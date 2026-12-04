"""Resume-first flow: upload a résumé, get matching jobs and prep; paste a JD, get a
tailored résumé and prep for that one job.

Discovery fetches each feed once for the visitor (nothing is saved as a recurring
source, so the background refresher never has to poll feeds for every visitor), and
feed responses are cached in memory for an hour so many visitors cost one upstream call.
"""

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.config import get_settings
from app.database.models import Job, PrepQuestion
from app.deps import DB, CurrentUser, get_profile
from app.jobs.ingestion import build_job, upsert_jobs
from app.jobs.matching import apply_match, recompute_all
from app.jobs.skills import SKILL_TO_TRACK
from app.jobs.sources import SourceError, SourceQuery, apply_filters, fetch
from app.routers.optimizer import run_optimization
from app.schemas import (
    PREP_TRACKS,
    DiscoverIn,
    DiscoverResult,
    DiscoverSource,
    JobCreate,
    TailorIn,
    TailorResult,
)

router = APIRouter(prefix="/api", tags=["start"])

# Company careers boards with steady engineering hiring in India (public ATS APIs).
COMPANY_BOARDS: list[tuple[str, str, str]] = [
    ("greenhouse", "groww", "Groww"),
    ("lever", "cred", "CRED"),
    ("lever", "meesho", "Meesho"),
    ("lever", "zeta", "Zeta"),
    ("ashby", "sarvam", "Sarvam AI"),
    ("ashby", "atlan", "Atlan"),
]
TECH_TITLES = "engineer, developer, sde, scientist, ml, llm, genai, ai, backend, frontend, full stack, python"
INDIA_PLACES = "india, bengaluru, bangalore, hyderabad, pune, chennai, mumbai, gurgaon, gurugram, noida, delhi"
# Remote roles a candidate in India can actually take (not "USA only" or "Europe only").
REMOTE_OPEN_TO_INDIA = "worldwide, anywhere, india, asia, apac"
PER_SOURCE_LIMIT = 40
CACHE_SECONDS = 3600

_cache: dict[tuple, tuple[float, list[JobCreate]]] = {}
_cache_lock = threading.Lock()


def _cached_fetch(q: SourceQuery) -> list[JobCreate]:
    key = (q.kind, q.query.lower(), q.location.lower(), q.limit)
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    jobs = fetch(q)
    with _cache_lock:
        _cache[key] = (now, jobs)
    return jobs


def _search_terms(roles: list[str], skills: list[str]) -> list[str]:
    """Short search phrases: feeds match whole phrases, so 'Senior Python Backend Engineer' finds little."""
    terms: list[str] = []
    for role in roles[:2]:
        words = [w for w in re.findall(r"[A-Za-z+#.]+", role) if w.lower() not in {"senior", "junior", "sr", "jr", "lead"}]
        if words:
            terms.append(" ".join(words[-2:]))
    if skills:
        terms.append(skills[0])
    return list(dict.fromkeys(t.lower() for t in terms)) or ["software engineer"]


def _plan(roles: list[str], skills: list[str], location: str) -> list[tuple[str, SourceQuery, str, str]]:
    """(display name, query, title filter, location filter) for every feed to check."""
    terms = _search_terms(roles, skills)
    plan = [
        (f"Remotive: {t}", SourceQuery("remotive", t, limit=100), TECH_TITLES, REMOTE_OPEN_TO_INDIA)
        for t in terms[:2]
    ]
    settings = get_settings()
    if settings.adzuna_app_id and settings.adzuna_app_key:
        where = location or "India"
        plan += [(f"Adzuna: {t}", SourceQuery("adzuna", t, location=where, limit=PER_SOURCE_LIMIT), "", "") for t in terms[:2]]
    places = f"{INDIA_PLACES}, {location.lower()}" if location else INDIA_PLACES
    plan += [
        (name, SourceQuery(kind, slug, company_name=name, limit=500), TECH_TITLES, places)
        for kind, slug, name in COMPANY_BOARDS
    ]
    return plan


@router.post("/start/discover", response_model=DiscoverResult)
def discover(payload: DiscoverIn, db: DB, user: CurrentUser):
    """Find real openings for the skills and roles read from the visitor's résumé."""
    profile = get_profile(db, user)
    if not profile.skills:
        raise HTTPException(400, "Upload your résumé first so we know which jobs to look for.")
    location = payload.location.strip()
    if location and location not in profile.locations:
        profile.locations = [*profile.locations, location]
        db.commit()

    plan = _plan(profile.target_roles, profile.skills, location)

    def run(item: tuple[str, SourceQuery, str, str]) -> tuple[str, list[JobCreate], str]:
        name, query, titles, places = item
        try:
            jobs = apply_filters(_cached_fetch(query), titles, places)
            if query.kind == "remotive":  # every Remotive job is remote, so check who may apply
                allowed = [p.strip() for p in places.split(",")]
                jobs = [j for j in jobs if any(p in j.location.lower() for p in allowed)]
            jobs = jobs[:PER_SOURCE_LIMIT]
            return name, jobs, ""
        except SourceError as exc:
            return name, [], str(exc)
        except Exception:  # one bad feed must not sink the whole search
            return name, [], "This source could not be reached right now."

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run, plan))

    found = created = 0
    sources: list[DiscoverSource] = []
    for (name, jobs, error), (_, query, _, _) in zip(results, plan):
        if jobs:
            created += upsert_jobs(db, jobs, query.kind, user.id).created
        found += len(jobs)
        sources.append(DiscoverSource(name=name, found=len(jobs), error=error))

    recompute_all(db, profile)
    matched = db.scalar(
        select(func.count()).select_from(Job).where(
            Job.user_id == user.id, Job.archived.is_(False), Job.match_score >= 50
        )
    )
    return DiscoverResult(found=found, created=created, matched=int(matched or 0), sources=sources)


def prep_for_skills(db: DB, user_id: int, missing: list[str], matched: list[str], limit: int = 12):
    """Questions for one job: those naming a missing skill first, then the tracks it needs."""
    focus = [s.lower() for s in missing]
    tracks = list(dict.fromkeys(SKILL_TO_TRACK[s] for s in [*focus, *matched] if SKILL_TO_TRACK.get(s) in PREP_TRACKS))
    if not tracks:
        tracks = list(PREP_TRACKS)
    questions = db.scalars(select(PrepQuestion).where(PrepQuestion.user_id == user_id)).all()
    rank = {t: i for i, t in enumerate(tracks)}

    def mentions(q: PrepQuestion) -> int:
        text = f"{q.question} {' '.join(q.tags)}".lower()
        return sum(1 for s in focus if re.search(rf"(?<![a-z]){re.escape(s)}(?![a-z])", text))

    picked = [q for q in questions if q.track in rank or mentions(q)]
    picked.sort(key=lambda q: (-mentions(q), rank.get(q.track, 99), q.confidence, q.id))
    return picked[:limit], tracks


@router.post("/tailor", response_model=TailorResult)
def tailor(payload: TailorIn, db: DB, user: CurrentUser):
    """Paste a job description: see your fit, get a tailored résumé and prep for that job."""
    profile = get_profile(db, user)
    if not profile.resume_text.strip():
        raise HTTPException(400, "Upload your résumé first.")

    data = JobCreate(
        title=payload.title.strip() or "Pasted job",
        company=payload.company.strip() or "Unknown company",
        location=payload.location.strip(),
        description=payload.description,
    )
    result = upsert_jobs(db, [data], "pasted", user.id)
    if result.created:
        job = db.get(Job, result.created_ids[0])
    else:  # same company/title/location pasted again: refresh its description
        fresh = build_job(data, "pasted", user.id)
        job = db.scalars(select(Job).where(Job.user_id == user.id, Job.fingerprint == fresh.fingerprint)).one()
        job.description, job.skills, job.archived = fresh.description, fresh.skills, False
    match = apply_match(job, profile)
    db.commit()

    optimization = run_optimization(db, user, job, profile.resume_text)
    missing = list(dict.fromkeys([*match.missing_skills, *optimization.missing_keywords]))
    prep, tracks = prep_for_skills(db, user.id, missing, match.matched_skills)
    return TailorResult(
        job=job,
        match_score=match.score,
        matched_skills=match.matched_skills,
        missing_skills=match.missing_skills,
        optimization=optimization,
        prep=prep,
        prep_tracks=tracks,
    )

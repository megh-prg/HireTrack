"""Resume-first flow: guest sessions, job discovery from a résumé, and paste-a-JD tailoring."""

import pytest
from fastapi.testclient import TestClient

from app.jobs.sources import SourceError
from app.main import app
from app.routers import start
from app.schemas import JobCreate

RESUME = """Megha Kumari
Python Backend Developer
SUMMARY
Backend developer with 2 years of experience building REST APIs with Python, FastAPI and PostgreSQL.
EXPERIENCE
Built FastAPI services with SQLAlchemy and Docker, wrote pytest suites, integrated LLM APIs.
SKILLS
Python, FastAPI, PostgreSQL, Docker, pytest, LLM, React
EDUCATION
MCA, Chandigarh University
"""

JD = """We are hiring a Python Backend Engineer in Bengaluru.
Requirements: Python, FastAPI, PostgreSQL, Redis, Kafka and Kubernetes.
You will design REST APIs and microservices, and own system design for high-traffic services."""


def _job(title: str, company: str, location: str, description: str) -> JobCreate:
    return JobCreate(title=title, company=company, location=location, description=description)


@pytest.fixture(autouse=True)
def fake_feeds(monkeypatch):
    """No network in tests: every feed answers from fixed data, one board is down."""
    start._cache.clear()

    def fake_fetch(q):
        if q.kind == "remotive":
            return [
                _job(f"Python Developer ({q.query})", "RemoteCo", "Worldwide", "Python FastAPI PostgreSQL Docker"),
                _job("Backend Engineer", "UsOnly", "USA", "Python"),  # filtered out: remote but US-only
                _job("Content Creator", "RemoteCo", "Worldwide", "YouTube channel about Python"),  # not a tech title
            ]
        if q.query == "groww":
            return [
                _job("Backend Engineer", "Groww", "Bengaluru", "Python, Django, PostgreSQL, Redis"),
                _job("Finance Analyst", "Groww", "Bengaluru", "Excel"),  # filtered out: not a tech title
                _job("Software Engineer", "Groww", "New York", "Go"),  # filtered out: not in India
            ]
        if q.query == "cred":
            raise SourceError("cred board is down")
        return []

    monkeypatch.setattr(start, "fetch", fake_fetch)


def _with_resume(client):
    assert client.put("/api/resume", json={"resume_text": RESUME}).status_code == 200
    built = client.post("/api/resume/build-profile")
    assert built.status_code == 200, built.text
    assert "python" in built.json()["skills"]


def test_guest_sessions_are_private_and_seeded():
    with TestClient(app) as anon:
        first = anon.post("/api/auth/guest")
        second = anon.post("/api/auth/guest")
    assert first.status_code == second.status_code == 201
    a, b = first.json()["token"], second.json()["token"]
    assert a != b

    with TestClient(app) as c:
        c.headers["Authorization"] = f"Bearer {a}"
        assert c.put("/api/resume", json={"resume_text": "guest A resume"}).status_code == 200
        assert len(c.get("/api/prep/questions").json()) > 0  # prep catalog is ready immediately
        c.headers["Authorization"] = f"Bearer {b}"
        assert c.get("/api/resume").json()["resume_text"] == ""


def test_guest_account_cannot_be_logged_into(client):
    me = client.post("/api/auth/guest").json()
    assert me["email"] == ""
    resp = client.post("/api/auth/login", json={"email": "guest-x@guest.hiretrack", "password": "!!!!!!"})
    assert resp.status_code == 401


def test_discover_needs_a_resume_first(client):
    resp = client.post("/api/start/discover", json={})
    assert resp.status_code == 400


def test_discover_finds_filters_and_scores_jobs(client):
    _with_resume(client)
    resp = client.post("/api/start/discover", json={"location": "Bengaluru"})
    assert resp.status_code == 200, resp.text
    body = resp.json()

    by_name = {s["name"]: s for s in body["sources"]}
    assert by_name["Groww"]["found"] == 1
    assert by_name["CRED"]["error"] == "cred board is down"
    assert body["created"] >= 2

    jobs = client.get("/api/jobs", params={"sort": "score"}).json()
    titles = {j["title"] for j in jobs}
    assert "Backend Engineer" in titles
    assert "Finance Analyst" not in titles and "Software Engineer" not in titles
    assert "Content Creator" not in titles
    assert not any(j["company"] == "UsOnly" for j in jobs)
    assert all(j["match_score"] is not None for j in jobs)
    assert "Bengaluru" in client.get("/api/profile").json()["locations"]

    # Running it again adds nothing new (deduplicated) and does not refetch (cached).
    again = client.post("/api/start/discover", json={"location": "Bengaluru"}).json()
    assert again["created"] == 0


def test_discover_does_not_create_recurring_sources(client):
    _with_resume(client)
    client.post("/api/start/discover", json={})
    assert client.get("/api/sources").json() == []


def test_tailor_needs_a_resume(client):
    resp = client.post("/api/tailor", json={"title": "Backend Engineer", "description": JD})
    assert resp.status_code == 400


def test_tailor_scores_tailors_and_focuses_prep(client):
    _with_resume(client)
    resp = client.post(
        "/api/tailor",
        json={"title": "Python Backend Engineer", "company": "Acme", "location": "Bengaluru", "description": JD},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert "python" in body["matched_skills"]
    assert {"redis", "kafka"} <= set(body["missing_skills"])
    assert body["optimization"]["job_id"] == body["job"]["id"]
    assert 0 <= body["optimization"]["score_before"] <= 100
    assert body["prep"], "expected prep questions for this job"
    assert body["prep_tracks"][0] in {"backend", "system-design", "python", "sql"}

    # Pasting the same job again updates it instead of creating a duplicate.
    client.post(
        "/api/tailor",
        json={"title": "Python Backend Engineer", "company": "Acme", "location": "Bengaluru", "description": JD + " Celery."},
    )
    pasted = [j for j in client.get("/api/jobs").json() if j["source"] == "pasted"]
    assert len(pasted) == 1
    assert "celery" in pasted[0]["skills"]


def test_search_terms_are_short_phrases():
    terms = start._search_terms(["Senior Python Backend Engineer", "AI Developer"], ["python", "fastapi"])
    assert terms == ["backend engineer", "ai developer", "python"]
    assert start._search_terms([], []) == ["software engineer"]


def test_roles_are_read_from_the_resume_without_ai(client):
    _with_resume(client)
    assert "Python Backend Developer" in client.get("/api/profile").json()["target_roles"]


def test_infer_roles():
    from app.jobs.skills import infer_roles

    text = "SUMMARY\nSoftware Engineer with 2 years. Previously AI Developer at Canum."
    assert infer_roles(text) == ["Software Engineer", "AI Developer"]
    assert infer_roles("Hobbies: cooking") == []

"""Optimizer fixes: singular section headings, clean JD keywords, AI retries, and a
rewrite that never scores lower just because it lost its section headings."""

import json

import pytest

from app.optimizer import ai, pipeline
from app.optimizer.ats import score_resume_against_jd
from app.optimizer.jd import clean_keywords
from app.optimizer.parse import detect_sections
from app.optimizer.pipeline import optimize_resume_for_job, resume_dict_to_text

RESUME = """SUMMARY
Python backend developer building REST APIs.
EXPERIENCE
- AI Developer: integrated backend APIs into an LLM chat assistant
PROJECT
- Kavach: FastAPI service with PostgreSQL, Redis and Docker
TECHNICAL SKILLS
Python, FastAPI, PostgreSQL, Redis, Docker
EDUCATION
MCA, Chandigarh University
"""


def test_singular_project_heading_counts_as_projects():
    sections = detect_sections(RESUME)
    assert "projects" in sections["present"]
    assert sections["missing"] == ["certifications"]


def test_section_aliases_and_word_boundaries():
    assert "experience" in detect_sections("Work History\nAcme")["present"]
    assert "projects" not in detect_sections("I projected sales")["present"]


def test_missing_certifications_does_not_lower_the_score():
    with_certs = score_resume_against_jd(RESUME + "\nCERTIFICATIONS\nAWS", ["python"])
    without = score_resume_against_jd(RESUME, ["python"])
    assert with_certs["breakdown"]["section_presence"] == without["breakdown"]["section_presence"] == 100


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("willingness to learn ruby", ["ruby"]),
        ("proficiency with ruby", ["ruby"]),
        ("ruby on rails knowledge", ["ruby on rails"]),
        ("ruby or go", ["ruby", "go"]),
        ("interest in cloud platforms", ["cloud platforms"]),
        ("infrastructure as code tools", ["infrastructure as code"]),
        ("strong experience with FastAPI", ["fastapi"]),
        ("CI/CD", ["ci/cd"]),
        ("collaboration mindset", []),
        ("application and systems observability", []),
    ],
)
def test_clean_keywords(phrase, expected):
    assert clean_keywords([phrase]) == expected


def test_clean_keywords_dedupes():
    assert clean_keywords(["Python", "python", "strong python skills"]) == ["python"]


def test_flattened_rewrite_keeps_section_headings():
    text = resume_dict_to_text(
        {"summary": "Dev", "skills": ["python"], "experience": ["Built an API"], "projects": ["Kavach"],
         "education": ["MCA"]}
    )
    assert set(detect_sections(text)["present"]) >= {"summary", "skills", "experience", "projects", "education"}


class _FakeModels:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def generate_content(self, **_):
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return type("Resp", (), {"text": reply})()


@pytest.fixture()
def fake_gemini(monkeypatch):
    def install(replies):
        models = _FakeModels(replies)
        monkeypatch.setattr(ai, "_client", type("Client", (), {"models": models})())
        monkeypatch.setattr(ai, "RETRY_DELAYS", (0, 0))
        return models
    return install


def test_ai_call_retries_after_a_busy_error(fake_gemini):
    models = fake_gemini([RuntimeError("429 RESOURCE_EXHAUSTED"), "not json", json.dumps({"ok": 1})])
    assert ai._generate_json("prompt") == {"ok": 1}
    assert models.calls == 3


def test_ai_call_gives_up_after_three_attempts(fake_gemini):
    fake_gemini([RuntimeError("429")] * 3)
    with pytest.raises(ai.AIServiceUnavailable):
        ai._generate_json("prompt")


def test_tailored_resume_does_not_score_lower_than_original(fake_gemini, monkeypatch):
    jd_keywords = {"required_skills": ["Python", "FastAPI", "PostgreSQL"], "preferred_skills": ["Redis"],
                   "tools": ["Docker"], "roles": ["backend engineer"]}
    rewrite = {
        "summary": "Python backend developer building REST APIs with FastAPI and PostgreSQL.",
        "skills": ["Python", "FastAPI", "PostgreSQL", "Redis", "Docker"],
        "experience": ["AI Developer: integrated backend APIs into an LLM chat assistant"],
        "projects": ["Kavach: FastAPI service with PostgreSQL, Redis and Docker"],
        "education": ["MCA, Chandigarh University"],
        "certifications": [],
    }
    fake_gemini([json.dumps(jd_keywords), json.dumps(rewrite)])
    seen = {}
    real = ai.generate_optimized_resume

    def spy(resume_text, job_description, keywords=None):
        seen["keywords"] = keywords
        return real(resume_text, job_description, keywords)

    monkeypatch.setattr(pipeline, "generate_optimized_resume", spy)
    result = optimize_resume_for_job(RESUME, "Python backend engineer: FastAPI, PostgreSQL, Redis, Docker.")
    assert result["ai_available"] is True
    assert "fastapi" in seen["keywords"]  # the rewrite is told which keywords to use
    assert result["score_after"] >= result["score_before"]

"""Turn a job description into required/preferred skill lists.

Wraps the Gemini call and degrades to an empty keyword set if the AI is
unavailable, so a transient outage never crashes the optimize flow.
"""

import logging
import re

from app.optimizer.ai import AIServiceUnavailable, extract_jd_keywords

logger = logging.getLogger("hiretrack.optimizer")

# Wording around a skill that a résumé would never contain word for word.
_ADJECTIVES = re.compile(r"^(?:(?:strong|solid|good|deep|basic|excellent|hands[- ]on|proven|prior)\s+)+", re.I)
_LEADING = re.compile(
    r"^(?:experience(?:\s+(?:with|in|of|using|working\s+(?:on|with)|optimi[sz]ing|building))?|"
    r"proficiency\s+(?:with|in)|knowledge\s+of|familiarity\s+with|understanding\s+of|"
    r"willingness\s+to\s+learn|interest\s+in|ability\s+to\s+use|expertise\s+in)\s+",
    re.I,
)
_TRAILING = re.compile(r"\s+(?:knowledge|skills?|experience|proficiency|tools|frameworks?|understanding)$", re.I)
_SOFT = re.compile(
    r"\b(mindset|collaboration|communication|teamwork|ownership|attitude|passion|curiosity|"
    r"problem[- ]solving|leadership|self[- ]starter|willingness|team player)\b",
    re.I,
)
MAX_KEYWORD_WORDS = 3


def clean_keywords(items: list) -> list[str]:
    """Turn the model's phrases into searchable skill names.

    "proficiency with ruby" -> "ruby", "ruby or go" -> "ruby", "go";
    soft skills and long phrases ("application and systems observability") are dropped,
    because no résumé contains them word for word and they only drag the ATS score down.
    """
    cleaned: list[str] = []
    for raw in items:
        text = str(raw).strip().lower()
        for part in re.split(r"\s+or\s+|\s*/\s*(?=[a-z]{3,})|,\s*", text):
            part = _LEADING.sub("", _ADJECTIVES.sub("", part.strip(" .;:")))
            part = _TRAILING.sub("", _ADJECTIVES.sub("", part)).strip()
            if not part or _SOFT.search(part) or len(part.split()) > MAX_KEYWORD_WORDS:
                continue
            if part not in cleaned:
                cleaned.append(part)
    return cleaned


def analyze_job_description(jd_text: str) -> dict:
    ai_degraded = False
    try:
        ai_result = extract_jd_keywords(jd_text)
    except AIServiceUnavailable:
        logger.warning("JD keyword extraction unavailable; using empty keyword set")
        ai_result = {"required_skills": [], "preferred_skills": [], "tools": [], "roles": []}
        ai_degraded = True

    required_skills = clean_keywords(ai_result.get("required_skills", []))
    preferred_skills = [s for s in clean_keywords(ai_result.get("preferred_skills", [])) if s not in required_skills]
    tools = clean_keywords(ai_result.get("tools", []))
    roles = [str(r).strip().lower() for r in ai_result.get("roles", []) if str(r).strip()]

    skills = list({*required_skills, *preferred_skills})
    keyword_set = list({*skills, *tools, *roles})
    return {
        "keywords": sorted(keyword_set),
        "skills": skills,
        "required_skills": required_skills,
        "preferred_skills": preferred_skills,
        "tools": tools,
        "roles": roles,
        "ai_degraded": ai_degraded,
    }

"""Filter raw job listings for SDE intern roles matching the user's criteria."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Iterable

from .scrapers import Job


@dataclass
class FilterConfig:
    role_keywords: list[str]      # any-match in title
    exclude_keywords: list[str]   # if any matches title, drop
    location_preferences: list[str]   # any-match in location (case-insensitive)
    require_intern_in_title: bool = True
    must_match_at_least_one_skill: bool = False


def _norm(s: str) -> str:
    return (s or "").lower().strip()


def _any_in(needles: list[str], hay: str) -> bool:
    hay = _norm(hay)
    return any(n.strip() and n.strip().lower() in hay for n in needles)


# Strong SDE signals to disambiguate from non-engineering interns
SDE_TITLE_HINTS = [
    "software", "engineer", "engineering", "developer", "swe", "sde",
    "frontend", "front-end", "front end", "backend", "back-end", "back end",
    "fullstack", "full-stack", "full stack", "web", "platform", "infrastructure",
    "ios", "android", "mobile",
]


def is_intern_role(title: str) -> bool:
    t = _norm(title)
    intern_signals = ["intern", "internship", "co-op", "coop ", "trainee"]
    return any(s in t for s in intern_signals)


def is_sde_role(title: str) -> bool:
    t = _norm(title)
    return any(s in t for s in SDE_TITLE_HINTS)


def passes_exclude(title: str, exclude: list[str]) -> bool:
    """Returns True if the title is OK (does NOT match any exclude keyword)."""
    t = _norm(title)
    for kw in exclude:
        kw = kw.strip().lower()
        if not kw:
            continue
        # Exclude seniority terms only if they refer to the role, not the company.
        if kw in t:
            return False
    return True


def location_match(location: str, prefs: list[str]) -> bool:
    if not prefs:
        return True
    return _any_in(prefs, location)


def filter_jobs(jobs: Iterable[Job], cfg: FilterConfig,
                applicant_skills: list[str] | None = None) -> list[Job]:
    out: list[Job] = []
    applicant_skills = [s.lower() for s in (applicant_skills or [])]
    for j in jobs:
        if cfg.require_intern_in_title and not is_intern_role(j.title):
            continue
        if not is_sde_role(j.title):
            continue
        if not passes_exclude(j.title, cfg.exclude_keywords):
            continue
        if not location_match(j.location, cfg.location_preferences):
            continue
        if cfg.must_match_at_least_one_skill and applicant_skills:
            desc = _norm(j.description)
            if not any(s in desc for s in applicant_skills):
                continue
        out.append(j)
    return out


def score_job(job: Job, applicant_skills: list[str]) -> int:
    """Simple match score: number of resume skills that appear in the JD."""
    desc = _norm(job.description) + " " + _norm(job.title)
    return sum(1 for s in applicant_skills if s.lower() in desc)

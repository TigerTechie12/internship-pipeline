"""Pull job listings from public ATS APIs.

These are official, public, documented JSON endpoints — no scraping or auth.
- Greenhouse: https://developers.greenhouse.io/job-board.html
- Lever:      https://github.com/lever/postings-api
- Ashby:      https://developers.ashbyhq.com/reference/getjobpostings
"""
from __future__ import annotations
import time
from dataclasses import dataclass, asdict
from typing import Iterable

import requests

UA = {"User-Agent": "internship-pipeline/1.0 (+personal-use)"}
TIMEOUT = 20


@dataclass
class Job:
    company: str          # display name
    company_slug: str     # ATS slug
    ats: str              # 'greenhouse' | 'lever' | 'ashby'
    title: str
    location: str
    url: str
    description: str
    external_id: str
    yc_batch: str | None = None
    tags: list[str] | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _safe_get(url: str, params: dict | None = None) -> dict | list | None:
    try:
        r = requests.get(url, headers=UA, timeout=TIMEOUT, params=params)
        if r.status_code != 200:
            return None
        return r.json()
    except (requests.RequestException, ValueError):
        return None


def fetch_greenhouse(slug: str) -> list[dict]:
    data = _safe_get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
                     params={"content": "true"})
    if not data or not isinstance(data, dict):
        return []
    jobs = []
    for j in data.get("jobs", []):
        jobs.append({
            "title": j.get("title", ""),
            "location": (j.get("location") or {}).get("name", "Unknown"),
            "url": j.get("absolute_url", ""),
            "description": _strip_html(j.get("content", "") or "")[:4000],
            "external_id": str(j.get("id", "")),
        })
    return jobs


def fetch_lever(slug: str) -> list[dict]:
    data = _safe_get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
    if not data or not isinstance(data, list):
        return []
    jobs = []
    for j in data:
        cats = j.get("categories") or {}
        jobs.append({
            "title": j.get("text", ""),
            "location": cats.get("location") or cats.get("allLocations", ["Unknown"])[0]
                        if cats.get("allLocations") else cats.get("location", "Unknown"),
            "url": j.get("hostedUrl", ""),
            "description": (j.get("descriptionPlain") or j.get("description", ""))[:4000],
            "external_id": j.get("id", ""),
        })
    return jobs


def fetch_ashby(slug: str) -> list[dict]:
    data = _safe_get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
                     params={"includeCompensation": "true"})
    if not data or not isinstance(data, dict):
        return []
    jobs = []
    for j in data.get("jobs", []):
        jobs.append({
            "title": j.get("title", ""),
            "location": j.get("locationName") or "Unknown",
            "url": j.get("jobUrl", ""),
            "description": (j.get("descriptionPlain") or j.get("description", ""))[:4000],
            "external_id": j.get("id", ""),
        })
    return jobs


SCRAPERS = {
    "greenhouse": fetch_greenhouse,
    "lever": fetch_lever,
    "ashby": fetch_ashby,
}


def _strip_html(html: str) -> str:
    """Quick-and-dirty HTML stripping. Good enough for descriptions."""
    import html as _html
    import re as _re
    text = _re.sub(r"<[^>]+>", " ", html)
    text = _html.unescape(text)
    text = _re.sub(r"\s+", " ", text)
    return text.strip()


def fetch_all(companies: list[dict], delay_seconds: float = 0.4,
              progress_cb=None) -> Iterable[Job]:
    """Iterate through every company and yield Job records.

    `delay_seconds` is a small inter-request pause to be polite to the ATS APIs.
    `progress_cb(i, total, company_name, n_jobs)` is called after each company.
    """
    total = len(companies)
    for i, c in enumerate(companies, 1):
        scraper = SCRAPERS.get(c.get("ats", ""))
        if not scraper:
            if progress_cb:
                progress_cb(i, total, c.get("name", "?"), 0)
            continue
        raw_jobs = scraper(c["slug"])
        if progress_cb:
            progress_cb(i, total, c.get("name", c["slug"]), len(raw_jobs))
        for rj in raw_jobs:
            yield Job(
                company=c.get("name", c["slug"]),
                company_slug=c["slug"],
                ats=c["ats"],
                title=rj["title"],
                location=rj["location"],
                url=rj["url"],
                description=rj["description"],
                external_id=rj["external_id"],
                yc_batch=c.get("yc_batch"),
                tags=c.get("tags", []),
            )
        time.sleep(delay_seconds)

"""LinkedIn + Indeed + Glassdoor discovery via python-jobspy.

Unlike the HTML scrapers, jobspy returns rich structured data — so this source
returns full JobPosting objects directly via `discover_jobs()`, bypassing the
generic LLM extractor.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from shared.models import JobPosting

SOURCE = "jobspy"
DEFAULT_TERMS = [
    "data engineer",
    "machine learning engineer",
    "data analyst",
    "ai engineer",
    "data scientist",
]


def _safe(d: dict, key: str, default: str = "") -> str:
    v = d.get(key)
    if v is None:
        return default
    s = str(v).strip()
    return "" if s.lower() == "nan" else s


def _parse_date(v: Any) -> date | None:
    if v is None:
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except (ValueError, TypeError):
        return None


def discover_jobs(
    search_terms: list[str] | None = None,
    location: str = "Morocco",
    results_wanted: int = 15,
    sites: tuple[str, ...] = ("linkedin", "indeed", "glassdoor"),
    hours_old: int = 168,  # 7 days
) -> list[JobPosting]:
    try:
        from jobspy import scrape_jobs
    except ImportError:
        print("[jobspy] python-jobspy not installed; skipping")
        return []

    out: list[JobPosting] = []
    seen: set[tuple[str, str]] = set()
    for term in (search_terms or DEFAULT_TERMS):
        try:
            df = scrape_jobs(
                site_name=list(sites),
                search_term=term,
                location=location,
                results_wanted=results_wanted,
                hours_old=hours_old,
                country_indeed="Morocco",
            )
        except Exception as e:
            print(f"[jobspy] term '{term}' failed: {e}")
            continue
        if df is None or df.empty:
            continue
        for _, row in df.iterrows():
            d = row.to_dict()
            site = _safe(d, "site") or "jobspy"
            url = _safe(d, "job_url") or _safe(d, "job_url_direct")
            if not url:
                continue
            jid = _safe(d, "id") or url
            key = (site, jid)
            if key in seen:
                continue
            seen.add(key)
            desc = _safe(d, "description")
            out.append(
                JobPosting(
                    source=f"jobspy/{site}",
                    external_id=jid[:120],
                    url=url,
                    company=_safe(d, "company"),
                    role=_safe(d, "title"),
                    location=_safe(d, "location"),
                    contract_type=_safe(d, "job_type"),
                    seniority="",
                    salary=_safe(d, "min_amount") + ("-" + _safe(d, "max_amount") if _safe(d, "max_amount") else ""),
                    language="en" if any(c.isascii() for c in desc[:50]) and "le " not in desc[:50].lower() else "fr",
                    jd_text=desc[:8000],
                    jd_summary=desc[:280],
                    apply_url=_safe(d, "job_url_direct") or url,
                    closes_at=_parse_date(d.get("date_posted")),
                )
            )
    return out

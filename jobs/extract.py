"""Generic JD detail-page → JobPosting extractor.

Fetches the page, strips to readable text, and asks the fast LLM to populate a
strict JSON schema. Source-agnostic — works as long as the detail page contains
the JD in human-readable French or English.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

from bs4 import BeautifulSoup

from shared import http, llm
from shared.models import JobPosting

_SYSTEM = """Tu es un extracteur d'offres d'emploi. À partir du texte brut d'une
page d'offre d'emploi marocaine (français ou anglais), produis un JSON strict
avec ces champs :

{
  "company": "...",            // nom de l'entreprise (vide si inconnu)
  "role": "...",               // intitulé du poste
  "location": "...",           // ville ou région
  "contract_type": "...",      // CDI, CDD, Stage, Freelance, Alternance, ...
  "seniority": "...",          // junior, mid, senior, ou ''
  "salary": "...",             // brut si visible, sinon ''
  "language": "fr",            // 'fr' ou 'en'
  "jd_text": "...",            // texte propre de la description (max ~3000 chars)
  "jd_summary": "...",         // résumé en 2 phrases (max 280 chars)
  "apply_url": "...",          // URL de candidature si différente, sinon ''
  "closes_at": "YYYY-MM-DD"    // date limite si visible, sinon null
}

Réponds UNIQUEMENT par le JSON, sans backticks ni commentaire."""


def _clean_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "iframe", "header", "footer", "nav"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text[:18_000]


def _parse_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def extract_job(source: str, external_id: str, url: str) -> Optional[JobPosting]:
    try:
        resp = http.get(url)
    except Exception as e:
        print(f"[extract] {source} {external_id}: fetch failed: {e}")
        return None
    text = _clean_text(resp.text)
    if len(text) < 200:
        print(f"[extract] {source} {external_id}: page too short, skipping")
        return None

    try:
        data = llm.chat_json(
            [
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": text},
            ],
            task=llm.TASK_DISCOVER,
            max_tokens=2048,
        )
    except Exception as e:
        print(f"[extract] {source} {external_id}: LLM failed: {e}")
        return None

    return JobPosting(
        source=source,
        external_id=external_id,
        url=url,
        company=str(data.get("company") or "").strip(),
        role=str(data.get("role") or "").strip(),
        location=str(data.get("location") or "").strip(),
        contract_type=str(data.get("contract_type") or "").strip(),
        seniority=str(data.get("seniority") or "").strip(),
        salary=str(data.get("salary") or "").strip(),
        language=str(data.get("language") or "fr").strip()[:2] or "fr",
        jd_text=str(data.get("jd_text") or "").strip(),
        jd_summary=str(data.get("jd_summary") or "").strip(),
        apply_url=str(data.get("apply_url") or url).strip(),
        closes_at=_parse_date(data.get("closes_at")),
    )

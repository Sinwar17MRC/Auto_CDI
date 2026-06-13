"""Anapec (public job service of Morocco).

Anapec's portal uses Liferay; URL patterns vary. We scan for any anchor that looks
like a job detail page (path contains 'offre' or query has a job id). Tune
heuristic over time as needed.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from shared import http

SOURCE = "anapec"
BASE = "https://www.anapec.org"
LISTING = BASE + "/web/guest/offres-d-emploi"
_ID_RE = re.compile(r"(?:offre|job|emploi)[^?]*?[?&_][^=]*?id[^=]*?=(\d+)", re.IGNORECASE)


def discover(max_pages: int = 1) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    try:
        resp = http.get(LISTING)
    except Exception as e:
        print(f"[anapec] listing failed: {e}")
        return out
    soup = BeautifulSoup(resp.text, "html.parser")
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "offre" not in href.lower():
            continue
        m = _ID_RE.search(href)
        if not m:
            continue
        external_id = m.group(1)
        if external_id in seen:
            continue
        seen.add(external_id)
        out.append((external_id, urljoin(BASE, href)))
    return out

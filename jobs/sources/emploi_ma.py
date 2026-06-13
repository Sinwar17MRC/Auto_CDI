"""Emploi.ma — major Moroccan job board.

Listing URL: https://www.emploi.ma/recherche-jobs-maroc?page={n}
Detail URL pattern: https://www.emploi.ma/offre-emploi-maroc/{slug}-{id}
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from shared import http

SOURCE = "emploi_ma"
BASE = "https://www.emploi.ma"
LISTING = BASE + "/recherche-jobs-maroc?page={page}"
_DETAIL_RE = re.compile(r"/offre-emploi-maroc/[^\"']+?-(\d+)(?:\?|#|$|\")", re.IGNORECASE)


def discover(max_pages: int = 2) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for page in range(1, max_pages + 1):
        try:
            resp = http.get(LISTING.format(page=page))
        except Exception as e:
            print(f"[emploi_ma] page {page} failed: {e}")
            continue
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"]
            m = _DETAIL_RE.search(href + '"')
            if not m:
                continue
            external_id = m.group(1)
            if external_id in seen:
                continue
            seen.add(external_id)
            out.append((external_id, urljoin(BASE, href)))
    return out

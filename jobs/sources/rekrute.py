"""Rekrute.com — Morocco's largest job board.

Listing URL pattern: https://www.rekrute.com/offres.html?p={page}
Detail URL pattern: https://www.rekrute.com/offre-emploi-{slug}-{id}.html
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from shared import http

SOURCE = "rekrute"
BASE = "https://www.rekrute.com"
LISTING = BASE + "/offres.html?p={page}"
_DETAIL_RE = re.compile(r"/offre-emploi-[^\"']+?(\d+)\.html", re.IGNORECASE)


def discover(max_pages: int = 2) -> list[tuple[str, str]]:
    """Return [(external_id, detail_url), ...] from the first `max_pages` listing pages."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for page in range(1, max_pages + 1):
        try:
            resp = http.get(LISTING.format(page=page))
        except Exception as e:
            print(f"[rekrute] page {page} failed: {e}")
            continue
        soup = BeautifulSoup(resp.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"]
            m = _DETAIL_RE.search(href)
            if not m:
                continue
            external_id = m.group(1)
            if external_id in seen:
                continue
            seen.add(external_id)
            out.append((external_id, urljoin(BASE, href)))
    return out

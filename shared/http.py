"""HTTP client with browser-like defaults to survive basic anti-bot."""
from __future__ import annotations

import random
import time

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

_UAS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:122.0) Gecko/20100101 Firefox/122.0",
]


def _headers() -> dict[str, str]:
    return {
        "User-Agent": random.choice(_UAS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    }


_last_hit: dict[str, float] = {}
_MIN_GAP = 1.0  # seconds between hits to the same host


def _throttle(host: str) -> None:
    now = time.monotonic()
    prev = _last_hit.get(host, 0.0)
    gap = now - prev
    if gap < _MIN_GAP:
        time.sleep(_MIN_GAP - gap + random.uniform(0, 0.3))
    _last_hit[host] = time.monotonic()


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=2, max=10),
    retry=retry_if_exception_type((httpx.HTTPError,)),
    reraise=True,
)
def get(url: str, *, timeout: float = 20.0, follow_redirects: bool = True) -> httpx.Response:
    host = httpx.URL(url).host
    _throttle(host)
    with httpx.Client(headers=_headers(), timeout=timeout, follow_redirects=follow_redirects) as c:
        r = c.get(url)
        r.raise_for_status()
        return r

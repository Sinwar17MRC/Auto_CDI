from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _req(name: str) -> str:
    val = os.environ.get(name)
    if not val:
        raise RuntimeError(
            f"Missing required env var: {name}. Copy .env.example to .env and fill it in."
        )
    return val


def _opt(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


class Settings:
    OPENROUTER_API_KEY = property(lambda self: _req("OPENROUTER_API_KEY"))
    DATABASE_URL = property(lambda self: _req("DATABASE_URL"))

    # Per-task models
    DISCOVER_MODEL = _opt("DISCOVER_MODEL", "google/gemini-2.5-flash")
    TAILOR_MODEL = _opt("TAILOR_MODEL", "anthropic/claude-sonnet-4")
    EMAIL_MODEL = _opt("EMAIL_MODEL", "anthropic/claude-sonnet-4")
    # Back-compat aliases
    LLM_MODEL_FAST = _opt("LLM_MODEL_FAST", _opt("DISCOVER_MODEL", "google/gemini-2.5-flash"))
    LLM_MODEL_QUALITY = _opt("LLM_MODEL_QUALITY", _opt("TAILOR_MODEL", "anthropic/claude-sonnet-4"))

    CV_BASE_DIR = Path(_opt("CV_BASE_DIR", str(Path.home() / "OneDrive" / "Bureau" / "cvbz")))
    ADAPTATION_MODE = _opt("ADAPTATION_MODE", "aggressive").lower()
    MIN_FIT_SCORE = int(_opt("MIN_FIT_SCORE", "3"))
    TAILOR_PARALLELISM = int(_opt("TAILOR_PARALLELISM", "4"))
    DISCOVER_INTERVAL_HOURS = int(_opt("DISCOVER_INTERVAL_HOURS", "8"))

    GMAIL_ADDRESS = _opt("GMAIL_ADDRESS")
    GMAIL_APP_PASSWORD = _opt("GMAIL_APP_PASSWORD")
    GMAIL_OAUTH_CLIENT_ID = _opt("GMAIL_OAUTH_CLIENT_ID")
    GMAIL_OAUTH_CLIENT_SECRET = _opt("GMAIL_OAUTH_CLIENT_SECRET")
    TELEGRAM_BOT_TOKEN = _opt("TELEGRAM_BOT_TOKEN")
    TELEGRAM_CHAT_ID = _opt("TELEGRAM_CHAT_ID")

    MAX_JOBS_PER_RUN = int(_opt("MAX_JOBS_PER_RUN", "20"))
    JOB_FRESHNESS_DAYS = int(_opt("JOB_FRESHNESS_DAYS", "30"))

    DATA_DIR = ROOT / "data"
    LOGS_DIR = DATA_DIR / "logs"
    DIGEST_PATH = DATA_DIR / "digest.md"
    JOBS_XLSX = DATA_DIR / "jobs.xlsx"
    OUTBOX_DIR = ROOT / "jobs" / "outbox"


settings = Settings()

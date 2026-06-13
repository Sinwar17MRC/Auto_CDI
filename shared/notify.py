"""Multi-channel notification fan-out. All channels are optional — falls back to digest.md."""
from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass, field
from datetime import datetime
from email.message import EmailMessage

import httpx

from .config import settings


@dataclass
class DigestSection:
    title: str
    body_md: str
    items: list[str] = field(default_factory=list)

    def render(self) -> str:
        lines = [f"## {self.title}", "", self.body_md.strip()]
        if self.items:
            lines.append("")
            lines.extend(f"- {it}" for it in self.items)
        return "\n".join(lines).strip()


def _render(subject: str, sections: list[DigestSection]) -> str:
    head = f"# {subject}\n\n_{datetime.now().strftime('%Y-%m-%d %H:%M')}_\n"
    return head + "\n\n" + "\n\n".join(s.render() for s in sections) + "\n"


def _send_email(subject: str, body: str) -> bool:
    if not (settings.GMAIL_ADDRESS and settings.GMAIL_APP_PASSWORD):
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.GMAIL_ADDRESS
    msg["To"] = settings.GMAIL_ADDRESS
    msg.set_content(body)
    ctx = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx) as s:
        s.login(settings.GMAIL_ADDRESS, settings.GMAIL_APP_PASSWORD)
        s.send_message(msg)
    return True


def _send_telegram(body: str) -> bool:
    if not (settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID):
        return False
    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
    # Telegram caps at 4096 chars per message.
    for chunk_start in range(0, len(body), 3800):
        chunk = body[chunk_start : chunk_start + 3800]
        r = httpx.post(
            url,
            json={"chat_id": settings.TELEGRAM_CHAT_ID, "text": chunk, "disable_web_page_preview": True},
            timeout=15,
        )
        r.raise_for_status()
    return True


def digest(subject: str, sections: list[DigestSection]) -> dict[str, bool]:
    body = _render(subject, sections)
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    settings.DIGEST_PATH.write_text(body, encoding="utf-8")
    results = {"digest_md": True, "email": False, "telegram": False}
    try:
        results["email"] = _send_email(subject, body)
    except Exception as e:
        print(f"[notify] email failed: {e}")
    try:
        results["telegram"] = _send_telegram(body)
    except Exception as e:
        print(f"[notify] telegram failed: {e}")
    return results

"""Quick application status summary — used by the CLI and Telegram /status."""
from __future__ import annotations

from shared import db


def text_report() -> str:
    counts = db.status_counts()
    recent = db.recent_applications(limit=10)
    lines: list[str] = ["📊 auto-pfe status\n"]
    if counts:
        lines.append("By status:")
        for k in (
            "discovered",
            "approved",
            "ready",
            "awaiting_confirmation",
            "email_drafted",
            "submitted",
            "interviewing",
            "rejected",
            "offer",
            "passed",
        ):
            n = counts.get(k, 0)
            if n:
                lines.append(f"  {k}: {n}")
        other = set(counts) - {
            "discovered",
            "approved",
            "ready",
            "awaiting_confirmation",
            "email_drafted",
            "submitted",
            "interviewing",
            "rejected",
            "offer",
            "passed",
        }
        for k in sorted(other):
            lines.append(f"  {k}: {counts[k]}")
    else:
        lines.append("(no applications yet)")
    if recent:
        lines.append("\nRecent activity:")
        for r in recent:
            when = (r.get("applied_at") or r.get("response_at") or "").__str__()[:10]
            lines.append(f"  {when}  {r['status']:<14}  {r['company']} — {r['role']}")
    return "\n".join(lines)

"""Telegram bot: shortlist cards, confirmation cards with PDFs, /status command,
and a callback poll loop that drives state transitions."""
from __future__ import annotations

import json
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from shared import db
from shared.config import settings
from shared.models import ApplicationStatus, JobPosting

_API = "https://api.telegram.org/bot{token}/{method}"
_OFFSET_KEY = "telegram_offset"


# --------------------------------------------------------------------------- core
def _enabled() -> bool:
    return bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID)


def _call(method: str, **payload: Any) -> dict[str, Any]:
    url = _API.format(token=settings.TELEGRAM_BOT_TOKEN, method=method)
    r = httpx.post(url, json=payload, timeout=30)
    r.raise_for_status()
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"telegram {method} failed: {data}")
    return data["result"]


def _upload(method: str, files: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    url = _API.format(token=settings.TELEGRAM_BOT_TOKEN, method=method)
    # cast non-string fields to JSON strings (per Telegram multipart spec)
    serialized = {k: (json.dumps(v) if not isinstance(v, str) else v) for k, v in data.items()}
    with httpx.Client(timeout=60) as c:
        r = c.post(url, data=serialized, files=files)
    r.raise_for_status()
    body = r.json()
    if not body.get("ok"):
        raise RuntimeError(f"telegram {method} failed: {body}")
    return body["result"]


# --------------------------------------------------------------------------- shortlist
def send_shortlist_card(job_row: dict[str, Any]) -> int | None:
    """One job, with Approve/Skip inline buttons."""
    if not _enabled():
        return None
    score = job_row.get("fit_score") or 0
    text = (
        f"\U0001F3AF Fit {score}/5 — {job_row.get('role','')}\n"
        f"{job_row.get('company','')} · {job_row.get('location','') or '?'} · "
        f"{job_row.get('contract_type','') or '?'}\n\n"
        f"{(job_row.get('jd_summary') or '')[:600]}\n\n"
        f"{job_row.get('url','')}"
    )
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "✅ Approve", "callback_data": f"app:approve:{job_row['id']}"},
                {"text": "⏭ Skip", "callback_data": f"app:skip:{job_row['id']}"},
            ]
        ]
    }
    res = _call(
        "sendMessage",
        chat_id=settings.TELEGRAM_CHAT_ID,
        text=text,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )
    msg_id = int(res["message_id"])
    db.set_shortlist_msg(int(job_row["id"]), msg_id)
    return msg_id


# --------------------------------------------------------------------------- confirmation
def send_confirmation_card(
    job_row: dict[str, Any],
    cv_pdf: Path,
    cover_pdf: Path | None,
) -> int | None:
    """Send CV + cover as attachments, plus a confirm/retry/cancel keyboard message."""
    if not _enabled():
        return None
    chat_id = settings.TELEGRAM_CHAT_ID

    # Upload PDFs one at a time so each has a meaningful caption.
    if cv_pdf.exists():
        with open(cv_pdf, "rb") as fh:
            _upload(
                "sendDocument",
                files={"document": (cv_pdf.name, fh, "application/pdf")},
                data={"chat_id": chat_id, "caption": f"CV — {job_row.get('company','')}"},
            )
    if cover_pdf and cover_pdf.exists():
        with open(cover_pdf, "rb") as fh:
            _upload(
                "sendDocument",
                files={"document": (cover_pdf.name, fh, "application/pdf")},
                data={"chat_id": chat_id, "caption": f"Cover — {job_row.get('company','')}"},
            )

    text = (
        f"✏️ Tailored — {job_row.get('role','')} @ {job_row.get('company','')}\n"
        f"Fit {job_row.get('fit_score','?')}/5 · {job_row.get('location','')}\n\n"
        "Review the PDFs above. If they look good, tap **Confirm** and I'll draft "
        "the email with these attached in your Gmail Drafts folder."
    )
    keyboard = {
        "inline_keyboard": [
            [
                {"text": "✅ Confirm & draft email", "callback_data": f"tail:confirm:{job_row['id']}"},
            ],
            [
                {"text": "🔄 Re-tailor", "callback_data": f"tail:retry:{job_row['id']}"},
                {"text": "❌ Cancel", "callback_data": f"tail:cancel:{job_row['id']}"},
            ],
        ]
    }
    res = _call(
        "sendMessage",
        chat_id=chat_id,
        text=text,
        reply_markup=keyboard,
        disable_web_page_preview=True,
    )
    msg_id = int(res["message_id"])
    db.set_confirmation_msg(int(job_row["id"]), msg_id)
    db.set_application_status_by_job_id(int(job_row["id"]), ApplicationStatus.awaiting_confirmation.value)
    return msg_id


# --------------------------------------------------------------------------- callbacks
def _clear_kb(chat_id: int, msg_id: int) -> None:
    try:
        _call("editMessageReplyMarkup", chat_id=chat_id, message_id=msg_id, reply_markup={"inline_keyboard": []})
    except Exception:
        pass


def _reply(chat_id: int, msg_id: int, text: str, keyboard: dict | None = None) -> None:
    payload = {
        "chat_id": chat_id,
        "reply_to_message_id": msg_id,
        "text": text,
        "disable_web_page_preview": True,
    }
    if keyboard:
        payload["reply_markup"] = keyboard
    try:
        _call("sendMessage", **payload)
    except Exception as e:
        print(f"[telegram] _reply failed: {e}")


def _handle_app_callback(decision: str, job_id: int) -> str:
    new_status = (
        ApplicationStatus.approved.value if decision == "approve" else ApplicationStatus.passed.value
    )
    db.set_application_status_by_job_id(job_id, new_status)
    return "approved" if decision == "approve" else "skipped"


def _handle_tail_callback(decision: str, job_id: int, chat_id: int, msg_id: int) -> str:
    if decision == "cancel":
        db.set_application_status_by_job_id(job_id, ApplicationStatus.passed.value)
        _reply(chat_id, msg_id, f"❌ Cancelled (job_id={job_id})")
        return "cancelled"
    if decision == "retry":
        db.set_application_status_by_job_id(job_id, ApplicationStatus.approved.value)
        _reply(chat_id, msg_id, f"🔄 Re-queued for tailoring (job_id={job_id})")
        return "re-tailored"
    # decision == "confirm" — draft the email + create Gmail draft inline
    return _confirm_and_draft(job_id, chat_id, msg_id)


def _confirm_and_draft(job_id: int, chat_id: int, msg_id: int) -> str:
    # Lazy import to avoid pulling google libs unless actually used
    from . import email_drafter, gmail_draft

    row = db.get_job_and_application(job_id)
    if not row:
        _reply(chat_id, msg_id, f"❓ job_id {job_id} not found")
        return "missing"
    job = JobPosting(
        source=row["source"],
        external_id=row["external_id"],
        url=row["url"],
        company=row.get("company") or "",
        role=row.get("role") or "",
        location=row.get("location") or "",
        contract_type=row.get("contract_type") or "",
        seniority=row.get("seniority") or "",
        salary=row.get("salary") or "",
        language=row.get("language") or "fr",
        jd_text=row.get("jd_text") or "",
        jd_summary=row.get("jd_summary") or "",
        apply_url=row.get("apply_url") or "",
        fit_score=row.get("fit_score") or 0,
        fit_reason=row.get("fit_reason") or "",
    )
    try:
        em = email_drafter.draft_email(job, row.get("base_cv") or "ai")
    except Exception as e:
        _reply(chat_id, msg_id, f"⚠️ Email drafting failed for job_id={job_id}: {e}")
        return "draft_failed"

    if not gmail_draft.is_configured():
        # Save the body to DB so the user can retrieve it; warn.
        db.save_email_draft(
            job_id,
            subject=em["subject"],
            body=em["body"],
            recruiter_email=em["recipient_email"],
            gmail_draft_id="",
        )
        _reply(
            chat_id,
            msg_id,
            f"⚠️ Gmail OAuth not configured. Email body saved to DB. "
            f"Run `pipeline gmail-setup` to enable draft creation.\n\n"
            f"Subject: {em['subject']}\n\n{em['body']}",
        )
        return "draft_db_only"

    cv_pdf = Path(row.get("tailored_cv_path") or "")
    cover_pdf = Path(row.get("cover_letter_path") or "")
    to = em["recipient_email"] or (settings.GMAIL_ADDRESS or "")
    try:
        draft_id = gmail_draft.create_draft(
            to=to,
            subject=em["subject"],
            body=em["body"],
            attachments=[p for p in (cv_pdf, cover_pdf) if p and p.exists()],
        )
    except Exception as e:
        traceback.print_exc()
        _reply(chat_id, msg_id, f"⚠️ Gmail draft creation failed: {e}")
        return "gmail_failed"

    db.save_email_draft(
        job_id,
        subject=em["subject"],
        body=em["body"],
        recruiter_email=em["recipient_email"],
        gmail_draft_id=draft_id,
    )
    keyboard = {
        "inline_keyboard": [
            [{"text": "📨 Sent", "callback_data": f"mail:sent:{job_id}"}],
            [{"text": "🗑 Discard", "callback_data": f"mail:discard:{job_id}"}],
        ]
    }
    addressee = to or "(unspecified)"
    _reply(
        chat_id,
        msg_id,
        f"📝 Gmail draft created (id={draft_id[:8]}…).\n"
        f"To: {addressee}\nSubject: {em['subject']}\n\n"
        f"Open Gmail Drafts, review, click Send. Then tap 📨 Sent below.",
        keyboard=keyboard,
    )
    return "drafted"


def _handle_mail_callback(decision: str, job_id: int, chat_id: int, msg_id: int) -> str:
    if decision == "sent":
        with db.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE applications SET status = 'submitted', applied_at = NOW() WHERE job_id = %s",
                (job_id,),
            )
            conn.commit()
        _reply(chat_id, msg_id, f"📨 Marked submitted (job_id={job_id})")
        return "submitted"
    if decision == "discard":
        with db.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE applications SET status = 'passed' WHERE job_id = %s",
                (job_id,),
            )
            conn.commit()
        _reply(chat_id, msg_id, f"🗑 Discarded (job_id={job_id})")
        return "discarded"
    return "unknown"


def _handle_text_command(text: str, chat_id: int) -> None:
    text = (text or "").strip().lower()
    if text in ("/status", "status"):
        from . import status as status_mod  # avoid cycles
        report = status_mod.text_report()
        try:
            _call("sendMessage", chat_id=chat_id, text=report, disable_web_page_preview=True)
        except Exception as e:
            print(f"[telegram] /status failed: {e}")


# --------------------------------------------------------------------------- poll loop
def poll_callbacks(max_iters: int = 5) -> int:
    """Drain pending updates: callback_query buttons + /status text commands."""
    if not _enabled():
        return 0
    offset = int(db.get_state(_OFFSET_KEY, "0") or "0")
    processed = 0
    for _ in range(max_iters):
        try:
            updates = _call(
                "getUpdates",
                offset=offset + 1,
                timeout=0,
                allowed_updates=["callback_query", "message"],
            )
        except Exception as e:
            print(f"[telegram] getUpdates failed: {e}")
            break
        if not updates:
            break
        for upd in updates:
            offset = max(offset, int(upd["update_id"]))
            try:
                if "callback_query" in upd:
                    _process_callback(upd["callback_query"])
                    processed += 1
                elif "message" in upd:
                    msg = upd["message"]
                    chat_id = int(msg["chat"]["id"])
                    if str(chat_id) != str(settings.TELEGRAM_CHAT_ID):
                        continue
                    _handle_text_command(msg.get("text", ""), chat_id)
                    processed += 1
            except Exception as e:
                print(f"[telegram] update failed: {e}")
        if len(updates) < 100:
            break
    db.set_state(_OFFSET_KEY, str(offset))
    return processed


def _process_callback(cq: dict[str, Any]) -> None:
    data = str(cq.get("data") or "")
    parts = data.split(":")
    if len(parts) != 3:
        return
    namespace, decision, raw_job_id = parts
    try:
        job_id = int(raw_job_id)
    except ValueError:
        return
    chat_id = int(cq["message"]["chat"]["id"])
    msg_id = int(cq["message"]["message_id"])
    _clear_kb(chat_id, msg_id)
    if namespace == "app":
        outcome = _handle_app_callback(decision, job_id)
    elif namespace == "tail":
        outcome = _handle_tail_callback(decision, job_id, chat_id, msg_id)
    elif namespace == "mail":
        outcome = _handle_mail_callback(decision, job_id, chat_id, msg_id)
    else:
        outcome = "unknown"
    try:
        _call("answerCallbackQuery", callback_query_id=cq["id"], text=outcome)
    except Exception:
        pass


# --------------------------------------------------------------------------- setup helper
def discover_chat_id(token: str) -> int | None:
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    r = httpx.get(url, timeout=15)
    r.raise_for_status()
    data = r.json()
    if not data.get("ok"):
        return None
    for upd in reversed(data.get("result", [])):
        msg = upd.get("message") or upd.get("edited_message")
        if msg and "chat" in msg:
            return int(msg["chat"]["id"])
    return None

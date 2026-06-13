"""Telegram bot: send per-job shortlist messages with inline buttons, and
poll for taps so the user can approve/skip from their phone."""
from __future__ import annotations

import json
from typing import Any

import httpx

from shared import db
from shared.config import settings
from shared.models import ApplicationStatus

_API = "https://api.telegram.org/bot{token}/{method}"
_OFFSET_KEY = "telegram_offset"


def _enabled() -> bool:
    return bool(settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID)


def _call(method: str, **payload: Any) -> dict[str, Any]:
    url = _API.format(token=settings.TELEGRAM_BOT_TOKEN, method=method)
    r = httpx.post(url, json=payload, timeout=20)
    r.raise_for_status()
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"telegram {method} failed: {data}")
    return data["result"]


def send_shortlist_card(job_row: dict[str, Any]) -> int | None:
    """Send one job as a card with Approve/Skip buttons. Returns message_id."""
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


def _edit_after_decision(chat_id: int, msg_id: int, job_id: int, decision: str) -> None:
    icon = "✅ Approved" if decision == "approve" else "⏭ Skipped"
    try:
        _call(
            "editMessageReplyMarkup",
            chat_id=chat_id,
            message_id=msg_id,
            reply_markup={"inline_keyboard": []},
        )
        _call(
            "sendMessage",
            chat_id=chat_id,
            reply_to_message_id=msg_id,
            text=f"{icon} (job_id={job_id})",
            disable_web_page_preview=True,
        )
    except Exception as e:
        print(f"[telegram] edit failed: {e}")


def poll_callbacks(max_iters: int = 5) -> int:
    """Drain pending callback_query updates. Returns count processed."""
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
                allowed_updates=["callback_query"],
            )
        except Exception as e:
            print(f"[telegram] getUpdates failed: {e}")
            break
        if not updates:
            break
        for upd in updates:
            offset = max(offset, int(upd["update_id"]))
            cq = upd.get("callback_query")
            if not cq:
                continue
            data = str(cq.get("data") or "")
            parts = data.split(":")
            if len(parts) != 3 or parts[0] != "app":
                continue
            _, decision, raw_job_id = parts
            try:
                job_id = int(raw_job_id)
            except ValueError:
                continue
            new_status = (
                ApplicationStatus.approved.value
                if decision == "approve"
                else ApplicationStatus.passed.value
            )
            ok = db.set_application_status_by_job_id(job_id, new_status)
            chat_id = cq["message"]["chat"]["id"]
            msg_id = cq["message"]["message_id"]
            try:
                _call("answerCallbackQuery", callback_query_id=cq["id"], text=f"{decision}d")
            except Exception:
                pass
            if ok:
                _edit_after_decision(chat_id, msg_id, job_id, decision)
            processed += 1
        if len(updates) < 100:
            break
    db.set_state(_OFFSET_KEY, str(offset))
    return processed


def discover_chat_id(token: str) -> int | None:
    """Helper for `pipeline telegram-setup`: ask Telegram for the most recent chat
    the user has messaged this bot from, and return its id."""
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

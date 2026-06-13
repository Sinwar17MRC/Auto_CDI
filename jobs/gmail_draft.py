"""Gmail draft creation via OAuth.

Token storage: Supabase `state` table (key = 'gmail_oauth_token'). This way the
same token works locally and from a Cloud Run job — no token file to ship.

Bootstrap (interactive, run once):
    python -m jobs.pipeline gmail-setup
This opens a browser, asks you to consent, and writes the token to Supabase.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
from email.message import EmailMessage
from pathlib import Path

from shared import db
from shared.config import settings

_STATE_KEY = "gmail_oauth_token"
_SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]


def _load_creds():
    """Load OAuth creds from Supabase state, refreshing if expired."""
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request

    raw = db.get_state(_STATE_KEY, "")
    if not raw:
        return None
    info = json.loads(raw)
    creds = Credentials.from_authorized_user_info(info, _SCOPES)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            db.set_state(_STATE_KEY, creds.to_json())
        else:
            return None
    return creds


def _gmail_service():
    from googleapiclient.discovery import build

    creds = _load_creds()
    if not creds:
        raise RuntimeError(
            "Gmail OAuth token missing. Run `python -m jobs.pipeline gmail-setup` once."
        )
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def is_configured() -> bool:
    try:
        return _load_creds() is not None
    except Exception:
        return False


def bootstrap_oauth() -> None:
    """Run an installed-app OAuth flow locally. Writes the token to Supabase."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not (settings.GMAIL_OAUTH_CLIENT_ID and settings.GMAIL_OAUTH_CLIENT_SECRET):
        raise RuntimeError(
            "Set GMAIL_OAUTH_CLIENT_ID and GMAIL_OAUTH_CLIENT_SECRET in .env first. "
            "Create them in Google Cloud Console > APIs & Services > Credentials > "
            "OAuth client ID (type: Desktop app)."
        )
    config = {
        "installed": {
            "client_id": settings.GMAIL_OAUTH_CLIENT_ID,
            "client_secret": settings.GMAIL_OAUTH_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }
    }
    flow = InstalledAppFlow.from_client_config(config, _SCOPES)
    creds = flow.run_local_server(port=0)
    db.set_state(_STATE_KEY, creds.to_json())


def create_draft(
    *,
    to: str,
    subject: str,
    body: str,
    attachments: list[Path],
    sender: str | None = None,
) -> str:
    """Create a Gmail draft with attachments. Returns the draft id."""
    svc = _gmail_service()
    msg = EmailMessage()
    msg["To"] = to or settings.GMAIL_ADDRESS
    msg["From"] = sender or settings.GMAIL_ADDRESS
    msg["Subject"] = subject
    msg.set_content(body)

    for path in attachments:
        if not path.exists():
            continue
        ctype, encoding = mimetypes.guess_type(str(path))
        if ctype is None or encoding is not None:
            ctype = "application/octet-stream"
        maintype, subtype = ctype.split("/", 1)
        msg.add_attachment(
            path.read_bytes(),
            maintype=maintype,
            subtype=subtype,
            filename=path.name,
        )

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    draft = svc.users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
    return draft["id"]

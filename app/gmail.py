"""Gmail, send-only.

OAuth 2.0 "web server" flow with the single scope
    https://www.googleapis.com/auth/gmail.send
which can send mail as you but cannot read, list or delete anything.
The refresh token is stored in the local SQLite settings table (data/, gitignored).

Setup (once): Google Cloud Console → create OAuth client (type "Web application"),
authorised redirect URI  http://localhost:8000/api/gmail/callback , put
GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET in .env, then Profile → Connect Gmail.
Without these keys JobPilot runs in "simulated send" mode: emails are written to
data/outbox/*.eml and clearly marked as NOT sent.
"""
from __future__ import annotations

import base64
import json
import secrets
import time
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx

from . import config, db

SCOPE = "https://www.googleapis.com/auth/gmail.send"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
_token_cache: dict[str, float | str] = {}


def configured() -> bool:
    s = config.settings
    return bool(s.google_client_id and s.google_client_secret)


def connected() -> bool:
    return configured() and bool(db.setting("gmail_refresh_token"))


def redirect_uri() -> str:
    return f"http://localhost:{config.settings.port}/api/gmail/callback"


def auth_url() -> str:
    state = secrets.token_urlsafe(16)
    db.set_setting("gmail_oauth_state", state)
    return AUTH_URL + "?" + urlencode({
        "client_id": config.settings.google_client_id, "redirect_uri": redirect_uri(), "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state})


def handle_callback(code: str, state: str) -> None:
    expected = db.setting("gmail_oauth_state")
    if not expected or not secrets.compare_digest(state, expected):
        raise ValueError("OAuth state mismatch — start the connection again from Profile")
    s = config.settings
    r = httpx.post(TOKEN_URL, data={"code": code, "client_id": s.google_client_id, "client_secret": s.google_client_secret,
                                    "redirect_uri": redirect_uri(), "grant_type": "authorization_code"}, timeout=30)
    r.raise_for_status()
    tok = r.json()
    if SCOPE not in tok.get("scope", SCOPE):
        raise ValueError("Google did not grant the gmail.send permission")
    if not tok.get("refresh_token"):
        raise ValueError("No refresh token returned; remove JobPilot at myaccount.google.com/permissions and retry")
    db.set_setting("gmail_refresh_token", tok["refresh_token"])
    db.set_setting("gmail_oauth_state", "")
    _token_cache.update(access=tok["access_token"], exp=time.time() + int(tok.get("expires_in", 3600)) - 60)


def disconnect() -> None:
    rt = db.setting("gmail_refresh_token")
    if rt:
        try:
            httpx.post("https://oauth2.googleapis.com/revoke", data={"token": rt}, timeout=15)
        except Exception:
            pass
    db.set_setting("gmail_refresh_token", "")
    _token_cache.clear()


def _access_token() -> str:
    if _token_cache.get("access") and float(_token_cache.get("exp", 0)) > time.time():
        return str(_token_cache["access"])
    s = config.settings
    r = httpx.post(TOKEN_URL, data={"client_id": s.google_client_id, "client_secret": s.google_client_secret,
                                    "refresh_token": db.setting("gmail_refresh_token"), "grant_type": "refresh_token"}, timeout=30)
    r.raise_for_status()
    tok = r.json()
    _token_cache.update(access=tok["access_token"], exp=time.time() + int(tok.get("expires_in", 3600)) - 60)
    return tok["access_token"]


def build_message(to: str, subject: str, body: str, attachment: tuple[bytes, str] | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if attachment:
        data, name = attachment
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    return msg


def send(msg: EmailMessage) -> str:
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    r = httpx.post(SEND_URL, headers={"Authorization": f"Bearer {_access_token()}"}, json={"raw": raw}, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"Gmail API {r.status_code}: {json.dumps(r.json())[:200] if r.content else ''}")
    return r.json().get("id", "")

"""Installed-app and browser OAuth for Google Calendar. Tokens stay outside the repository."""

from __future__ import annotations

import os
import time
from pathlib import Path

from study_planner.config import GOOGLE_SCOPES
from study_planner.gcal import GoogleCalendarError
from study_planner.paths import ROOT

# This exact URL must be listed under Authorized redirect URIs for the web client.
DEFAULT_REDIRECT_URI = "http://localhost:8080/api/auth/google/callback"
_pending_states: dict[str, float] = {}


def load_local_env(path: Path | None = None) -> None:
    """Load KEY=VALUE pairs from the project .env. Existing process variables win, and values are not logged."""
    source = path or (ROOT / ".env")
    if not source.is_file():
        return
    for raw in source.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        os.environ[key] = value


def token_path() -> Path:
    override = os.environ.get("GOOGLE_TOKEN_PATH")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".study_planner" / "google_token.json"


def load_access_token() -> str:
    direct = os.environ.get("GOOGLE_ACCESS_TOKEN")
    if direct:
        return direct
    path = token_path()
    if not path.exists():
        raise GoogleCalendarError(
            "No Google access token is configured. Set GOOGLE_ACCESS_TOKEN or run "
            "`python -m study_planner auth` after placing the OAuth client file outside the repo "
            "and pointing GOOGLE_CREDENTIALS_PATH at it."
        )
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
    except ImportError as exc:
        raise GoogleCalendarError("Install google-auth and google-auth-oauthlib to refresh a stored Google token.") from exc
    credentials = Credentials.from_authorized_user_file(str(path), list(GOOGLE_SCOPES))
    if not credentials.valid:
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            path.write_text(credentials.to_json(), encoding="utf-8")
        else:
            raise GoogleCalendarError("The stored Google token is not valid. Run `python -m study_planner auth` again.")
    if not credentials.token:
        raise GoogleCalendarError("The stored Google token did not include an access token.")
    return credentials.token


def run_installed_app_flow() -> Path:
    credentials_path = os.environ.get("GOOGLE_CREDENTIALS_PATH")
    if not credentials_path:
        raise GoogleCalendarError("Set GOOGLE_CREDENTIALS_PATH to an OAuth client JSON file stored outside this repository.")
    source = Path(credentials_path).expanduser()
    if not source.exists():
        raise GoogleCalendarError(f"OAuth client file was not found at {source}.")
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise GoogleCalendarError("Install google-auth-oauthlib to start the Google sign-in flow.") from exc
    flow = InstalledAppFlow.from_client_secrets_file(str(source), scopes=list(GOOGLE_SCOPES))
    credentials = flow.run_local_server(port=0)
    destination = token_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(credentials.to_json(), encoding="utf-8")
    return destination


def oauth_public_status() -> dict:
    """Report whether OAuth settings are present. The client secret is never included."""
    client_id, secret, redirect = _oauth_values()
    token_ready = bool(os.environ.get("GOOGLE_ACCESS_TOKEN")) or token_path().is_file()
    return {
        "client_id": client_id,
        "secret_loaded": bool(secret),
        "redirect_uri": redirect,
        "connected": token_ready,
    }


def begin_web_flow() -> str:
    """Return Google's authorization URL. The browser must be sent there by navigation, not by the React bundle."""
    client_id, secret, redirect = _oauth_values()
    if not client_id or not secret:
        raise GoogleCalendarError("Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in the project .env file, then restart the backend.")
    flow = _web_flow(client_id, secret, redirect)
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    _pending_states[state] = time.time()
    return url


def finish_web_flow(state: str, code: str) -> None:
    """Exchange the callback code and store the token outside the repository. Does not write calendar events."""
    started = _pending_states.pop(state, None)
    if started is None or time.time() - started > 600:
        raise GoogleCalendarError("The Google sign-in state did not match. Start Connect Google Calendar again.")
    client_id, secret, redirect = _oauth_values()
    flow = _web_flow(client_id, secret, redirect)
    try:
        flow.fetch_token(code=code)
    except Exception:
        raise GoogleCalendarError("Google did not accept the sign-in code. Start Connect Google Calendar again.") from None
    destination = token_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(flow.credentials.to_json(), encoding="utf-8")


def _oauth_values() -> tuple[str, str, str]:
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    redirect = os.environ.get("GOOGLE_REDIRECT_URI", "").strip() or DEFAULT_REDIRECT_URI
    return client_id, secret, redirect


def _web_flow(client_id: str, secret: str, redirect: str):
    try:
        from google_auth_oauthlib.flow import Flow
    except ImportError as exc:
        raise GoogleCalendarError("Install google-auth-oauthlib to start the Google sign-in flow.") from exc
    flow = Flow.from_client_config(
        {
            "web": {
                "client_id": client_id,
                "client_secret": secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [redirect],
            }
        },
        scopes=list(GOOGLE_SCOPES),
    )
    flow.redirect_uri = redirect
    return flow


load_local_env()

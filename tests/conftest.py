"""Keep automated tests off real credentials, tokens, and the local library."""

from __future__ import annotations

import pytest

CREDENTIAL_VARS = (
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REDIRECT_URI",
    "GOOGLE_ACCESS_TOKEN",
    "GOOGLE_CALENDAR_ID",
    "GOOGLE_CREDENTIALS_PATH",
    "CANVAS_BASE_URL",
    "CANVAS_API_TOKEN",
    "CANVAS_COURSE_ID",
    "STUDY_PLANNER_LIVE_WRITE",
)


@pytest.fixture(autouse=True)
def isolate_credentials(monkeypatch, tmp_path):
    """Tests never read a developer .env token or write the home token file."""
    for name in CREDENTIAL_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GOOGLE_TOKEN_PATH", str(tmp_path / "missing-google-token.json"))

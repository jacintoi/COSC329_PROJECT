"""Google token loading stays off the network and never prints secrets."""

import pytest
from study_planner.gcal import GoogleCalendarError
from study_planner.google_auth import load_access_token, token_path


def test_token_path_honors_the_environment_override(monkeypatch, tmp_path):
    destination = tmp_path / "custom-token.json"
    monkeypatch.setenv("GOOGLE_TOKEN_PATH", str(destination))
    assert token_path() == destination


def test_direct_access_token_wins_over_a_missing_file(monkeypatch):
    monkeypatch.setenv("GOOGLE_ACCESS_TOKEN", "ya29.unit-test-token")
    assert load_access_token() == "ya29.unit-test-token"


def test_missing_token_file_asks_for_auth(monkeypatch, tmp_path):
    monkeypatch.delenv("GOOGLE_ACCESS_TOKEN", raising=False)
    monkeypatch.setenv("GOOGLE_TOKEN_PATH", str(tmp_path / "absent.json"))
    with pytest.raises(GoogleCalendarError, match="No Google access token"):
        load_access_token()

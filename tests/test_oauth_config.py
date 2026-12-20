"""OAuth settings stay on the backend and out of the image, the React app, and responses."""

import json

import pytest
from fastapi.testclient import TestClient
from study_planner.gcal import GoogleCalendarError
from study_planner.google_auth import DEFAULT_REDIRECT_URI, begin_web_flow, load_local_env, oauth_public_status
from study_planner.paths import ROOT
from study_planner.server import create_app

CLIENT_ID = "test-client.apps.googleusercontent.com"
FAKE_SECRET = "unit-test-secret-value"


def test_env_loader_keeps_existing_values_and_does_not_print_them(tmp_path, monkeypatch, capsys):
    source = tmp_path / ".env"
    source.write_text(
        "GOOGLE_CLIENT_SECRET=replacement-should-not-win\nSAMPLE_ONLY=present\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "already-present")
    monkeypatch.delenv("SAMPLE_ONLY", raising=False)
    load_local_env(source)
    import os

    assert os.environ["GOOGLE_CLIENT_SECRET"] == "already-present"
    assert os.environ["SAMPLE_ONLY"] == "present"
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""
    assert "replacement-should-not-win" not in captured.out


def test_status_names_the_client_and_omits_the_secret(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", FAKE_SECRET)
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", DEFAULT_REDIRECT_URI)
    status = oauth_public_status()
    encoded = json.dumps(status)
    assert status["client_id"] == CLIENT_ID
    assert status["secret_loaded"] is True
    assert status["redirect_uri"] == "http://localhost:8080/api/auth/google/callback"
    assert FAKE_SECRET not in encoded
    assert "client_secret" not in status


def test_connect_refuses_a_blank_secret(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "   ")
    with pytest.raises(GoogleCalendarError, match="GOOGLE_CLIENT_SECRET"):
        begin_web_flow()


def test_authorization_url_uses_the_fixed_callback_and_hides_the_secret(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", FAKE_SECRET)
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", DEFAULT_REDIRECT_URI)
    url = begin_web_flow()
    assert FAKE_SECRET not in url
    assert "localhost%3A8080%2Fapi%2Fauth%2Fgoogle%2Fcallback" in url


def test_status_route_does_not_return_a_secret(monkeypatch, tmp_path):
    from study_planner.library import Library

    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", FAKE_SECRET)
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", DEFAULT_REDIRECT_URI)
    response = TestClient(create_app(Library(tmp_path / "library.json"))).get("/api/auth/google/status")
    assert response.status_code == 200
    assert response.json()["secret_loaded"] is True
    assert FAKE_SECRET not in response.text


def test_secret_is_runtime_configuration_only():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    web = "\n".join(path.read_text(encoding="utf-8") for path in (ROOT / "web" / "src").rglob("*.js*"))
    assert "GOOGLE_CLIENT_SECRET: ${GOOGLE_CLIENT_SECRET:-}" in compose
    assert "build:" in compose
    assert "args:" not in compose
    assert "ARG " not in dockerfile
    assert "COPY .env" not in dockerfile
    assert ".env" in ignored
    assert "client_secret*.json" in ignored
    assert "GOOGLE_CLIENT_SECRET=" in example
    assert CLIENT_ID not in example
    assert "VITE_" not in web
    assert FAKE_SECRET not in web

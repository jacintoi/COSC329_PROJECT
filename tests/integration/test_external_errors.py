"""Failed Canvas and Google requests stay mocked and redact secrets."""

from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from study_planner.canvas import CanvasClient, CanvasError
from study_planner.gcal import GoogleCalendarClient, GoogleCalendarError
from study_planner.schedule import parse_datetime

NOW = parse_datetime("2026-12-01T09:00:00-07:00")
TZ = ZoneInfo("America/Denver")


class StatusSession:
    def __init__(self, status, text, payload=None):
        self.status = status
        self.text = text
        self.payload = payload

    def request(self, method, url, params=None, headers=None, timeout=None, json=None):
        class Response:
            def __init__(self, session):
                self.status_code = session.status
                self.text = session.text
                self.content = session.text.encode()
                self.headers = {}
                self._payload = session.payload

            def json(self):
                if self._payload is None:
                    raise ValueError("no json")
                return self._payload

        return Response(self)


def test_canvas_http_error_redacts_the_bearer_token():
    client = CanvasClient(
        "https://canvas.example.edu",
        "canvas-secret-token",
        session=StatusSession(401, "Authorization Bearer canvas-secret-token rejected"),
    )
    with pytest.raises(CanvasError) as caught:
        client.get_self()
    assert "canvas-secret-token" not in str(caught.value)
    assert "[redacted]" in str(caught.value)


def test_canvas_rejects_a_non_json_body():
    client = CanvasClient(
        "https://canvas.example.edu",
        "canvas-secret-token",
        session=StatusSession(200, "<html>nope</html>"),
    )
    with pytest.raises(CanvasError, match="non-JSON"):
        client.get_self()


def test_google_unavailable_calendar_is_reported():
    client = GoogleCalendarClient(
        "google-secret-token",
        session=StatusSession(503, "backend unavailable"),
    )
    with pytest.raises(GoogleCalendarError, match="503"):
        client.freebusy("primary", NOW, NOW + timedelta(hours=1), TZ)


def test_empty_google_token_is_rejected():
    with pytest.raises(GoogleCalendarError, match="access token"):
        GoogleCalendarClient("")

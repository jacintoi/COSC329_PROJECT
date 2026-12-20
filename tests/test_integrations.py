"""Mocked Canvas and Google Calendar calls, plus the credential-free CLI."""

import json
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from study_planner.canvas import CanvasClient, exam_candidates, load_canvas_fixture
from study_planner.cli import main
from study_planner.events import DesiredSchedule
from study_planner.gcal import GoogleCalendarClient, GoogleCalendarStore
from study_planner.inputs import parse_concept, parse_stress
from study_planner.paths import FIXTURES
from study_planner.redact import redact
from study_planner.schedule import parse_datetime

NOW = parse_datetime("2026-12-01T09:00:00-07:00")
TZ = ZoneInfo("America/Denver")


class FakeResponse:
    def __init__(self, status, payload=None, headers=None, text=None):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}
        self.content = b"" if payload is None and status == 204 else b"{}"
        self.text = text if text is not None else ("" if payload is None else json.dumps(payload))

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeCanvasSession:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def request(self, method, url, params=None, headers=None, timeout=None, json=None):
        self.calls.append({"method": method, "url": url, "params": params, "headers": headers})
        key = url.split("/api/v1", 1)[-1]
        page = self.pages[key]
        if isinstance(page, tuple):
            payload, headers_out = page
        else:
            payload, headers_out = page, {}
        return FakeResponse(200, payload, headers_out)


def test_canvas_pagination_and_candidate_rules():
    payload = json.loads((FIXTURES / "canvas_candidates.json").read_text(encoding="utf-8"))
    session = FakeCanvasSession(
        {
            "/courses": ([{"id": 101, "name": "COSC 329"}], {"Link": ""}),
            "/courses/101/assignments": (
                payload["assignments"][:1],
                {"Link": '<https://canvas.example.edu/api/v1/courses/101/assignments?page=2>; rel="next"'},
            ),
            "/courses/101/assignments?page=2": (payload["assignments"][1:], {}),
            "/courses/101/quizzes": (payload["quizzes"], {}),
            "/users/self": ({"id": 7, "name": "Student"}, {}),
        }
    )
    client = CanvasClient("https://canvas.example.edu", "secret-token", session=session)
    assert client.get_self()["id"] == 7
    assignments = client.list_upcoming_assignments("101")
    quizzes = client.list_quizzes("101")
    assert any(call["params"]["bucket"] == "upcoming" for call in session.calls if "assignments" in call["url"] and "page=2" not in call["url"])
    assert all(call["headers"]["Authorization"] == "Bearer secret-token" for call in session.calls)
    candidates = exam_candidates(assignments, quizzes, course_id="101", now=NOW)
    names = [candidate.name for candidate in candidates]
    assert names == ["Bayesian Networks Midterm", "Final Exam"]
    midterm = candidates[0]
    assert midterm.quiz_id == "620"
    assert midterm.assignment_id == "4"
    assert midterm.suggested_start == parse_datetime("2026-12-05T15:00:00-07:00")
    assert midterm.suggested_start != midterm.due_at
    final = candidates[1]
    assert final.suggested_start is None
    assert final.due_at is not None


def test_fixture_loader_matches_the_client_parser():
    candidates = load_canvas_fixture(FIXTURES / "canvas_candidates.json", now=NOW)
    assert [candidate.name for candidate in candidates] == ["Bayesian Networks Midterm", "Final Exam"]


def test_mastery_and_stress_thresholds():
    assert parse_concept("Inference|easy|").mastery is None
    assert parse_concept("Inference|easy|practice:70").mastery == "high"
    assert parse_concept("Inference|hard|practice:69.9").mastery == "low"
    assert parse_concept("Inference|easy|self:4").mastery == "high"
    assert parse_concept("Inference|easy|self:2").mastery == "low"
    assert parse_concept("Inference|easy|self:3").mastery is None
    assert parse_stress("5") == "low"
    assert parse_stress("6") == "high"
    assert parse_stress("high") == "high"


class FakeGoogleSession:
    def __init__(self):
        self.events = {}
        self.user_events = [
            {
                "id": "user-lunch",
                "summary": "Lunch",
                "start": {"dateTime": "2026-12-01T12:00:00-07:00"},
                "end": {"dateTime": "2026-12-01T13:00:00-07:00"},
            }
        ]
        self.calls = []
        self._counter = 1

    def request(self, method, url, params=None, headers=None, timeout=None, json=None):
        self.calls.append({"method": method, "url": url, "params": params, "headers": headers, "json": json})
        assert "secret-google-token" not in url
        if url.endswith("/freeBusy"):
            return FakeResponse(200, {"calendars": {"primary": {"busy": self._busy(json)}}})
        if method == "GET" and url.endswith("/events"):
            return FakeResponse(200, {"items": self._filtered(params)})
        if method == "POST" and url.endswith("/events"):
            event_id = f"g{self._counter}"
            self._counter += 1
            stored = dict(json)
            stored["id"] = event_id
            self.events[event_id] = stored
            return FakeResponse(200, stored)
        if method == "PATCH":
            event_id = url.rstrip("/").split("/")[-1]
            stored = dict(self.events[event_id])
            stored.update(json)
            stored["id"] = event_id
            self.events[event_id] = stored
            return FakeResponse(200, stored)
        if method == "DELETE":
            event_id = url.rstrip("/").split("/")[-1]
            self.events.pop(event_id, None)
            return FakeResponse(204, None)
        raise AssertionError(f"unexpected {method} {url}")

    def _busy(self, body):
        blocks = []
        for event in [*self.user_events, *self.events.values()]:
            blocks.append({"start": event["start"]["dateTime"], "end": event["end"]["dateTime"]})
        return blocks

    def _filtered(self, params):
        constraints = {}
        for key, value in params or []:
            if key == "privateExtendedProperty":
                name, prop = value.split("=", 1)
                constraints[name] = prop
        if not constraints:
            return [*self.user_events, *self.events.values()]
        found = []
        for event in self.events.values():
            private = event["extendedProperties"]["private"]
            if all(private.get(name) == expected for name, expected in constraints.items()):
                found.append(event)
        return found


def test_google_rerun_rest_and_preserved_events():
    session = FakeGoogleSession()
    client = GoogleCalendarClient("secret-google-token", session=session)
    store = GoogleCalendarStore(client, "primary", TZ)
    busy = store.busy_intervals(NOW, NOW + timedelta(hours=12))
    assert busy and busy[0][0].hour in {12, 19}
    desired = _desired("intensive", "2026-12-01T09:00:00-07:00", "2026-12-01T14:00:00-07:00")
    created = store.sync(desired, mutate=True)
    assert created.operation == "create"
    posted = [call for call in session.calls if call["method"] == "POST" and call["url"].endswith("/events")]
    private = posted[0]["json"]["extendedProperties"]["private"]
    assert private["studyPlannerApp"] == "cosc329-study-planner"
    assert private["studyPlannerExam"] == "networks-midterm"
    assert private["studyPlannerLocalDate"] == "2026-12-01"
    assert "secret-google-token" not in json.dumps(posted[0]["json"])

    again = store.sync(desired, mutate=True)
    assert again.operation == "unchanged"
    assert len(session.events) == 1

    moved = _desired("intensive", "2026-12-01T15:00:00-07:00", "2026-12-01T20:00:00-07:00")
    updated = store.sync(moved, mutate=True)
    assert updated.operation == "update"
    assert updated.event_id == created.event_id
    assert len(session.events) == 1

    rested = _desired("rest", None, None)
    removed = store.sync(rested, mutate=True)
    assert removed.operation == "delete"
    assert session.events == {}
    assert session.user_events[0]["id"] == "user-lunch"
    list_params = [call["params"] for call in session.calls if call["method"] == "GET"]
    assert any(("privateExtendedProperty", "studyPlannerApp=cosc329-study-planner") in params for params in list_params)
    freebusy = [call for call in session.calls if call["url"].endswith("/freeBusy")]
    assert freebusy
    assert freebusy[0]["json"]["items"] == [{"id": "primary"}]


def test_google_error_redacts_bearer_tokens():
    class Boom:
        def request(self, method, url, params=None, headers=None, timeout=None, json=None):
            return FakeResponse(401, text="Authorization Bearer secret-google-token was rejected")

    client = GoogleCalendarClient("secret-google-token", session=Boom())
    with pytest.raises(Exception) as caught:
        client.freebusy("primary", NOW, NOW + timedelta(hours=1), TZ)
    message = str(caught.value)
    assert "secret-google-token" not in message
    assert "[redacted]" in message
    assert "secret-google-token" not in redact("Bearer secret-google-token")


def test_cli_dry_run_does_not_touch_google_or_the_fixture_file(monkeypatch, capsys):
    fixture = FIXTURES / "open_day.json"
    before = fixture.read_text(encoding="utf-8")

    def fail_google(*args, **kwargs):
        raise AssertionError("dry run called Google")

    monkeypatch.setattr("study_planner.cli.GoogleCalendarClient", fail_google)
    code = main(
        [
            "plan",
            "--calendar-fixture",
            str(fixture),
            "--exam-name",
            "Networks midterm",
            "--exam-start",
            "2026-12-01T21:00:00-07:00",
            "--concept",
            "Search|hard|low",
            "--concept",
            "Bayes nets|hard|low",
            "--concept",
            "Elimination|hard|low",
            "--stress",
            "low",
            "--now",
            "2026-12-01T09:00:00-07:00",
            "--timezone",
            "America/Denver",
        ]
    )
    output = capsys.readouterr().out
    assert code == 0
    assert "intensive" in output
    assert "Dry run" in output
    assert "secret" not in output.lower()
    assert fixture.read_text(encoding="utf-8") == before


def test_cli_canvas_choice_accepts_unlock_at_only(capsys):
    code = main(
        [
            "canvas",
            "--canvas-fixture",
            str(FIXTURES / "canvas_candidates.json"),
            "--now",
            "2026-12-01T09:00:00-07:00",
        ]
    )
    listed = capsys.readouterr().out
    assert code == 0
    assert "due_at is a deadline" in listed
    assert "Homework 5" not in listed
    assert "Old quiz" not in listed

    code = main(
        [
            "plan",
            "--calendar-fixture",
            str(FIXTURES / "open_day.json"),
            "--canvas-fixture",
            str(FIXTURES / "canvas_candidates.json"),
            "--canvas-choice",
            "1",
            "--accept-suggested-start",
            "--concept",
            "Search|hard|low",
            "--concept",
            "Bayes nets|hard|low",
            "--concept",
            "Elimination|hard|low",
            "--stress",
            "3",
            "--now",
            "2026-12-01T09:00:00-07:00",
            "--timezone",
            "America/Denver",
        ]
    )
    output = capsys.readouterr().out
    assert code == 0
    assert "2026-12-05T15:00:00-07:00" in output
    assert "DaysToExam: later" in output


def test_accept_suggested_start_requires_unlock_at(capsys):
    code = main(
        [
            "plan",
            "--calendar-fixture",
            str(FIXTURES / "open_day.json"),
            "--canvas-fixture",
            str(FIXTURES / "canvas_candidates.json"),
            "--canvas-choice",
            "2",
            "--accept-suggested-start",
            "--concept",
            "A|easy|high",
            "--concept",
            "B|easy|high",
            "--concept",
            "C|easy|high",
            "--stress",
            "low",
            "--now",
            "2026-12-01T09:00:00-07:00",
        ]
    )
    assert code == 2
    assert "unlock_at" in capsys.readouterr().out


def test_interactive_manual_plan(monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    answers = iter(
        [
            "manual",
            "Probability quiz",
            "2026-12-06T15:00:00",
            "Counting|easy|high",
            "Bayes rule|easy|self:5",
            "Independence|hard|practice:40",
            "low",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    code = main(
        [
            "plan",
            "--calendar-fixture",
            str(FIXTURES / "open_day.json"),
            "--now",
            "2026-12-01T09:00:00-07:00",
            "--timezone",
            "America/Denver",
        ]
    )
    output = capsys.readouterr().out
    assert code == 0, output
    assert "Light review is selected" in output
    assert "practice 40 -> low" in output


def _desired(action, start, end):
    slot = None
    if start and end:
        slot = (parse_datetime(start), parse_datetime(end))
    return DesiredSchedule(
        exam_key="networks-midterm",
        exam_name="Networks midterm",
        local_date=datetime(2026, 12, 1).date(),
        action=action,
        slot=slot,
        timezone_name="America/Denver",
        concepts_line="Search",
    )

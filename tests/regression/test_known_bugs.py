"""Regressions for calendar ownership, Canvas start times, and upload storage."""

from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from study_planner.canvas import load_canvas_fixture
from study_planner.events import DesiredSchedule, MemoryCalendar, TrackedEvent
from study_planner.library import Library
from study_planner.paths import FIXTURES
from study_planner.schedule import parse_datetime
from study_planner.server import create_app

TZ = ZoneInfo("America/Denver")


def test_rest_does_not_delete_another_exam_or_a_personal_event():
    store = MemoryCalendar(
        [
            TrackedEvent(
                event_id="user-club",
                summary="Club meeting",
                start=parse_datetime("2026-12-01T15:00:00-07:00"),
                end=parse_datetime("2026-12-01T16:00:00-07:00"),
                app_owned=False,
            ),
            TrackedEvent(
                event_id="app-this",
                summary="Study (intensive): Networks midterm",
                start=parse_datetime("2026-12-01T09:00:00-07:00"),
                end=parse_datetime("2026-12-01T14:00:00-07:00"),
                app_owned=True,
                exam_key="networks-midterm",
                local_date="2026-12-01",
                action="intensive",
            ),
            TrackedEvent(
                event_id="app-other",
                summary="Study (light): Other course",
                start=parse_datetime("2026-12-01T18:00:00-07:00"),
                end=parse_datetime("2026-12-01T19:00:00-07:00"),
                app_owned=True,
                exam_key="other-course",
                local_date="2026-12-01",
                action="light",
            ),
        ]
    )
    change = store.sync(
        DesiredSchedule(
            exam_key="networks-midterm",
            exam_name="Networks midterm",
            local_date=datetime(2026, 12, 1).date(),
            action="rest",
            slot=None,
            timezone_name="America/Denver",
            concepts_line="Search",
        ),
        mutate=True,
    )
    remaining = {event.event_id for event in store.events}
    assert change.operation == "delete"
    assert remaining == {"user-club", "app-other"}


def test_canvas_due_at_is_never_used_as_the_suggested_start():
    candidates = load_canvas_fixture(
        FIXTURES / "canvas_candidates.json",
        now=parse_datetime("2026-12-01T09:00:00-07:00"),
    )
    final = next(candidate for candidate in candidates if candidate.name == "Final Exam")
    assert final.due_at is not None
    assert final.suggested_start is None


def test_uploaded_file_stays_under_the_library_uploads_folder(tmp_path):
    from io import BytesIO

    client = TestClient(create_app(Library(tmp_path / "library.json")))
    demo = client.post("/api/demo/scenario").json()
    exam_id = demo["exam_ids"][0]
    text = "Practice inverse-CDF sampling\nLecture 6\npp. 4-7\n\nWalk through the inverse transform for an exponential random variable."
    response = client.post(
        f"/api/exams/{exam_id}/materials/file",
        data={"concepts": "Practice set", "page_hint": "pp. 4-7"},
        files={"files": ("lecture 6.txt", BytesIO(text.encode()), "text/plain")},
    )
    assert response.status_code == 200
    uploads = list((tmp_path / "uploads").rglob("*"))
    files = [path for path in uploads if path.is_file()]
    assert files
    assert all(tmp_path in path.resolve().parents or path.resolve() == tmp_path for path in files)
    material = next(item for item in response.json()["materials"] if item["filename"] == "lecture 6.txt")
    assert material["readable"] is True

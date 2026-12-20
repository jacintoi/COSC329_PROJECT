"""Authentication boundaries, input checks, and private note handling."""

from io import BytesIO

from fastapi.testclient import TestClient
from study_planner.library import Library
from study_planner.server import MAX_UPLOAD_BYTES, create_app


def _ready_exam(client):
    demo = client.post("/api/demo/scenario").json()
    return demo, demo["exam_ids"][0]


def test_oauth_status_never_returns_the_client_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "super-secret-value")
    client = TestClient(create_app(Library(tmp_path / "library.json")))
    response = client.get("/api/auth/google/status")
    assert response.status_code == 200
    assert "super-secret-value" not in response.text
    assert response.json()["secret_loaded"] is True


def test_google_connect_without_secret_is_rejected(tmp_path):
    client = TestClient(create_app(Library(tmp_path / "library.json")))
    response = client.get("/api/auth/google", follow_redirects=False)
    assert response.status_code == 400
    assert "GOOGLE_CLIENT_SECRET" in response.json()["detail"]


def test_callback_without_code_does_not_connect(tmp_path):
    client = TestClient(create_app(Library(tmp_path / "library.json")))
    response = client.get("/api/auth/google/callback", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/?google=denied"


def test_upload_path_traversal_and_oversize_files_are_rejected(tmp_path):
    library = Library(tmp_path / "library.json")
    client = TestClient(create_app(library))
    demo, exam_id = _ready_exam(client)

    traversal = client.post(
        "/api/exams/../outside/materials/file",
        data={"concepts": "Practice set"},
        files={"files": ("notes.txt", BytesIO(b"readable notes " * 8), "text/plain")},
    )
    assert traversal.status_code in {400, 404, 405, 422}

    missing = client.post(
        "/api/exams/not-a-real-exam/materials/file",
        data={"concepts": "Practice set"},
        files={"files": ("notes.txt", BytesIO(b"readable notes " * 8), "text/plain")},
    )
    assert missing.status_code == 400

    huge = client.post(
        f"/api/exams/{exam_id}/materials/file",
        data={"concepts": "Practice set"},
        files={"files": ("notes.txt", BytesIO(b"x" * (MAX_UPLOAD_BYTES + 1)), "text/plain")},
    )
    assert huge.status_code == 400
    assert "8 MB" in huge.json()["detail"]
    assert not (tmp_path / "outside").exists()
    assert demo["exam_ids"]


def test_private_notes_are_not_copied_into_calendar_descriptions(tmp_path):
    client = TestClient(create_app(Library(tmp_path / "library.json")))
    demo, exam_id = _ready_exam(client)
    client.post(
        f"/api/exams/{exam_id}/materials",
        json={
            "kind": "note",
            "title": "Private notes",
            "text": "SECRET_NOTE_BODY stays in the app and must not be copied to the calendar event.",
            "concept_names": ["Practice set"],
        },
    )
    preview = client.post(
        "/api/plan/preview",
        json={
            "exam_ids": [exam_id],
            "now": demo["now"],
            "timezone": demo["timezone"],
            "weekly_hours": demo["hours"],
        },
    )
    client.post("/api/plan/commit", json={"timezone": demo["timezone"]})
    stored = (tmp_path / "library.json").read_text(encoding="utf-8")
    assert "SECRET_NOTE_BODY" in stored
    assert preview.status_code == 200
    for block in preview.json()["blocks"]:
        assert "SECRET_NOTE_BODY" not in (block.get("resource_text") or "")
        assert "SECRET_NOTE_BODY" not in (block.get("agenda_text") or "")


def test_invalid_inputs_return_client_errors(tmp_path):
    client = TestClient(create_app(Library(tmp_path / "library.json")))
    unknown = client.get("/api/model", params={"name": "experimental"})
    assert unknown.status_code == 400
    bad_zone = client.get("/api/exams", params={"timezone": "Not/AZone"})
    assert bad_zone.status_code == 400
    empty_plan = client.post("/api/plan/preview", json={"exam_ids": []})
    assert empty_plan.status_code == 400
    missing_commit = client.post("/api/plan/commit", json={})
    assert missing_commit.status_code == 400
    occupy = client.post("/api/demo/occupy", json={"timezone": "America/Vancouver"})
    assert occupy.status_code == 400

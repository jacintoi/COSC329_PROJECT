"""Dashboard API workflows against a temporary library."""

from fastapi.testclient import TestClient
from study_planner.library import Library
from study_planner.server import create_app


def _client(tmp_path):
    return TestClient(create_app(Library(tmp_path / "library.json")))


def test_health_and_hours_round_trip(tmp_path):
    client = _client(tmp_path)
    assert client.get("/api/health").json() == {"ok": True}
    hours = client.get("/api/hours").json()
    assert hours["preset"] == "full_days"
    saved = client.put("/api/hours", json={"preset": "weekend_mornings", "horizon_days": 5})
    assert saved.status_code == 200
    assert saved.json()["preset"] == "weekend_mornings"
    assert client.get("/api/hours").json()["horizon_days"] == 5


def test_import_preview_plan_and_commit_stay_local(tmp_path):
    client = _client(tmp_path)
    csv_text = client.get("/api/template.csv").text
    preview = client.post("/api/imports/preview", json={"csv": csv_text, "timezone": "America/Vancouver"})
    assert preview.status_code == 200
    saved = client.post(
        "/api/imports/save",
        json={"rows": preview.json()["rows"], "now": "2026-12-11T09:00:00", "timezone": "America/Vancouver"},
    )
    exams = saved.json()["saved"]
    assert len(exams) == 2
    exam_ids = [exam["id"] for exam in exams]
    plan = client.post(
        "/api/plan/preview",
        json={
            "exam_ids": exam_ids,
            "now": "2026-12-11T09:00:00",
            "timezone": "America/Vancouver",
            "study_hours": "09:00-22:00",
            "model": "balanced",
        },
    )
    assert plan.status_code == 200
    assert plan.json()["calendar_mode"] == "preview"
    blocks = plan.json()["blocks"]
    assert len(blocks) == 2
    commit = client.post("/api/plan/commit", json={"timezone": "America/Vancouver"})
    assert commit.status_code == 200
    assert {item["status"] for item in commit.json()["results"]} <= {"scheduled", "rest", "unchanged"}


def test_canvas_candidates_use_the_fixture_without_credentials(tmp_path):
    client = _client(tmp_path)
    response = client.get(
        "/api/canvas/candidates",
        params={"now": "2026-12-01T09:00:00", "timezone": "America/Denver"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "fixture"
    names = [row["exam_name"] for row in body["rows"]]
    assert "Bayesian Networks Midterm" in names
    files = client.get("/api/canvas/files").json()
    assert files["source"] == "fixture"
    assert files["files"]


def test_model_compare_does_not_write(tmp_path):
    client = _client(tmp_path)
    demo = client.post("/api/demo/scenario").json()
    compared = client.post(
        "/api/plan/compare",
        json={
            "exam_ids": demo["exam_ids"],
            "now": demo["now"],
            "timezone": demo["timezone"],
            "weekly_hours": demo["hours"],
        },
    )
    assert compared.status_code == 200
    body = compared.json()
    assert body["wrote"] is False
    assert [item["model"] for item in body["models"]] == ["balanced", "exam_focus", "stress_sensitive"]


def test_exam_update_materials_and_delete(tmp_path):
    client = _client(tmp_path)
    demo = client.post("/api/demo/scenario").json()
    exam_id = demo["exam_ids"][0]
    updated = client.patch(
        f"/api/exams/{exam_id}",
        json={
            "concepts": [
                {"name": "Core method", "difficulty": "hard", "mastery": "low"},
                {"name": "Practice set", "difficulty": "hard", "mastery": "practice:80"},
                {"name": "Interpretation", "difficulty": "easy", "mastery": ""},
            ],
            "stress": "7",
            "timezone": demo["timezone"],
            "now": demo["now"],
        },
    )
    assert updated.status_code == 200
    assert updated.json()["stress"] == "high"
    material = client.post(
        f"/api/exams/{exam_id}/materials",
        json={
            "kind": "note",
            "title": "Private notes",
            "text": "SECRET_NOTE_BODY stays in the library and is long enough to count as readable notes.",
            "concept_names": ["Practice set"],
            "now": demo["now"],
            "timezone": demo["timezone"],
        },
    )
    assert material.status_code == 200
    notes = [item for item in material.json()["materials"] if item["kind"] == "note"]
    assert notes[-1]["text"].startswith("SECRET_NOTE_BODY")
    deleted = client.delete(f"/api/exams/{exam_id}")
    assert deleted.json() == {"ok": True}
    remaining = client.get("/api/exams", params={"now": demo["now"], "timezone": demo["timezone"]}).json()["exams"]
    assert exam_id not in {exam["id"] for exam in remaining}

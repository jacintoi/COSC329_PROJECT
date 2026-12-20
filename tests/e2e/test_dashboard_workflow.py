"""Critical dashboard workflow: demo, preview, conflict, and local commit."""

from fastapi.testclient import TestClient
from study_planner.library import Library
from study_planner.server import create_app


def test_two_exam_demo_preview_conflict_and_local_save(tmp_path):
    client = TestClient(create_app(Library(tmp_path / "library.json")))

    demo = client.post("/api/demo/scenario")
    assert demo.status_code == 200
    payload = demo.json()
    assert len(payload["exams"]) == 2

    preview = client.post(
        "/api/plan/preview",
        json={
            "exam_ids": payload["exam_ids"],
            "now": payload["now"],
            "timezone": payload["timezone"],
            "weekly_hours": payload["hours"],
            "model": "balanced",
        },
    )
    assert preview.status_code == 200
    blocks = preview.json()["blocks"]
    assert blocks[0]["course"] == "DATA_O 405"
    first = next(block for block in blocks if block["slot_start"])

    occupied = client.post(
        "/api/demo/occupy",
        json={
            "slot_start": first["slot_start"],
            "slot_end": first["slot_end"],
            "timezone": payload["timezone"],
            "summary": "Personal event",
            "event_id": "new-conflict",
        },
    )
    assert occupied.status_code == 200

    conflict = client.post(
        "/api/plan/commit",
        json={"block_ids": [first["id"]], "timezone": payload["timezone"]},
    )
    assert conflict.status_code == 200
    result = conflict.json()["results"][0]
    assert result["status"] == "conflict"
    assert result["alternatives"]
    assert result["event_id"] is None

    alternative = result["alternatives"][0]
    retried = client.post(
        "/api/plan/commit",
        json={
            "block_ids": [first["id"]],
            "replacements": {first["id"]: alternative},
            "timezone": payload["timezone"],
        },
    )
    assert retried.status_code == 200
    saved = retried.json()["results"][0]
    assert saved["status"] in {"scheduled", "unchanged"}
    assert saved["event_id"]

    explained = client.post(
        "/api/model/explain",
        json={
            "exam_id": payload["exam_ids"][0],
            "model": "balanced",
            "days_to_exam": blocks[0]["days_state"],
            "success_reward": 100,
            "stress_penalty": 40,
        },
    )
    assert explained.status_code == 200
    assert explained.json()["preferred_action"] in {"intensive", "light", "rest"}

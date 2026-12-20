"""Switchable models, weekly hours, and a blocked Friday morning."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from study_planner.batch import commit_blocks, preview_batch
from study_planner.bayes import MODEL_LABELS, build_model, evaluate, explain_scenario
from study_planner.events import TrackedEvent
from study_planner.hours import hours_for_date, normalize_hours
from study_planner.library import Library
from study_planner.scenario import demo_hours, populate_blocked_morning
from study_planner.search import open_options

TZ = ZoneInfo("America/Vancouver")
NOW = datetime(2026, 12, 11, 9, 0, tzinfo=TZ)


def test_each_model_has_ten_nodes_and_normalized_tables():
    assert set(MODEL_LABELS) == {"balanced", "exam_focus", "stress_sensitive"}
    for name in MODEL_LABELS:
        model = build_model(name)
        assert len(list(model.nodes())) == 10
        assert model.check_model()
        for cpd in model.get_cpds():
            values = cpd.get_values()
            for column in range(values.shape[1]):
                assert abs(float(values[:, column].sum()) - 1.0) < 1e-8


def test_exam_focus_changes_the_action_and_stress_sensitive_raises_stress():
    difficulties = ("easy", "easy", "easy")
    masteries = ("high", "low", "high")
    balanced = evaluate(difficulties, masteries, "near", "low")
    focused = evaluate(difficulties, masteries, "near", "low", model_name="exam_focus")
    balanced_winner = max(balanced.actions, key=lambda action: balanced.actions[action].expected_utility)
    focused_winner = max(focused.actions, key=lambda action: focused.actions[action].expected_utility)
    assert balanced_winner == "light"
    assert focused_winner == "intensive"
    assert focused.actions["intensive"].p_success > balanced.actions["intensive"].p_success

    hard = ("hard", "hard", "hard")
    low = ("low", "low", "low")
    base = evaluate(hard, low, "later", "high")
    sensitive = evaluate(hard, low, "later", "high", model_name="stress_sensitive")
    assert sensitive.actions["intensive"].p_high_stress > base.actions["intensive"].p_high_stress
    assert sensitive.actions["intensive"].expected_utility < base.actions["intensive"].expected_utility
    assert sensitive.actions["intensive"].p_success == pytest.approx(base.actions["intensive"].p_success)

    heavier = evaluate(hard, low, "later", "low", stress_penalty=80)
    same = evaluate(hard, low, "later", "low")
    assert heavier.actions["intensive"].p_success == pytest.approx(same.actions["intensive"].p_success)
    assert heavier.actions["intensive"].expected_utility < same.actions["intensive"].expected_utility


def test_model_endpoint_returns_the_ten_variable_network(tmp_path):
    from fastapi.testclient import TestClient
    from study_planner.server import create_app

    client = TestClient(create_app(Library(tmp_path / "library.json")))
    response = client.get("/api/model", params={"name": "exam_focus"})
    assert response.status_code == 200
    body = response.json()
    assert body["label"] == "Exam Focus"
    assert len(body["nodes"]) == 10
    mastery_sources = {edge["source"] for edge in body["edges"] if edge["target"].startswith("Mastery")}
    assert mastery_sources == {"Difficulty1", "Difficulty2", "Difficulty3"}
    outcome_sources = {edge["source"] for edge in body["edges"] if edge["target"] == "Outcome"}
    assert outcome_sources == {"Mastery1", "Mastery2", "Mastery3", "DaysToExam", "CurrentStress", "Action"}
    explained = explain_scenario(("hard", "hard", "hard"), ("low", "low", "low"), "later", "low")
    intensive = next(item for item in explained["actions"] if item["action"] == "intensive")
    assert intensive["preferred"]
    assert "5-hour" in explained["plain"] or "intensive" in explained["plain"].lower()
    total = sum(term["product"] for term in intensive["terms"])
    assert total == pytest.approx(intensive["expected_utility"], abs=0.02)


def test_weekly_hours_and_a_one_off_date():
    hours = normalize_hours({"preset": "weekday_evenings", "horizon_days": 7})
    assert hours_for_date(hours, datetime(2026, 12, 11).date()) == (
        datetime.strptime("18:00", "%H:%M").time(),
        datetime.strptime("22:00", "%H:%M").time(),
    )
    assert hours_for_date(hours, datetime(2026, 12, 12).date()) is None
    custom = demo_hours()
    closed = normalize_hours({**custom, "exceptions": {"2026-12-11": None}})
    assert hours_for_date(closed, datetime(2026, 12, 11).date()) is None
    assert hours_for_date(closed, datetime(2026, 12, 12).date()) is not None


def test_blocked_morning_finds_later_slots_without_overlap_or_duplicates(tmp_path):
    library = Library(tmp_path / "library.json")
    payload = populate_blocked_morning(library, now=NOW)
    blocks = preview_batch(
        library.exams,
        library.calendar,
        NOW,
        "America/Vancouver",
        datetime.strptime("09:00", "%H:%M").time(),
        datetime.strptime("17:00", "%H:%M").time(),
        hours=payload["hours"],
    )
    assert [block["course"] for block in blocks] == ["DATA_O 405", "GISC_O 380"]
    assert blocks[0]["local_date"] == "2026-12-12"
    assert blocks[0]["action"] == "intensive"
    assert blocks[0]["calendar_limited"] is True
    assert "does not fit" in blocks[0]["selected_day_note"]
    assert blocks[0]["days_state"] == "later"
    assert blocks[1]["local_date"] == "2026-12-14"
    assert blocks[1]["action"] == "intensive"
    assert "DATA_O 405" in blocks[1]["deferral"]
    assert "Practice inverse-CDF sampling" in blocks[0]["agenda_text"]
    assert "https://example.edu/simulation-notes" in blocks[0]["resource_text"]
    assert "Digitize the campus boundary" in blocks[1]["agenda_text"]
    first_end = datetime.fromisoformat(blocks[0]["slot_end"])
    second_start = datetime.fromisoformat(blocks[1]["slot_start"])
    assert first_end <= second_start
    assert blocks[0]["packed_minutes"] <= blocks[0]["duration_minutes"]
    assert any(event.event_id == "morning-class" for event in library.calendar.events)

    saturday = datetime(2026, 12, 12, 9, 0, tzinfo=TZ)
    library.calendar.events.append(
        TrackedEvent(
            event_id="new-conflict",
            summary="Personal event",
            start=saturday,
            end=datetime(2026, 12, 12, 14, 0, tzinfo=TZ),
            app_owned=False,
        )
    )

    def alternatives_for(exam, placed):
        return open_options(exam, library.calendar, NOW, "America/Vancouver", payload["hours"], placed)

    conflict = commit_blocks(
        blocks,
        {exam.id: exam for exam in library.exams},
        library.calendar,
        mutate=True,
        selected_ids={blocks[0]["id"]},
        alternatives_for=alternatives_for,
    )
    assert conflict[0]["status"] == "conflict"
    assert conflict[0]["event_id"] is None
    assert conflict[0]["alternatives"]
    assert all(
        item["slot_start"] != blocks[0]["slot_start"] or item["action"] != "intensive"
        for item in conflict[0]["alternatives"]
        if item["local_date"] == "2026-12-12"
    )
    assert [event.event_id for event in library.calendar.events if event.app_owned] == []
    assert any(event.event_id == "morning-class" for event in library.calendar.events)
    assert any(event.event_id == "new-conflict" for event in library.calendar.events)

    library.calendar.events = [event for event in library.calendar.events if event.event_id != "new-conflict"]
    created = commit_blocks(blocks, {exam.id: exam for exam in library.exams}, library.calendar, mutate=True, selected_ids={blocks[0]["id"]})
    assert created[0]["status"] == "scheduled"
    first_id = created[0]["event_id"]
    again = commit_blocks(blocks, {exam.id: exam for exam in library.exams}, library.calendar, mutate=True, selected_ids={blocks[0]["id"]})
    assert again[0]["status"] == "unchanged"
    assert again[0]["event_id"] == first_id
    owned = [event for event in library.calendar.events if event.app_owned]
    assert len(owned) == 1
    assert "Practice inverse-CDF sampling" in owned[0].description
    assert "SECRET" not in owned[0].description

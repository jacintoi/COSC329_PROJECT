"""Fixture calendar conflicts, reruns, rest, and the five demo decisions."""

import pytest
from study_planner.config import ACTIONS
from study_planner.demo import run_demo
from study_planner.events import load_memory_calendar
from study_planner.paths import FIXTURES


def test_readme_matches_the_generated_demo_table():
    from pathlib import Path

    from study_planner.demo import format_results_table

    readme = Path("README.md").read_text(encoding="utf-8")
    table = format_results_table(run_demo())
    assert table in readme


def test_demo_decisions_and_calendar_operations():
    rows = {row.scenario: row for row in run_demo()}
    struggling = rows["1. Struggling student, near exam"]
    rerun = rows["1b. Rerun of the struggling plan"]
    moderate = rows["2. Moderate preparation"]
    advanced = rows["3. Advanced student, high stress"]
    easy = rows["4a. Unobserved mastery, easy concepts"]
    hard = rows["4b. Unobserved mastery, hard concepts"]
    blocked = rows["5. Calendar blocks intensive study"]

    assert struggling.result.winner == "intensive"
    assert struggling.result.days_state == "near"
    assert struggling.result.change.operation == "create"
    assert _hour(struggling, 9, 14)

    assert rerun.result.winner == "intensive"
    assert rerun.result.change.operation == "unchanged"
    assert rerun.result.change.event_id == struggling.result.change.event_id

    assert moderate.result.winner == "light"
    assert moderate.result.days_state == "later"
    assert _hour(moderate, 9, 10)

    assert advanced.result.winner == "rest"
    assert advanced.result.change.operation == "delete"
    assert advanced.result.change.delete_ids == ["app-this-exam"]
    rest_store = load_memory_calendar(FIXTURES / "rest_day.json")
    # The demo mutates its own copy. Rebuild the expected survivors from a fresh load
    # and compare them with the ids named by the operation.
    survivor_ids = {"user-club", "app-other-exam", "app-next-day"}
    assert survivor_ids.isdisjoint(advanced.result.change.delete_ids)
    assert {event.event_id for event in rest_store.events} >= survivor_ids

    assert easy.result.winner == "light"
    assert hard.result.winner == "intensive"
    assert easy.result.winner != hard.result.winner
    for index in (1, 2, 3):
        assert easy.result.inference.mastery[f"Mastery{index}"]["high"] > 0.7
        assert hard.result.inference.mastery[f"Mastery{index}"]["high"] < 0.4
    assert _only_difficulty_changes(easy, hard)

    assert blocked.result.inference.actions["intensive"].expected_utility > blocked.result.inference.actions["light"].expected_utility
    assert blocked.result.feasibility["intensive"].feasible is False
    assert blocked.result.feasibility["light"].feasible is True
    assert blocked.result.feasibility["rest"].feasible is True
    assert blocked.result.winner == "light"
    assert "5 hour" in blocked.result.feasibility["intensive"].reason
    assert _hour(blocked, 12, 13)

    for row in rows.values():
        for action in ACTIONS:
            evaluation = row.result.inference.actions[action]
            assert evaluation.expected_utility == pytest.approx(_shortcut(evaluation))


def test_rest_removes_only_this_exam_on_this_local_day():
    # Re-run scenario 3 against a store we keep, instead of trusting only the id list.
    from study_planner.demo import LATER_EXAM, _run

    store = load_memory_calendar(FIXTURES / "rest_day.json")
    _run(
        "rest-check",
        exam_name="Decision theory final",
        exam_start=LATER_EXAM,
        concepts=("Utility|easy|high", "Decisions|easy|high", "Networks|easy|high"),
        stress="high",
        fixture_store=store,
        mutate=True,
        inputs="check",
    )
    remaining = {event.event_id: event for event in store.events}
    assert "app-this-exam" not in remaining
    assert "user-club" in remaining
    assert remaining["app-other-exam"].exam_key == "other-course"
    assert remaining["app-next-day"].local_date == "2026-12-02"
    assert remaining["user-club"].summary == "Club meeting"


def test_rerun_moves_one_event_when_a_new_conflict_appears():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from study_planner.demo import NEAR_EXAM, _run
    from study_planner.events import TrackedEvent
    from study_planner.schedule import parse_datetime

    store = load_memory_calendar(FIXTURES / "open_day.json")
    first = _run(
        "move-1",
        exam_name="Networks midterm",
        exam_start=NEAR_EXAM,
        concepts=("Search|hard|low", "Bayes nets|hard|low", "Elimination|hard|low"),
        stress="low",
        fixture_store=store,
        mutate=True,
        inputs="move",
    )
    assert first.result.change.operation == "create"
    event_id = first.result.change.event_id
    store.events.append(
        TrackedEvent(
            event_id="user-new",
            summary="New conflict",
            start=parse_datetime("2026-12-01T09:00:00-07:00"),
            end=parse_datetime("2026-12-01T15:00:00-07:00"),
            app_owned=False,
        )
    )
    second = _run(
        "move-2",
        exam_name="Networks midterm",
        exam_start=NEAR_EXAM,
        concepts=("Search|hard|low", "Bayes nets|hard|low", "Elimination|hard|low"),
        stress="low",
        fixture_store=store,
        mutate=True,
        inputs="move",
    )
    app_events = [event for event in store.events if event.app_owned and event.exam_key == "networks-midterm"]
    assert second.result.change.operation == "update"
    assert second.result.change.event_id == event_id
    assert len(app_events) == 1
    assert app_events[0].start.astimezone(ZoneInfo("America/Denver")).strftime("%H:%M") == "15:00"
    assert any(event.event_id == "user-new" for event in store.events)
    assert isinstance(datetime.now(), datetime)


def _hour(row, start_hour: int, end_hour: int) -> bool:
    slot = row.result.change.slot
    assert slot is not None
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("America/Denver")
    return slot[0].astimezone(tz).hour == start_hour and slot[1].astimezone(tz).hour == end_hour


def _shortcut(evaluation) -> float:
    return 100 * evaluation.p_success - 40 * evaluation.p_high_stress


def _only_difficulty_changes(easy, hard) -> bool:
    assert [concept.name for concept in easy.result.request.concepts] == [concept.name for concept in hard.result.request.concepts]
    assert [concept.mastery for concept in easy.result.request.concepts] == [None, None, None]
    assert [concept.difficulty for concept in easy.result.request.concepts] == ["easy", "easy", "easy"]
    assert [concept.difficulty for concept in hard.result.request.concepts] == ["hard", "hard", "hard"]
    assert easy.result.request.stress == hard.result.request.stress
    assert easy.result.days_state == hard.result.days_state
    return True

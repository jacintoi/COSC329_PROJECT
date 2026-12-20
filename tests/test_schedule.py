"""Local-day windows, the day boundary, and deterministic tie-breaks."""

from datetime import time, timedelta
from zoneinfo import ZoneInfo

import pytest
from study_planner.decision import Feasibility, choose
from study_planner.schedule import (
    assess_feasibility,
    days_to_exam_state,
    days_until_exam,
    earliest_slot,
    free_gaps,
    merge_intervals,
    parse_datetime,
    planning_busy,
    study_window,
)

DENVER = ZoneInfo("America/Denver")
LA = ZoneInfo("America/Los_Angeles")


def test_days_threshold_uses_local_dates():
    now = parse_datetime("2026-12-01T23:30:00-07:00")
    assert days_until_exam(now, parse_datetime("2026-12-01T23:45:00-07:00"), DENVER) == 0
    assert days_to_exam_state(0) == "near"
    assert days_to_exam_state(2) == "near"
    assert days_until_exam(now, parse_datetime("2026-12-04T00:30:00-07:00"), DENVER) == 3
    assert days_to_exam_state(3) == "later"
    with pytest.raises(ValueError):
        days_until_exam(now, parse_datetime("2026-11-30T12:00:00-07:00"), DENVER)


def test_local_day_boundary_keeps_utc_next_day_on_the_local_day():
    now = parse_datetime("2026-12-01T09:00:00-08:00")
    exam = parse_datetime("2026-12-04T15:00:00-08:00")
    window = study_window(now, exam, LA, time(9, 0), time(21, 0))
    assert window is not None
    assert window[0].astimezone(LA).date().isoformat() == "2026-12-01"
    # 2026-12-02 01:00Z–03:00Z is 17:00–19:00 on Dec 1 in Los Angeles.
    busy = [
        (
            parse_datetime("2026-12-02T01:00:00Z"),
            parse_datetime("2026-12-02T03:00:00Z"),
        )
    ]
    next_local_day = [
        (
            parse_datetime("2026-12-02T17:00:00Z"),
            parse_datetime("2026-12-02T18:00:00Z"),
        )
    ]
    gaps = free_gaps(window, busy)
    slot = earliest_slot(gaps, timedelta(hours=5))
    assert slot is not None
    assert slot[0].astimezone(LA).strftime("%Y-%m-%d %H:%M") == "2026-12-01 09:00"
    assert slot[1].astimezone(LA).strftime("%H:%M") == "14:00"
    untouched = free_gaps(window, next_local_day)
    open_slot = earliest_slot(untouched, timedelta(hours=5))
    assert open_slot[0].astimezone(LA).strftime("%H:%M") == "09:00"
    assert open_slot[1] - open_slot[0] == timedelta(hours=5)


def test_replaceable_app_block_is_removed_before_the_search():
    window = (
        parse_datetime("2026-12-01T09:00:00-07:00"),
        parse_datetime("2026-12-01T22:00:00-07:00"),
    )
    user = (
        parse_datetime("2026-12-01T12:00:00-07:00"),
        parse_datetime("2026-12-01T13:00:00-07:00"),
    )
    app = (
        parse_datetime("2026-12-01T09:00:00-07:00"),
        parse_datetime("2026-12-01T14:00:00-07:00"),
    )
    # Free/busy can merge the user event into the app block. The user event is added back.
    merged = [(app[0], app[1])]
    open_again = planning_busy(merged, [app], [], window)
    slot = earliest_slot(free_gaps(window, open_again), timedelta(hours=5))
    assert slot[0].astimezone(DENVER).strftime("%H:%M") == "09:00"
    restored = planning_busy(merged, [app], [user], window)
    blocked_slot = earliest_slot(free_gaps(window, restored), timedelta(hours=5))
    assert blocked_slot[0].astimezone(DENVER).strftime("%H:%M") == "13:00"
    assert merge_intervals(restored) == [user]


def test_tie_break_prefers_rest_then_light_then_intensive():
    def feasible(action):
        return Feasibility(action, True, "open", None)

    utilities = {"intensive": 10.0, "light": 10.0, "rest": 10.0}
    feasibility = {action: feasible(action) for action in utilities}
    choice = choose(utilities, feasibility)
    assert choice.winner == "rest"
    assert choice.used_tie_break

    utilities["rest"] = 9.0
    choice = choose(utilities, feasibility)
    assert choice.winner == "light"
    assert choice.used_tie_break


def test_infeasible_top_action_loses_to_the_next_feasible_action():
    feasibility = {
        "intensive": Feasibility("intensive", False, "The longest free block is 1 hour.", None),
        "light": Feasibility("light", True, "Earliest block is 12:00–13:00.", None),
        "rest": Feasibility("rest", True, "Rest is always feasible.", None),
    }
    choice = choose({"intensive": 44.0, "light": 11.6, "rest": -0.8}, feasibility)
    assert choice.winner == "light"
    assert "infeasible" in choice.notes["intensive"]
    assert "1 hour" in choice.notes["intensive"]


def test_short_window_leaves_only_rest():
    now = parse_datetime("2026-12-01T09:00:00-07:00")
    exam = parse_datetime("2026-12-01T09:30:00-07:00")
    window = study_window(now, exam, DENVER, time(9, 0), time(22, 0))
    gaps = free_gaps(window, [])
    feasibility = assess_feasibility(window, gaps, DENVER)
    choice = choose({"intensive": 50, "light": 20, "rest": 1}, feasibility)
    assert choice.winner == "rest"
    assert feasibility["intensive"].feasible is False
    assert feasibility["light"].feasible is False
    assert feasibility["rest"].feasible is True

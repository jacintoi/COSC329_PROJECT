"""Datetime parsing, study windows, and interval arithmetic."""

from datetime import time, timedelta
from zoneinfo import ZoneInfo

import pytest
from study_planner.schedule import (
    UserInputError,
    clip_interval,
    format_duration,
    merge_intervals,
    parse_datetime,
    parse_study_hours,
    study_window,
    subtract_intervals,
)

DENVER = ZoneInfo("America/Denver")


def test_parse_datetime_accepts_zulu_and_requires_offset_without_zone():
    parsed = parse_datetime("2026-12-01T16:00:00Z")
    assert parsed.utcoffset() == timedelta(0)
    local = parse_datetime("2026-12-01T09:00:00", DENVER)
    assert local.tzinfo == DENVER
    with pytest.raises(UserInputError, match="no timezone"):
        parse_datetime("2026-12-01T09:00:00")
    with pytest.raises(UserInputError, match="Could not read"):
        parse_datetime("tomorrow")


def test_study_hours_must_stay_on_one_day():
    assert parse_study_hours("09:00-22:00") == (time(9, 0), time(22, 0))
    with pytest.raises(UserInputError):
        parse_study_hours("2200")
    with pytest.raises(UserInputError, match="end after"):
        parse_study_hours("22:00-09:00")


def test_window_clips_to_now_and_same_day_exam():
    now = parse_datetime("2026-12-01T10:15:30-07:00")
    exam = parse_datetime("2026-12-01T12:00:00-07:00")
    window = study_window(now, exam, DENVER, time(9, 0), time(22, 0))
    assert window is not None
    assert window[0].strftime("%H:%M") == "10:16"
    assert window[1].strftime("%H:%M") == "12:00"


def test_interval_helpers_ignore_empty_spans():
    window = (
        parse_datetime("2026-12-01T09:00:00-07:00"),
        parse_datetime("2026-12-01T12:00:00-07:00"),
    )
    assert clip_interval((window[1], window[1] + timedelta(hours=1)), window) is None
    merged = merge_intervals(
        [
            (window[0], window[0] + timedelta(hours=1)),
            (window[0] + timedelta(minutes=30), window[0] + timedelta(hours=2)),
            (window[1], window[1]),
        ]
    )
    assert len(merged) == 1
    remaining = subtract_intervals(merged, [(window[0], window[0] + timedelta(hours=2))])
    assert remaining == []
    assert format_duration(timedelta(hours=1)) == "1 hour"
    assert format_duration(timedelta(minutes=1)) == "1 minute"

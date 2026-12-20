"""Weekly hours, presets, and invalid one-off dates."""

from datetime import date, time

import pytest
from study_planner.hours import default_hours, describe_hours, hours_for_date, normalize_hours
from study_planner.schedule import UserInputError


def test_default_hours_open_every_day():
    hours = default_hours()
    assert hours_for_date(hours, date(2026, 12, 11)) == (time(9, 0), time(22, 0))
    described = describe_hours(hours)
    assert described["preset"] == "full_days"
    assert described["horizon_days"] == 7


def test_weekday_evenings_close_the_weekend():
    hours = normalize_hours({"preset": "weekday_evenings", "horizon_days": 99})
    assert hours["horizon_days"] == 14
    assert hours_for_date(hours, date(2026, 12, 11)) == (time(18, 0), time(22, 0))
    assert hours_for_date(hours, date(2026, 12, 12)) is None


def test_custom_hours_and_closed_exception():
    hours = normalize_hours(
        {
            "preset": "custom",
            "horizon_days": 0,
            "weekdays": {"mon": ["10:00", "12:00"], "tue": None},
            "exceptions": {"2026-12-14": None, "2026-12-15": ["08:00", "11:00"]},
        }
    )
    assert hours["horizon_days"] == 1
    assert hours_for_date(hours, date(2026, 12, 14)) is None
    assert hours_for_date(hours, date(2026, 12, 15)) == (time(8, 0), time(11, 0))
    assert hours_for_date(hours, date(2026, 12, 8)) is None


def test_invalid_hour_payloads_raise_user_input_error():
    with pytest.raises(UserInputError, match="YYYY-MM-DD"):
        normalize_hours({"preset": "custom", "exceptions": {"Friday": ["09:00", "10:00"]}})
    with pytest.raises(UserInputError, match="HH:MM"):
        normalize_hours({"preset": "custom", "exceptions": {"2026-12-11": ["morning", "noon"]}})
    with pytest.raises(UserInputError, match="end after"):
        normalize_hours({"preset": "custom", "exceptions": {"2026-12-11": ["18:00", "09:00"]}})
    hours = normalize_hours({"preset": "custom", "weekdays": {"fri": ["22:00", "09:00"]}})
    with pytest.raises(UserInputError, match="end after"):
        hours_for_date(hours, date(2026, 12, 11))

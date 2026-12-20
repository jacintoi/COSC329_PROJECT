"""Weekly study hours, presets, and one-off dates."""

from __future__ import annotations

from datetime import date, time

from study_planner.schedule import UserInputError

WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

PRESETS: dict[str, dict[str, tuple[str, str] | None]] = {
    "weekday_evenings": {
        "mon": ("18:00", "22:00"),
        "tue": ("18:00", "22:00"),
        "wed": ("18:00", "22:00"),
        "thu": ("18:00", "22:00"),
        "fri": ("18:00", "22:00"),
        "sat": None,
        "sun": None,
    },
    "weekend_mornings": {
        "mon": None,
        "tue": None,
        "wed": None,
        "thu": None,
        "fri": None,
        "sat": ("09:00", "13:00"),
        "sun": ("09:00", "13:00"),
    },
    "full_days": {key: ("09:00", "22:00") for key in WEEKDAY_KEYS},
}

PRESET_LABELS = {
    "weekday_evenings": "Weekday evenings",
    "weekend_mornings": "Weekend mornings",
    "full_days": "Full days",
    "custom": "Custom",
}


def default_hours() -> dict:
    return {
        "preset": "full_days",
        "horizon_days": 7,
        "weekdays": {key: ["09:00", "22:00"] for key in WEEKDAY_KEYS},
        "exceptions": {},
    }


def hours_for_date(hours: dict, day: date) -> tuple[time, time] | None:
    """Return that date's study window, or None when the day is closed."""
    exceptions = hours.get("exceptions") or {}
    if day.isoformat() in exceptions:
        span = exceptions[day.isoformat()]
    else:
        span = _weekday_span(hours, WEEKDAY_KEYS[day.weekday()])
    if not span:
        return None
    start = _clock(span[0])
    end = _clock(span[1])
    if end <= start:
        raise UserInputError("Study hours must end after they start.")
    return start, end


def describe_hours(hours: dict) -> dict:
    preset = str(hours.get("preset") or "full_days")
    if preset not in PRESET_LABELS:
        preset = "custom"
    return {
        "preset": preset,
        "label": PRESET_LABELS[preset],
        "horizon_days": _horizon(hours),
        "weekdays": _public_weekdays(hours),
        "exceptions": hours.get("exceptions") or {},
        "presets": [{"id": key, "label": label, "weekdays": _as_lists(PRESETS[key]) if key in PRESETS else None} for key, label in PRESET_LABELS.items()],
    }


def normalize_hours(payload: dict | None) -> dict:
    if not payload:
        return default_hours()
    preset = str(payload.get("preset") or "full_days")
    if preset not in PRESET_LABELS:
        preset = "custom"
    source = PRESETS[preset] if preset in PRESETS else (payload.get("weekdays") or {})
    if preset == "custom":
        source = payload.get("weekdays") or {}
    weekdays: dict[str, list[str] | None] = {}
    for key in WEEKDAY_KEYS:
        span = source.get(key)
        if span is None:
            weekdays[key] = None
        else:
            weekdays[key] = [str(span[0]), str(span[1])]
    exceptions: dict[str, list[str] | None] = {}
    for raw_day, span in (payload.get("exceptions") or {}).items():
        try:
            date.fromisoformat(str(raw_day))
        except ValueError as exc:
            raise UserInputError("A one-off date must use YYYY-MM-DD.") from exc
        if span is None:
            exceptions[str(raw_day)] = None
        else:
            start = _clock(span[0])
            end = _clock(span[1])
            if end <= start:
                raise UserInputError("Study hours must end after they start.")
            exceptions[str(raw_day)] = [str(span[0]), str(span[1])]
    return {
        "preset": preset,
        "horizon_days": _horizon(payload),
        "weekdays": weekdays,
        "exceptions": exceptions,
    }


def _weekday_span(hours: dict, key: str):
    preset = str(hours.get("preset") or "full_days")
    if preset in PRESETS:
        return PRESETS[preset][key]
    return (hours.get("weekdays") or {}).get(key)


def _public_weekdays(hours: dict) -> dict:
    preset = str(hours.get("preset") or "full_days")
    source = PRESETS[preset] if preset in PRESETS else (hours.get("weekdays") or {})
    if preset == "custom":
        source = hours.get("weekdays") or {}
    return _as_lists(source)


def _as_lists(source: dict) -> dict:
    public = {}
    for key in WEEKDAY_KEYS:
        span = source.get(key)
        public[key] = None if not span else [str(span[0]), str(span[1])]
    return public


def _horizon(hours: dict) -> int:
    raw = hours.get("horizon_days")
    if raw is None or raw == "":
        value = 7
    else:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = 7
    return min(14, max(1, value))


def _clock(value: str) -> time:
    try:
        hour, minute = str(value).split(":")
        return time(int(hour), int(minute))
    except (TypeError, ValueError) as exc:
        raise UserInputError("Study hours use HH:MM, for example 09:00.") from exc

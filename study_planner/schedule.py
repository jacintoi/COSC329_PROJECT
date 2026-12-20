"""Timezone-aware study windows and free-slot search."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from study_planner.config import (
    ACTION_LABELS,
    DURATIONS,
    NEAR_DAY_LIMIT,
)


class UserInputError(ValueError):
    """Raised when a date, concept, or stress value cannot be used."""


def require_aware(value: datetime, label: str) -> datetime:
    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        raise UserInputError(f"{label} must include a timezone offset.")
    return value


def parse_datetime(text: str, tz: ZoneInfo | None = None) -> datetime:
    raw = text.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise UserInputError(f"Could not read a datetime from {text!r}.") from exc
    if parsed.tzinfo is None:
        if tz is None:
            raise UserInputError(f"{text!r} has no timezone offset.")
        return parsed.replace(tzinfo=tz)
    return parsed


def parse_clock(text: str) -> time:
    try:
        hour, minute = text.split(":")
        return time(int(hour), int(minute))
    except (ValueError, TypeError) as exc:
        raise UserInputError("Study hours use HH:MM-HH:MM, for example 09:00-22:00.") from exc


def parse_study_hours(text: str) -> tuple[time, time]:
    if "-" not in text:
        raise UserInputError("Study hours use HH:MM-HH:MM, for example 09:00-22:00.")
    start_text, end_text = text.split("-", 1)
    start = parse_clock(start_text.strip())
    end = parse_clock(end_text.strip())
    if end <= start:
        raise UserInputError("Study hours must start and end on the same local day, with the end after the start.")
    return start, end


def local_day(value: datetime, tz: ZoneInfo) -> date:
    return require_aware(value, "Datetime").astimezone(tz).date()


def days_until_exam(now: datetime, exam_start: datetime, tz: ZoneInfo) -> int:
    count = (local_day(exam_start, tz) - local_day(now, tz)).days
    if count < 0:
        raise UserInputError("The exam start falls on an earlier local date than the planning day. Confirm the start time or run the planner on the exam day.")
    return count


def days_to_exam_state(day_count: int) -> str:
    """Return near when the exam local date is fewer than NEAR_DAY_LIMIT days away."""
    if day_count < 0:
        raise UserInputError("Days until the exam cannot be negative.")
    return "near" if day_count < NEAR_DAY_LIMIT else "later"


def _ceil_minute(value: datetime) -> datetime:
    if value.second == 0 and value.microsecond == 0:
        return value
    trimmed = value.replace(second=0, microsecond=0)
    return trimmed + timedelta(minutes=1)


def study_window(
    now: datetime,
    exam_start: datetime,
    tz: ZoneInfo,
    study_start: time,
    study_end: time,
) -> tuple[datetime, datetime] | None:
    """Return today's local study window clipped by now and by an exam that starts today."""
    if study_end <= study_start:
        raise UserInputError("Study hours must end after they start on the same local day.")
    now_local = require_aware(now, "Planning time").astimezone(tz)
    exam_local = require_aware(exam_start, "Exam start").astimezone(tz)
    window_start = datetime.combine(now_local.date(), study_start, tzinfo=tz)
    window_end = datetime.combine(now_local.date(), study_end, tzinfo=tz)
    if now_local > window_start:
        window_start = _ceil_minute(now_local)
    if exam_local.date() == now_local.date():
        window_end = min(window_end, exam_local)
    elif exam_local <= window_start:
        return None
    if window_end <= window_start:
        return None
    return window_start, window_end


def clip_interval(
    interval: tuple[datetime, datetime],
    window: tuple[datetime, datetime],
) -> tuple[datetime, datetime] | None:
    start = max(interval[0], window[0])
    end = min(interval[1], window[1])
    if end <= start:
        return None
    return start, end


def merge_intervals(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    merged: list[list[datetime]] = []
    for start, end in sorted(intervals, key=lambda item: (item[0], item[1])):
        if end <= start:
            continue
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    return [(start, end) for start, end in merged]


def subtract_intervals(
    busy: list[tuple[datetime, datetime]],
    remove: list[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    """Remove replaceable app blocks from busy time. Intervals are half-open."""
    remaining = merge_intervals(busy)
    for remove_start, remove_end in merge_intervals(remove):
        next_remaining: list[tuple[datetime, datetime]] = []
        for start, end in remaining:
            if remove_end <= start or remove_start >= end:
                next_remaining.append((start, end))
                continue
            if start < remove_start:
                next_remaining.append((start, remove_start))
            if remove_end < end:
                next_remaining.append((remove_end, end))
        remaining = next_remaining
    return merge_intervals(remaining)


def planning_busy(
    freebusy: list[tuple[datetime, datetime]],
    replaceable: list[tuple[datetime, datetime]],
    other_events: list[tuple[datetime, datetime]],
    window: tuple[datetime, datetime],
) -> list[tuple[datetime, datetime]]:
    """Busy time for a new plan.

    FreeBusy merges every opaque event, including blocks this app created.
    Subtracting those replaceable blocks can also hide a user event that
    overlapped them, so visible non-app events are added back.
    """
    clipped_free = [item for item in (clip_interval(block, window) for block in freebusy) if item]
    clipped_app = [item for item in (clip_interval(block, window) for block in replaceable) if item]
    clipped_other = [item for item in (clip_interval(block, window) for block in other_events) if item]
    return merge_intervals(subtract_intervals(clipped_free, clipped_app) + clipped_other)


def free_gaps(
    window: tuple[datetime, datetime],
    busy: list[tuple[datetime, datetime]],
) -> list[tuple[datetime, datetime]]:
    gaps: list[tuple[datetime, datetime]] = []
    cursor = window[0]
    for start, end in merge_intervals(busy):
        if start > cursor:
            gaps.append((cursor, start))
        if end > cursor:
            cursor = end
    if cursor < window[1]:
        gaps.append((cursor, window[1]))
    return gaps


def earliest_slot(
    gaps: list[tuple[datetime, datetime]],
    duration: timedelta,
) -> tuple[datetime, datetime] | None:
    for start, end in gaps:
        if end - start >= duration:
            return start, start + duration
    return None


def longest_gap(gaps: list[tuple[datetime, datetime]]) -> timedelta:
    if not gaps:
        return timedelta(0)
    return max((end - start for start, end in gaps), default=timedelta(0))


def format_duration(duration: timedelta) -> str:
    minutes = int(duration.total_seconds() // 60)
    hours, mins = divmod(minutes, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours} hour" if hours == 1 else f"{hours} hours")
    if mins or not parts:
        parts.append(f"{mins} minute" if mins == 1 else f"{mins} minutes")
    return " ".join(parts)


def format_span(start: datetime, end: datetime, tz: ZoneInfo) -> str:
    local_start = start.astimezone(tz)
    local_end = end.astimezone(tz)
    if local_start.date() == local_end.date():
        return f"{local_start.strftime('%Y-%m-%d %H:%M')}–{local_end.strftime('%H:%M %Z')}"
    return f"{local_start.strftime('%Y-%m-%d %H:%M %Z')}–{local_end.strftime('%Y-%m-%d %H:%M %Z')}"


def same_instant(left: datetime, right: datetime) -> bool:
    return left.astimezone(ZoneInfo("UTC")) == right.astimezone(ZoneInfo("UTC"))


def assess_feasibility(window, gaps, tz: ZoneInfo):
    """Return feasibility records for the three actions. Rest is always feasible."""
    from study_planner.decision import Feasibility

    longest = longest_gap(gaps) if window is not None else timedelta(0)
    records = {}
    for action in ("intensive", "light"):
        duration = DURATIONS[action]
        label = ACTION_LABELS[action]
        if window is None:
            records[action] = Feasibility(
                action=action,
                feasible=False,
                reason=(f"No time remains today inside study hours before the exam starts. {label} needs one contiguous block of {format_duration(duration)}."),
                slot=None,
            )
            continue
        slot = earliest_slot(gaps, duration)
        if slot is None:
            records[action] = Feasibility(
                action=action,
                feasible=False,
                reason=(
                    f"The longest free block in today's study hours before the exam is "
                    f"{format_duration(longest)}. {label} needs one contiguous block of "
                    f"{format_duration(duration)}."
                ),
                slot=None,
            )
        else:
            records[action] = Feasibility(
                action=action,
                feasible=True,
                reason=f"The earliest free block is {format_span(slot[0], slot[1], tz)}.",
                slot=slot,
            )
    records["rest"] = Feasibility(
        action="rest",
        feasible=True,
        reason="Rest is always feasible. It does not add a study block.",
        slot=None,
    )
    return records

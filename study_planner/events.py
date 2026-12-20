"""App-owned calendar events and the in-memory fixture calendar."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from study_planner.config import (
    APP_ID,
    PROP_ACTION,
    PROP_APP,
    PROP_DATE,
    PROP_EXAM,
)
from study_planner.schedule import parse_datetime, same_instant


@dataclass
class TrackedEvent:
    event_id: str
    summary: str
    start: datetime
    end: datetime
    app_owned: bool
    exam_key: str | None = None
    local_date: str | None = None
    action: str | None = None
    description: str = ""
    html_link: str = ""


@dataclass
class DesiredSchedule:
    exam_key: str
    exam_name: str
    local_date: date
    action: str
    slot: tuple[datetime, datetime] | None
    timezone_name: str
    concepts_line: str
    agenda_text: str = ""
    resource_text: str = ""


@dataclass
class CalendarChange:
    operation: str
    event_id: str | None = None
    delete_ids: list[str] = field(default_factory=list)
    slot: tuple[datetime, datetime] | None = None
    summary: str = ""
    detail: str = ""
    html_link: str = ""


def study_summary(exam_name: str, action: str) -> str:
    return f"Study ({action}): {exam_name}"


def study_description(desired: DesiredSchedule) -> str:
    lines = [
        "Created by the COSC 329 study planner.",
        f"Exam: {desired.exam_name}",
        f"Action: {desired.action}",
        f"Concepts: {desired.concepts_line}",
    ]
    if desired.agenda_text:
        lines.append("Agenda:")
        lines.append(desired.agenda_text)
    if desired.resource_text:
        lines.append("Resources:")
        lines.append(desired.resource_text)
    lines.append("Private extended properties identify this event so a later run can update or remove it.")
    return "\n".join(lines)


def private_properties(desired: DesiredSchedule) -> dict[str, str]:
    return {
        PROP_APP: APP_ID,
        PROP_EXAM: desired.exam_key,
        PROP_DATE: desired.local_date.isoformat(),
        PROP_ACTION: desired.action,
    }


def parse_event_resource(item: dict, tz: ZoneInfo | None = None) -> TrackedEvent:
    zone = tz or ZoneInfo("UTC")
    start = _resource_time(item.get("start") or {}, "start", zone)
    end = _resource_time(item.get("end") or {}, "end", zone)
    private = (item.get("extendedProperties") or {}).get("private") or {}
    app_owned = private.get(PROP_APP) == APP_ID
    return TrackedEvent(
        event_id=str(item.get("id") or ""),
        summary=str(item.get("summary") or ""),
        start=start,
        end=end,
        app_owned=app_owned,
        exam_key=private.get(PROP_EXAM) if app_owned else None,
        local_date=private.get(PROP_DATE) if app_owned else None,
        action=private.get(PROP_ACTION) if app_owned else None,
        description=str(item.get("description") or ""),
        html_link=str(item.get("htmlLink") or ""),
    )


def _resource_time(value: dict, label: str, tz: ZoneInfo) -> datetime:
    if "dateTime" in value:
        return parse_datetime(str(value["dateTime"]))
    if "date" in value:
        # Google all-day end dates are exclusive. Interpret the date in the event
        # time zone when Google supplies one, otherwise in the planning time zone.
        zone = ZoneInfo(value["timeZone"]) if value.get("timeZone") else tz
        day = date.fromisoformat(str(value["date"]))
        return datetime.combine(day, datetime.min.time(), tzinfo=zone)
    raise ValueError(f"Calendar event {label} needs dateTime or date.")


def diff_events(existing: list[TrackedEvent], desired: DesiredSchedule) -> CalendarChange:
    ordered = sorted(existing, key=lambda event: event.event_id)
    summary = study_summary(desired.exam_name, desired.action) if desired.action != "rest" else ""
    if desired.action == "rest" or desired.slot is None:
        if not ordered:
            return CalendarChange(
                operation="none",
                detail="Left the day free of app study blocks for this exam.",
            )
        return CalendarChange(
            operation="delete",
            delete_ids=[event.event_id for event in ordered],
            detail=(f"Removed {len(ordered)} app study block{'' if len(ordered) == 1 else 's'} for this exam on this local day."),
        )
    if not ordered:
        return CalendarChange(
            operation="create",
            slot=desired.slot,
            summary=summary,
            detail="Created a new app study block.",
        )
    keep = ordered[0]
    extras = ordered[1:]
    same_slot = same_instant(keep.start, desired.slot[0]) and same_instant(keep.end, desired.slot[1])
    if same_slot and keep.action == desired.action and not extras:
        return CalendarChange(
            operation="unchanged",
            event_id=keep.event_id,
            slot=desired.slot,
            summary=keep.summary,
            detail="Kept the existing app study block.",
        )
    return CalendarChange(
        operation="update",
        event_id=keep.event_id,
        delete_ids=[event.event_id for event in extras],
        slot=desired.slot,
        summary=summary,
        detail="Updated the existing app study block.",
    )


def describe_change(change: CalendarChange, tz: ZoneInfo, *, calendar_mode: str) -> str:
    """calendar_mode is google, preview, or fixture."""
    if calendar_mode == "google":
        verbs = {
            "create": "Created",
            "update": "Updated",
            "unchanged": "Kept",
            "delete": "Removed",
            "none": "Left",
        }
        prefix = ""
    elif calendar_mode == "fixture":
        verbs = {
            "create": "Created",
            "update": "Updated",
            "unchanged": "Kept",
            "delete": "Removed",
            "none": "Left",
        }
        prefix = "Fixture: "
    else:
        verbs = {
            "create": "Would create",
            "update": "Would update",
            "unchanged": "Would keep",
            "delete": "Would remove",
            "none": "Would leave",
        }
        prefix = "Dry run: "
    verb = verbs[change.operation]
    preserved = "Other calendar events stay in place."
    if change.operation == "create" and change.slot is not None:
        return f"{prefix}{verb} {change.summary} at {_span(change.slot, tz)}. {preserved}"
    if change.operation == "update" and change.slot is not None:
        extra = ""
        if change.delete_ids:
            extra = f" Also removed {len(change.delete_ids)} extra app block(s) for this exam."
        return f"{prefix}{verb} event {change.event_id} to {_span(change.slot, tz)}.{extra} {preserved}"
    if change.operation == "unchanged" and change.slot is not None:
        return f"{prefix}{verb} event {change.event_id} at {_span(change.slot, tz)}. {preserved}"
    if change.operation == "delete":
        count = len(change.delete_ids)
        noun = "app study block" if count == 1 else "app study blocks"
        return f"{prefix}{verb} {count} {noun} for this exam on this local day. {preserved}"
    return f"{prefix}{verb} the day free of app study blocks for this exam. {preserved}"


def _span(slot: tuple[datetime, datetime], tz: ZoneInfo) -> str:
    from study_planner.schedule import format_span

    return format_span(slot[0], slot[1], tz)


class MemoryCalendar:
    """Fixture calendar. Mutations stay in this process and never call Google."""

    def __init__(self, events: list[TrackedEvent] | None = None):
        self.events = list(events or [])
        self._counter = 1

    def busy_intervals(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
        intervals = []
        for event in self.events:
            if event.start < end and start < event.end:
                intervals.append((event.start, event.end))
        return intervals

    def app_events(self, exam_key: str, local_day: date) -> list[TrackedEvent]:
        marker = local_day.isoformat()
        return [event for event in self.events if event.app_owned and event.exam_key == exam_key and event.local_date == marker]

    def blocking_intervals(
        self,
        exam_key: str,
        local_day: date,
        start: datetime,
        end: datetime,
    ) -> list[tuple[datetime, datetime]]:
        marker = local_day.isoformat()
        intervals = []
        for event in self.events:
            replaceable = event.app_owned and event.exam_key == exam_key and event.local_date == marker
            if replaceable:
                continue
            if event.start < end and start < event.end:
                intervals.append((event.start, event.end))
        return intervals

    def sync(self, desired: DesiredSchedule, *, mutate: bool) -> CalendarChange:
        existing = self.app_events(desired.exam_key, desired.local_date)
        change = diff_events(existing, desired)
        if not mutate or change.operation in {"none", "unchanged"}:
            return change
        if change.operation == "delete":
            remove = set(change.delete_ids)
            self.events = [event for event in self.events if event.event_id not in remove]
            return change
        if change.operation == "create":
            assert desired.slot is not None
            event = TrackedEvent(
                event_id=self._new_id(),
                summary=study_summary(desired.exam_name, desired.action),
                start=desired.slot[0],
                end=desired.slot[1],
                app_owned=True,
                exam_key=desired.exam_key,
                local_date=desired.local_date.isoformat(),
                action=desired.action,
                description=study_description(desired),
            )
            self.events.append(event)
            change.event_id = event.event_id
            return change
        if change.operation == "update":
            assert desired.slot is not None
            remove = set(change.delete_ids)
            self.events = [event for event in self.events if event.event_id not in remove]
            for event in self.events:
                if event.event_id == change.event_id:
                    event.summary = study_summary(desired.exam_name, desired.action)
                    event.start = desired.slot[0]
                    event.end = desired.slot[1]
                    event.action = desired.action
                    event.local_date = desired.local_date.isoformat()
                    event.description = study_description(desired)
                    event.app_owned = True
                    event.exam_key = desired.exam_key
            return change
        return change

    def _new_id(self) -> str:
        existing = {event.event_id for event in self.events}
        while True:
            event_id = f"mem-{self._counter}"
            self._counter += 1
            if event_id not in existing:
                return event_id


def load_memory_calendar(path: Path) -> MemoryCalendar:
    payload = json.loads(path.read_text(encoding="utf-8"))
    events = [parse_event_resource(item) for item in payload.get("events", [])]
    return MemoryCalendar(events)

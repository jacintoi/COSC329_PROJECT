"""Google Calendar free/busy queries and app-owned event updates.

OAuth scopes, checked against the Calendar API docs:
- https://www.googleapis.com/auth/calendar.freebusy for freeBusy.query
- https://www.googleapis.com/auth/calendar.events for events.list, insert, patch, and delete

calendar.events is not in the freeBusy scope list, so both scopes are requested.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

from study_planner.config import APP_ID, GOOGLE_SCOPES, PROP_APP, PROP_DATE, PROP_EXAM
from study_planner.events import (
    CalendarChange,
    DesiredSchedule,
    TrackedEvent,
    diff_events,
    parse_event_resource,
    private_properties,
    study_description,
    study_summary,
)
from study_planner.redact import redact
from study_planner.schedule import merge_intervals, parse_datetime

FREEBUSY_URL = "https://www.googleapis.com/calendar/v3/freeBusy"
API_ROOT = "https://www.googleapis.com/calendar/v3/calendars"


class GoogleCalendarError(RuntimeError):
    """Raised when Google Calendar returns an error."""


class GoogleCalendarClient:
    def __init__(self, access_token: str, session: requests.Session | None = None):
        if not access_token:
            raise GoogleCalendarError("A Google access token is required for live calendar calls.")
        self._token = access_token
        self.session = session or requests.Session()

    def freebusy(
        self,
        calendar_id: str,
        start: datetime,
        end: datetime,
        tz: ZoneInfo,
    ) -> list[tuple[datetime, datetime]]:
        body = {
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "timeZone": str(tz),
            "items": [{"id": calendar_id}],
        }
        payload = self._request("POST", FREEBUSY_URL, json_body=body)
        calendars = (payload or {}).get("calendars") or {}
        entry = calendars.get(calendar_id)
        if entry is None and calendars:
            entry = next(iter(calendars.values()))
        if entry is None:
            raise GoogleCalendarError("Google Calendar freeBusy did not return the requested calendar.")
        errors = entry.get("errors") or []
        if errors:
            reason = errors[0].get("reason", "unknown")
            raise GoogleCalendarError(f"Google Calendar freeBusy failed: {reason}.")
        intervals = []
        for block in entry.get("busy") or []:
            intervals.append((parse_datetime(str(block["start"])), parse_datetime(str(block["end"]))))
        return intervals

    def list_calendars(self) -> list[dict]:
        payload = self._request("GET", "https://www.googleapis.com/calendar/v3/users/me/calendarList") or {}
        calendars = []
        for item in payload.get("items") or []:
            calendar_id = str(item.get("id") or "")
            if calendar_id:
                calendars.append({"id": calendar_id, "summary": str(item.get("summary") or calendar_id)})
        return calendars

    def list_events(self, calendar_id: str, start: datetime, end: datetime, tz: ZoneInfo) -> list[TrackedEvent]:
        params = [
            ("singleEvents", "true"),
            ("orderBy", "startTime"),
            ("timeMin", start.isoformat()),
            ("timeMax", end.isoformat()),
            ("timeZone", str(tz)),
            ("maxResults", "250"),
        ]
        return self._collect_events(calendar_id, params, tz)

    def list_app_events(
        self,
        calendar_id: str,
        exam_key: str,
        local_day,
        tz: ZoneInfo,
    ) -> list[TrackedEvent]:
        day_start = datetime.combine(local_day, datetime.min.time(), tzinfo=tz)
        day_end = day_start + timedelta(days=1)
        params = [
            ("privateExtendedProperty", f"{PROP_APP}={APP_ID}"),
            ("privateExtendedProperty", f"{PROP_EXAM}={exam_key}"),
            ("privateExtendedProperty", f"{PROP_DATE}={local_day.isoformat()}"),
            ("singleEvents", "true"),
            ("orderBy", "startTime"),
            ("timeMin", (day_start - timedelta(minutes=1)).isoformat()),
            ("timeMax", (day_end + timedelta(minutes=1)).isoformat()),
            ("timeZone", str(tz)),
            ("maxResults", "50"),
        ]
        events = []
        for event in self._collect_events(calendar_id, params, tz):
            if event.app_owned and event.exam_key == exam_key and event.local_date == local_day.isoformat():
                events.append(event)
        return events

    def _collect_events(self, calendar_id: str, params: list[tuple[str, str]], tz: ZoneInfo) -> list[TrackedEvent]:
        events: list[TrackedEvent] = []
        page_token = None
        for _ in range(10):
            query = list(params)
            if page_token:
                query.append(("pageToken", page_token))
            payload = self._request(
                "GET",
                f"{API_ROOT}/{quote(calendar_id, safe='')}/events",
                params=query,
            )
            for item in (payload or {}).get("items") or []:
                events.append(parse_event_resource(item, tz))
            page_token = (payload or {}).get("nextPageToken")
            if not page_token:
                return events
        raise GoogleCalendarError("Stopped after 10 pages while listing calendar events.")

    def insert_event(self, calendar_id: str, desired: DesiredSchedule, tz: ZoneInfo) -> TrackedEvent:
        payload = self._request(
            "POST",
            f"{API_ROOT}/{quote(calendar_id, safe='')}/events",
            params={"sendUpdates": "none"},
            json_body=_event_body(desired, tz),
        )
        return parse_event_resource(payload, tz)

    def patch_event(
        self,
        calendar_id: str,
        event_id: str,
        desired: DesiredSchedule,
        tz: ZoneInfo,
    ) -> TrackedEvent:
        payload = self._request(
            "PATCH",
            f"{API_ROOT}/{quote(calendar_id, safe='')}/events/{quote(event_id, safe='')}",
            params={"sendUpdates": "none"},
            json_body=_event_body(desired, tz),
        )
        return parse_event_resource(payload, tz)

    def delete_event(self, calendar_id: str, event_id: str) -> None:
        self._request(
            "DELETE",
            f"{API_ROOT}/{quote(calendar_id, safe='')}/events/{quote(event_id, safe='')}",
            params={"sendUpdates": "none"},
        )

    def _request(self, method: str, url: str, params=None, json_body=None):
        response = self.session.request(
            method,
            url,
            params=params,
            json=json_body,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/json",
            },
            timeout=30,
        )
        if response.status_code >= 400:
            detail = redact(getattr(response, "text", "")[:300])
            path = url.split("?", 1)[0]
            raise GoogleCalendarError(f"Google Calendar returned status {response.status_code} for {method} {path}. {detail}")
        if response.status_code == 204 or not getattr(response, "content", b""):
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise GoogleCalendarError(f"Google Calendar returned a non-JSON body for {method}.") from exc


class GoogleCalendarStore:
    def __init__(
        self,
        client: GoogleCalendarClient,
        calendar_id: str,
        tz: ZoneInfo,
        availability_ids: list[str] | None = None,
    ):
        self.client = client
        self.calendar_id = calendar_id
        self.tz = tz
        selected = []
        for item in [calendar_id, *(availability_ids or [])]:
            if item and item not in selected:
                selected.append(item)
        self.availability_ids = selected

    def busy_intervals(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
        intervals = []
        for calendar_id in self.availability_ids:
            intervals.extend(self.client.freebusy(calendar_id, start, end, self.tz))
        return merge_intervals(intervals)

    def app_events(self, exam_key: str, local_day) -> list[TrackedEvent]:
        return self.client.list_app_events(self.calendar_id, exam_key, local_day, self.tz)

    def blocking_intervals(self, exam_key: str, local_day, start: datetime, end: datetime):
        marker = local_day.isoformat()
        intervals = []
        for calendar_id in self.availability_ids:
            for event in self.client.list_events(calendar_id, start, end, self.tz):
                replaceable = calendar_id == self.calendar_id and event.app_owned and event.exam_key == exam_key and event.local_date == marker
                if not replaceable:
                    intervals.append((event.start, event.end))
        return intervals

    def sync(self, desired: DesiredSchedule, *, mutate: bool) -> CalendarChange:
        existing = self.app_events(desired.exam_key, desired.local_date)
        change = diff_events(existing, desired)
        if not mutate or change.operation in {"none", "unchanged"}:
            return change
        if change.operation == "delete":
            for event_id in change.delete_ids:
                self.client.delete_event(self.calendar_id, event_id)
            return change
        if change.operation == "create":
            created = self.client.insert_event(self.calendar_id, desired, self.tz)
            change.event_id = created.event_id
            change.summary = created.summary
            change.html_link = created.html_link
            return change
        if change.operation == "update":
            assert change.event_id is not None
            updated = self.client.patch_event(self.calendar_id, change.event_id, desired, self.tz)
            change.summary = updated.summary
            change.html_link = updated.html_link
            for event_id in change.delete_ids:
                self.client.delete_event(self.calendar_id, event_id)
            return change
        return change


def _event_body(desired: DesiredSchedule, tz: ZoneInfo) -> dict:
    if desired.slot is None:
        raise GoogleCalendarError("A study event needs a start and end.")
    start, end = desired.slot
    return {
        "summary": study_summary(desired.exam_name, desired.action),
        "description": study_description(desired),
        "start": {"dateTime": start.isoformat(), "timeZone": str(tz)},
        "end": {"dateTime": end.isoformat(), "timeZone": str(tz)},
        "extendedProperties": {"private": private_properties(desired)},
        "transparency": "opaque",
    }


def scopes() -> tuple[str, ...]:
    return GOOGLE_SCOPES

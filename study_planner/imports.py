"""CSV template, row checks, and exam rows from Canvas or a form."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from study_planner.canvas import ExamCandidate

TEMPLATE_COLUMNS = (
    "course",
    "exam_name",
    "exam_date",
    "start_time",
    "timezone",
    "duration_minutes",
    "location",
)


def template_csv() -> str:
    """Header plus two example rows. Slash dates are month/day/year."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(TEMPLATE_COLUMNS)
    writer.writerow(
        [
            "DATA_O 405",
            "Stochastic Modelling and Simulation",
            "2026-12-15",
            "19:00",
            "America/Vancouver",
            "180",
            "UBCO Arts Building room 366",
        ]
    )
    writer.writerow(
        [
            "GISC_O 380",
            "Fundamentals of Geographic Information Science I",
            "2026-12-18",
            "19:00",
            "America/Vancouver",
            "180",
            "UBCO Arts Building room 366",
        ]
    )
    return buffer.getvalue()


@dataclass
class ImportRow:
    course: str = ""
    exam_name: str = ""
    exam_date: str = ""
    start_time: str = ""
    timezone: str = ""
    duration_minutes: str = ""
    location: str = ""
    exam_key: str = ""
    source: str = "csv"
    skip: bool = False
    errors: list[str] = field(default_factory=list)
    exam_start: datetime | None = None

    @property
    def valid(self) -> bool:
        return not self.errors


def parse_csv(text: str) -> list[ImportRow]:
    sample = text.lstrip("\ufeff")
    if not sample.strip():
        return []
    reader = csv.DictReader(io.StringIO(sample))
    if reader.fieldnames is None:
        return [ImportRow(errors=["The CSV needs a header row."])]
    missing = [column for column in ("course", "exam_name", "exam_date", "start_time") if column not in reader.fieldnames]
    if missing:
        return [ImportRow(errors=[f"The CSV is missing columns: {', '.join(missing)}."])]
    rows = []
    for raw in reader:
        if raw is None or not any((value or "").strip() for value in raw.values()):
            continue
        rows.append(
            ImportRow(
                course=(raw.get("course") or "").strip(),
                exam_name=(raw.get("exam_name") or "").strip(),
                exam_date=(raw.get("exam_date") or "").strip(),
                start_time=(raw.get("start_time") or "").strip(),
                timezone=(raw.get("timezone") or "").strip(),
                duration_minutes=(raw.get("duration_minutes") or "").strip(),
                location=(raw.get("location") or "").strip(),
                exam_key=(raw.get("exam_key") or "").strip(),
                source=(raw.get("source") or "csv").strip() or "csv",
            )
        )
    return rows


def row_from_mapping(raw: dict) -> ImportRow:
    return ImportRow(
        course=str(raw.get("course") or "").strip(),
        exam_name=str(raw.get("exam_name") or "").strip(),
        exam_date=str(raw.get("exam_date") or "").strip(),
        start_time=str(raw.get("start_time") or "").strip(),
        timezone=str(raw.get("timezone") or "").strip(),
        duration_minutes=str(raw.get("duration_minutes") or "").strip(),
        location=str(raw.get("location") or "").strip(),
        exam_key=str(raw.get("exam_key") or "").strip(),
        source=str(raw.get("source") or "manual").strip() or "manual",
        skip=bool(raw.get("skip")),
    )


def rows_from_canvas(candidates: list[ExamCandidate], *, default_timezone: str) -> list[ImportRow]:
    rows = []
    for candidate in candidates:
        start = candidate.suggested_start
        if start is None:
            rows.append(
                ImportRow(
                    course=candidate.course_id,
                    exam_name=candidate.name,
                    exam_key=candidate.exam_key,
                    timezone=default_timezone,
                    source="canvas",
                    location=candidate.html_url or "",
                )
            )
            continue
        local = start.astimezone(ZoneInfo(default_timezone))
        rows.append(
            ImportRow(
                course=candidate.course_id,
                exam_name=candidate.name,
                exam_date=local.date().isoformat(),
                start_time=local.strftime("%H:%M"),
                timezone=default_timezone,
                exam_key=candidate.exam_key,
                source="canvas",
                location=candidate.html_url or "",
            )
        )
    return rows


def preview_rows(
    rows: list[ImportRow],
    *,
    existing: list[tuple[str, str, datetime]] | None = None,
    default_timezone: str = "America/Vancouver",
) -> list[ImportRow]:
    """Flag invalid dates, missing times, and possible duplicates. Does not save."""
    saved = list(existing or [])
    seen: list[tuple[int, str, str, datetime | None]] = []
    checked: list[ImportRow] = []
    for index, row in enumerate(rows, start=1):
        item = ImportRow(
            **{
                field_name: getattr(row, field_name)
                for field_name in (
                    "course",
                    "exam_name",
                    "exam_date",
                    "start_time",
                    "timezone",
                    "duration_minutes",
                    "location",
                    "exam_key",
                    "source",
                    "skip",
                )
            }
        )
        item.errors = []
        if not item.timezone:
            item.timezone = default_timezone
        _check_identity(item)
        parsed = _check_when(item)
        item.exam_start = parsed
        _check_duration(item)
        if not item.skip:
            _check_duplicates(item, index, seen, saved)
            if item.course and item.exam_name:
                seen.append((index, _norm(item.course), _norm(item.exam_name), parsed))
        checked.append(item)
    return checked


def _check_identity(item: ImportRow) -> None:
    if not item.course:
        item.errors.append("Missing course.")
    if not item.exam_name:
        item.errors.append("Missing exam name.")


def _check_when(item: ImportRow) -> datetime | None:
    parsed_date = _parse_date(item.exam_date) if item.exam_date else None
    if item.exam_date and parsed_date is None:
        item.errors.append("Invalid date.")
    if not item.exam_date:
        item.errors.append("Invalid date.")
    parsed_time = _parse_time(item.start_time) if item.start_time else None
    if not item.start_time or parsed_time is None:
        item.errors.append("Missing start time." if not item.start_time else "Invalid start time.")
    try:
        zone = ZoneInfo(item.timezone)
    except ZoneInfoNotFoundError:
        item.errors.append("Unknown timezone.")
        return None
    if parsed_date is None or parsed_time is None:
        return None
    return datetime.combine(parsed_date, parsed_time, tzinfo=zone)


def _check_duration(item: ImportRow) -> None:
    if not item.duration_minutes:
        return
    try:
        minutes = int(item.duration_minutes)
    except ValueError:
        item.errors.append("Invalid duration.")
        return
    if minutes <= 0 or minutes > 24 * 60:
        item.errors.append("Invalid duration.")


def _check_duplicates(
    item: ImportRow,
    index: int,
    seen: list[tuple[int, str, str, datetime | None]],
    saved: list[tuple[str, str, datetime]],
) -> None:
    course = _norm(item.course)
    name = _norm(item.exam_name)
    if not course or not name:
        return
    for earlier, earlier_course, earlier_name, earlier_start in seen:
        same_name = course == earlier_course and name == earlier_name
        same_slot = item.exam_start is not None and earlier_start is not None and course == earlier_course and item.exam_start == earlier_start
        if same_name or same_slot:
            item.errors.append(f"Possible duplicate of row {earlier}.")
            return
    for saved_course, saved_name, saved_start in saved:
        if course == _norm(saved_course) and name == _norm(saved_name):
            item.errors.append(f"Possible duplicate of saved exam {saved_course} {saved_name}.")
            return
        if item.exam_start is not None and course == _norm(saved_course) and item.exam_start == saved_start:
            item.errors.append(f"Possible duplicate of saved exam {saved_course} {saved_name}.")
            return


def _parse_date(text: str) -> date | None:
    raw = text.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _parse_time(text: str) -> time | None:
    raw = text.strip()
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M%p"):
        try:
            return datetime.strptime(raw.upper() if "%p" in fmt else raw, fmt).time()
        except ValueError:
            continue
    return None


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().lower()

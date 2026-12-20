"""CSV import checks and library persistence."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from study_planner.imports import parse_csv, preview_rows, row_from_mapping, template_csv
from study_planner.library import Library, exam_from_row
from study_planner.schedule import UserInputError


def test_empty_and_headerless_csv():
    assert parse_csv("") == []
    assert parse_csv("   ") == []
    missing = parse_csv("course,exam_name\nDATA,Midterm\n")
    assert missing[0].errors
    assert "missing columns" in missing[0].errors[0]


def test_slash_dates_and_unknown_timezone():
    rows = preview_rows(
        [
            row_from_mapping(
                {
                    "course": "DATA_O 405",
                    "exam_name": "Final",
                    "exam_date": "12/15/2026",
                    "start_time": "7:00 PM",
                    "timezone": "America/Vancouver",
                    "duration_minutes": "180",
                }
            ),
            row_from_mapping(
                {
                    "course": "DATA_O 405",
                    "exam_name": "Other",
                    "exam_date": "2026-12-16",
                    "start_time": "19:00",
                    "timezone": "Not/AZone",
                }
            ),
            row_from_mapping(
                {
                    "course": "DATA_O 405",
                    "exam_name": "Bad duration",
                    "exam_date": "2026-12-17",
                    "start_time": "19:00",
                    "timezone": "America/Vancouver",
                    "duration_minutes": "0",
                }
            ),
        ]
    )
    assert rows[0].valid
    assert rows[0].exam_start == datetime(2026, 12, 15, 19, 0, tzinfo=ZoneInfo("America/Vancouver"))
    assert any("Unknown timezone" in error for error in rows[1].errors)
    assert any("Invalid duration" in error for error in rows[2].errors)


def test_library_round_trip_and_missing_exam(tmp_path):
    library = Library(tmp_path / "library.json")
    row = preview_rows(parse_csv(template_csv()))[0]
    exam = exam_from_row(row)
    library.add_exam(exam)
    reloaded = Library(tmp_path / "library.json")
    assert reloaded.get(exam.id).exam_name == exam.exam_name
    with pytest.raises(UserInputError, match="not in the library"):
        reloaded.get("missing")
    reloaded.delete(exam.id)
    assert reloaded.sorted_exams() == []


def test_task_validation_rejects_unknown_concept_and_bad_minutes(tmp_path):
    library = Library(tmp_path / "library.json")
    exam = exam_from_row(preview_rows(parse_csv(template_csv()))[0])
    library.add_exam(exam)
    with pytest.raises(UserInputError, match="three concepts"):
        library.add_task(exam.id, {"concept": "Unknown", "task": "Read", "minutes": 20})
    with pytest.raises(UserInputError, match="description"):
        library.add_task(exam.id, {"concept": "Core ideas", "task": "  ", "minutes": 20})
    with pytest.raises(UserInputError, match="1 to 300"):
        library.add_task(exam.id, {"concept": "Core ideas", "task": "Read", "minutes": 0})

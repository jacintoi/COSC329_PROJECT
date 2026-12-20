"""Several exams, materials, and a shared calendar preview."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from study_planner.batch import commit_blocks, preview_batch
from study_planner.events import MemoryCalendar
from study_planner.imports import parse_csv, preview_rows, row_from_mapping, template_csv
from study_planner.library import ConceptState, ExamRecord, Library, exam_from_row, new_id
from study_planner.materials import MaterialRecord, TaskRecord, extract_document, suggest_tasks
from study_planner.server import create_app

TZ = ZoneInfo("America/Vancouver")
NOW = datetime(2026, 12, 11, 9, 0, tzinfo=TZ)
LECTURE = (
    "Practice inverse-CDF sampling\n"
    "Lecture 6\n"
    "pp. 4-7\n\n"
    "Walk through the inverse transform for an exponential random variable and compare the "
    "histogram with the target density. Then repeat the derivation for a second distribution "
    "and write down the step that changes."
)
GIS_NOTES = (
    "Digitize the campus boundary\n"
    "Lab 2, section 3\n\n"
    "Trace the building footprint, check the attribute table, and write one sentence on the "
    "coordinate system used for the layer. Compare that system with the one in the lab handout."
)


class FlakyCalendar(MemoryCalendar):
    def __init__(self, fail_keys: set[str]):
        super().__init__()
        self.fail_keys = set(fail_keys)

    def sync(self, desired, *, mutate: bool):
        if mutate and desired.exam_key in self.fail_keys and desired.action != "rest":
            self.fail_keys.discard(desired.exam_key)
            raise RuntimeError("calendar write failed")
        return super().sync(desired, mutate=mutate)


def _concepts():
    return [
        ConceptState("Markov chains", "hard", "low", "low"),
        ConceptState("Simulation", "hard", "low", "low"),
        ConceptState("Estimation", "hard", "low", "low"),
    ]


def _exam(course: str, name: str, day: int, materials: list[MaterialRecord], tasks: list[TaskRecord]) -> ExamRecord:
    return ExamRecord(
        id=new_id(),
        course=course,
        exam_name=name,
        exam_start=datetime(2026, 12, day, 19, 0, tzinfo=TZ),
        timezone_name="America/Vancouver",
        duration_minutes=180,
        location="UBCO Arts Building room 366",
        exam_key=f"{course}-{name}".lower().replace(" ", "-")[:48],
        concepts=_concepts(),
        stress="low",
        materials=materials,
        tasks=tasks,
    )


def _task(concept: str, title: str, source: str, minutes: int, source_kind: str = "estimate") -> TaskRecord:
    return TaskRecord(id=new_id(), concept=concept, task=title, source=source, minutes=minutes, minutes_source=source_kind)


def test_template_and_import_flags(tmp_path):
    template = template_csv()
    assert template.splitlines()[0] == "course,exam_name,exam_date,start_time,timezone,duration_minutes,location"
    parsed = parse_csv(template)
    assert len(parsed) == 2
    assert preview_rows(parsed)[0].valid

    rows = parse_csv(template)
    rows.append(
        row_from_mapping(
            {
                "course": "DATA_O 405",
                "exam_name": "Broken date",
                "exam_date": "2026-13-40",
                "start_time": "19:00",
                "timezone": "America/Vancouver",
            }
        )
    )
    rows.append(
        row_from_mapping(
            {
                "course": "GISC_O 380",
                "exam_name": "Missing time",
                "exam_date": "2026-12-18",
                "start_time": "",
                "timezone": "America/Vancouver",
            }
        )
    )
    rows.append(
        row_from_mapping(
            {
                "course": "DATA_O 405",
                "exam_name": "Stochastic Modelling and Simulation",
                "exam_date": "2026-12-15",
                "start_time": "19:00",
                "timezone": "America/Vancouver",
            }
        )
    )
    checked = preview_rows(rows)
    assert checked[0].valid and checked[1].valid
    assert any("Invalid date" in error for error in checked[2].errors)
    assert any("Missing start time" in error for error in checked[3].errors)
    assert any("Possible duplicate of row 1" in error for error in checked[4].errors)

    checked[2].skip = True
    checked[3].exam_date = "2026-12-19"
    checked[3].start_time = "19:00"
    checked[3].exam_name = "Make-up quiz"
    checked[4].skip = True
    library = Library(tmp_path / "library.json")
    saved, skipped = library.save_import(checked)
    assert [exam.exam_name for exam in saved] == [
        "Stochastic Modelling and Simulation",
        "Fundamentals of Geographic Information Science I",
        "Make-up quiz",
    ]
    assert len(skipped) == 2
    again, skipped_again = library.save_import(
        preview_rows(parse_csv(template), existing=[(exam.course, exam.exam_name, exam.exam_start) for exam in library.exams])
    )
    assert again == []
    assert any("Possible duplicate of saved exam" in error for row in skipped_again for error in row.errors)


def test_readable_tasks_and_unreadable_files():
    text, readable, reason = extract_document("lecture6.txt", LECTURE.encode())
    assert readable and reason == ""
    material = MaterialRecord(
        id="m1",
        kind="text",
        title="Lecture 6",
        concept_names=["Simulation"],
        text=text,
        readable=True,
    )
    suggestions = suggest_tasks(material, ["Markov chains", "Simulation", "Estimation"])
    assert suggestions
    assert suggestions[0]["task"] == "Practice inverse-CDF sampling"
    assert suggestions[0]["source"] == "Lecture 6, pp. 4–7"
    lab = MaterialRecord(id="lab", kind="note", title="Lab 2", concept_names=["Maps"], text=GIS_NOTES, readable=True)
    lab_tasks = suggest_tasks(lab, ["Coordinates", "Attributes", "Maps"])
    assert lab_tasks[0]["source"] == "Lab 2, section 3"
    assert suggestions[0]["minutes_source"] == "estimate"
    assert suggestions[0]["concept"] == "Simulation"
    assert "Estimate" not in suggestions[0]["task"]

    scanned, scanned_ok, scanned_reason = extract_document("scan.pdf", b"%PDF-1.4\nnot a readable document")
    assert scanned_ok is False
    assert "manually" in scanned_reason
    assert (
        suggest_tasks(
            MaterialRecord(id="m2", kind="pdf", title="scan", concept_names=["Estimation"], text=scanned, readable=False),
            ["Estimation"],
        )
        == []
    )


def test_two_exams_fit_without_overlap_and_retry_does_not_duplicate():
    lecture = MaterialRecord(
        id="lec",
        kind="text",
        title="Lecture 6",
        concept_names=["Simulation"],
        text=LECTURE,
        readable=True,
        filename="lecture6.txt",
    )
    link = MaterialRecord(
        id="link",
        kind="url",
        title="Simulation notes",
        concept_names=["Simulation"],
        url="https://example.edu/simulation",
    )
    private = MaterialRecord(
        id="note",
        kind="note",
        title="Private notes",
        concept_names=["Estimation"],
        text="First line of the note\nSECRET_NOTE_BODY stays in the app and must not be copied to the calendar.",
        readable=True,
    )
    gis = MaterialRecord(
        id="gis",
        kind="text",
        title="Lab 2",
        concept_names=["Markov chains"],
        text=GIS_NOTES,
        readable=True,
        filename="lab2.txt",
    )
    data_tasks = [
        _task("Simulation", "Practice inverse-CDF sampling", "Lecture 6, pp. 4–7", 30),
        _task("Estimation", "Redo the estimator examples", "Lecture 6, pp. 8–9", 45),
        _task("Markov chains", "Sketch the chain from the notes", "Manual entry", 30, "user"),
    ]
    gis_tasks = [
        _task("Markov chains", "Digitize the campus boundary", "Lab 2, section 3", 40),
        _task("Simulation", "Check the attribute table", "Lab 2, section 4", 40),
    ]
    data = _exam("DATA_O 405", "Stochastic Modelling and Simulation", 15, [lecture, link, private], data_tasks)
    gis_exam = _exam("GISC_O 380", "Fundamentals of Geographic Information Science I", 18, [gis], gis_tasks)
    store = MemoryCalendar()
    blocks = preview_batch(
        [gis_exam, data],
        store,
        NOW,
        "America/Vancouver",
        time(9, 0),
        time(15, 0),
    )
    assert [block["course"] for block in blocks] == ["DATA_O 405", "GISC_O 380"]
    assert blocks[0]["action"] == "intensive"
    assert blocks[1]["action"] == "light"
    assert "DATA_O 405" in blocks[1]["deferral"]
    assert "deferred" in blocks[1]["deferral"]
    assert blocks[0]["deferral"] == ""

    for block in blocks:
        agenda_minutes = sum(item["minutes"] for item in block["agenda"])
        assert agenda_minutes == block["packed_minutes"]
        assert block["packed_minutes"] <= block["duration_minutes"]
        assert block["fits"]
        assert block["packed_minutes"] + block["future_minutes"] == block["remaining_minutes"]
    assert blocks[0]["packed_minutes"] == 105
    assert blocks[0]["duration_minutes"] == 300
    assert blocks[1]["packed_minutes"] == 40
    assert blocks[1]["future_minutes"] == 40
    assert "Check the attribute table" not in blocks[1]["agenda_text"]

    first_end = datetime.fromisoformat(blocks[0]["slot_end"])
    second_start = datetime.fromisoformat(blocks[1]["slot_start"])
    assert first_end <= second_start
    assert blocks[0]["slot_start"] != blocks[1]["slot_start"]

    flaky = FlakyCalendar({gis_exam.exam_key})
    exams = {data.id: data, gis_exam.id: gis_exam}
    first_pass = commit_blocks(blocks, exams, flaky, mutate=True)
    assert first_pass[0]["status"] == "scheduled"
    assert first_pass[1]["status"] == "retry"
    assert len([event for event in flaky.events if event.app_owned]) == 1
    first_id = first_pass[0]["event_id"]

    second_pass = commit_blocks(blocks, exams, flaky, mutate=True)
    assert second_pass[0]["status"] == "unchanged"
    assert second_pass[0]["event_id"] == first_id
    assert second_pass[1]["status"] == "scheduled"
    owned = [event for event in flaky.events if event.app_owned]
    assert len(owned) == 2
    assert len({event.event_id for event in owned}) == 2
    data_event = next(event for event in owned if event.exam_key == data.exam_key)
    assert "Stochastic Modelling and Simulation" in data_event.description
    assert "Practice inverse-CDF sampling · Lecture 6, pp. 4–7 · 30 min" in data_event.description
    assert "Simulation notes: https://example.edu/simulation" in data_event.description
    assert "Lecture 6" in data_event.description
    assert "SECRET_NOTE_BODY" not in data_event.description
    assert gis_tasks[1].task in [task.task for task in gis_exam.tasks]
    assert not any(event.start < other.end and other.start < event.end and event.event_id != other.event_id for event in owned for other in owned)


def test_dashboard_import_preview(tmp_path):
    client = TestClient(create_app(Library(tmp_path / "library.json")))
    template = client.get("/api/template.csv")
    assert template.status_code == 200
    assert "exam_name" in template.text
    preview = client.post("/api/imports/preview", json={"csv": template.text + "\nSTAT 230,Bad,not-a-date,,America/Vancouver,,\n"})
    assert preview.status_code == 200
    rows = preview.json()["rows"]
    assert rows[0]["valid"] and rows[1]["valid"]
    assert rows[2]["valid"] is False
    rows[2]["skip"] = True
    saved = client.post("/api/imports/save", json={"rows": rows, "now": "2026-12-11T09:00:00", "timezone": "America/Vancouver"})
    assert saved.status_code == 200
    body = saved.json()
    assert len(body["saved"]) == 2
    assert len(body["skipped"]) == 1
    listed = client.get("/api/exams", params={"now": "2026-12-11T09:00:00", "timezone": "America/Vancouver"})
    exams = listed.json()["exams"]
    assert [exam["course"] for exam in exams] == ["DATA_O 405", "GISC_O 380"]
    assert exams[0]["days_remaining"] == 4
    assert exams[0]["planning_status"] == "not planned"


def test_manual_task_stays_when_file_has_no_text(tmp_path):
    library = Library(tmp_path / "library.json")
    row = preview_rows(
        [
            row_from_mapping(
                {
                    "course": "DATA_O 405",
                    "exam_name": "Stochastic Modelling and Simulation",
                    "exam_date": "12/15/2026",
                    "start_time": "7:00 PM",
                    "timezone": "America/Vancouver",
                    "duration_minutes": "180",
                    "location": "ART 366",
                }
            )
        ]
    )[0]
    assert row.valid
    exam = exam_from_row(row)
    exam.concepts = _concepts()
    library.add_exam(exam)
    library.add_material(
        exam.id,
        MaterialRecord(
            id=new_id(),
            kind="pdf",
            title="Scanned problem set",
            concept_names=["Estimation"],
            readable=False,
            note="This PDF looks scanned or has no accessible text. Enter the relevant pages and study tasks manually.",
        ),
    )
    library.add_task(
        exam.id,
        {
            "concept": "Estimation",
            "task": "Work the scanned problems on pages 2–3",
            "source": "Scanned problem set, pp. 2–3",
            "minutes": 25,
            "minutes_source": "user",
        },
    )
    stored = library.get(exam.id)
    assert stored.tasks[0].task.startswith("Work the scanned")
    assert stored.materials[0].readable is False
    blocks = preview_batch([stored], library.calendar, NOW, "America/Vancouver", time(9, 0), time(22, 0))
    assert blocks[0]["packed_minutes"] == 25
    assert stored.tasks[0].done is False

"""Two-exam demo: a Friday morning class blocks the first intensive block."""

from __future__ import annotations

from datetime import datetime

from study_planner.events import MemoryCalendar, TrackedEvent
from study_planner.hours import normalize_hours
from study_planner.library import ConceptState, ExamRecord, Library, new_id
from study_planner.materials import MaterialRecord, TaskRecord

TZ_NAME = "America/Vancouver"


def demo_hours() -> dict:
    weekdays: dict[str, list[str] | None] = {key: ["09:00", "17:00"] for key in ("mon", "tue", "wed", "thu", "fri")}
    weekdays["sat"] = ["09:00", "15:00"]
    weekdays["sun"] = None
    return normalize_hours({"preset": "custom", "horizon_days": 7, "weekdays": weekdays, "exceptions": {}})


def populate_blocked_morning(library: Library, *, now: datetime | None = None) -> dict:
    """Replace the library with DATA_O 405, GISC_O 380, and a Friday 09:00–14:00 class."""
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(TZ_NAME)
    moment = now or datetime(2026, 12, 11, 9, 0, tzinfo=tz)
    concepts = [
        ConceptState("Core method", "hard", "low", "low"),
        ConceptState("Practice set", "hard", "low", "low"),
        ConceptState("Interpretation", "hard", "low", "low"),
    ]
    data = ExamRecord(
        id=new_id(),
        course="DATA_O 405",
        exam_name="Stochastic Modelling and Simulation",
        exam_start=datetime(2026, 12, 15, 19, 0, tzinfo=tz),
        timezone_name=TZ_NAME,
        duration_minutes=180,
        location="UBCO Arts Building room 366",
        exam_key="data-o-405-stochastic",
        concepts=[ConceptState(item.name, item.difficulty, item.mastery, item.observation) for item in concepts],
        stress="low",
        materials=[
            MaterialRecord(
                id=new_id(),
                kind="url",
                title="Simulation notes",
                concept_names=["Practice set"],
                url="https://example.edu/simulation-notes",
            )
        ],
        tasks=[
            TaskRecord(
                id=new_id(),
                concept="Practice set",
                task="Practice inverse-CDF sampling",
                source="Lecture 6, pp. 4–7",
                minutes=30,
                minutes_source="user",
            ),
            TaskRecord(
                id=new_id(),
                concept="Core method",
                task="Redo the Markov chain example",
                source="Lecture 4, section 2",
                minutes=40,
                minutes_source="estimate",
            ),
        ],
    )
    gis_concepts = [
        ConceptState("Coordinates", "hard", "low", "low"),
        ConceptState("Attributes", "hard", "low", "low"),
        ConceptState("Maps", "hard", "low", "low"),
    ]
    gis = ExamRecord(
        id=new_id(),
        course="GISC_O 380",
        exam_name="Fundamentals of Geographic Information Science I",
        exam_start=datetime(2026, 12, 18, 19, 0, tzinfo=tz),
        timezone_name=TZ_NAME,
        duration_minutes=180,
        location="UBCO Arts Building room 366",
        exam_key="gisc-o-380-gis",
        concepts=gis_concepts,
        stress="low",
        materials=[
            MaterialRecord(
                id=new_id(),
                kind="text",
                title="Lab 2",
                concept_names=["Coordinates"],
                text="Digitize the campus boundary and check the coordinate system against the lab handout.",
                readable=True,
                filename="lab2.txt",
            )
        ],
        tasks=[
            TaskRecord(
                id=new_id(),
                concept="Coordinates",
                task="Digitize the campus boundary",
                source="Lab 2, section 3",
                minutes=40,
                minutes_source="user",
            ),
            TaskRecord(
                id=new_id(),
                concept="Attributes",
                task="Check the attribute table",
                source="Lab 2, section 4",
                minutes=40,
                minutes_source="estimate",
            ),
        ],
    )
    library.exams = [data, gis]
    library.calendar = MemoryCalendar(
        [
            TrackedEvent(
                event_id="morning-class",
                summary="Morning class",
                start=datetime(2026, 12, 11, 9, 0, tzinfo=tz),
                end=datetime(2026, 12, 11, 14, 0, tzinfo=tz),
                app_owned=False,
            )
        ]
    )
    library.preview = []
    library.hours = demo_hours()
    library.preview_context = {}
    library.persist()
    return {
        "now": moment.isoformat(),
        "timezone": TZ_NAME,
        "hours": library.hours,
        "exam_ids": [data.id, gis.id],
    }

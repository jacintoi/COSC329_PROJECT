"""Saved exams, materials, and the local fixture calendar."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from study_planner.events import MemoryCalendar, TrackedEvent, parse_event_resource
from study_planner.hours import default_hours, normalize_hours
from study_planner.imports import ImportRow
from study_planner.inputs import parse_mastery_observation, slug_exam_key
from study_planner.materials import MaterialRecord, TaskRecord, suggest_tasks
from study_planner.paths import ROOT
from study_planner.schedule import UserInputError, days_until_exam, format_span

DEFAULT_CONCEPTS = (
    ("Core ideas", "easy"),
    ("Methods", "easy"),
    ("Practice", "easy"),
)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class ConceptState:
    name: str
    difficulty: str = "easy"
    mastery: str | None = None
    observation: str = "unobserved"


@dataclass
class ExamRecord:
    id: str
    course: str
    exam_name: str
    exam_start: datetime
    timezone_name: str
    duration_minutes: int | None
    location: str
    exam_key: str
    concepts: list[ConceptState] = field(default_factory=list)
    stress: str = "low"
    materials: list[MaterialRecord] = field(default_factory=list)
    tasks: list[TaskRecord] = field(default_factory=list)
    source: str = "manual"

    def unfinished_minutes(self) -> int:
        return sum(task.minutes for task in self.tasks if not task.done)

    def planning_status(self) -> str:
        if any(task.done for task in self.tasks) and all(task.done for task in self.tasks) and self.tasks:
            return "checklist complete"
        if any(not task.done for task in self.tasks):
            return "tasks ready"
        if any(not material.readable for material in self.materials):
            return "needs manual tasks"
        if self.materials:
            return "materials added"
        return "not planned"


class Library:
    def __init__(self, path: Path | None = None):
        self.path = path or (ROOT / "data" / "library.json")
        self.exams: list[ExamRecord] = []
        self.calendar = MemoryCalendar()
        self.preview: list[dict] = []
        self.preview_context: dict = {}
        self.hours = default_hours()
        self.calendar_ids: list[str] = []
        if self.path.exists():
            self._load()

    def save_import(self, rows: list[ImportRow]) -> tuple[list[ExamRecord], list[ImportRow]]:
        from study_planner.imports import preview_rows

        existing = [(exam.course, exam.exam_name, exam.exam_start) for exam in self.exams]
        checked = preview_rows(rows, existing=existing)
        saved: list[ExamRecord] = []
        skipped: list[ImportRow] = []
        for item in checked:
            if item.skip or not item.valid or item.exam_start is None:
                skipped.append(item)
                continue
            exam = exam_from_row(item)
            self.exams.append(exam)
            saved.append(exam)
            existing.append((exam.course, exam.exam_name, exam.exam_start))
        self.persist()
        return saved, skipped

    def add_exam(self, exam: ExamRecord) -> ExamRecord:
        self.exams.append(exam)
        self.persist()
        return exam

    def get(self, exam_id: str) -> ExamRecord:
        for exam in self.exams:
            if exam.id == exam_id:
                return exam
        raise UserInputError("That exam is not in the library.")

    def delete(self, exam_id: str) -> None:
        self.exams = [exam for exam in self.exams if exam.id != exam_id]
        self.persist()

    def update_model(self, exam_id: str, *, concepts: list[dict], stress: str) -> ExamRecord:
        from study_planner.inputs import parse_stress

        exam = self.get(exam_id)
        if len(concepts) != 3:
            raise UserInputError("Each exam has exactly three concepts.")
        parsed = []
        for item in concepts:
            name = str(item.get("name") or "").strip()
            difficulty = str(item.get("difficulty") or "easy").strip().lower()
            if not name:
                raise UserInputError("Each concept needs a name.")
            if difficulty not in {"easy", "hard"}:
                raise UserInputError("Difficulty is easy or hard.")
            mastery, observation = parse_mastery_observation(str(item.get("mastery") or ""))
            parsed.append(ConceptState(name, difficulty, mastery, observation))
        exam.concepts = parsed
        exam.stress = parse_stress(stress)
        self.persist()
        return exam

    def add_material(self, exam_id: str, material: MaterialRecord) -> MaterialRecord:
        exam = self.get(exam_id)
        known = {concept.name for concept in exam.concepts}
        unknown = [name for name in material.concept_names if name not in known]
        if unknown:
            raise UserInputError("Assign each item to one or more of this exam's three concepts.")
        if not material.concept_names:
            raise UserInputError("Assign this item to at least one concept.")
        exam.materials.append(material)
        self.persist()
        return material

    def delete_material(self, exam_id: str, material_id: str) -> None:
        exam = self.get(exam_id)
        exam.materials = [item for item in exam.materials if item.id != material_id]
        self.persist()

    def suggest_for_material(self, exam_id: str, material_id: str) -> list[TaskRecord]:
        exam = self.get(exam_id)
        material = next((item for item in exam.materials if item.id == material_id), None)
        if material is None:
            raise UserInputError("That material is not on this exam.")
        suggestions = suggest_tasks(material, [concept.name for concept in exam.concepts])
        exam.tasks = [task for task in exam.tasks if not (task.material_id == material_id and task.minutes_source == "estimate")]
        created = []
        for item in suggestions:
            task = TaskRecord(id=new_id(), **item)
            exam.tasks.append(task)
            created.append(task)
        self.persist()
        return created

    def add_task(self, exam_id: str, payload: dict) -> TaskRecord:
        exam = self.get(exam_id)
        task = _task_from_payload(payload, exam)
        exam.tasks.append(task)
        self.persist()
        return task

    def replace_tasks(self, exam_id: str, payloads: list[dict]) -> list[TaskRecord]:
        exam = self.get(exam_id)
        exam.tasks = [_task_from_payload(item, exam, fallback_id=str(item.get("id") or "")) for item in payloads]
        self.persist()
        return exam.tasks

    def sorted_exams(self) -> list[ExamRecord]:
        return sorted(self.exams, key=lambda exam: (exam.exam_start, exam.course.lower(), exam.exam_name.lower()))

    def persist(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "exams": [_exam_to_json(exam) for exam in self.exams],
            "events": [_event_to_json(event) for event in self.calendar.events],
            "hours": self.hours,
            "calendar_ids": self.calendar_ids,
        }
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def _load(self) -> None:
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.exams = [_exam_from_json(item) for item in payload.get("exams", [])]
        self.calendar = MemoryCalendar([parse_event_resource(item) for item in payload.get("events", [])])
        self.hours = normalize_hours(payload.get("hours")) if payload.get("hours") else default_hours()
        self.calendar_ids = [str(item) for item in payload.get("calendar_ids") or []]


def exam_from_row(row: ImportRow) -> ExamRecord:
    assert row.exam_start is not None
    key = row.exam_key or slug_exam_key(f"{row.course} {row.exam_name}")
    duration = int(row.duration_minutes) if row.duration_minutes else None
    return ExamRecord(
        id=new_id(),
        course=row.course,
        exam_name=row.exam_name,
        exam_start=row.exam_start,
        timezone_name=row.timezone,
        duration_minutes=duration,
        location=row.location,
        exam_key=key,
        concepts=[ConceptState(name, difficulty) for name, difficulty in DEFAULT_CONCEPTS],
        source=row.source or "csv",
    )


def describe_exam(exam: ExamRecord, now: datetime) -> dict:
    zone = ZoneInfo(exam.timezone_name)
    try:
        remaining_days = days_until_exam(now, exam.exam_start, zone)
        day_label = str(remaining_days)
    except UserInputError:
        remaining_days = None
        day_label = "past"
    return {
        "id": exam.id,
        "course": exam.course,
        "exam_name": exam.exam_name,
        "exam_start": exam.exam_start.isoformat(),
        "local_exam_time": format_span(exam.exam_start, exam.exam_start, zone).split("–")[0],
        "timezone": exam.timezone_name,
        "duration_minutes": exam.duration_minutes,
        "location": exam.location,
        "exam_key": exam.exam_key,
        "source": exam.source,
        "stress": exam.stress,
        "days_remaining": remaining_days,
        "days_label": day_label,
        "planning_status": exam.planning_status(),
        "remaining_minutes": exam.unfinished_minutes(),
        "concepts": [
            {
                "name": concept.name,
                "difficulty": concept.difficulty,
                "mastery": concept.mastery or "",
                "observation": concept.observation,
            }
            for concept in exam.concepts
        ],
        "materials": [
            {
                "id": material.id,
                "kind": material.kind,
                "title": material.title,
                "concept_names": material.concept_names,
                "url": material.url,
                "readable": material.readable,
                "page_hint": material.page_hint,
                "filename": material.filename,
                "note": material.note,
                "text": material.text if material.kind == "note" else "",
            }
            for material in exam.materials
        ],
        "tasks": [
            {
                "id": task.id,
                "concept": task.concept,
                "task": task.task,
                "source": task.source,
                "minutes": task.minutes,
                "minutes_source": task.minutes_source,
                "material_id": task.material_id,
                "done": task.done,
                "line": task.line(),
            }
            for task in exam.tasks
        ],
    }


def _task_from_payload(payload: dict, exam: ExamRecord, fallback_id: str = "") -> TaskRecord:
    concept = str(payload.get("concept") or "").strip()
    names = {item.name for item in exam.concepts}
    if concept not in names:
        raise UserInputError("Each task belongs to one of this exam's three concepts.")
    task_text = str(payload.get("task") or "").strip()
    if not task_text:
        raise UserInputError("Each task needs a description.")
    try:
        minutes = int(payload.get("minutes") or 0)
    except (TypeError, ValueError) as exc:
        raise UserInputError("Each task needs a duration in minutes.") from exc
    if minutes <= 0 or minutes > 300:
        raise UserInputError("A task estimate must be from 1 to 300 minutes.")
    source_kind = str(payload.get("minutes_source") or "user")
    if source_kind not in {"estimate", "user"}:
        source_kind = "user"
    return TaskRecord(
        id=fallback_id or str(payload.get("id") or "") or new_id(),
        concept=concept,
        task=task_text,
        source=str(payload.get("source") or "Manual entry").strip() or "Manual entry",
        minutes=minutes,
        minutes_source=source_kind,
        material_id=str(payload.get("material_id") or ""),
        done=bool(payload.get("done")),
    )


def _exam_to_json(exam: ExamRecord) -> dict:
    return {
        "id": exam.id,
        "course": exam.course,
        "exam_name": exam.exam_name,
        "exam_start": exam.exam_start.isoformat(),
        "timezone_name": exam.timezone_name,
        "duration_minutes": exam.duration_minutes,
        "location": exam.location,
        "exam_key": exam.exam_key,
        "stress": exam.stress,
        "source": exam.source,
        "concepts": [
            {
                "name": concept.name,
                "difficulty": concept.difficulty,
                "mastery": concept.mastery,
                "observation": concept.observation,
            }
            for concept in exam.concepts
        ],
        "materials": [
            {
                "id": material.id,
                "kind": material.kind,
                "title": material.title,
                "concept_names": material.concept_names,
                "url": material.url,
                "text": material.text,
                "filename": material.filename,
                "readable": material.readable,
                "page_hint": material.page_hint,
                "note": material.note,
            }
            for material in exam.materials
        ],
        "tasks": [
            {
                "id": task.id,
                "concept": task.concept,
                "task": task.task,
                "source": task.source,
                "minutes": task.minutes,
                "minutes_source": task.minutes_source,
                "material_id": task.material_id,
                "done": task.done,
            }
            for task in exam.tasks
        ],
    }


def _exam_from_json(raw: dict) -> ExamRecord:
    return ExamRecord(
        id=raw["id"],
        course=raw["course"],
        exam_name=raw["exam_name"],
        exam_start=datetime.fromisoformat(raw["exam_start"]),
        timezone_name=raw["timezone_name"],
        duration_minutes=raw.get("duration_minutes"),
        location=raw.get("location") or "",
        exam_key=raw["exam_key"],
        stress=raw.get("stress") or "low",
        source=raw.get("source") or "manual",
        concepts=[
            ConceptState(
                name=item["name"],
                difficulty=item.get("difficulty") or "easy",
                mastery=item.get("mastery"),
                observation=item.get("observation") or "unobserved",
            )
            for item in raw.get("concepts", [])
        ],
        materials=[
            MaterialRecord(
                id=item["id"],
                kind=item.get("kind") or "text",
                title=item.get("title") or "",
                concept_names=list(item.get("concept_names") or []),
                url=item.get("url") or "",
                text=item.get("text") or "",
                filename=item.get("filename") or "",
                readable=bool(item.get("readable")),
                page_hint=item.get("page_hint") or "",
                note=item.get("note") or "",
            )
            for item in raw.get("materials", [])
        ],
        tasks=[
            TaskRecord(
                id=item["id"],
                concept=item["concept"],
                task=item["task"],
                source=item.get("source") or "",
                minutes=int(item["minutes"]),
                minutes_source=item.get("minutes_source") or "user",
                material_id=item.get("material_id") or "",
                done=bool(item.get("done")),
            )
            for item in raw.get("tasks", [])
        ],
    )


def _event_to_json(event: TrackedEvent) -> dict:
    payload = {
        "id": event.event_id,
        "summary": event.summary,
        "description": event.description,
        "start": {"dateTime": event.start.isoformat()},
        "end": {"dateTime": event.end.isoformat()},
    }
    if event.app_owned:
        from study_planner.config import APP_ID, PROP_ACTION, PROP_APP, PROP_DATE, PROP_EXAM

        payload["extendedProperties"] = {
            "private": {
                PROP_APP: APP_ID,
                PROP_EXAM: event.exam_key or "",
                PROP_DATE: event.local_date or "",
                PROP_ACTION: event.action or "",
            }
        }
    return payload

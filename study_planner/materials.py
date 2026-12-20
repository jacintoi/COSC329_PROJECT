"""Read study files and turn accessible text into estimated checklist tasks."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

MIN_READABLE_CHARS = 40


@dataclass
class MaterialRecord:
    id: str
    kind: str
    title: str
    concept_names: list[str] = field(default_factory=list)
    url: str = ""
    text: str = ""
    filename: str = ""
    readable: bool = False
    page_hint: str = ""
    note: str = ""


@dataclass
class TaskRecord:
    id: str
    concept: str
    task: str
    source: str
    minutes: int
    minutes_source: str
    material_id: str = ""
    done: bool = False

    def line(self) -> str:
        return f"{self.task} · {self.source} · {self.minutes} min"


def extract_document(filename: str, data: bytes) -> tuple[str, bool, str]:
    """Return extracted text, whether it is usable, and a short reason when it is not."""
    name = filename.lower()
    if name.endswith((".txt", ".md", ".text")):
        text = data.decode("utf-8", errors="replace").strip()
        if len(text) < MIN_READABLE_CHARS:
            return text, False, "This file does not have enough readable text. Enter the pages and study tasks manually."
        return text, True, ""
    if name.endswith(".pdf"):
        text = _pdf_text(data).strip()
        if len(text) < MIN_READABLE_CHARS:
            return text, False, ("This PDF looks scanned or has no accessible text. Enter the relevant pages and study tasks manually.")
        return text, True, ""
    return "", False, "This file cannot be read as text. Enter the study tasks manually."


def _pdf_text(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        return ""
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception:
        return ""
    parts: list[str] = []
    for page in reader.pages:
        try:
            parts.append(page.extract_text() or "")
        except Exception:
            parts.append("")
    return "\n".join(parts)


def suggest_tasks(material: MaterialRecord, concept_names: list[str]) -> list[dict]:
    """Build estimated tasks only from text the app could read."""
    if not material.readable or len(material.text.strip()) < MIN_READABLE_CHARS:
        return []
    assigned = [name for name in material.concept_names if name in concept_names]
    if not assigned:
        assigned = list(concept_names[:1])
    if not assigned:
        return []
    sections = _sections(material.text)
    tasks = []
    for index, section in enumerate(sections[:6]):
        concept = assigned[index % len(assigned)]
        tasks.append(
            {
                "concept": concept,
                "task": _task_title(section),
                "source": _source_label(material),
                "minutes": _estimate_minutes(section),
                "minutes_source": "estimate",
                "material_id": material.id,
            }
        )
    return tasks


def public_resource_lines(materials: list[MaterialRecord]) -> str:
    """Titles and links only. Note bodies and file text stay out of the calendar."""
    lines = []
    for material in materials:
        if material.kind == "note":
            continue
        if material.url:
            lines.append(f"{material.title}: {material.url}")
        elif material.title:
            lines.append(material.title)
    return "\n".join(lines)


def agenda_text(tasks: list[TaskRecord]) -> str:
    return "\n".join(task.line() for task in tasks)


def _sections(text: str) -> list[str]:
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    if len(blocks) >= 2:
        return blocks
    words = text.split()
    if len(words) <= 80:
        return [text.strip()]
    chunks = []
    for start in range(0, len(words), 80):
        chunks.append(" ".join(words[start : start + 80]))
    return chunks


def _task_title(section: str) -> str:
    lines = [line.strip(" -•\t") for line in section.splitlines() if line.strip()]
    for line in lines:
        if re.fullmatch(r"Lecture\s+\d+.*", line, re.I):
            continue
        if re.fullmatch(r"pp?\.\s*\d+.*", line, re.I):
            continue
        cleaned = line.rstrip(".")
        if len(cleaned) > 80:
            clipped = cleaned[:80]
            if " " in clipped:
                clipped = clipped.rsplit(" ", 1)[0]
            cleaned = clipped.rstrip(".")
        if cleaned:
            return cleaned
    return "Review this section"


def _source_label(material: MaterialRecord) -> str:
    lecture = re.search(r"Lecture\s+\d+", material.text, re.I)
    pages = re.search(r"pp?\.\s*\d+\s*[–-]\s*\d+", material.text, re.I)
    section = re.search(r"(?:Lab|Chapter)\s+\d+(?:,\s*section\s+\d+)?", material.text, re.I)
    parts: list[str] = []
    if lecture:
        parts.append(lecture.group(0))
    elif section:
        parts.append(section.group(0))
    if material.page_hint:
        parts.append(material.page_hint)
    elif pages:
        parts.append(pages.group(0).replace("-", "–"))
    if not parts:
        parts.append(material.title or "Notes")
    return ", ".join(parts)


def _estimate_minutes(section: str) -> int:
    words = len(section.split())
    minutes = int(round(max(words, 40) / 40) * 5)
    return max(15, min(45, minutes))

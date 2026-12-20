"""Read upcoming exam candidates from the Canvas assignments and quizzes APIs."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

from study_planner.inputs import canvas_exam_key
from study_planner.redact import redact
from study_planner.schedule import UserInputError, parse_datetime

EXAM_NAME = re.compile(r"\b(exam|midterm|final|quiz|test)\b", re.IGNORECASE)


class CanvasError(RuntimeError):
    """Raised when Canvas returns an error or an unexpected payload."""


@dataclass(frozen=True)
class ExamCandidate:
    course_id: str
    name: str
    assignment_id: str | None
    quiz_id: str | None
    due_at: datetime | None
    unlock_at: datetime | None
    lock_at: datetime | None
    html_url: str | None
    exam_key: str

    @property
    def suggested_start(self) -> datetime | None:
        """unlock_at is the only Canvas field treated as a possible start."""
        return self.unlock_at


class CanvasClient:
    """Bearer-token client. The token is sent in the Authorization header only."""

    def __init__(self, base_url: str, token: str, session: requests.Session | None = None):
        self.base_url = _normalize_base_url(base_url)
        self._token = token
        self.session = session or requests.Session()

    def get_self(self) -> dict:
        return self._get("/users/self")

    def list_courses(self) -> list[dict]:
        return self._get_pages("/courses", {"enrollment_state": "active", "per_page": 50})

    def list_upcoming_assignments(self, course_id: str) -> list[dict]:
        # bucket=upcoming is the documented filter for assignments that are not yet due.
        return self._get_pages(
            f"/courses/{course_id}/assignments",
            {"bucket": "upcoming", "order_by": "due_at", "per_page": 50},
        )

    def list_quizzes(self, course_id: str) -> list[dict]:
        return self._get_pages(f"/courses/{course_id}/quizzes", {"per_page": 50})

    def list_files(self, course_id: str) -> list[dict]:
        return self._get_pages(f"/courses/{course_id}/files", {"per_page": 50})

    def _get(self, path: str, params: dict | None = None):
        url = f"{self.base_url}/api/v1{path}"
        response = self.session.request(
            "GET",
            url,
            params=params,
            headers=self._headers(),
            timeout=30,
        )
        if response.status_code >= 400:
            detail = redact(getattr(response, "text", "")[:300])
            raise CanvasError(f"Canvas returned status {response.status_code} for {path}. {detail}")
        try:
            return response.json()
        except ValueError as exc:
            raise CanvasError(f"Canvas returned a non-JSON body for {path}.") from exc

    def _get_pages(self, path: str, params: dict) -> list[dict]:
        items: list[dict] = []
        url = f"{self.base_url}/api/v1{path}"
        next_params: dict | None = dict(params)
        for _ in range(20):
            response = self.session.request(
                "GET",
                url,
                params=next_params,
                headers=self._headers(),
                timeout=30,
            )
            if response.status_code >= 400:
                detail = redact(getattr(response, "text", "")[:300])
                raise CanvasError(f"Canvas returned status {response.status_code} for {path}. {detail}")
            try:
                page = response.json()
            except ValueError as exc:
                raise CanvasError(f"Canvas returned a non-JSON body for {path}.") from exc
            if not isinstance(page, list):
                raise CanvasError(f"Canvas list {path} was not a JSON array.")
            items.extend(page)
            nxt = _next_link(response.headers.get("Link", ""))
            if not nxt:
                return items
            url = nxt
            next_params = None
        raise CanvasError(f"Stopped after 20 pages while reading {path}.")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }


def exam_candidates(
    assignments: list[dict],
    quizzes: list[dict],
    *,
    course_id: str,
    now: datetime,
    include_all_upcoming: bool = False,
) -> list[ExamCandidate]:
    """Merge upcoming assignments and quizzes into confirmable exam candidates.

    due_at is kept as a deadline. suggested_start is unlock_at only.
    """
    by_key: dict[tuple[str, str], ExamCandidate] = {}
    for quiz in quizzes:
        if quiz.get("published") is False:
            continue
        quiz_type = str(quiz.get("quiz_type") or "")
        title = str(quiz.get("title") or "Quiz")
        if quiz_type in {"survey", "graded_survey"} and not _looks_like_exam(title):
            continue
        due_at = _optional_time(quiz.get("due_at"))
        unlock_at = _optional_time(quiz.get("unlock_at"))
        if not _still_relevant(due_at, unlock_at, now):
            continue
        if not include_all_upcoming and not _looks_like_exam(title) and quiz_type != "assignment":
            continue
        assignment_id = _optional_id(quiz.get("assignment_id"))
        quiz_id = _optional_id(quiz.get("id"))
        candidate = ExamCandidate(
            course_id=str(course_id),
            name=title,
            assignment_id=assignment_id,
            quiz_id=quiz_id,
            due_at=due_at,
            unlock_at=unlock_at,
            lock_at=_optional_time(quiz.get("lock_at")),
            html_url=quiz.get("html_url"),
            exam_key=canvas_exam_key(course_id, assignment_id, quiz_id),
        )
        by_key[_dedup_key(candidate)] = candidate

    for assignment in assignments:
        if assignment.get("published") is False:
            continue
        name = str(assignment.get("name") or "Assignment")
        submission_types = [str(item) for item in assignment.get("submission_types") or []]
        quiz_id = _optional_id(assignment.get("quiz_id"))
        looks_like_exam = _looks_like_exam(name) or "online_quiz" in submission_types or quiz_id is not None
        if not include_all_upcoming and not looks_like_exam:
            continue
        due_at = _optional_time(assignment.get("due_at"))
        unlock_at = _optional_time(assignment.get("unlock_at"))
        if due_at is not None and due_at < now and (unlock_at is None or unlock_at < now):
            continue
        assignment_id = _optional_id(assignment.get("id"))
        candidate = ExamCandidate(
            course_id=str(assignment.get("course_id") or course_id),
            name=name,
            assignment_id=assignment_id,
            quiz_id=quiz_id,
            due_at=due_at,
            unlock_at=unlock_at,
            lock_at=_optional_time(assignment.get("lock_at")),
            html_url=assignment.get("html_url"),
            exam_key=canvas_exam_key(str(assignment.get("course_id") or course_id), assignment_id, quiz_id),
        )
        key = _dedup_key(candidate)
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = candidate
        else:
            by_key[key] = _merge_candidates(existing, candidate)

    def sort_key(candidate: ExamCandidate):
        stamp = candidate.due_at or candidate.unlock_at or now
        return (stamp, candidate.name)

    return sorted(by_key.values(), key=sort_key)


def format_candidate(index: int, candidate: ExamCandidate) -> str:
    due = _fmt(candidate.due_at)
    unlock = _fmt(candidate.unlock_at)
    lock = _fmt(candidate.lock_at)
    suggested = _fmt(candidate.suggested_start) if candidate.suggested_start else "none; enter the start time"
    return (
        f"{index}. {candidate.name} [{candidate.exam_key}]\n"
        f"   due_at (deadline): {due}\n"
        f"   unlock_at: {unlock}\n"
        f"   lock_at: {lock}\n"
        f"   suggested start: {suggested}"
    )


def load_canvas_fixture(path: Path, *, now: datetime, include_all_upcoming: bool = False) -> list[ExamCandidate]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    found: list[ExamCandidate] = []
    courses = payload.get("courses") or [{"id": payload.get("course_id") or "0"}]
    for course in courses:
        course_id = str(course["id"])
        assignments = [item for item in payload.get("assignments", []) if str(item.get("course_id", course_id)) == course_id]
        quizzes = payload.get("quizzes", [])
        found.extend(
            exam_candidates(
                assignments,
                quizzes,
                course_id=course_id,
                now=now,
                include_all_upcoming=include_all_upcoming,
            )
        )
    return found


def _merge_candidates(left: ExamCandidate, right: ExamCandidate) -> ExamCandidate:
    return ExamCandidate(
        course_id=left.course_id or right.course_id,
        name=left.name or right.name,
        assignment_id=left.assignment_id or right.assignment_id,
        quiz_id=left.quiz_id or right.quiz_id,
        due_at=left.due_at or right.due_at,
        unlock_at=left.unlock_at or right.unlock_at,
        lock_at=left.lock_at or right.lock_at,
        html_url=left.html_url or right.html_url,
        exam_key=canvas_exam_key(
            left.course_id or right.course_id,
            left.assignment_id or right.assignment_id,
            left.quiz_id or right.quiz_id,
        ),
    )


def _dedup_key(candidate: ExamCandidate) -> tuple[str, str]:
    if candidate.quiz_id:
        return (candidate.course_id, f"quiz:{candidate.quiz_id}")
    if candidate.assignment_id:
        return (candidate.course_id, f"assignment:{candidate.assignment_id}")
    return (candidate.course_id, f"name:{candidate.name}")


def _looks_like_exam(name: str) -> bool:
    return EXAM_NAME.search(name) is not None


def _still_relevant(due_at: datetime | None, unlock_at: datetime | None, now: datetime) -> bool:
    if due_at is None and unlock_at is None:
        return True
    if due_at is not None and due_at >= now:
        return True
    if unlock_at is not None and unlock_at >= now:
        return True
    return False


def _optional_time(value) -> datetime | None:
    if value in (None, ""):
        return None
    return parse_datetime(str(value))


def _optional_id(value) -> str | None:
    if value in (None, ""):
        return None
    return str(value)


def _fmt(value: datetime | None) -> str:
    if value is None:
        return "not set"
    return value.isoformat()


def _normalize_base_url(base_url: str) -> str:
    raw = base_url.strip().rstrip("/")
    if not raw:
        raise UserInputError("CANVAS_BASE_URL is empty.")
    if raw.endswith("/api/v1"):
        raw = raw[: -len("/api/v1")]
    parsed = urlparse(raw)
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise UserInputError("CANVAS_BASE_URL must be an http or https Canvas host.")
    return raw


def _next_link(header: str) -> str | None:
    for part in header.split(","):
        section = part.strip()
        if 'rel="next"' in section:
            start = section.find("<")
            end = section.find(">")
            if start != -1 and end != -1:
                return section[start + 1 : end]
    return None

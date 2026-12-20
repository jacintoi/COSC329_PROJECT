"""Local API for the study dashboard. Files and notes stay in the library."""

from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response

from study_planner.batch import commit_blocks, preview_batch, retarget_block
from study_planner.canvas import CanvasClient, CanvasError, load_canvas_fixture
from study_planner.gcal import GoogleCalendarClient, GoogleCalendarError, GoogleCalendarStore
from study_planner.google_auth import begin_web_flow, finish_web_flow, load_access_token, oauth_public_status
from study_planner.hours import normalize_hours
from study_planner.imports import parse_csv, preview_rows, row_from_mapping, rows_from_canvas, template_csv
from study_planner.library import Library, describe_exam, new_id
from study_planner.materials import MaterialRecord, extract_document
from study_planner.paths import FIXTURES
from study_planner.redact import redact
from study_planner.schedule import UserInputError, parse_datetime, parse_study_hours

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

SAMPLE_CANVAS_FILES = [
    {
        "id": "lecture-6",
        "course_id": "101",
        "title": "Lecture 6",
        "url": "https://canvas.example.edu/courses/101/files/6",
        "text": (
            "Practice inverse-CDF sampling\n"
            "Lecture 6\n"
            "pp. 4-7\n\n"
            "Walk through the inverse transform for an exponential random variable and compare the "
            "histogram with the target density. Then repeat the derivation for a second distribution "
            "and write down the step that changes."
        ),
    },
    {
        "id": "scan-1",
        "course_id": "101",
        "title": "Scanned problem set",
        "url": "https://canvas.example.edu/courses/101/files/9",
        "text": "",
    },
]


def create_app(library: Library | None = None) -> FastAPI:
    app = FastAPI(title="Study planner")
    app.state.library = library or Library()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(UserInputError)
    async def _user_error(_request, exc: UserInputError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(GoogleCalendarError)
    async def _google_error(_request, exc: GoogleCalendarError):
        return JSONResponse(status_code=502, content={"detail": redact(str(exc))})

    @app.exception_handler(CanvasError)
    async def _canvas_error(_request, exc: CanvasError):
        return JSONResponse(status_code=502, content={"detail": redact(str(exc))})

    @app.exception_handler(ZoneInfoNotFoundError)
    async def _timezone_error(_request, _exc: ZoneInfoNotFoundError):
        return JSONResponse(status_code=400, content={"detail": "Unknown timezone."})

    @app.exception_handler(ValueError)
    async def _value_error(_request, exc: ValueError):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.get("/api/auth/google/status")
    def google_auth_status():
        return oauth_public_status()

    @app.get("/api/auth/google")
    def google_auth_start():
        try:
            url = begin_web_flow()
        except GoogleCalendarError as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
        return RedirectResponse(url, status_code=302)

    @app.get("/api/auth/google/callback")
    def google_auth_callback(code: str = "", state: str = ""):
        if not code or not state:
            return RedirectResponse("/?google=denied", status_code=302)
        try:
            finish_web_flow(state, code)
        except Exception:
            return RedirectResponse("/?google=error", status_code=302)
        return RedirectResponse("/?google=connected", status_code=302)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/template.csv")
    def template():
        return Response(
            content=template_csv(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=exam_import_template.csv"},
        )

    @app.post("/api/imports/preview")
    def preview_import(body: dict):
        rows = _rows_from_body(body)
        checked = preview_rows(rows, existing=_existing(app), default_timezone=body.get("timezone") or "America/Vancouver")
        return {"rows": [_row_json(row) for row in checked]}

    @app.post("/api/imports/save")
    def save_import(body: dict):
        rows = _rows_from_body(body)
        saved, skipped = app.state.library.save_import(rows)
        now = _now(body)
        return {
            "saved": [describe_exam(exam, now) for exam in saved],
            "skipped": [_row_json(row) for row in skipped],
        }

    @app.get("/api/exams")
    def list_exams(now: str = "", timezone: str = "America/Vancouver"):
        moment = _now({"now": now, "timezone": timezone})
        return {"exams": [describe_exam(exam, moment) for exam in app.state.library.sorted_exams()]}

    @app.patch("/api/exams/{exam_id}")
    def update_exam(exam_id: str, body: dict):
        exam = app.state.library.update_model(exam_id, concepts=body.get("concepts") or [], stress=str(body.get("stress") or "low"))
        return describe_exam(exam, _now(body))

    @app.delete("/api/exams/{exam_id}")
    def delete_exam(exam_id: str):
        app.state.library.delete(exam_id)
        return {"ok": True}

    @app.post("/api/exams/{exam_id}/materials/file")
    async def upload_files(
        exam_id: str,
        concepts: str = Form(...),
        page_hint: str = Form(""),
        files: list[UploadFile] = File(...),
    ):
        _require_exam(app.state.library, exam_id)
        names = _concept_list(concepts)
        created = []
        for upload in files:
            data = await upload.read()
            if len(data) > MAX_UPLOAD_BYTES:
                raise UserInputError("Each upload must be 8 MB or smaller.")
            filename = upload.filename or "upload.txt"
            text, readable, reason = extract_document(filename, data)
            material = MaterialRecord(
                id=new_id(),
                kind="pdf" if filename.lower().endswith(".pdf") else "text",
                title=Path(filename).stem,
                concept_names=names,
                text=text,
                filename=filename,
                readable=readable,
                page_hint=page_hint,
                note=reason,
            )
            _store_upload(app.state.library, exam_id, material.id, filename, data)
            created.append(app.state.library.add_material(exam_id, material))
        exam = app.state.library.get(exam_id)
        return describe_exam(exam, datetime.now(ZoneInfo(exam.timezone_name)))

    @app.post("/api/exams/{exam_id}/materials")
    def add_material(exam_id: str, body: dict):
        kind = str(body.get("kind") or "note")
        if kind not in {"note", "url", "canvas", "text"}:
            raise UserInputError("Material type must be a note, a URL, Canvas, or text.")
        text = str(body.get("text") or "")
        readable = kind != "url" and len(text.strip()) >= 40
        reason = ""
        if kind != "url" and not readable:
            reason = "There is no accessible text yet. Enter the pages and study tasks manually."
        if kind == "url" and not str(body.get("url") or "").strip():
            raise UserInputError("A URL material needs a link.")
        material = MaterialRecord(
            id=new_id(),
            kind=kind,
            title=str(body.get("title") or "Untitled").strip() or "Untitled",
            concept_names=_concept_list_value(body.get("concept_names") or []),
            url=str(body.get("url") or "").strip(),
            text=text,
            readable=readable,
            page_hint=str(body.get("page_hint") or "").strip(),
            note=reason,
        )
        app.state.library.add_material(exam_id, material)
        exam = app.state.library.get(exam_id)
        return describe_exam(exam, _now(body))

    @app.delete("/api/exams/{exam_id}/materials/{material_id}")
    def delete_material(exam_id: str, material_id: str):
        app.state.library.delete_material(exam_id, material_id)
        return {"ok": True}

    @app.post("/api/exams/{exam_id}/materials/{material_id}/suggest")
    def suggest(exam_id: str, material_id: str):
        app.state.library.suggest_for_material(exam_id, material_id)
        exam = app.state.library.get(exam_id)
        return describe_exam(exam, datetime.now(ZoneInfo(exam.timezone_name)))

    @app.put("/api/exams/{exam_id}/tasks")
    def replace_tasks(exam_id: str, body: dict):
        app.state.library.replace_tasks(exam_id, body.get("tasks") or [])
        exam = app.state.library.get(exam_id)
        return describe_exam(exam, _now(body))

    @app.post("/api/exams/{exam_id}/tasks")
    def add_task(exam_id: str, body: dict):
        app.state.library.add_task(exam_id, body)
        exam = app.state.library.get(exam_id)
        return describe_exam(exam, _now(body))

    @app.get("/api/canvas/candidates")
    def canvas_candidates(now: str = "", timezone: str = "America/Vancouver"):
        moment = _now({"now": now, "timezone": timezone})
        live = _live_candidates(moment)
        if live is not None:
            rows = rows_from_canvas(live, default_timezone=timezone)
            return {"source": "canvas", "rows": [_row_json(row) for row in preview_rows(rows, existing=_existing(app))]}
        fixture = load_canvas_fixture(FIXTURES / "canvas_candidates.json", now=moment)
        rows = rows_from_canvas(fixture, default_timezone=timezone)
        return {
            "source": "fixture",
            "rows": [_row_json(row) for row in preview_rows(rows, existing=_existing(app), default_timezone=timezone)],
        }

    @app.get("/api/canvas/files")
    def canvas_files():
        live = _live_files()
        if live is not None:
            return {"source": "canvas", "files": live}
        return {"source": "fixture", "files": SAMPLE_CANVAS_FILES}

    @app.post("/api/plan/preview")
    def plan_preview(body: dict):
        library = app.state.library
        selected = [library.get(exam_id) for exam_id in body.get("exam_ids") or []]
        if not selected:
            raise UserInputError("Select at least one exam.")
        now = _now(body)
        timezone_name = str(body.get("timezone") or "America/Vancouver")
        study_start, study_end = parse_study_hours(str(body.get("study_hours") or "09:00-22:00"))
        hours = _hours_from_body(body, library)
        model_name = str(body.get("model") or "balanced")
        reward, penalty = _weights(body)
        store, mode = open_store(library, ZoneInfo(timezone_name))
        blocks = preview_batch(
            selected,
            store,
            now,
            timezone_name,
            study_start,
            study_end,
            hours=hours,
            model_name=model_name,
            success_reward=reward,
            stress_penalty=penalty,
        )
        library.preview = blocks
        library.preview_context = {
            "now": now.isoformat(),
            "timezone": timezone_name,
            "hours": hours,
            "model": model_name,
            "success_reward": reward,
            "stress_penalty": penalty,
        }
        return {"calendar_mode": mode, "blocks": blocks, "model": model_name}

    @app.post("/api/plan/compare")
    def plan_compare(body: dict):
        from study_planner.bayes import MODEL_LABELS

        library = app.state.library
        selected = [library.get(exam_id) for exam_id in body.get("exam_ids") or []]
        if not selected:
            raise UserInputError("Select at least one exam.")
        now = _now(body)
        timezone_name = str(body.get("timezone") or "America/Vancouver")
        study_start, study_end = parse_study_hours(str(body.get("study_hours") or "09:00-22:00"))
        hours = _hours_from_body(body, library)
        reward, penalty = _weights(body)
        store, mode = open_store(library, ZoneInfo(timezone_name))
        models = []
        for name in ("balanced", "exam_focus", "stress_sensitive"):
            blocks = preview_batch(
                selected,
                store,
                now,
                timezone_name,
                study_start,
                study_end,
                hours=hours,
                model_name=name,
                success_reward=reward,
                stress_penalty=penalty,
            )
            models.append({"model": name, "label": MODEL_LABELS[name], "blocks": blocks})
        return {"calendar_mode": mode, "models": models, "wrote": False}

    @app.post("/api/plan/commit")
    def plan_commit(body: dict):
        from study_planner.search import open_options

        library = app.state.library
        blocks = [dict(block) for block in library.preview]
        if not blocks:
            raise UserInputError("Generate a preview before scheduling.")
        exams = {exam.id: exam for exam in library.exams}
        for block_id, replacement in (body.get("replacements") or {}).items():
            blocks = [retarget_block(block, replacement, exams[block["exam_id"]]) if block["id"] == block_id else block for block in blocks]
        library.preview = blocks
        selected = body.get("block_ids")
        selected_ids = set(selected) if selected is not None else None
        timezone_name = str(body.get("timezone") or library.preview_context.get("timezone") or "America/Vancouver")
        context = library.preview_context
        store, mode = open_store(library, ZoneInfo(timezone_name))

        def alternatives_for(exam, placed):
            if not context.get("hours"):
                return []
            return open_options(
                exam,
                store,
                _parse_now(context.get("now"), timezone_name),
                timezone_name,
                context["hours"],
                placed,
                model_name=context.get("model") or "balanced",
                success_reward=context.get("success_reward"),
                stress_penalty=context.get("stress_penalty"),
            )

        results = commit_blocks(
            blocks,
            exams,
            store,
            mutate=True,
            selected_ids=selected_ids,
            alternatives_for=alternatives_for,
        )
        if mode == "preview":
            library.persist()
        return {"calendar_mode": mode, "results": results}

    @app.get("/api/model")
    def model_graph(name: str = "balanced"):
        from study_planner.bayes import describe_network

        try:
            return describe_network(name)
        except ValueError as exc:
            raise UserInputError(str(exc)) from exc

    @app.post("/api/model/explain")
    def model_explain(body: dict):
        from study_planner.bayes import explain_scenario

        library = app.state.library
        exam = library.get(str(body["exam_id"])) if body.get("exam_id") else None
        if exam is None:
            raise UserInputError("Choose an exam to explain.")
        reward, penalty = _weights(body)
        notes = body.get("calendar_notes") or {}
        return explain_scenario(
            tuple(concept.difficulty for concept in exam.concepts),
            tuple(concept.mastery for concept in exam.concepts),
            str(body.get("days_to_exam") or "later"),
            exam.stress,
            model_name=str(body.get("model") or "balanced"),
            success_reward=reward,
            stress_penalty=penalty,
            concept_names=tuple(concept.name for concept in exam.concepts),  # type: ignore[arg-type]
            infeasible={str(key): str(value) for key, value in notes.items()},
        )

    @app.get("/api/hours")
    def get_hours():
        from study_planner.hours import describe_hours

        return describe_hours(app.state.library.hours)

    @app.put("/api/hours")
    def put_hours(body: dict):
        from study_planner.hours import describe_hours

        app.state.library.hours = normalize_hours(body)
        app.state.library.persist()
        return describe_hours(app.state.library.hours)

    @app.get("/api/calendars")
    def get_calendars():
        return _calendar_choices(app.state.library)

    @app.put("/api/calendars")
    def put_calendars(body: dict):
        destination = os.environ.get("GOOGLE_CALENDAR_ID") or ""
        app.state.library.calendar_ids = [str(item) for item in body.get("ids") or [] if str(item) and str(item) != destination and str(item) != "local"]
        app.state.library.persist()
        return _calendar_choices(app.state.library)

    @app.post("/api/demo/scenario")
    def demo_scenario():
        from study_planner.hours import describe_hours
        from study_planner.scenario import populate_blocked_morning

        payload = populate_blocked_morning(app.state.library)
        now = _parse_now(payload["now"], payload["timezone"])
        return {
            **payload,
            "hours": describe_hours(app.state.library.hours),
            "exams": [describe_exam(exam, now) for exam in app.state.library.sorted_exams()],
        }

    @app.post("/api/demo/occupy")
    def demo_occupy(body: dict):
        from study_planner.events import TrackedEvent

        if not body.get("slot_start") or not body.get("slot_end"):
            raise UserInputError("A demo conflict needs slot_start and slot_end.")
        start = _parse_now(str(body["slot_start"]), str(body.get("timezone") or "America/Vancouver"))
        end = _parse_now(str(body["slot_end"]), str(body.get("timezone") or "America/Vancouver"))
        event = TrackedEvent(
            event_id=str(body.get("event_id") or "new-conflict"),
            summary=str(body.get("summary") or "Personal event"),
            start=start,
            end=end,
            app_owned=False,
        )
        app.state.library.calendar.events.append(event)
        app.state.library.persist()
        return {"event_id": event.event_id, "summary": event.summary}

    _mount_web(app)
    return app


def _weights(body: dict) -> tuple[float | None, float | None]:
    reward = body.get("success_reward")
    penalty = body.get("stress_penalty")
    return (None if reward is None else float(reward), None if penalty is None else float(penalty))


def _hours_from_body(body: dict, library: Library):
    if not body.get("weekly_hours"):
        return None
    library.hours = normalize_hours(body["weekly_hours"])
    return library.hours


def _parse_now(value: str, timezone_name: str) -> datetime:
    return parse_datetime(value, ZoneInfo(timezone_name))


def _mount_web(app: FastAPI) -> None:
    import os
    from pathlib import Path

    from fastapi.staticfiles import StaticFiles

    raw = os.environ.get("STUDY_PLANNER_WEB_DIST")
    dist = Path(raw) if raw else Path(__file__).resolve().parents[1] / "web" / "dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")


def _rows_from_body(body: dict):
    if body.get("csv"):
        rows = parse_csv(str(body["csv"]))
    else:
        rows = [row_from_mapping(item) for item in body.get("rows") or []]
    for row, raw in zip(rows, body.get("rows") or []):
        if body.get("csv") and body.get("rows"):
            break
        if isinstance(raw, dict) and "skip" in raw:
            row.skip = bool(raw.get("skip"))
    if body.get("csv") and isinstance(body.get("rows"), list):
        edited = {index: item for index, item in enumerate(body["rows"]) if isinstance(item, dict)}
        for index, row in enumerate(rows):
            extra = edited.get(index)
            if not extra:
                continue
            for key in ("course", "exam_name", "exam_date", "start_time", "timezone", "duration_minutes", "location"):
                if key in extra:
                    setattr(row, key, str(extra.get(key) or "").strip())
            row.skip = bool(extra.get("skip"))
    return rows


def _existing(app: FastAPI):
    return [(exam.course, exam.exam_name, exam.exam_start) for exam in app.state.library.exams]


def _row_json(row) -> dict:
    return {
        "course": row.course,
        "exam_name": row.exam_name,
        "exam_date": row.exam_date,
        "start_time": row.start_time,
        "timezone": row.timezone,
        "duration_minutes": row.duration_minutes,
        "location": row.location,
        "exam_key": row.exam_key,
        "source": row.source,
        "skip": row.skip,
        "errors": row.errors,
        "valid": row.valid,
        "exam_start": row.exam_start.isoformat() if row.exam_start else None,
    }


def _now(body: dict) -> datetime:
    timezone_name = str(body.get("timezone") or "America/Vancouver")
    try:
        zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise UserInputError("Unknown timezone.") from exc
    raw = str(body.get("now") or "")
    if raw:
        return parse_datetime(raw, zone)
    return datetime.now(zone)


def _concept_list(value: str) -> list[str]:
    return _concept_list_value([part.strip() for part in value.split(",") if part.strip()])


def _concept_list_value(values) -> list[str]:
    if isinstance(values, str):
        return _concept_list(values)
    names = []
    for item in values:
        text = str(item).strip()
        if text and text not in names:
            names.append(text)
    return names


def _require_exam(library: Library, exam_id: str) -> None:
    if not SAFE_ID.fullmatch(exam_id):
        raise UserInputError("That exam is not in the library.")
    library.get(exam_id)


def _store_upload(library: Library, exam_id: str, material_id: str, filename: str, data: bytes) -> None:
    if library.path is None:
        return
    if not SAFE_ID.fullmatch(exam_id) or not SAFE_ID.fullmatch(material_id):
        raise UserInputError("That exam is not in the library.")
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", filename).strip("-") or "upload"
    uploads_root = (library.path.parent / "uploads").resolve()
    destination = (uploads_root / exam_id / f"{material_id}-{safe}").resolve()
    if uploads_root not in destination.parents and destination != uploads_root:
        raise UserInputError("The upload path is not allowed.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)


def _live_candidates(now: datetime):
    base_url = os.environ.get("CANVAS_BASE_URL")
    token = os.environ.get("CANVAS_API_TOKEN")
    if not base_url or not token:
        return None
    try:
        client = CanvasClient(base_url, token)
        from study_planner.canvas import exam_candidates

        found = []
        course_id = os.environ.get("CANVAS_COURSE_ID")
        courses = [{"id": course_id}] if course_id else client.list_courses()
        for course in courses:
            if course.get("id") is None:
                continue
            cid = str(course["id"])
            found.extend(
                exam_candidates(
                    client.list_upcoming_assignments(cid),
                    client.list_quizzes(cid),
                    course_id=cid,
                    now=now,
                )
            )
        return found
    except Exception:
        return None


def _live_files():
    base_url = os.environ.get("CANVAS_BASE_URL")
    token = os.environ.get("CANVAS_API_TOKEN")
    course_id = os.environ.get("CANVAS_COURSE_ID")
    if not base_url or not token or not course_id:
        return None
    try:
        client = CanvasClient(base_url, token)
        files = []
        for item in client.list_files(course_id):
            files.append(
                {
                    "id": str(item.get("id") or ""),
                    "course_id": course_id,
                    "title": str(item.get("display_name") or item.get("filename") or "Canvas file"),
                    "url": str(item.get("url") or ""),
                    "text": "",
                }
            )
        return files
    except Exception:
        return None


def _calendar_choices(library: Library) -> dict:
    calendar_id = os.environ.get("GOOGLE_CALENDAR_ID")
    token = _optional_token()
    if not calendar_id or not token:
        return {
            "mode": "preview",
            "destination": "local",
            "calendars": [
                {
                    "id": "local",
                    "summary": "Local calendar",
                    "selected": True,
                    "destination": True,
                }
            ],
        }
    selected = set(library.calendar_ids)
    calendars = [
        {
            "id": calendar_id,
            "summary": "Study calendar",
            "selected": True,
            "destination": True,
        }
    ]
    try:
        for item in GoogleCalendarClient(token).list_calendars():
            if item["id"] == calendar_id:
                calendars[0]["summary"] = item["summary"]
                continue
            calendars.append(
                {
                    "id": item["id"],
                    "summary": item["summary"],
                    "selected": item["id"] in selected,
                    "destination": False,
                }
            )
    except Exception:
        calendars[0]["summary"] = calendar_id
    return {"mode": "google", "destination": calendar_id, "calendars": calendars}


def open_store(library: Library, tz: ZoneInfo):
    calendar_id = os.environ.get("GOOGLE_CALENDAR_ID")
    token = _optional_token()
    if calendar_id and token:
        client = GoogleCalendarClient(token)
        return GoogleCalendarStore(client, calendar_id, tz, library.calendar_ids), "google"
    return library.calendar, "preview"


def _optional_token() -> str | None:
    if os.environ.get("GOOGLE_ACCESS_TOKEN"):
        return os.environ["GOOGLE_ACCESS_TOKEN"]
    try:
        return load_access_token()
    except (GoogleCalendarError, OSError):
        return None


app = create_app()

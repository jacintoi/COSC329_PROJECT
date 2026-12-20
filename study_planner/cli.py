"""Command-line entry point for dry runs, the offline demo, and live apply."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from study_planner.canvas import CanvasClient, CanvasError, format_candidate, load_canvas_fixture
from study_planner.config import DEFAULT_STUDY_END, DEFAULT_STUDY_START, DEFAULT_TIMEZONE
from study_planner.demo import format_demo
from study_planner.events import load_memory_calendar
from study_planner.gcal import GoogleCalendarClient, GoogleCalendarError, GoogleCalendarStore
from study_planner.google_auth import load_access_token, run_installed_app_flow
from study_planner.inputs import parse_concept, parse_stress, slug_exam_key
from study_planner.planner import PlanRequest, plan_study
from study_planner.redact import redact
from study_planner.report import format_plan
from study_planner.schedule import UserInputError, parse_datetime, parse_study_hours


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            print(format_demo())
            return 0
        if args.command == "plan":
            print(format_plan(build_plan(args)))
            return 0
        if args.command == "canvas":
            print(format_canvas_list(args))
            return 0
        if args.command == "auth":
            destination = run_installed_app_flow()
            print(f"Saved a Google token outside the repository at {destination}.")
            return 0
        if args.command == "live-check":
            return live_check(write_probe=args.write_probe)
        if args.command == "dashboard":
            return serve_dashboard()
    except UserInputError as exc:
        print(redact(str(exc)))
        return 2
    except (CanvasError, GoogleCalendarError) as exc:
        print(redact(str(exc)))
        return 1
    print("Unknown command.")
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="study-planner",
        description="Choose intensive study, light review, or rest for one exam.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="Run the credential-free scenarios and print the results table.")

    plan = sub.add_parser("plan", help="Plan one exam. Dry-run uses a fixture unless --apply is set.")
    plan.add_argument("--apply", action="store_true", help="Write the chosen block to Google Calendar.")
    plan.add_argument("--yes", action="store_true", help="Skip the apply confirmation prompt.")
    plan.add_argument("--calendar-fixture", help="JSON fixture used for a credential-free dry run.")
    plan.add_argument("--calendar-id", help="Google calendar id. Defaults to GOOGLE_CALENDAR_ID.")
    plan.add_argument("--exam-name")
    plan.add_argument("--exam-key")
    plan.add_argument("--exam-start", help="Confirmed exam start, with a timezone offset.")
    plan.add_argument("--concept", action="append", default=[], help="Name|easy-or-hard|observation. Repeat three times.")
    plan.add_argument("--stress", help="low, high, or an integer 0-10. 6 or higher is high.")
    plan.add_argument("--now", help="Planning time. Defaults to the current time.")
    plan.add_argument("--timezone", default=DEFAULT_TIMEZONE)
    plan.add_argument("--study-hours", default="09:00-22:00")
    plan.add_argument("--canvas-fixture", help="Offline Canvas payload used instead of the live API.")
    plan.add_argument("--from-canvas", action="store_true", help="Import candidates from the live Canvas API.")
    plan.add_argument("--canvas-choice", type=int, help="1-based candidate number.")
    plan.add_argument("--accept-suggested-start", action="store_true", help="Use Canvas unlock_at as the confirmed start.")
    plan.add_argument("--course-id", help="Canvas course id. Defaults to CANVAS_COURSE_ID when using the live API.")
    plan.add_argument("--include-all-upcoming", action="store_true")

    canvas = sub.add_parser("canvas", help="List upcoming exam candidates.")
    canvas.add_argument("--canvas-fixture")
    canvas.add_argument("--from-canvas", action="store_true")
    canvas.add_argument("--course-id")
    canvas.add_argument("--now")
    canvas.add_argument("--timezone", default=DEFAULT_TIMEZONE)
    canvas.add_argument("--include-all-upcoming", action="store_true")

    sub.add_parser("auth", help="Run Google OAuth and store the token outside the repository.")
    live = sub.add_parser("live-check", help="Read Canvas and the designated Google calendar when credentials exist.")
    live.add_argument("--write-probe", action="store_true", help="Create and delete one marked event on the test calendar.")
    sub.add_parser("dashboard", help="Start the local dashboard API at http://127.0.0.1:8765.")
    return parser


def build_plan(args, input_fn=None):
    if input_fn is None:
        input_fn = input
    tz = ZoneInfo(args.timezone)
    study_start, study_end = (
        parse_study_hours(args.study_hours)
        if args.study_hours
        else (
            DEFAULT_STUDY_START,
            DEFAULT_STUDY_END,
        )
    )
    now = parse_datetime(args.now, tz) if args.now else datetime.now(tz)
    store, calendar_mode, target = build_store(args, tz)
    exam_name, exam_key, exam_start = resolve_exam(args, tz, now, input_fn)
    concepts = resolve_concepts(args, input_fn)
    stress = resolve_stress(args, input_fn)
    if args.apply and not args.yes and sys.stdin.isatty():
        answer = input_fn(f"Type apply to update Google Calendar {target}: ")
        if answer.strip().lower() != "apply":
            raise UserInputError("Apply was not confirmed. The calendar was not changed.")
    request = PlanRequest(
        exam_name=exam_name,
        exam_key=exam_key,
        exam_start=exam_start,
        concepts=concepts,
        stress=stress,
        now=now,
        timezone_name=args.timezone,
        study_start=study_start,
        study_end=study_end,
        mutate=calendar_mode == "google",
        calendar_mode=calendar_mode,
        target_label=target,
    )
    return plan_study(request, store)


def build_store(args, tz: ZoneInfo):
    if args.apply:
        if args.calendar_fixture:
            raise UserInputError("Apply mode writes to Google Calendar. Remove --calendar-fixture.")
        calendar_id = args.calendar_id or os.environ.get("GOOGLE_CALENDAR_ID")
        if not calendar_id:
            raise UserInputError("Set --calendar-id or GOOGLE_CALENDAR_ID to the designated test calendar.")
        client = GoogleCalendarClient(load_access_token())
        return (
            GoogleCalendarStore(client, calendar_id, tz),
            "google",
            f"Google Calendar {calendar_id}",
        )
    if not args.calendar_fixture:
        raise UserInputError("A dry run needs --calendar-fixture. Pass --apply to write to Google Calendar.")
    path = Path(args.calendar_fixture)
    if not path.exists():
        raise UserInputError(f"Calendar fixture was not found at {path}.")
    return load_memory_calendar(path), "preview", f"fixture {path} (Google Calendar was not changed)"


def resolve_exam(args, tz: ZoneInfo, now: datetime, input_fn):
    use_canvas = bool(args.canvas_fixture or args.from_canvas)
    if args.exam_name and (args.exam_start or args.accept_suggested_start) and not use_canvas:
        if not args.exam_start:
            raise UserInputError("Manual entry needs --exam-start. Canvas unlock_at is only a suggestion after you import a candidate.")
        return args.exam_name, args.exam_key or slug_exam_key(args.exam_name), parse_datetime(args.exam_start, tz)

    if not use_canvas:
        if not sys.stdin.isatty() and not (args.exam_name and args.exam_start):
            raise UserInputError("Provide --exam-name and --exam-start, or a Canvas fixture/API source.")
        source = "manual"
        if not (args.exam_name and args.exam_start):
            source = input_fn("Enter canvas or manual: ").strip().lower()
        if source == "canvas":
            raise UserInputError("Pass --canvas-fixture or --from-canvas to import Canvas candidates.")
        if source not in {"manual", ""}:
            raise UserInputError("Enter canvas or manual.")
        name = args.exam_name or input_fn("Exam name: ").strip()
        start_text = args.exam_start or input_fn("Confirmed exam start (ISO, offset optional): ").strip()
        if not name or not start_text:
            raise UserInputError("Manual entry needs an exam name and a confirmed start time.")
        return name, args.exam_key or slug_exam_key(name), parse_datetime(start_text, tz)

    candidates = load_candidates(args, tz, now)
    if not candidates:
        raise UserInputError("No upcoming exam candidates were found. Enter the exam manually.")
    if args.canvas_choice is None:
        if not sys.stdin.isatty():
            raise UserInputError("Pass --canvas-choice to select a candidate.")
        for index, candidate in enumerate(candidates, start=1):
            print(format_candidate(index, candidate))
        print("due_at is a deadline. The suggested start is unlock_at, and only a confirmed start is used.")
        raw_choice = input_fn("Candidate number: ").strip()
        try:
            choice = int(raw_choice)
        except ValueError as exc:
            raise UserInputError("Enter the candidate number.") from exc
    else:
        choice = args.canvas_choice
    if choice < 1 or choice > len(candidates):
        raise UserInputError(f"Choose a candidate from 1 to {len(candidates)}.")
    candidate = candidates[choice - 1]
    exam_start = confirm_start(args, candidate, tz, input_fn)
    name = args.exam_name or candidate.name
    return name, args.exam_key or candidate.exam_key, exam_start


def confirm_start(args, candidate, tz: ZoneInfo, input_fn):
    if args.exam_start:
        return parse_datetime(args.exam_start, tz)
    if args.accept_suggested_start:
        if candidate.suggested_start is None:
            raise UserInputError("Canvas did not provide unlock_at. due_at is a deadline, so enter the actual start with --exam-start.")
        return candidate.suggested_start
    if not sys.stdin.isatty():
        raise UserInputError(
            "Confirm the start with --exam-start, or pass --accept-suggested-start when unlock_at is present. due_at is not used as the start."
        )
    suggested = candidate.suggested_start.isoformat() if candidate.suggested_start else ""
    entered = input_fn(f"Confirmed exam start [{suggested}]: ").strip()
    if not entered:
        if candidate.suggested_start is None:
            raise UserInputError("Enter the exam start time. Canvas did not provide unlock_at, and due_at is a deadline rather than a start.")
        return candidate.suggested_start
    return parse_datetime(entered, tz)


def load_candidates(args, tz: ZoneInfo, now: datetime):
    if args.canvas_fixture:
        return load_canvas_fixture(
            Path(args.canvas_fixture),
            now=now,
            include_all_upcoming=args.include_all_upcoming,
        )
    base_url = os.environ.get("CANVAS_BASE_URL")
    token = os.environ.get("CANVAS_API_TOKEN")
    if not base_url or not token:
        raise UserInputError("Canvas credentials are not configured. Use --canvas-fixture or enter the exam manually.")
    client = CanvasClient(base_url, token)
    course_ids = []
    if args.course_id or os.environ.get("CANVAS_COURSE_ID"):
        course_ids.append(args.course_id or os.environ.get("CANVAS_COURSE_ID"))
    else:
        for course in client.list_courses():
            if course.get("id") is not None:
                course_ids.append(str(course["id"]))
    found = []
    for course_id in course_ids:
        if not course_id:
            continue
        assignments = client.list_upcoming_assignments(str(course_id))
        quizzes = client.list_quizzes(str(course_id))
        from study_planner.canvas import exam_candidates

        found.extend(
            exam_candidates(
                assignments,
                quizzes,
                course_id=str(course_id),
                now=now,
                include_all_upcoming=args.include_all_upcoming,
            )
        )
    return found


def resolve_concepts(args, input_fn):
    raw_concepts = list(args.concept or [])
    while len(raw_concepts) < 3:
        if not sys.stdin.isatty():
            raise UserInputError("Provide exactly three --concept values as Name|easy-or-hard|observation.")
        raw_concepts.append(input_fn(f"Concept {len(raw_concepts) + 1} (Name|easy-or-hard|observation): "))
    if len(raw_concepts) != 3:
        raise UserInputError("Provide exactly three concepts.")
    parsed = tuple(parse_concept(text) for text in raw_concepts)
    return parsed  # type: ignore[return-value]


def resolve_stress(args, input_fn):
    if args.stress:
        return parse_stress(args.stress)
    if not sys.stdin.isatty():
        raise UserInputError("Provide --stress low, high, or a number from 0 to 10.")
    return parse_stress(input_fn("Current stress (low, high, or 0-10; 6 or higher is high): "))


def format_canvas_list(args) -> str:
    tz = ZoneInfo(args.timezone)
    now = parse_datetime(args.now, tz) if args.now else datetime.now(tz)
    if not args.canvas_fixture and not args.from_canvas:
        raise UserInputError("Pass --canvas-fixture or --from-canvas.")
    candidates = load_candidates(args, tz, now)
    if not candidates:
        return "No upcoming exam candidates. Enter the exam manually in plan."
    lines = [
        "Upcoming exam candidates. due_at is a deadline. The suggested start is unlock_at only.",
        "Confirm or replace the start before planning.",
        "",
    ]
    lines.extend(format_candidate(index, candidate) for index, candidate in enumerate(candidates, start=1))
    return "\n".join(lines)


def live_check(write_probe: bool) -> int:
    lines = ["Live credential check. Tokens are not printed."]
    base_url = os.environ.get("CANVAS_BASE_URL")
    token = os.environ.get("CANVAS_API_TOKEN")
    if base_url and token:
        try:
            client = CanvasClient(base_url, token)
            profile = client.get_self()
            lines.append(f"Canvas read: ok (user id {profile.get('id')}).")
            course_id = os.environ.get("CANVAS_COURSE_ID")
            if course_id:
                assignments = client.list_upcoming_assignments(course_id)
                quizzes = client.list_quizzes(course_id)
                lines.append(f"Canvas course {course_id}: {len(assignments)} upcoming assignment(s), {len(quizzes)} quiz record(s).")
        except Exception:
            lines.append("Canvas read: failed. The error body was not printed.")
    else:
        lines.append("Canvas read: skipped, credentials are not configured. Tests mock this API.")

    calendar_id = os.environ.get("GOOGLE_CALENDAR_ID")
    access = _optional_google_token()
    if access and calendar_id:
        try:
            google_client = GoogleCalendarClient(access)
            tz = ZoneInfo(os.environ.get("STUDY_TIMEZONE", DEFAULT_TIMEZONE))
            now = datetime.now(tz)
            busy = google_client.freebusy(calendar_id, now, now + timedelta(hours=1), tz)
            lines.append(f"Google freeBusy: ok ({len(busy)} busy block(s) in the next hour on the designated calendar).")
            if write_probe or os.environ.get("STUDY_PLANNER_LIVE_WRITE") == "1":
                lines.append(_probe_google(google_client, calendar_id, tz, now))
            else:
                lines.append("Google write: skipped. Pass --write-probe to create and delete one marked event.")
        except Exception:
            lines.append("Google Calendar: failed. The error body was not printed.")
    else:
        lines.append("Google Calendar: skipped, credentials or GOOGLE_CALENDAR_ID are not configured. Tests mock this API.")
    print("\n".join(lines))
    return 0


def _optional_google_token() -> str | None:
    if os.environ.get("GOOGLE_ACCESS_TOKEN"):
        return os.environ["GOOGLE_ACCESS_TOKEN"]
    try:
        return load_access_token()
    except GoogleCalendarError:
        return None


def _probe_google(client: GoogleCalendarClient, calendar_id: str, tz: ZoneInfo, now: datetime) -> str:
    from study_planner.events import DesiredSchedule

    start = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    desired = DesiredSchedule(
        exam_key="live-probe",
        exam_name="live probe",
        local_date=start.date(),
        action="light",
        slot=(start, start + timedelta(minutes=15)),
        timezone_name=str(tz),
        concepts_line="probe",
    )
    created = client.insert_event(calendar_id, desired, tz)
    found = client.list_app_events(calendar_id, "live-probe", start.date(), tz)
    client.delete_event(calendar_id, created.event_id)
    remaining = client.list_app_events(calendar_id, "live-probe", start.date(), tz)
    return f"Google write probe: created {created.event_id}, listed {len(found)} matching event(s), deleted it, {len(remaining)} remaining."


def serve_dashboard() -> int:
    import uvicorn

    from study_planner.server import app

    print("Dashboard API at http://127.0.0.1:8765")
    print("In another terminal, from the web folder, run: npm install && npm run dev")
    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

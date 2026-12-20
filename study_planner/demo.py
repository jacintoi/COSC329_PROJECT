"""Offline scenarios. Every row is a call to the same planner the CLI uses."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from pathlib import Path

from study_planner.config import ACTIONS
from study_planner.events import load_memory_calendar
from study_planner.inputs import ConceptInput, parse_concept, slug_exam_key
from study_planner.paths import FIXTURES
from study_planner.planner import PlanRequest, PlanResult, plan_study
from study_planner.report import format_plan, worked_example
from study_planner.schedule import parse_datetime

DEMO_NOW = "2026-12-01T09:00:00-07:00"
DEMO_TZ = "America/Denver"
LATER_EXAM = "2026-12-06T15:00:00-07:00"
NEAR_EXAM = "2026-12-01T21:00:00-07:00"
STUDY_HOURS = (time(9, 0), time(22, 0))


@dataclass(frozen=True)
class DemoRow:
    scenario: str
    inputs: str
    result: PlanResult

    def utilities(self) -> dict[str, float]:
        return {action: self.result.inference.actions[action].expected_utility for action in ACTIONS}


def run_demo() -> list[DemoRow]:
    rows: list[DemoRow] = []

    struggling_store = load_memory_calendar(FIXTURES / "open_day.json")
    struggling = _run(
        "1. Struggling student, near exam",
        exam_name="Networks midterm",
        exam_start=NEAR_EXAM,
        concepts=("Search|hard|low", "Bayes nets|hard|low", "Elimination|hard|low"),
        stress="low",
        fixture_store=struggling_store,
        mutate=True,
        inputs=("mastery low/low/low, difficulties hard, stress low, exam today (near), open study day"),
    )
    rows.append(struggling)
    rerun = _run(
        "1b. Rerun of the struggling plan",
        exam_name="Networks midterm",
        exam_start=NEAR_EXAM,
        concepts=("Search|hard|low", "Bayes nets|hard|low", "Elimination|hard|low"),
        stress="low",
        fixture_store=struggling_store,
        mutate=True,
        inputs="same evidence and the same fixture calendar as scenario 1",
    )
    rows.append(rerun)

    rows.append(
        _run(
            "2. Moderate preparation",
            exam_name="Probability quiz",
            exam_start=LATER_EXAM,
            concepts=("Counting|easy|high", "Bayes rule|easy|high", "Independence|hard|low"),
            stress="low",
            fixture_name="open_day.json",
            mutate=True,
            inputs=("mastery high/high/low, stress low, exam in 5 local days (later), open study day"),
        )
    )
    rows.append(
        _run(
            "3. Advanced student, high stress",
            exam_name="Decision theory final",
            exam_start=LATER_EXAM,
            concepts=("Utility|easy|high", "Decisions|easy|high", "Networks|easy|high"),
            stress="high",
            fixture_name="rest_day.json",
            mutate=True,
            inputs=("mastery high/high/high, stress high, exam in 5 local days (later), fixture already has an app intensive block plus a club meeting"),
        )
    )
    easy = ("Independence|easy|", "Inference|easy|", "Utility|easy|")
    hard = ("Independence|hard|", "Inference|hard|", "Utility|hard|")
    rows.append(
        _run(
            "4a. Unobserved mastery, easy concepts",
            exam_name="Concepts checkpoint",
            exam_start=LATER_EXAM,
            concepts=easy,
            stress="low",
            fixture_name="open_day.json",
            mutate=True,
            inputs="mastery unobserved, all difficulties easy, stress low, exam later, open study day",
        )
    )
    rows.append(
        _run(
            "4b. Unobserved mastery, hard concepts",
            exam_name="Concepts checkpoint",
            exam_start=LATER_EXAM,
            concepts=hard,
            stress="low",
            fixture_name="open_day.json",
            mutate=True,
            inputs=("same names, stress, day, and calendar as 4a; only the three difficulties change from easy to hard"),
        )
    )
    rows.append(
        _run(
            "5. Calendar blocks intensive study",
            exam_name="Networks midterm",
            exam_start=NEAR_EXAM,
            concepts=("Search|hard|low", "Bayes nets|hard|low", "Elimination|hard|low"),
            stress="low",
            fixture_name="constrained_day.json",
            mutate=True,
            inputs=("same evidence as scenario 1; the fixture's longest free block is 1 hour, so a 5-hour block does not fit"),
        )
    )
    return rows


def format_demo(rows: list[DemoRow] | None = None) -> str:
    rows = rows if rows is not None else run_demo()
    sections = [
        "Offline demo. Planning time is fixed at 2026-12-01 09:00 America/Denver.",
        "Study hours are 09:00–22:00 local. Google Calendar is not contacted.",
        "",
    ]
    for row in rows:
        sections.append("=" * 72)
        sections.append(row.scenario)
        sections.append(row.inputs)
        sections.append("")
        sections.append(format_plan(row.result))
        sections.append("")
    struggling = next(row for row in rows if row.scenario.startswith("1. "))
    sections.append("=" * 72)
    sections.append(worked_example(struggling.result.inference.actions["intensive"]))
    sections.append("")
    sections.append(format_results_table(rows))
    return "\n".join(sections)


def format_results_table(rows: list[DemoRow]) -> str:
    header = "| Scenario | Inputs | EU intensive | EU light | EU rest | Winner | Calendar operation |\n| --- | --- | ---: | ---: | ---: | --- | --- |"
    body = []
    for row in rows:
        utilities = row.utilities()
        operation = _operation_cell(row)
        inputs = row.inputs.replace("|", "/")
        body.append(
            "| {scenario} | {inputs} | {intensive:.2f} | {light:.2f} | {rest:.2f} | {winner} | {operation} |".format(
                scenario=row.scenario,
                inputs=inputs,
                intensive=utilities["intensive"],
                light=utilities["light"],
                rest=utilities["rest"],
                winner=row.result.winner,
                operation=operation.replace("|", "/"),
            )
        )
    return "\n".join([header, *body])


def _operation_cell(row: DemoRow) -> str:
    change = row.result.change
    if change.operation == "delete":
        count = len(change.delete_ids)
        noun = "app block" if count == 1 else "app blocks"
        return f"delete {count} {noun} for this exam on this local day"
    if change.operation == "none":
        return "leave the day free of app study blocks"
    if change.slot is not None:
        from zoneinfo import ZoneInfo

        span = format_span_safe(change.slot, ZoneInfo(DEMO_TZ))
        return f"{change.operation} {span}"
    return change.operation


def format_span_safe(slot, tz) -> str:
    from study_planner.schedule import format_span

    return format_span(slot[0], slot[1], tz)


def _run(
    scenario: str,
    *,
    exam_name: str,
    exam_start: str,
    concepts: tuple[str, str, str],
    stress: str,
    inputs: str,
    fixture_name: str | None = None,
    fixture_store=None,
    mutate: bool,
) -> DemoRow:
    if fixture_store is not None:
        store = fixture_store
    else:
        if fixture_name is None:
            raise RuntimeError("Each demo scenario needs a fixture calendar.")
        store = load_memory_calendar(FIXTURES / fixture_name)
    parsed = tuple(parse_concept(text) for text in concepts)
    if len(parsed) != 3:
        raise RuntimeError("Each demo scenario needs three concepts.")
    concepts_typed: tuple[ConceptInput, ConceptInput, ConceptInput] = parsed  # type: ignore[assignment]
    request = PlanRequest(
        exam_name=exam_name,
        exam_key=slug_exam_key(exam_name),
        exam_start=parse_datetime(exam_start),
        concepts=concepts_typed,
        stress=stress,
        now=parse_datetime(DEMO_NOW),
        timezone_name=DEMO_TZ,
        study_start=STUDY_HOURS[0],
        study_end=STUDY_HOURS[1],
        mutate=mutate,
        calendar_mode="fixture",
        target_label=f"fixture calendar ({_store_label(fixture_name, fixture_store)})",
    )
    result = plan_study(request, store)
    return DemoRow(scenario=scenario, inputs=inputs, result=result)


def _store_label(fixture_name: str | None, fixture_store) -> str:
    if fixture_name:
        return fixture_name
    return "shared open_day.json"


def fixture_path(name: str) -> Path:
    return FIXTURES / name

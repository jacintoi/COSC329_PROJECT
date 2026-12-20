"""Connect inference, feasibility, and the calendar store."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from zoneinfo import ZoneInfo

from study_planner.bayes import InferenceResult, evaluate
from study_planner.config import ACTIONS
from study_planner.decision import Choice, Feasibility, choose
from study_planner.events import CalendarChange, DesiredSchedule, describe_change
from study_planner.inputs import ConceptInput
from study_planner.schedule import (
    assess_feasibility,
    days_to_exam_state,
    days_until_exam,
    free_gaps,
    local_day,
    planning_busy,
    study_window,
)


@dataclass(frozen=True)
class PlanRequest:
    exam_name: str
    exam_key: str
    exam_start: datetime
    concepts: tuple[ConceptInput, ConceptInput, ConceptInput]
    stress: str
    now: datetime
    timezone_name: str
    study_start: time
    study_end: time
    mutate: bool
    calendar_mode: str = "preview"
    target_label: str = "in-memory fixture"
    model_name: str = "balanced"
    success_reward: float | None = None
    stress_penalty: float | None = None


@dataclass(frozen=True)
class PlanResult:
    request: PlanRequest
    days_until: int
    days_state: str
    inference: InferenceResult
    feasibility: dict[str, Feasibility]
    choice: Choice
    change: CalendarChange
    calendar_text: str

    @property
    def winner(self) -> str:
        return self.choice.winner


def plan_study(request: PlanRequest, store) -> PlanResult:
    tz = ZoneInfo(request.timezone_name)
    days_until = days_until_exam(request.now, request.exam_start, tz)
    days_state = days_to_exam_state(days_until)
    difficulties = tuple(concept.difficulty for concept in request.concepts)
    masteries = tuple(concept.mastery for concept in request.concepts)
    inference = evaluate(
        difficulties=difficulties,  # type: ignore[arg-type]
        masteries=masteries,  # type: ignore[arg-type]
        days_to_exam=days_state,
        current_stress=request.stress,
        model_name=request.model_name,
        success_reward=request.success_reward,
        stress_penalty=request.stress_penalty,
    )
    window = study_window(
        request.now,
        request.exam_start,
        tz,
        request.study_start,
        request.study_end,
    )
    planning_day = local_day(request.now, tz)
    if window is None:
        gaps = []
    else:
        app_events = store.app_events(request.exam_key, planning_day)
        busy = planning_busy(
            store.busy_intervals(window[0], window[1]),
            [(event.start, event.end) for event in app_events],
            store.blocking_intervals(request.exam_key, planning_day, window[0], window[1]),
            window,
        )
        gaps = free_gaps(window, busy)
    feasibility = assess_feasibility(window, gaps, tz)
    utilities = {action: inference.actions[action].expected_utility for action in ACTIONS}
    choice = choose(utilities, feasibility)
    winner = choice.winner
    desired = DesiredSchedule(
        exam_key=request.exam_key,
        exam_name=request.exam_name,
        local_date=planning_day,
        action=winner,
        slot=feasibility[winner].slot,
        timezone_name=request.timezone_name,
        concepts_line="; ".join(f"{concept.name} ({concept.difficulty}, {concept.observation})" for concept in request.concepts),
    )
    change = store.sync(desired, mutate=request.mutate)
    calendar_text = describe_change(change, tz, calendar_mode=request.calendar_mode)
    return PlanResult(
        request=request,
        days_until=days_until,
        days_state=days_state,
        inference=inference,
        feasibility=feasibility,
        choice=choice,
        change=change,
        calendar_text=calendar_text,
    )

"""Search later days when the preferred action does not fit the selected day."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from study_planner.config import ACTION_LABELS, ACTIONS, DURATIONS, TIE_BREAK_ORDER
from study_planner.events import TrackedEvent
from study_planner.hours import hours_for_date
from study_planner.inputs import ConceptInput
from study_planner.planner import PlanRequest, PlanResult, plan_study
from study_planner.schedule import format_span, local_day


@dataclass
class DayChoice:
    plan: PlanResult
    preferred: str
    preferred_fits: bool
    local_date: str


@dataclass
class Placement:
    exam: object
    proposed: PlanResult
    preferred_on_selected_day: str
    selected_day_fits: bool
    selected_note: str
    alternatives: list[DayChoice] = field(default_factory=list)
    deferral: str = ""


def place_exams(
    exams,
    store,
    now: datetime,
    timezone_name: str,
    hours: dict,
    *,
    model_name: str = "balanced",
    success_reward: float | None = None,
    stress_penalty: float | None = None,
) -> list[Placement]:
    """Give the earlier exam the best fitting day, then keep later exams off that time."""
    tz = ZoneInfo(timezone_name)
    ordered = sorted(exams, key=lambda exam: (exam.exam_start, exam.course.lower(), exam.exam_name.lower()))
    reservations: list[TrackedEvent] = []
    placed: list[Placement] = []
    for exam in ordered:
        alone = _place_one(
            exam,
            store,
            now,
            tz,
            hours,
            reservations=[],
            model_name=model_name,
            success_reward=success_reward,
            stress_penalty=stress_penalty,
        )
        held = _place_one(
            exam,
            store,
            now,
            tz,
            hours,
            reservations=reservations,
            model_name=model_name,
            success_reward=success_reward,
            stress_penalty=stress_penalty,
        )
        held.deferral = _deferral(alone, held, reservations, tz)
        slot = held.proposed.feasibility[held.proposed.winner].slot
        if held.proposed.winner != "rest" and slot is not None:
            reservations.append(
                TrackedEvent(
                    event_id=f"preview-{exam.id}",
                    summary=f"{exam.course} {exam.exam_name}",
                    start=slot[0],
                    end=slot[1],
                    app_owned=False,
                )
            )
        placed.append(held)
    return placed


def _place_one(exam, store, now, tz, hours, reservations, *, model_name, success_reward, stress_penalty) -> Placement:
    from study_planner.batch import ReservedCalendar

    calendar = ReservedCalendar(store, reservations)
    days = _days(now, exam.exam_start, tz, hours)
    choices: list[DayChoice] = []
    for moment, start, end in days:
        plan = plan_study(
            _request(exam, moment, str(tz), start, end, model_name, success_reward, stress_penalty),
            calendar,
        )
        preferred = _preferred(plan)
        choices.append(
            DayChoice(
                plan=plan,
                preferred=preferred,
                preferred_fits=plan.feasibility[preferred].feasible,
                local_date=local_day(moment, tz).isoformat(),
            )
        )
    selected_key = now.astimezone(tz).date().isoformat()
    selected = next((choice for choice in choices if choice.local_date == selected_key), None)
    proposed = _best(choices)
    if selected is None:
        note = f"{selected_key} has no study hours in this weekly schedule."
        preferred_name = proposed.preferred if proposed else "rest"
        selected_fits = False
    else:
        note = _selected_note(selected, tz)
        preferred_name = selected.preferred
        selected_fits = selected.preferred_fits
    note = f"{note} {_later_utility_note(proposed, choices)}".strip()
    alternatives = [
        choice
        for choice in choices
        if proposed is not None and choice is not proposed and choice.plan.winner != "rest" and choice.plan.feasibility[choice.plan.winner].slot
    ]
    if proposed is None:
        raise ValueError(f"{exam.exam_name} has no planning day before the exam.")
    return Placement(
        exam=exam,
        proposed=proposed.plan,
        preferred_on_selected_day=preferred_name,
        selected_day_fits=selected_fits,
        selected_note=note,
        alternatives=alternatives,
    )


def _days(now: datetime, exam_start: datetime, tz: ZoneInfo, hours: dict):
    horizon = int(hours.get("horizon_days") or 7)
    origin = now.astimezone(tz)
    exam_day = exam_start.astimezone(tz).date()
    found = []
    for offset in range(horizon):
        day = origin.date() + timedelta(days=offset)
        if day > exam_day:
            break
        span = hours_for_date(hours, day)
        if span is None:
            continue
        moment = origin if offset == 0 else datetime.combine(day, span[0], tzinfo=tz)
        found.append((moment, span[0], span[1]))
    if found:
        return found
    return [(origin, time(9, 0), time(9, 1))]


def _best(choices: list[DayChoice]) -> DayChoice | None:
    """Use the earliest day the preferred action fits as one continuous block.

    A later day can have a higher utility after the days-to-exam state changes.
    Those days stay in the alternatives instead of skipping a day that already fits.
    When the preferred action never fits, use the highest-utility feasible action
    and break remaining ties toward the earlier day.
    """
    fitting = [
        choice
        for choice in choices
        if choice.preferred != "rest"
        and choice.preferred_fits
        and choice.plan.winner == choice.preferred
        and choice.plan.feasibility[choice.preferred].slot is not None
    ]
    if fitting:
        return fitting[0]
    usable = [choice for choice in choices if choice.plan.winner != "rest" and choice.plan.feasibility[choice.plan.winner].slot is not None]
    if not usable:
        return choices[0] if choices else None
    return max(
        usable,
        key=lambda choice: (
            choice.plan.inference.actions[choice.plan.winner].expected_utility,
            -choices.index(choice),
        ),
    )


def _later_utility_note(proposed: DayChoice | None, choices: list[DayChoice]) -> str:
    if proposed is None:
        return ""
    score = proposed.plan.inference.actions[proposed.plan.winner].expected_utility
    better = [
        choice
        for choice in choices
        if choice is not proposed
        and choice.plan.winner != "rest"
        and choice.plan.feasibility[choice.plan.winner].slot is not None
        and choice.plan.inference.actions[choice.plan.winner].expected_utility > score + 1e-6
    ]
    if not better:
        return ""
    best = max(better, key=lambda choice: choice.plan.inference.actions[choice.plan.winner].expected_utility)
    utility = best.plan.inference.actions[best.plan.winner].expected_utility
    return f"{best.local_date} has a higher expected utility ({utility:.2f}) after recounting the days left, and it stays in the list of open days."


def _preferred(plan: PlanResult) -> str:
    def sort_key(action: str):
        score = round(plan.inference.actions[action].expected_utility, 6)
        return (score, -TIE_BREAK_ORDER.index(action))

    return max(ACTIONS, key=sort_key)


def _selected_note(choice: DayChoice, tz: ZoneInfo) -> str:
    preferred = choice.preferred
    winner = choice.plan.winner
    if choice.preferred_fits or preferred == "rest":
        return ""
    reason = choice.plan.feasibility[preferred].reason
    text = (
        f"{ACTION_LABELS[preferred]} has the highest expected utility on {choice.local_date} "
        f"but does not fit. {reason} "
        f"{ACTION_LABELS[winner]} is the highest-utility action that fits that day."
    )
    slot = choice.plan.feasibility[winner].slot
    if slot is not None and winner != preferred:
        text += f" That day can hold {format_span(slot[0], slot[1], tz)}."
    return text


def _deferral(alone: Placement, held: Placement, reservations: list[TrackedEvent], tz: ZoneInfo) -> str:
    if not reservations:
        return ""
    left = alone.proposed.feasibility[alone.proposed.winner].slot
    right = held.proposed.feasibility[held.proposed.winner].slot
    if alone.proposed.winner == held.proposed.winner and _same_slot(left, right):
        return ""
    earlier = reservations[-1].summary
    when = format_span(left[0], left[1], tz) if left else "the earlier opening"
    return (
        f"{ACTION_LABELS[alone.proposed.winner]} at {when} was deferred because {earlier} "
        f"is scheduled first. This exam uses {ACTION_LABELS[held.proposed.winner]} in the next opening that fits."
    )


def _same_slot(left, right) -> bool:
    from study_planner.schedule import same_instant

    if left is None or right is None:
        return left is None and right is None
    return same_instant(left[0], right[0]) and same_instant(left[1], right[1])


def _request(exam, now, timezone_name, study_start, study_end, model_name, success_reward, stress_penalty) -> PlanRequest:
    concepts = tuple(ConceptInput(concept.name, concept.difficulty, concept.mastery, concept.observation) for concept in exam.concepts)
    return PlanRequest(
        exam_name=f"{exam.course} {exam.exam_name}",
        exam_key=exam.exam_key,
        exam_start=exam.exam_start,
        concepts=concepts,  # type: ignore[arg-type]
        stress=exam.stress,
        now=now,
        timezone_name=timezone_name,
        study_start=study_start,
        study_end=study_end,
        mutate=False,
        calendar_mode="preview",
        model_name=model_name,
        success_reward=success_reward,
        stress_penalty=stress_penalty,
    )


def open_options(exam, store, now, timezone_name, hours, placed_slots, *, model_name="balanced", success_reward=None, stress_penalty=None) -> list[dict]:
    """Free days for one exam after a write was refused, including blocks already saved in this batch."""
    tz = ZoneInfo(timezone_name)
    reservations = [
        TrackedEvent(
            event_id=f"placed-{index}",
            summary="Already scheduled",
            start=slot[0],
            end=slot[1],
            app_owned=False,
        )
        for index, slot in enumerate(placed_slots)
    ]
    placement = _place_one(
        exam,
        store,
        now,
        tz,
        hours,
        reservations,
        model_name=model_name,
        success_reward=success_reward,
        stress_penalty=stress_penalty,
    )
    proposed = DayChoice(
        plan=placement.proposed,
        preferred=placement.preferred_on_selected_day,
        preferred_fits=placement.selected_day_fits,
        local_date=local_day(placement.proposed.request.now, tz).isoformat(),
    )
    options = [choice_to_public(proposed, tz)]
    options.extend(choice_to_public(choice, tz) for choice in placement.alternatives)
    return options


def choice_to_public(choice: DayChoice, tz: ZoneInfo) -> dict:
    slot = choice.plan.feasibility[choice.plan.winner].slot
    return {
        "local_date": choice.local_date,
        "action": choice.plan.winner,
        "action_label": ACTION_LABELS[choice.plan.winner],
        "slot_start": slot[0].isoformat() if slot else None,
        "slot_end": slot[1].isoformat() if slot else None,
        "slot_label": format_span(slot[0], slot[1], tz) if slot else "Rest",
        "preferred_action": choice.preferred,
        "preferred_fits": choice.preferred_fits,
        "expected_utility": round(choice.plan.inference.actions[choice.plan.winner].expected_utility, 2),
        "duration_minutes": int(DURATIONS[choice.plan.winner].total_seconds() // 60) if choice.plan.winner in DURATIONS else 0,
    }

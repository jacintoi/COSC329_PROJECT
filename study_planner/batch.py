"""Plan several exams in start-time order without overlapping study blocks."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from study_planner.config import ACTION_LABELS, ACTIONS, DURATIONS
from study_planner.events import DesiredSchedule, TrackedEvent
from study_planner.inputs import ConceptInput
from study_planner.materials import TaskRecord, agenda_text, public_resource_lines
from study_planner.planner import PlanRequest, PlanResult, plan_study
from study_planner.schedule import (
    format_span,
    local_day,
    merge_intervals,
    planning_busy,
    same_instant,
)


class ReservedCalendar:
    """Show blocks already placed in this preview as busy, without writing them."""

    def __init__(self, inner, extra: list[TrackedEvent]):
        self.inner = inner
        self.extra = extra

    def busy_intervals(self, start: datetime, end: datetime):
        return list(self.inner.busy_intervals(start, end)) + _overlapping(self.extra, start, end)

    def app_events(self, exam_key: str, local_day: date):
        return self.inner.app_events(exam_key, local_day)

    def blocking_intervals(self, exam_key: str, local_day: date, start: datetime, end: datetime):
        return list(self.inner.blocking_intervals(exam_key, local_day, start, end)) + _overlapping(self.extra, start, end)

    def sync(self, desired: DesiredSchedule, *, mutate: bool):
        return self.inner.sync(desired, mutate=mutate)


def preview_batch(
    exams,
    store,
    now: datetime,
    timezone_name: str,
    study_start: time,
    study_end: time,
    *,
    hours: dict | None = None,
    model_name: str = "balanced",
    success_reward: float | None = None,
    stress_penalty: float | None = None,
) -> list[dict]:
    """Run the existing model once per exam. Earlier exams take a slot first."""
    if hours is not None:
        from study_planner.search import choice_to_public, place_exams

        tz = ZoneInfo(timezone_name)
        placements = place_exams(
            exams,
            store,
            now,
            timezone_name,
            hours,
            model_name=model_name,
            success_reward=success_reward,
            stress_penalty=stress_penalty,
        )
        blocks = []
        for index, placement in enumerate(placements, start=1):
            blocks.append(_placement_block(placement, tz, index, choice_to_public))
        return blocks
    tz = ZoneInfo(timezone_name)
    ordered = sorted(exams, key=lambda exam: (exam.exam_start, exam.course.lower(), exam.exam_name.lower()))
    reservations: list[TrackedEvent] = []
    blocks = []
    for exam in ordered:
        request = _request(exam, now, timezone_name, study_start, study_end, model_name, success_reward, stress_penalty)
        alone = plan_study(request, store)
        held = plan_study(request, ReservedCalendar(store, reservations))
        earlier = reservations[-1].summary if reservations else ""
        deferral = _deferral(alone, held, earlier, tz) if earlier else ""
        winner = held.winner
        slot = held.feasibility[winner].slot
        duration = int(DURATIONS[winner].total_seconds() // 60) if winner in DURATIONS else 0
        unfinished = [task for task in exam.tasks if not task.done]
        packed, packed_minutes = _pack(unfinished, duration)
        remaining = sum(task.minutes for task in unfinished)
        agenda = _agenda(packed, slot)
        block_id = f"{exam.id}:{winner}:{len(blocks) + 1}"
        blocks.append(
            {
                "id": block_id,
                "exam_id": exam.id,
                "exam_key": exam.exam_key,
                "course": exam.course,
                "exam_name": exam.exam_name,
                "action": winner,
                "action_label": ACTION_LABELS[winner],
                "local_date": local_day(now, tz).isoformat(),
                "slot_start": slot[0].isoformat() if slot else None,
                "slot_end": slot[1].isoformat() if slot else None,
                "slot_label": format_span(slot[0], slot[1], tz) if slot else "No study block",
                "duration_minutes": duration,
                "packed_minutes": packed_minutes,
                "remaining_minutes": remaining,
                "future_minutes": remaining - packed_minutes,
                "fits": packed_minutes <= duration,
                "agenda": agenda,
                "agenda_text": agenda_text(packed),
                "resource_text": public_resource_lines(exam.materials),
                "concepts_line": request.concepts
                and "; ".join(f"{concept.name} ({concept.difficulty}, {concept.observation})" for concept in request.concepts),
                "deferral": deferral,
                "rationale": held.choice.rationale(),
                "days_until": held.days_until,
                "days_state": held.days_state,
                "utilities": {action: round(held.inference.actions[action].expected_utility, 2) for action in ACTIONS},
            }
        )
        if winner != "rest" and slot is not None:
            reservations.append(
                TrackedEvent(
                    event_id=f"preview-{exam.id}",
                    summary=f"{exam.course} {exam.exam_name}",
                    start=slot[0],
                    end=slot[1],
                    app_owned=False,
                )
            )
    return blocks


def _placement_block(placement, tz: ZoneInfo, index: int, choice_to_public) -> dict:
    plan = placement.proposed
    exam = placement.exam
    winner = plan.winner
    slot = plan.feasibility[winner].slot
    duration = int(DURATIONS[winner].total_seconds() // 60) if winner in DURATIONS else 0
    unfinished = [task for task in exam.tasks if not task.done]
    packed, packed_minutes = _pack(unfinished, duration)
    remaining = sum(task.minutes for task in unfinished)
    request = plan.request
    preferred = placement.preferred_on_selected_day
    return {
        "id": f"{exam.id}:{winner}:{plan.days_until}:{index}",
        "exam_id": exam.id,
        "exam_key": exam.exam_key,
        "course": exam.course,
        "exam_name": exam.exam_name,
        "action": winner,
        "action_label": ACTION_LABELS[winner],
        "model_name": request.model_name,
        "local_date": local_day(request.now, tz).isoformat(),
        "slot_start": slot[0].isoformat() if slot else None,
        "slot_end": slot[1].isoformat() if slot else None,
        "slot_label": format_span(slot[0], slot[1], tz) if slot else "No study block",
        "duration_minutes": duration,
        "packed_minutes": packed_minutes,
        "remaining_minutes": remaining,
        "future_minutes": remaining - packed_minutes,
        "fits": packed_minutes <= duration,
        "agenda": _agenda(packed, slot),
        "agenda_text": agenda_text(packed),
        "resource_text": public_resource_lines(exam.materials),
        "concepts_line": "; ".join(f"{concept.name} ({concept.difficulty}, {concept.observation})" for concept in request.concepts),
        "deferral": placement.deferral,
        "rationale": plan.choice.rationale(),
        "days_until": plan.days_until,
        "days_state": plan.days_state,
        "utilities": {action: round(plan.inference.actions[action].expected_utility, 2) for action in ACTIONS},
        "p_success": round(plan.inference.actions[winner].p_success, 4),
        "p_high_stress": round(plan.inference.actions[winner].p_high_stress, 4),
        "preferred_action": preferred,
        "preferred_label": ACTION_LABELS.get(preferred, preferred),
        "preferred_fits_selected_day": placement.selected_day_fits,
        "calendar_limited": not placement.selected_day_fits and preferred != "rest",
        "selected_day_note": placement.selected_note,
        "alternatives": [choice_to_public(choice, tz) for choice in placement.alternatives],
    }


def commit_blocks(
    blocks: list[dict],
    exams_by_id: dict,
    store,
    *,
    mutate: bool = True,
    selected_ids: set[str] | None = None,
    alternatives_for=None,
) -> list[dict]:
    """Recheck each selected slot, then write. A failed write is reported for retry and is not duplicated later."""
    placed: list[tuple[datetime, datetime]] = []
    results = []
    for block in blocks:
        if selected_ids is not None and block["id"] not in selected_ids:
            continue
        exam = exams_by_id[block["exam_id"]]
        if block["action"] == "rest" or not block.get("slot_start"):
            results.append(_commit_one(block, exam, store, mutate=mutate, slot=None, placed=placed))
            continue
        slot = (_parse(block["slot_start"]), _parse(block["slot_end"]))
        local_date = date.fromisoformat(block["local_date"])
        if not slot_available(store, exam.exam_key, local_date, slot, placed):
            alternatives = alternatives_for(exam, placed) if alternatives_for else []
            results.append(
                {
                    "id": block["id"],
                    "exam_id": exam.id,
                    "exam_name": exam.exam_name,
                    "status": "conflict",
                    "operation": "conflict",
                    "event_id": None,
                    "html_link": "",
                    "alternatives": alternatives,
                    "detail": (
                        "That time is no longer free, so it was not written. "
                        "Personal events were left where they are. Choose one of the open times and schedule again."
                    ),
                }
            )
            continue
        results.append(_commit_one(block, exam, store, mutate=mutate, slot=slot, placed=placed))
    return results


def slot_available(store, exam_key: str, local_date: date, slot: tuple[datetime, datetime], extra: list[tuple[datetime, datetime]]) -> bool:
    start, end = slot
    own = [(event.start, event.end) for event in store.app_events(exam_key, local_date)]
    busy = planning_busy(
        store.busy_intervals(start, end),
        own,
        store.blocking_intervals(exam_key, local_date, start, end),
        (start, end),
    )
    busy = merge_intervals(list(busy) + list(extra))
    return not any(left < end and start < right for left, right in busy)


def _commit_one(block, exam, store, *, mutate: bool, slot, placed: list) -> dict:
    desired = DesiredSchedule(
        exam_key=exam.exam_key,
        exam_name=f"{exam.course} {exam.exam_name}",
        local_date=date.fromisoformat(block["local_date"]),
        action=block["action"],
        slot=slot,
        timezone_name=exam.timezone_name,
        concepts_line=block.get("concepts_line") or "",
        agenda_text=block.get("agenda_text") or "",
        resource_text=block.get("resource_text") or "",
    )
    try:
        change = store.sync(desired, mutate=mutate)
    except Exception as exc:
        return {
            "id": block["id"],
            "exam_id": exam.id,
            "exam_name": exam.exam_name,
            "status": "retry",
            "operation": "retry",
            "event_id": None,
            "html_link": "",
            "alternatives": [],
            "detail": f"The calendar write failed ({exc}). This block was not saved. Retry it.",
        }
    if slot is not None and change.operation in {"create", "update", "unchanged"}:
        placed.append(slot)
    status = "rest" if block["action"] == "rest" else "scheduled"
    if change.operation == "unchanged":
        status = "unchanged"
    return {
        "id": block["id"],
        "exam_id": exam.id,
        "exam_name": exam.exam_name,
        "status": status,
        "operation": change.operation,
        "event_id": change.event_id,
        "html_link": change.html_link,
        "alternatives": [],
        "detail": change.detail,
    }


def _request(
    exam,
    now: datetime,
    timezone_name: str,
    study_start: time,
    study_end: time,
    model_name: str = "balanced",
    success_reward: float | None = None,
    stress_penalty: float | None = None,
) -> PlanRequest:
    if len(exam.concepts) != 3:
        raise ValueError(f"{exam.exam_name} needs exactly three concepts.")
    concepts = tuple(
        ConceptInput(
            name=concept.name,
            difficulty=concept.difficulty,
            mastery=concept.mastery,
            observation=concept.observation,
        )
        for concept in exam.concepts
    )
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


def retarget_block(block: dict, replacement: dict, exam) -> dict:
    """Point a preview block at a chosen alternative and pack tasks into that duration."""
    updated = dict(block)
    action = str(replacement.get("action") or block["action"])
    updated["action"] = action
    updated["action_label"] = ACTION_LABELS[action]
    updated["local_date"] = replacement.get("local_date") or block["local_date"]
    updated["slot_start"] = replacement.get("slot_start")
    updated["slot_end"] = replacement.get("slot_end")
    updated["slot_label"] = replacement.get("slot_label") or block.get("slot_label")
    duration = int(DURATIONS[action].total_seconds() // 60) if action in DURATIONS else 0
    slot = None
    if updated["slot_start"] and updated["slot_end"]:
        slot = (_parse(updated["slot_start"]), _parse(updated["slot_end"]))
    packed, packed_minutes = _pack([task for task in exam.tasks if not task.done], duration)
    remaining = sum(task.minutes for task in exam.tasks if not task.done)
    updated["duration_minutes"] = duration
    updated["packed_minutes"] = packed_minutes
    updated["remaining_minutes"] = remaining
    updated["future_minutes"] = remaining - packed_minutes
    updated["fits"] = packed_minutes <= duration
    updated["agenda"] = _agenda(packed, slot)
    updated["agenda_text"] = agenda_text(packed)
    return updated


def _pack(tasks: list[TaskRecord], duration_minutes: int) -> tuple[list[TaskRecord], int]:
    packed: list[TaskRecord] = []
    used = 0
    for task in tasks:
        if task.minutes <= 0:
            continue
        if used + task.minutes <= duration_minutes:
            packed.append(task)
            used += task.minutes
    return packed, used


def _agenda(tasks: list[TaskRecord], slot: tuple[datetime, datetime] | None) -> list[dict]:
    if slot is None:
        return []
    cursor = slot[0]
    items = []
    for task in tasks:
        end = cursor + timedelta(minutes=task.minutes)
        items.append(
            {
                "task_id": task.id,
                "concept": task.concept,
                "task": task.task,
                "source": task.source,
                "minutes": task.minutes,
                "minutes_source": task.minutes_source,
                "start": cursor.isoformat(),
                "end": end.isoformat(),
                "line": task.line(),
            }
        )
        cursor = end
    return items


def _deferral(alone: PlanResult, held: PlanResult, earlier_name: str, tz: ZoneInfo) -> str:
    if alone.winner == "rest" or _same_choice(alone, held):
        return ""
    slot = alone.feasibility[alone.winner].slot
    when = format_span(slot[0], slot[1], tz) if slot else "the earlier opening"
    return (
        f"{ACTION_LABELS[alone.winner]} at {when} was deferred because {earlier_name} "
        f"is scheduled first. This exam uses {ACTION_LABELS[held.winner]} in the next opening that fits."
    )


def _same_choice(alone: PlanResult, held: PlanResult) -> bool:
    if alone.winner != held.winner:
        return False
    left = alone.feasibility[alone.winner].slot
    right = held.feasibility[held.winner].slot
    if left is None or right is None:
        return left is None and right is None
    return same_instant(left[0], right[0]) and same_instant(left[1], right[1])


def _overlapping(events: list[TrackedEvent], start: datetime, end: datetime):
    return [(event.start, event.end) for event in events if event.start < end and start < event.end]


def _parse(value: str) -> datetime:
    text = value.replace("Z", "+00:00")
    return datetime.fromisoformat(text)

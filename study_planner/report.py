"""Text reports for one plan and for the offline demo."""

from __future__ import annotations

from study_planner.bayes import OUTCOME_LABELS, OUTCOME_STATES, ActionEvaluation, outcome_utilities
from study_planner.config import ACTION_LABELS, ACTIONS, NEAR_DAY_LIMIT
from study_planner.planner import PlanResult
from study_planner.schedule import format_span


def format_plan(result: PlanResult) -> str:
    tz_name = result.request.timezone_name
    concepts = []
    for index, concept in enumerate(result.request.concepts, start=1):
        mastery = concept.mastery if concept.mastery is not None else "unobserved"
        concepts.append(f"  {index}. {concept.name}: difficulty {concept.difficulty}, mastery {mastery} ({concept.observation})")
    lines = [
        f"Exam: {result.request.exam_name}",
        f"Confirmed start: {result.request.exam_start.isoformat()}",
        (f"DaysToExam: {result.days_state} ({result.days_until} local days; near means fewer than {NEAR_DAY_LIMIT})"),
        f"CurrentStress: {result.request.stress}",
        "Concepts:",
        *concepts,
        "",
        "Inference uses pgmpy variable elimination. For each action a:",
        "  P(Outcome | difficulties, available mastery, CurrentStress, DaysToExam, Action = a)",
        "",
    ]
    for action in ACTIONS:
        evaluation = result.inference.actions[action]
        feasibility = result.feasibility[action]
        lines.append(f"{ACTION_LABELS[action]}")
        for state in OUTCOME_STATES:
            probability = evaluation.outcome_probabilities[state]
            lines.append(f"  P({OUTCOME_LABELS[state]}) = {probability:.4f}")
        lines.append(f"  P(exam success) = {evaluation.p_success:.4f}")
        lines.append(f"  P(high post-action stress) = {evaluation.p_high_stress:.4f}")
        lines.append(f"  Expected utility = {evaluation.expected_utility:.2f}")
        status = "feasible" if feasibility.feasible else "infeasible"
        lines.append(f"  Calendar: {status}. {feasibility.reason}")
        lines.append(f"  Decision: {result.choice.notes[action]}")
        lines.append("")
    lines.append(f"Chosen action: {result.winner}")
    if result.winner != "rest" and result.feasibility[result.winner].slot is not None:
        from zoneinfo import ZoneInfo

        slot = result.feasibility[result.winner].slot
        assert slot is not None
        lines.append(f"Proposed time: {format_span(slot[0], slot[1], ZoneInfo(tz_name))}")
    else:
        lines.append("Proposed time: none. Rest leaves this exam's study blocks off today's plan.")
    if result.choice.used_tie_break:
        lines.append("Tie-break: equal expected utility, so the order is rest, then light review, then intensive study.")
    lines.append(f"Target: {result.request.target_label}")
    lines.append(result.calendar_text)
    lines.append("Mastery probabilities from variable elimination:")
    for index in (1, 2, 3):
        name = f"Mastery{index}"
        probs = result.inference.mastery[name]
        concept = result.request.concepts[index - 1]
        lines.append(f"  {concept.name}: P(low) = {probs['low']:.4f}, P(high) = {probs['high']:.4f}")
    return "\n".join(lines)


def worked_example(evaluation: ActionEvaluation) -> str:
    utilities = outcome_utilities()
    lines = [
        f"Worked expected utility for {evaluation.action}, using this run's probabilities:",
    ]
    total = 0.0
    for state in OUTCOME_STATES:
        probability = evaluation.outcome_probabilities[state]
        utility = utilities[state]
        term = probability * utility
        total += term
        lines.append(f"  {probability:.4f} × {utility:.0f} = {term:.4f}    {OUTCOME_LABELS[state]}")
    lines.append(f"  Sum of probability × utility = {total:.4f}")
    shortcut = 100 * evaluation.p_success - 40 * evaluation.p_high_stress
    lines.append(
        f"  100 × P(success) − 40 × P(high post-action stress) = 100 × {evaluation.p_success:.4f} − 40 × {evaluation.p_high_stress:.4f} = {shortcut:.4f}"
    )
    lines.append(f"  Program expected utility = {evaluation.expected_utility:.4f}")
    return "\n".join(lines)

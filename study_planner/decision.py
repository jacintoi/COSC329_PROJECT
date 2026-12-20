"""Choose the highest-utility feasible action and explain the others."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from study_planner.config import (
    ACTION_LABELS,
    ACTIONS,
    EU_TIE_DECIMALS,
    TIE_BREAK_ORDER,
)


@dataclass(frozen=True)
class Feasibility:
    action: str
    feasible: bool
    reason: str
    slot: tuple[datetime, datetime] | None


@dataclass(frozen=True)
class Choice:
    winner: str
    used_tie_break: bool
    tied_actions: tuple[str, ...]
    notes: dict[str, str]

    def rationale(self) -> str:
        ordered = [self.notes[action] for action in ACTIONS]
        return " ".join(ordered)


def choose(utilities: dict[str, float], feasibility: dict[str, Feasibility]) -> Choice:
    missing = [action for action in ACTIONS if action not in utilities or action not in feasibility]
    if missing:
        raise ValueError(f"Missing decision inputs for {', '.join(missing)}.")
    if not feasibility["rest"].feasible:
        raise RuntimeError("Rest must always be feasible.")

    feasible = [action for action in ACTIONS if feasibility[action].feasible]

    def sort_key(action: str) -> tuple[float, int]:
        score = round(utilities[action], EU_TIE_DECIMALS)
        return (-score, TIE_BREAK_ORDER.index(action))

    winner = min(feasible, key=sort_key)
    winning_score = round(utilities[winner], EU_TIE_DECIMALS)
    tied = tuple(action for action in feasible if round(utilities[action], EU_TIE_DECIMALS) == winning_score)
    used_tie_break = len(tied) > 1
    notes = {
        action: _note(
            action,
            utilities[action],
            feasibility[action],
            winner,
            utilities[winner],
            used_tie_break,
            tied,
        )
        for action in ACTIONS
    }
    return Choice(
        winner=winner,
        used_tie_break=used_tie_break,
        tied_actions=tied,
        notes=notes,
    )


def _note(
    action: str,
    utility: float,
    feasibility: Feasibility,
    winner: str,
    winner_utility: float,
    used_tie_break: bool,
    tied: tuple[str, ...],
) -> str:
    label = ACTION_LABELS[action]
    score = f"{utility:.2f}"
    if action == winner and used_tie_break:
        return (
            f"{label} is selected with expected utility {score}. "
            "Feasible actions tie on expected utility, and the tie-break prefers rest, "
            "then light review, then intensive study."
        )
    if action == winner:
        return f"{label} is selected. It has the highest expected utility among feasible actions ({score})."
    if not feasibility.feasible:
        return f"{label} has expected utility {score}. It is infeasible. {feasibility.reason}"
    if used_tie_break and action in tied:
        return f"{label} ties the selected action at expected utility {score}. The tie-break prefers rest, then light review, then intensive study."
    winner_label = ACTION_LABELS[winner]
    return f"{label} is feasible, with expected utility {score}. {winner_label} is selected with expected utility {winner_utility:.2f}."

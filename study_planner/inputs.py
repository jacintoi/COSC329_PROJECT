"""Parse concepts, stress, and exam keys from CLI text."""

from __future__ import annotations

import re
from dataclasses import dataclass

from study_planner.config import (
    PRACTICE_HIGH_AT,
    SELF_HIGH_AT,
    SELF_LOW_AT,
    STRESS_HIGH_AT,
)
from study_planner.schedule import UserInputError


@dataclass(frozen=True)
class ConceptInput:
    name: str
    difficulty: str
    mastery: str | None
    observation: str


def parse_stress(text: str) -> str:
    raw = text.strip().lower()
    if raw in {"low", "high"}:
        return raw
    try:
        value = int(raw)
    except ValueError as exc:
        raise UserInputError("Stress must be low, high, or an integer from 0 to 10.") from exc
    if value < 0 or value > 10:
        raise UserInputError("A numeric stress level must be from 0 to 10.")
    return "high" if value >= STRESS_HIGH_AT else "low"


def parse_mastery_observation(text: str) -> tuple[str | None, str]:
    """Map one observation to low, high, or unobserved.

    An empty observation stays unobserved. practice:N is high at or above
    PRACTICE_HIGH_AT. self:N uses a 1–5 scale: 4–5 high, 1–2 low, and 3
    unobserved because the midpoint is not treated as evidence.
    """
    raw = text.strip()
    if raw == "":
        return None, "unobserved"
    lowered = raw.lower()
    if lowered in {"low", "high"}:
        return lowered, lowered
    if lowered.startswith("practice:"):
        try:
            score = float(lowered.split(":", 1)[1])
        except ValueError as exc:
            raise UserInputError("A practice observation uses practice:PERCENT, for example practice:82.") from exc
        if score < 0 or score > 100:
            raise UserInputError("A practice percentage must be from 0 to 100.")
        mastery = "high" if score >= PRACTICE_HIGH_AT else "low"
        return mastery, f"practice {score:g} -> {mastery}"
    if lowered.startswith("self:"):
        try:
            score = int(lowered.split(":", 1)[1])
        except ValueError as exc:
            raise UserInputError("A self-assessment uses self:1 through self:5.") from exc
        if score < 1 or score > 5:
            raise UserInputError("A self-assessment must be an integer from 1 to 5.")
        if score >= SELF_HIGH_AT:
            return "high", f"self-assessment {score} -> high"
        if score <= SELF_LOW_AT:
            return "low", f"self-assessment {score} -> low"
        return None, f"self-assessment {score} -> unobserved"
    raise UserInputError("Mastery observations are low, high, practice:PERCENT, self:1-5, or blank for no evidence.")


def parse_concept(text: str) -> ConceptInput:
    parts = text.split("|")
    if len(parts) != 3:
        raise UserInputError("Each concept uses Name|easy-or-hard|observation. Leave the observation blank when you have no evidence.")
    name, difficulty, observation = (part.strip() for part in parts)
    if not name:
        raise UserInputError("Each concept needs a name.")
    difficulty_key = difficulty.lower()
    if difficulty_key not in {"easy", "hard"}:
        raise UserInputError(f"Difficulty for {name} must be easy or hard.")
    mastery, description = parse_mastery_observation(observation)
    return ConceptInput(name=name, difficulty=difficulty_key, mastery=mastery, observation=description)


def slug_exam_key(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    slug = slug[:48]
    if not slug:
        raise UserInputError("The exam name needs at least one letter or number so it can be tracked.")
    return slug


def canvas_exam_key(course_id: str, assignment_id: str | None, quiz_id: str | None) -> str:
    course = re.sub(r"[^a-z0-9]+", "", str(course_id).lower()) or "course"
    if assignment_id:
        return f"c{course}-a{re.sub(r'[^a-z0-9]+', '', str(assignment_id).lower())}"
    if quiz_id:
        return f"c{course}-q{re.sub(r'[^a-z0-9]+', '', str(quiz_id).lower())}"
    raise UserInputError("A Canvas exam needs an assignment id or a quiz id.")

"""Concept, stress, and exam-key parsing."""

import pytest
from study_planner.inputs import canvas_exam_key, parse_concept, parse_mastery_observation, parse_stress, slug_exam_key
from study_planner.schedule import UserInputError


def test_blank_mastery_stays_unobserved():
    mastery, description = parse_mastery_observation("  ")
    assert mastery is None
    assert description == "unobserved"


def test_practice_and_self_assessment_boundaries():
    assert parse_mastery_observation("practice:70")[0] == "high"
    assert parse_mastery_observation("practice:69.9")[0] == "low"
    assert parse_mastery_observation("practice:0")[0] == "low"
    assert parse_mastery_observation("practice:100")[0] == "high"
    assert parse_mastery_observation("self:1")[0] == "low"
    assert parse_mastery_observation("self:5")[0] == "high"
    assert parse_mastery_observation("self:3")[0] is None


@pytest.mark.parametrize(
    "text",
    ["practice:abc", "practice:-1", "practice:101", "self:0", "self:6", "self:2.5", "maybe"],
)
def test_invalid_mastery_observations_are_rejected(text):
    with pytest.raises(UserInputError):
        parse_mastery_observation(text)


def test_parse_concept_requires_three_fields_and_a_name():
    parsed = parse_concept(" Search | HARD | low ")
    assert parsed.name == "Search"
    assert parsed.difficulty == "hard"
    assert parsed.mastery == "low"
    with pytest.raises(UserInputError, match="Name\\|easy-or-hard"):
        parse_concept("Search|hard")
    with pytest.raises(UserInputError, match="needs a name"):
        parse_concept("|easy|low")
    with pytest.raises(UserInputError, match="easy or hard"):
        parse_concept("Search|medium|low")


def test_numeric_stress_boundaries():
    assert parse_stress("0") == "low"
    assert parse_stress("5") == "low"
    assert parse_stress("6") == "high"
    assert parse_stress("10") == "high"
    assert parse_stress("HIGH") == "high"
    with pytest.raises(UserInputError):
        parse_stress("11")
    with pytest.raises(UserInputError):
        parse_stress("-1")
    with pytest.raises(UserInputError):
        parse_stress("tired")


def test_exam_keys_need_letters_or_numbers():
    assert slug_exam_key("Networks Midterm!") == "networks-midterm"
    with pytest.raises(UserInputError):
        slug_exam_key("@@@")
    assert canvas_exam_key("101", "4", None) == "c101-a4"
    assert canvas_exam_key("101", None, "620") == "c101-q620"
    with pytest.raises(UserInputError):
        canvas_exam_key("101", None, None)

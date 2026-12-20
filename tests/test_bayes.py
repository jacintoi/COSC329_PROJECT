"""CPT normalization, missing mastery, utility arithmetic, and the difficulty comparison."""

from study_planner.bayes import (
    OUTCOME_STATES,
    SUCCESS,
    build_model,
    evaluate,
    expected_utility_from_joint,
    get_model,
    iter_outcome_assignments,
    joint_outcome,
    outcome_utilities,
    p_high_post_stress,
    p_success,
)
from study_planner.config import P_MASTERY_HIGH


def test_model_has_ten_variables_and_checks():
    model = get_model()
    assert len(list(model.nodes())) == 10
    assert model.check_model()
    parents = {
        "Mastery1": {"Difficulty1"},
        "Mastery2": {"Difficulty2"},
        "Mastery3": {"Difficulty3"},
        "Outcome": {"Mastery1", "Mastery2", "Mastery3", "DaysToExam", "CurrentStress", "Action"},
    }
    for child, expected in parents.items():
        assert set(model.get_parents(child)) == expected
    assert set(model.get_parents("Action")) == set()


def test_every_cpt_column_sums_to_one():
    model = build_model()
    for cpd in model.get_cpds():
        values = cpd.get_values()
        for column in range(values.shape[1]):
            assert abs(float(values[:, column].sum()) - 1.0) < 1e-8


def test_joint_rows_match_independence_and_inference():
    for assignment, n_low in iter_outcome_assignments():
        expected = joint_outcome(
            n_low,
            assignment["DaysToExam"],
            assignment["CurrentStress"],
            assignment["Action"],
        )
        assert abs(sum(expected.values()) - 1.0) < 1e-8
        success = p_success(n_low, assignment["DaysToExam"], assignment["CurrentStress"], assignment["Action"])
        high = p_high_post_stress(n_low, assignment["DaysToExam"], assignment["CurrentStress"], assignment["Action"])
        assert expected["success_high_stress"] == success * high
        result = evaluate(
            difficulties=("easy", "easy", "easy"),
            masteries=(
                assignment["Mastery1"],
                assignment["Mastery2"],
                assignment["Mastery3"],
            ),
            days_to_exam=assignment["DaysToExam"],
            current_stress=assignment["CurrentStress"],
        )
        got = result.actions[assignment["Action"]].outcome_probabilities
        for state in OUTCOME_STATES:
            assert got[state] == pytest_approx(expected[state])


def test_missing_mastery_uses_difficulty_cpt():
    result = evaluate(
        difficulties=("hard", "easy", "easy"),
        masteries=("low", None, "high"),
        days_to_exam="later",
        current_stress="low",
    )
    assert result.mastery["Mastery1"]["low"] == pytest_approx(1.0)
    assert result.mastery["Mastery2"]["high"] == pytest_approx(P_MASTERY_HIGH["easy"])
    assert result.mastery["Mastery2"]["low"] == pytest_approx(1.0 - P_MASTERY_HIGH["easy"])
    assert result.mastery["Mastery3"]["high"] == pytest_approx(1.0)
    for evaluation in result.actions.values():
        assert sum(evaluation.outcome_probabilities.values()) == pytest_approx(1.0)


def test_observed_mastery_screens_off_difficulty():
    masteries = ("low", "low", "high")
    hard = evaluate(("hard", "hard", "hard"), masteries, "near", "low")
    easy = evaluate(("easy", "easy", "easy"), masteries, "near", "low")
    for action in hard.actions:
        assert hard.actions[action].expected_utility == pytest_approx(easy.actions[action].expected_utility)


def test_expected_utility_identity():
    result = evaluate(("hard", "hard", "hard"), ("low", "low", "low"), "near", "low")
    utilities = outcome_utilities()
    for evaluation in result.actions.values():
        summed = sum(evaluation.outcome_probabilities[state] * utilities[state] for state in OUTCOME_STATES)
        shortcut = 100 * evaluation.p_success - 40 * evaluation.p_high_stress
        assert evaluation.expected_utility == pytest_approx(summed)
        assert evaluation.expected_utility == pytest_approx(shortcut)
        assert evaluation.expected_utility == pytest_approx(expected_utility_from_joint(evaluation.outcome_probabilities))


def test_difficulty_comparison_changes_the_winner():
    easy = evaluate(("easy", "easy", "easy"), (None, None, None), "later", "low")
    hard = evaluate(("hard", "hard", "hard"), (None, None, None), "later", "low")
    for name in ("Mastery1", "Mastery2", "Mastery3"):
        assert easy.mastery[name]["high"] == pytest_approx(P_MASTERY_HIGH["easy"])
        assert hard.mastery[name]["high"] == pytest_approx(P_MASTERY_HIGH["hard"])
    easy_winner = max(easy.actions, key=lambda action: easy.actions[action].expected_utility)
    hard_winner = max(hard.actions, key=lambda action: hard.actions[action].expected_utility)
    assert easy_winner == "light"
    assert hard_winner == "intensive"
    assert easy.actions["light"].expected_utility > easy.actions["intensive"].expected_utility
    assert hard.actions["intensive"].expected_utility > hard.actions["light"].expected_utility


def test_success_and_stress_tables_are_interpretable():
    for days in SUCCESS:
        for stress in SUCCESS[days]:
            for n_low in range(4):
                rest = p_success(n_low, days, stress, "rest")
                light = p_success(n_low, days, stress, "light")
                intensive = p_success(n_low, days, stress, "intensive")
                assert intensive >= light >= rest
                assert p_high_post_stress(n_low, days, stress, "intensive") >= p_high_post_stress(n_low, days, stress, "light")
                assert p_high_post_stress(n_low, days, stress, "light") >= p_high_post_stress(n_low, days, stress, "rest")
                if n_low > 0:
                    assert p_success(n_low, days, stress, "rest") < p_success(n_low - 1, days, stress, "rest")
            for action in ("intensive", "light", "rest"):
                assert p_high_post_stress(0, days, "high", action) > p_high_post_stress(0, days, "low", action)
                assert p_success(0, days, "high", action) < p_success(0, days, "low", action)


def pytest_approx(value):
    import pytest

    return pytest.approx(value, abs=1e-6)

"""Discrete Bayesian network, hand-authored CPTs, and exact inference.

Exam success and high post-action stress are treated as conditionally
independent given the outcome's parents. The four joint probabilities in each
CPT row are the product of those two probabilities, so every row sums to one.
The outcome depends on the count of low-mastery concepts, which shares one
parameter row across concepts that are exchangeable given that count.
"""

from __future__ import annotations

import copy
import warnings
from dataclasses import dataclass
from functools import lru_cache
from itertools import product

warnings.filterwarnings("ignore", category=FutureWarning, module=r"pgmpy\..*")

from pgmpy.factors.discrete import TabularCPD
from pgmpy.inference import VariableElimination
from pgmpy.models import DiscreteBayesianNetwork

from study_planner.config import (
    P_MASTERY_HIGH,
    UTILITY_STRESS_PENALTY,
    UTILITY_SUCCESS,
)

DIFFICULTY_STATES = ("easy", "hard")
MASTERY_STATES = ("low", "high")
DAYS_STATES = ("near", "later")
STRESS_STATES = ("low", "high")
ACTION_STATES = ("intensive", "light", "rest")
OUTCOME_STATES = (
    "success_low_stress",
    "success_high_stress",
    "fail_low_stress",
    "fail_high_stress",
)
OUTCOME_LABELS = {
    "success_low_stress": "exam success and low post-action stress",
    "success_high_stress": "exam success and high post-action stress",
    "fail_low_stress": "no exam success and low post-action stress",
    "fail_high_stress": "no exam success and high post-action stress",
}
OUTCOME_PARENTS = (
    "Mastery1",
    "Mastery2",
    "Mastery3",
    "DaysToExam",
    "CurrentStress",
    "Action",
)

# P(exam success | days, current stress, action)[n_low], n_low = 0, 1, 2, 3.
# Rest is current preparedness. Light review helps most when one concept is weak.
# Intensive study helps most when two or three concepts are weak. A near exam
# lowers success under rest and raises the intensive-study gain once at least
# two concepts are weak. High current stress lowers success for every action.
SUCCESS: dict[str, dict[str, dict[str, tuple[float, float, float, float]]]] = {
    "later": {
        "low": {
            "rest": (0.90, 0.68, 0.42, 0.20),
            "light": (0.95, 0.84, 0.56, 0.34),
            "intensive": (0.96, 0.90, 0.78, 0.70),
        },
        "high": {
            "rest": (0.84, 0.62, 0.36, 0.16),
            "light": (0.88, 0.76, 0.50, 0.30),
            "intensive": (0.90, 0.82, 0.70, 0.62),
        },
    },
    "near": {
        "low": {
            "rest": (0.82, 0.56, 0.30, 0.12),
            "light": (0.88, 0.78, 0.52, 0.30),
            "intensive": (0.93, 0.88, 0.80, 0.76),
        },
        "high": {
            "rest": (0.76, 0.50, 0.24, 0.08),
            "light": (0.80, 0.70, 0.46, 0.26),
            "intensive": (0.86, 0.80, 0.72, 0.66),
        },
    },
}

# P(high post-action stress | days, current stress, action)[n_low].
# Intensive study adds the most stress, light review adds some, and rest leaves
# stress low. High current stress and a near exam raise every entry. Resting
# close to the exam adds a little worry as the number of weak concepts grows.
POST_STRESS: dict[str, dict[str, dict[str, tuple[float, float, float, float]]]] = {
    "later": {
        "low": {
            "rest": (0.08, 0.10, 0.12, 0.14),
            "light": (0.26, 0.28, 0.32, 0.36),
            "intensive": (0.58, 0.62, 0.66, 0.72),
        },
        "high": {
            "rest": (0.30, 0.32, 0.36, 0.40),
            "light": (0.50, 0.52, 0.56, 0.60),
            "intensive": (0.80, 0.84, 0.88, 0.92),
        },
    },
    "near": {
        "low": {
            "rest": (0.16, 0.20, 0.26, 0.32),
            "light": (0.34, 0.36, 0.42, 0.46),
            "intensive": (0.68, 0.72, 0.76, 0.80),
        },
        "high": {
            "rest": (0.40, 0.44, 0.50, 0.56),
            "light": (0.58, 0.60, 0.66, 0.70),
            "intensive": (0.88, 0.90, 0.94, 0.96),
        },
    },
}


def outcome_utilities(
    success_reward: float | None = None,
    stress_penalty: float | None = None,
) -> dict[str, float]:
    reward = float(UTILITY_SUCCESS if success_reward is None else success_reward)
    penalty = float(UTILITY_STRESS_PENALTY if stress_penalty is None else stress_penalty)
    return {
        "success_low_stress": reward,
        "success_high_stress": reward - penalty,
        "fail_low_stress": 0.0,
        "fail_high_stress": -penalty,
    }


def p_success(n_low: int, days: str, stress: str, action: str) -> float:
    return SUCCESS[days][stress][action][n_low]


def p_high_post_stress(n_low: int, days: str, stress: str, action: str) -> float:
    return POST_STRESS[days][stress][action][n_low]


def joint_outcome(n_low: int, days: str, stress: str, action: str) -> dict[str, float]:
    """Product joint under conditional independence of success and post-action stress."""
    success = p_success(n_low, days, stress, action)
    high_stress = p_high_post_stress(n_low, days, stress, action)
    return {
        "success_low_stress": success * (1.0 - high_stress),
        "success_high_stress": success * high_stress,
        "fail_low_stress": (1.0 - success) * (1.0 - high_stress),
        "fail_high_stress": (1.0 - success) * high_stress,
    }


def expected_utility_from_joint(
    probabilities: dict[str, float],
    success_reward: float | None = None,
    stress_penalty: float | None = None,
) -> float:
    utilities = outcome_utilities(success_reward, stress_penalty)
    return sum(probabilities[state] * utilities[state] for state in OUTCOME_STATES)


def iter_outcome_assignments():
    """Yield parent assignments in TabularCPD column order, then the low-mastery count."""
    state_lists = (
        MASTERY_STATES,
        MASTERY_STATES,
        MASTERY_STATES,
        DAYS_STATES,
        STRESS_STATES,
        ACTION_STATES,
    )
    for values in product(*state_lists):
        assignment = dict(zip(OUTCOME_PARENTS, values))
        n_low = sum(assignment[name] == "low" for name in ("Mastery1", "Mastery2", "Mastery3"))
        yield assignment, n_low


def _root_cpd(name: str, states: tuple[str, ...], probabilities: tuple[float, ...]) -> TabularCPD:
    probs = list(probabilities)
    drift = 1.0 - sum(probs)
    probs[-1] = probs[-1] + drift
    return TabularCPD(
        variable=name,
        variable_card=len(states),
        values=[[probability] for probability in probs],
        state_names={name: list(states)},
    )


def _mastery_cpd(index: int) -> TabularCPD:
    variable = f"Mastery{index}"
    difficulty = f"Difficulty{index}"
    p_high_easy = P_MASTERY_HIGH["easy"]
    p_high_hard = P_MASTERY_HIGH["hard"]
    return TabularCPD(
        variable=variable,
        variable_card=2,
        values=[
            [1.0 - p_high_easy, 1.0 - p_high_hard],
            [p_high_easy, p_high_hard],
        ],
        evidence=[difficulty],
        evidence_card=[2],
        state_names={variable: list(MASTERY_STATES), difficulty: list(DIFFICULTY_STATES)},
    )


def _outcome_cpd(success_table=None, stress_table=None) -> TabularCPD:
    success_table = SUCCESS if success_table is None else success_table
    stress_table = POST_STRESS if stress_table is None else stress_table
    columns: dict[str, list[float]] = {state: [] for state in OUTCOME_STATES}
    for assignment, n_low in iter_outcome_assignments():
        joint = _joint_from_tables(
            success_table,
            stress_table,
            n_low,
            assignment["DaysToExam"],
            assignment["CurrentStress"],
            assignment["Action"],
        )
        total = sum(joint.values())
        adjusted = dict(joint)
        adjusted["fail_high_stress"] += 1.0 - total
        for state in OUTCOME_STATES:
            columns[state].append(adjusted[state])
    if len(columns["success_low_stress"]) != 96:
        raise RuntimeError("The outcome CPT must have 96 parent columns.")
    state_names = {
        "Outcome": list(OUTCOME_STATES),
        "Mastery1": list(MASTERY_STATES),
        "Mastery2": list(MASTERY_STATES),
        "Mastery3": list(MASTERY_STATES),
        "DaysToExam": list(DAYS_STATES),
        "CurrentStress": list(STRESS_STATES),
        "Action": list(ACTION_STATES),
    }
    return TabularCPD(
        variable="Outcome",
        variable_card=len(OUTCOME_STATES),
        values=[columns[state] for state in OUTCOME_STATES],
        evidence=list(OUTCOME_PARENTS),
        evidence_card=[2, 2, 2, 2, 2, 3],
        state_names=state_names,
    )


def network_edges() -> list[tuple[str, str]]:
    """The edges the planner actually builds. The website reads this list."""
    edges = [(f"Difficulty{index}", f"Mastery{index}") for index in (1, 2, 3)]
    edges.extend((parent, "Outcome") for parent in OUTCOME_PARENTS)
    return edges


def build_model(model_name: str = "balanced") -> DiscreteBayesianNetwork:
    success_table, stress_table = tables_for(model_name)
    model = DiscreteBayesianNetwork(network_edges())
    cpds = [
        _root_cpd("Difficulty1", DIFFICULTY_STATES, (0.5, 0.5)),
        _root_cpd("Difficulty2", DIFFICULTY_STATES, (0.5, 0.5)),
        _root_cpd("Difficulty3", DIFFICULTY_STATES, (0.5, 0.5)),
        _root_cpd("DaysToExam", DAYS_STATES, (0.5, 0.5)),
        _root_cpd("CurrentStress", STRESS_STATES, (0.5, 0.5)),
        # Placeholder prior required by the library. Decisions set Action as evidence.
        _root_cpd("Action", ACTION_STATES, (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0)),
        _mastery_cpd(1),
        _mastery_cpd(2),
        _mastery_cpd(3),
        _outcome_cpd(success_table, stress_table),
    ]
    model.add_cpds(*cpds)
    if not model.check_model():
        raise RuntimeError("The Bayesian network failed pgmpy's model check.")
    return model


@lru_cache(maxsize=4)
def get_model(model_name: str = "balanced") -> DiscreteBayesianNetwork:
    return build_model(model_name)


@lru_cache(maxsize=4)
def get_engine(model_name: str = "balanced") -> VariableElimination:
    return VariableElimination(get_model(model_name))


def _factor_probabilities(factor, variable: str) -> dict[str, float]:
    names = [str(name) for name in factor.state_names[variable]]
    raw = [float(value) for value in factor.values.reshape(-1)]
    if len(raw) != len(names):
        raise RuntimeError(f"Unexpected inference shape for {variable}: {getattr(factor.values, 'shape', None)}")
    return dict(zip(names, raw))


def _query(variables: list[str], evidence: dict[str, str], model_name: str = "balanced") -> dict[str, float]:
    factor = get_engine(model_name).query(variables=variables, evidence=evidence, show_progress=False)
    return _factor_probabilities(factor, variables[0])


@dataclass(frozen=True)
class ActionEvaluation:
    action: str
    outcome_probabilities: dict[str, float]
    p_success: float
    p_high_stress: float
    expected_utility: float


@dataclass(frozen=True)
class InferenceResult:
    mastery: dict[str, dict[str, float]]
    actions: dict[str, ActionEvaluation]


def evaluate(
    difficulties: tuple[str, str, str],
    masteries: tuple[str | None, str | None, str | None],
    days_to_exam: str,
    current_stress: str,
    model_name: str = "balanced",
    success_reward: float | None = None,
    stress_penalty: float | None = None,
) -> InferenceResult:
    """Query variable elimination once per action, with that action set as evidence."""
    tables_for(model_name)
    _validate_query(difficulties, masteries, days_to_exam, current_stress)
    base_evidence = {
        "Difficulty1": difficulties[0],
        "Difficulty2": difficulties[1],
        "Difficulty3": difficulties[2],
        "DaysToExam": days_to_exam,
        "CurrentStress": current_stress,
    }
    for index, mastery in enumerate(masteries, start=1):
        if mastery is not None:
            base_evidence[f"Mastery{index}"] = mastery

    mastery_probabilities: dict[str, dict[str, float]] = {}
    for index, mastery in enumerate(masteries, start=1):
        name = f"Mastery{index}"
        if mastery is None:
            mastery_probabilities[name] = _query([name], base_evidence, model_name)
        else:
            mastery_probabilities[name] = {
                "low": 1.0 if mastery == "low" else 0.0,
                "high": 1.0 if mastery == "high" else 0.0,
            }

    actions: dict[str, ActionEvaluation] = {}
    for action in ACTION_STATES:
        evidence = dict(base_evidence)
        evidence["Action"] = action
        probabilities = _query(["Outcome"], evidence, model_name)
        p_success_value = probabilities["success_low_stress"] + probabilities["success_high_stress"]
        p_high = probabilities["success_high_stress"] + probabilities["fail_high_stress"]
        actions[action] = ActionEvaluation(
            action=action,
            outcome_probabilities=probabilities,
            p_success=p_success_value,
            p_high_stress=p_high,
            expected_utility=expected_utility_from_joint(probabilities, success_reward, stress_penalty),
        )
    return InferenceResult(mastery=mastery_probabilities, actions=actions)


def _validate_query(difficulties, masteries, days_to_exam: str, current_stress: str) -> None:
    if len(difficulties) != 3 or len(masteries) != 3:
        raise ValueError("The network expects exactly three concepts.")
    for difficulty in difficulties:
        if difficulty not in DIFFICULTY_STATES:
            raise ValueError("Difficulty must be easy or hard.")
    for mastery in masteries:
        if mastery is not None and mastery not in MASTERY_STATES:
            raise ValueError("Observed mastery must be low or high.")
    if days_to_exam not in DAYS_STATES:
        raise ValueError("DaysToExam must be near or later.")
    if current_stress not in STRESS_STATES:
        raise ValueError("CurrentStress must be low or high.")


def _joint_from_tables(success_table, stress_table, n_low: int, days: str, stress: str, action: str) -> dict[str, float]:
    success = success_table[days][stress][action][n_low]
    high_stress = stress_table[days][stress][action][n_low]
    return {
        "success_low_stress": success * (1.0 - high_stress),
        "success_high_stress": success * high_stress,
        "fail_low_stress": (1.0 - success) * (1.0 - high_stress),
        "fail_high_stress": (1.0 - success) * high_stress,
    }


MODEL_LABELS = {
    "balanced": "Balanced",
    "exam_focus": "Exam Focus",
    "stress_sensitive": "Stress-Sensitive",
}


def tables_for(model_name: str):
    """Return the success and post-stress tables for one named model.

    Balanced is the original hand-authored table. Exam Focus raises intensive
    success by 0.08 when the exam is near and at least one concept is low
    mastery, capped at 0.97, and never below light review. Stress-Sensitive
    raises the chance of high stress after intensive study by 0.12 when current
    stress is already high, capped at 0.99. Utility weights are not part of
    these tables.
    """
    if model_name == "balanced":
        return SUCCESS, POST_STRESS
    if model_name == "exam_focus":
        return _exam_focus_success(), POST_STRESS
    if model_name == "stress_sensitive":
        return SUCCESS, _stress_sensitive_post()
    raise ValueError(f"Unknown model {model_name}.")


def _exam_focus_success():
    updated = copy.deepcopy(SUCCESS)
    for level in ("low", "high"):
        current = list(updated["near"][level]["intensive"])
        light = updated["near"][level]["light"]
        for index in (1, 2, 3):
            current[index] = min(0.97, round(current[index] + 0.08, 2))
            current[index] = max(current[index], light[index])
        updated["near"][level]["intensive"] = tuple(current)
    return updated


def _stress_sensitive_post():
    updated = copy.deepcopy(POST_STRESS)
    for days in ("near", "later"):
        updated[days]["high"]["intensive"] = tuple(min(0.99, round(value + 0.12, 2)) for value in updated[days]["high"]["intensive"])
    return updated


NODE_COPY = {
    "Difficulty1": "How hard concept 1 is. You set this. It affects mastery only when mastery is not observed.",
    "Difficulty2": "How hard concept 2 is. You set this. It affects mastery only when mastery is not observed.",
    "Difficulty3": "How hard concept 3 is. You set this. It affects mastery only when mastery is not observed.",
    "Mastery1": "Whether concept 1 is in a low or high mastery state. Entered evidence fixes it. Otherwise it is inferred from difficulty.",
    "Mastery2": "Whether concept 2 is in a low or high mastery state. Entered evidence fixes it. Otherwise it is inferred from difficulty.",
    "Mastery3": "Whether concept 3 is in a low or high mastery state. Entered evidence fixes it. Otherwise it is inferred from difficulty.",
    "DaysToExam": "Near when the exam is today, tomorrow, or the day after. Later when three or more local days remain. Recalculated for each candidate day.",
    "CurrentStress": "Your stress before studying. High current stress lowers success and raises the chance of high stress afterward.",
    "Action": "The candidate being scored, not a variable the model averages over. Intensive study is one 5-hour block, light review is one 1-hour block, and rest adds no block.",
    "Outcome": "The joint of passing the exam and whether stress is high after the action. Those two parts are treated as independent given the parents, so each row is their product.",
}


def describe_network(model_name: str = "balanced") -> dict:
    success_table, stress_table = tables_for(model_name)
    parents: dict[str, list[str]] = {
        child: []
        for child in (
            "Difficulty1",
            "Difficulty2",
            "Difficulty3",
            "DaysToExam",
            "CurrentStress",
            "Action",
            "Mastery1",
            "Mastery2",
            "Mastery3",
            "Outcome",
        )
    }
    for parent, child in network_edges():
        parents[child].append(parent)
    nodes = []
    for name in (
        "Difficulty1",
        "Difficulty2",
        "Difficulty3",
        "Mastery1",
        "Mastery2",
        "Mastery3",
        "DaysToExam",
        "CurrentStress",
        "Action",
        "Outcome",
    ):
        nodes.append(
            {
                "id": name,
                "role": _role(name),
                "meaning": NODE_COPY[name],
                "states": list(_states(name)),
                "parents": parents[name],
                "cpt": _cpt_for(name, success_table, stress_table),
            }
        )
    return {
        "model": model_name,
        "label": MODEL_LABELS[model_name],
        "summary": _model_summary(model_name),
        "utility": {
            "success_reward": UTILITY_SUCCESS,
            "stress_penalty": UTILITY_STRESS_PENALTY,
            "formula": "EU = success reward × P(pass) − stress penalty × P(high stress afterward)",
        },
        "nodes": nodes,
        "edges": [{"source": source, "target": target} for source, target in network_edges()],
    }


def explain_scenario(
    difficulties,
    masteries,
    days_to_exam: str,
    current_stress: str,
    *,
    model_name: str = "balanced",
    success_reward: float | None = None,
    stress_penalty: float | None = None,
    concept_names: tuple[str, str, str] | None = None,
    infeasible: dict[str, str] | None = None,
) -> dict:
    result = evaluate(
        difficulties,
        masteries,
        days_to_exam,
        current_stress,
        model_name=model_name,
        success_reward=success_reward,
        stress_penalty=stress_penalty,
    )
    utilities = outcome_utilities(success_reward, stress_penalty)
    names = concept_names or ("Concept 1", "Concept 2", "Concept 3")
    preferred = max(ACTION_STATES, key=lambda action: result.actions[action].expected_utility)
    actions = []
    for action in ACTION_STATES:
        evaluation = result.actions[action]
        terms = []
        for state in OUTCOME_STATES:
            probability = evaluation.outcome_probabilities[state]
            utility = utilities[state]
            terms.append(
                {
                    "state": state,
                    "label": OUTCOME_LABELS[state],
                    "probability": round(probability, 4),
                    "utility": utility,
                    "product": round(probability * utility, 4),
                }
            )
        actions.append(
            {
                "action": action,
                "label": _action_label(action),
                "p_success": round(evaluation.p_success, 4),
                "p_high_stress": round(evaluation.p_high_stress, 4),
                "expected_utility": round(evaluation.expected_utility, 4),
                "preferred": action == preferred,
                "calendar_blocked": bool(infeasible and infeasible.get(action)),
                "calendar_note": (infeasible or {}).get(action, ""),
                "terms": terms,
                "shortcut": (
                    f"{utilities['success_low_stress']:.0f} × {evaluation.p_success:.4f} "
                    f"− {abs(utilities['fail_high_stress']):.0f} × {evaluation.p_high_stress:.4f} "
                    f"= {evaluation.expected_utility:.4f}"
                ),
            }
        )
    observed = []
    inferred = []
    for index, name in enumerate(names):
        mastery = masteries[index]
        if mastery is None:
            marginal = result.mastery[f"Mastery{index + 1}"]
            inferred.append(f"{name} mastery was not observed. Difficulty {difficulties[index]} implies P(high mastery) = {marginal['high']:.2f}.")
        else:
            observed.append(f"{name} mastery is {mastery} and difficulty is {difficulties[index]}.")
    observed.append(f"Days to exam are {days_to_exam}.")
    observed.append(f"Current stress is {current_stress}.")
    blocked = [item for item in actions if item["preferred"] and item["calendar_blocked"]]
    plain = (
        f"{MODEL_LABELS[model_name]} uses the evidence above. "
        + (" ".join(inferred) + " " if inferred else "All three mastery states were observed, so difficulty does not affect the outcome. ")
        + f"The highest expected utility is {_action_label(preferred)} "
        + f"({result.actions[preferred].expected_utility:.2f}). "
        + "Passing adds the success reward. High stress afterward subtracts the stress penalty. "
        + (
            f"{_action_label(preferred)} is what the probabilities prefer, but the calendar cannot fit it. {blocked[0]['calendar_note']}"
            if blocked
            else "The comparison below includes the 5-hour intensive block, the 1-hour light review, and rest."
        )
    )
    return {
        "model": model_name,
        "label": MODEL_LABELS[model_name],
        "preferred_action": preferred,
        "plain": plain,
        "observed": observed,
        "inferred": inferred,
        "mastery": {f"Mastery{index}": {key: round(value, 4) for key, value in result.mastery[f"Mastery{index}"].items()} for index in (1, 2, 3)},
        "actions": actions,
        "utility": outcome_utilities(success_reward, stress_penalty),
    }


def _role(name: str) -> str:
    if name.startswith("Difficulty") or name in {"DaysToExam", "CurrentStress"}:
        return "observed"
    if name.startswith("Mastery"):
        return "inferred"
    if name == "Action":
        return "action"
    return "outcome"


def _states(name: str):
    if name.startswith("Difficulty"):
        return DIFFICULTY_STATES
    if name.startswith("Mastery"):
        return MASTERY_STATES
    if name == "DaysToExam":
        return DAYS_STATES
    if name == "CurrentStress":
        return STRESS_STATES
    if name == "Action":
        return ACTION_STATES
    return OUTCOME_STATES


def _cpt_for(name: str, success_table, stress_table) -> dict:
    if name.startswith("Difficulty") or name in {"DaysToExam", "CurrentStress"}:
        return {"kind": "prior", "rows": [{"state": state, "probability": 0.5} for state in _states(name)]}
    if name == "Action":
        return {
            "kind": "prior",
            "note": "This prior is only a placeholder. Each decision fixes the action as evidence.",
            "rows": [{"state": state, "probability": round(1 / 3, 4)} for state in ACTION_STATES],
        }
    if name.startswith("Mastery"):
        return {
            "kind": "conditional",
            "given": "difficulty",
            "rows": [
                {"difficulty": "easy", "low": round(1 - P_MASTERY_HIGH["easy"], 2), "high": P_MASTERY_HIGH["easy"]},
                {"difficulty": "hard", "low": round(1 - P_MASTERY_HIGH["hard"], 2), "high": P_MASTERY_HIGH["hard"]},
            ],
        }
    return {
        "kind": "outcome",
        "note": "Each of the four outcome probabilities is P(pass) × P(stress) or its complement. Rows are n_low = 0, 1, 2, 3.",
        "success": _jsonify(success_table),
        "post_stress": _jsonify(stress_table),
    }


def _jsonify(value):
    if isinstance(value, tuple):
        return [_jsonify(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonify(item) for key, item in value.items()}
    return value


def _model_summary(model_name: str) -> str:
    if model_name == "exam_focus":
        return (
            "Same network as Balanced. When the exam is near and at least one concept has low mastery, "
            "intensive study is 0.08 more likely to lead to a pass, capped at 0.97."
        )
    if model_name == "stress_sensitive":
        return (
            "Same network as Balanced. When current stress is already high, intensive study is 0.12 more likely to leave stress high afterward, capped at 0.99."
        )
    return "The original hand-authored probabilities. Light review helps most when one concept is weak. Intensive study helps most when two or three are weak."


def _action_label(action: str) -> str:
    from study_planner.config import ACTION_LABELS

    return ACTION_LABELS[action]

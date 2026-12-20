"""Execute Bayesian-network validation, scenarios, and sampling experiments.

All numbers written to reports/results.json and reports/figures/ come from this
script. The study planner uses exact variable elimination. Sampling is a
separate Monte Carlo check of the same CPTs.
"""

from __future__ import annotations

import json
import math
import sys
import time
import tracemalloc
from pathlib import Path


def process_working_set_bytes() -> int | None:
    """Return the current process working set on Windows, if available."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(ProcessMemoryCounters)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    handle = kernel32.GetCurrentProcess()
    ok = psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
    if not ok:
        return None
    return int(counters.WorkingSetSize)

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from pgmpy.factors.discrete import TabularCPD
from pgmpy.inference import BeliefPropagation, VariableElimination

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from study_planner.bayes import (
    ACTION_STATES,
    OUTCOME_PARENTS,
    OUTCOME_STATES,
    POST_STRESS,
    SUCCESS,
    build_model,
    evaluate,
    expected_utility_from_joint,
    get_engine,
    get_model,
    iter_outcome_assignments,
    joint_outcome,
    outcome_utilities,
    p_high_post_stress,
    p_success,
    tables_for,
)
from study_planner.config import P_MASTERY_HIGH, UTILITY_STRESS_PENALTY, UTILITY_SUCCESS

ROOT = Path(__file__).resolve().parents[1]
FIGURES = ROOT / "reports" / "figures"
RESULTS = ROOT / "reports" / "results.json"
SEED = 329
SAMPLE_SIZES = (100, 1_000, 10_000, 100_000)
ABS_TOL = 1e-8


def _ok(error: float, tol: float = ABS_TOL) -> str:
    return "pass" if abs(error) <= tol else "fail"


def _mae(errors: list[float]) -> float:
    return float(np.mean(np.abs(errors))) if errors else 0.0


def _rmse(errors: list[float]) -> float:
    return float(np.sqrt(np.mean(np.square(errors)))) if errors else 0.0


def validate_mathematics() -> dict:
    model = build_model("balanced")
    column_errors = []
    cpd_summaries = []
    for cpd in model.get_cpds():
        values = np.asarray(cpd.get_values(), dtype=float)
        sums = values.sum(axis=0)
        max_error = float(np.max(np.abs(sums - 1.0)))
        column_errors.append(max_error)
        cpd_summaries.append(
            {
                "variable": str(cpd.variable),
                "columns": int(values.shape[1]),
                "max_abs_column_sum_error": max_error,
                "status": _ok(max_error),
            }
        )

    joint_errors = []
    independence_errors = []
    inference_errors = []
    eu_manual = []
    eu_program = []
    reference_rows = []
    for assignment, n_low in iter_outcome_assignments():
        joint = joint_outcome(
            n_low,
            assignment["DaysToExam"],
            assignment["CurrentStress"],
            assignment["Action"],
        )
        joint_sum_error = abs(sum(joint.values()) - 1.0)
        joint_errors.append(joint_sum_error)
        success = p_success(n_low, assignment["DaysToExam"], assignment["CurrentStress"], assignment["Action"])
        high = p_high_post_stress(n_low, assignment["DaysToExam"], assignment["CurrentStress"], assignment["Action"])
        independence_errors.append(abs(joint["success_high_stress"] - success * high))
        result = evaluate(
            difficulties=("easy", "easy", "easy"),
            masteries=(assignment["Mastery1"], assignment["Mastery2"], assignment["Mastery3"]),
            days_to_exam=assignment["DaysToExam"],
            current_stress=assignment["CurrentStress"],
        )
        inferred = result.actions[assignment["Action"]].outcome_probabilities
        for state in OUTCOME_STATES:
            inference_errors.append(abs(inferred[state] - joint[state]))
        manual_eu = expected_utility_from_joint(joint)
        program_eu = result.actions[assignment["Action"]].expected_utility
        eu_manual.append(manual_eu)
        eu_program.append(program_eu)
        if assignment["Mastery1"] == assignment["Mastery2"] == assignment["Mastery3"] == "low" and assignment[
            "DaysToExam"
        ] == "near" and assignment["CurrentStress"] == "low" and assignment["Action"] == "intensive":
            reference_rows.append(
                {
                    "assignment": assignment,
                    "n_low": n_low,
                    "joint": joint,
                    "manual_eu": manual_eu,
                    "program_eu": program_eu,
                    "p_success": success,
                    "p_high_stress": high,
                }
            )

    engine = get_engine("balanced")
    prior_mastery = engine.query(["Mastery1"], evidence={}, show_progress=False)
    prior_high = float(prior_mastery.values[list(prior_mastery.state_names["Mastery1"]).index("high")])
    manual_prior_high = 0.5 * P_MASTERY_HIGH["easy"] + 0.5 * P_MASTERY_HIGH["hard"]
    posterior_easy = engine.query(["Mastery1"], evidence={"Difficulty1": "easy"}, show_progress=False)
    posterior_easy_high = float(posterior_easy.values[list(posterior_easy.state_names["Mastery1"]).index("high")])
    posterior_hard = engine.query(["Mastery1"], evidence={"Difficulty1": "hard"}, show_progress=False)
    posterior_hard_high = float(posterior_hard.values[list(posterior_hard.state_names["Mastery1"]).index("high")])

    # Bayes: P(D=easy | M=high) = P(M=high | D=easy) P(D=easy) / P(M=high)
    bayes_easy_given_high = (P_MASTERY_HIGH["easy"] * 0.5) / manual_prior_high
    inferred_d = engine.query(["Difficulty1"], evidence={"Mastery1": "high"}, show_progress=False)
    inferred_easy = float(inferred_d.values[list(inferred_d.state_names["Difficulty1"]).index("easy")])

    ve = VariableElimination(model)
    bp = BeliefPropagation(model)
    evidence = {
        "Difficulty1": "hard",
        "Difficulty2": "hard",
        "Difficulty3": "hard",
        "Mastery1": "low",
        "Mastery2": "low",
        "Mastery3": "low",
        "DaysToExam": "near",
        "CurrentStress": "low",
        "Action": "intensive",
    }
    ve_factor = ve.query(["Outcome"], evidence=evidence, show_progress=False)
    bp_factor = bp.query(["Outcome"], evidence=evidence, show_progress=False)
    ve_probs = {state: float(ve_factor.values[index]) for index, state in enumerate(ve_factor.state_names["Outcome"])}
    bp_probs = {state: float(bp_factor.values[index]) for index, state in enumerate(bp_factor.state_names["Outcome"])}
    algorithm_errors = [abs(ve_probs[state] - bp_probs[state]) for state in OUTCOME_STATES]

    invalid = {"raised": False, "message": ""}
    try:
        bad = TabularCPD("Probe", 2, [[0.7], [0.7]])
        invalid["raised"] = not bool(np.isclose(np.asarray(bad.values).sum(), 1.0))
        invalid["message"] = f"column sum {float(np.asarray(bad.values).sum()):.4f}"
        try:
            bad.get_values()
            from pgmpy.models import DiscreteBayesianNetwork

            probe = DiscreteBayesianNetwork([("Probe", "Child")])
            child = TabularCPD("Child", 2, [[0.5, 0.5], [0.5, 0.5]], evidence=["Probe"], evidence_card=[2])
            probe.add_cpds(bad, child)
            invalid["model_check"] = bool(probe.check_model())
        except Exception as exc:  # noqa: BLE001
            invalid["model_check"] = False
            invalid["message"] = f"{invalid['message']}; {exc}"
    except Exception as exc:  # noqa: BLE001
        invalid["raised"] = True
        invalid["message"] = str(exc)
        invalid["model_check"] = False

    eu_errors = [program - manual for program, manual in zip(eu_program, eu_manual, strict=True)]
    return {
        "cpd_normalization": cpd_summaries,
        "max_cpd_column_sum_error": max(column_errors),
        "joint_rows_checked": len(joint_errors),
        "max_joint_sum_error": max(joint_errors),
        "max_independence_product_error": max(independence_errors),
        "max_inference_vs_joint_error": max(inference_errors),
        "inference_mae": _mae(inference_errors),
        "inference_rmse": _rmse(inference_errors),
        "eu_mae": _mae(eu_errors),
        "eu_rmse": _rmse(eu_errors),
        "eu_max_abs_error": max(abs(value) for value in eu_errors),
        "reference_intensive_near_low": reference_rows[0] if reference_rows else {},
        "prior_mastery1_high": {"manual": manual_prior_high, "inferred": prior_high, "error": prior_high - manual_prior_high},
        "posterior_mastery1_high_given_easy": {
            "manual": P_MASTERY_HIGH["easy"],
            "inferred": posterior_easy_high,
            "error": posterior_easy_high - P_MASTERY_HIGH["easy"],
        },
        "posterior_mastery1_high_given_hard": {
            "manual": P_MASTERY_HIGH["hard"],
            "inferred": posterior_hard_high,
            "error": posterior_hard_high - P_MASTERY_HIGH["hard"],
        },
        "bayes_difficulty_easy_given_mastery_high": {
            "manual": bayes_easy_given_high,
            "inferred": inferred_easy,
            "error": inferred_easy - bayes_easy_given_high,
        },
        "variable_elimination_vs_belief_propagation": {
            "ve": ve_probs,
            "bp": bp_probs,
            "max_abs_error": max(algorithm_errors),
            "status": _ok(max(algorithm_errors), 1e-8),
        },
        "invalid_distribution": invalid,
        "utilities": outcome_utilities(),
    }


def _winner(result) -> str:
    return max(result.actions, key=lambda action: result.actions[action].expected_utility)


def run_scenarios() -> list[dict]:
    scenarios = []

    def record(name, inputs, expected, actual, error, status, notes=""):
        scenarios.append(
            {
                "name": name,
                "input": inputs,
                "expected": expected,
                "actual": actual,
                "numerical_error": error,
                "status": status,
                "notes": notes,
            }
        )

    normal = evaluate(("hard", "hard", "hard"), ("low", "low", "low"), "near", "low")
    record(
        "Normal operating conditions",
        {"difficulties": ["hard", "hard", "hard"], "masteries": ["low", "low", "low"], "days": "near", "stress": "low"},
        {"p_success_intensive": 0.76, "winner": "intensive", "eu_intensive": 44.0},
        {
            "p_success_intensive": normal.actions["intensive"].p_success,
            "winner": _winner(normal),
            "eu_intensive": normal.actions["intensive"].expected_utility,
            "eu_light": normal.actions["light"].expected_utility,
            "eu_rest": normal.actions["rest"].expected_utility,
        },
        abs(normal.actions["intensive"].p_success - 0.76),
        "pass" if abs(normal.actions["intensive"].p_success - 0.76) < 1e-9 and _winner(normal) == "intensive" else "fail",
        "Matches the README worked example: P(success)=0.76 and EU=44.",
    )

    missing = evaluate(("hard", "easy", "easy"), (None, None, None), "later", "low")
    record(
        "Missing observations",
        {"difficulties": ["hard", "easy", "easy"], "masteries": [None, None, None], "days": "later", "stress": "low"},
        {"mastery1_high": 0.25, "mastery2_high": 0.80, "mastery3_high": 0.80},
        {
            "mastery1_high": missing.mastery["Mastery1"]["high"],
            "mastery2_high": missing.mastery["Mastery2"]["high"],
            "mastery3_high": missing.mastery["Mastery3"]["high"],
            "winner": _winner(missing),
        },
        max(
            abs(missing.mastery["Mastery1"]["high"] - 0.25),
            abs(missing.mastery["Mastery2"]["high"] - 0.80),
            abs(missing.mastery["Mastery3"]["high"] - 0.80),
        ),
        "pass"
        if abs(missing.mastery["Mastery1"]["high"] - 0.25) < 1e-9 and abs(missing.mastery["Mastery2"]["high"] - 0.80) < 1e-9
        else "fail",
        "Unobserved mastery is inferred from difficulty.",
    )

    conflict_hard = evaluate(("hard", "hard", "hard"), ("high", "high", "high"), "later", "low")
    conflict_easy = evaluate(("easy", "easy", "easy"), ("high", "high", "high"), "later", "low")
    conflict_error = abs(conflict_hard.actions["intensive"].expected_utility - conflict_easy.actions["intensive"].expected_utility)
    record(
        "Conflicting evidence",
        {"observed_mastery": ["high", "high", "high"], "difficulty_pair": ["all hard", "all easy"]},
        {"outcome_independent_of_difficulty": True, "eu_difference": 0.0},
        {
            "eu_intensive_hard": conflict_hard.actions["intensive"].expected_utility,
            "eu_intensive_easy": conflict_easy.actions["intensive"].expected_utility,
            "winner_hard": _winner(conflict_hard),
            "winner_easy": _winner(conflict_easy),
        },
        conflict_error,
        "pass" if conflict_error < 1e-9 else "fail",
        "Observed mastery screens outcome off from difficulty.",
    )

    extreme = evaluate(("hard", "hard", "hard"), ("low", "low", "low"), "near", "high")
    record(
        "Extreme probability values",
        {"difficulties": ["hard", "hard", "hard"], "masteries": ["low", "low", "low"], "days": "near", "stress": "high"},
        {"p_success_rest": 0.08, "p_high_stress_intensive": 0.96},
        {
            "p_success_rest": extreme.actions["rest"].p_success,
            "p_high_stress_intensive": extreme.actions["intensive"].p_high_stress,
            "eu_rest": extreme.actions["rest"].expected_utility,
            "winner": _winner(extreme),
        },
        max(abs(extreme.actions["rest"].p_success - 0.08), abs(extreme.actions["intensive"].p_high_stress - 0.96)),
        "pass"
        if abs(extreme.actions["rest"].p_success - 0.08) < 1e-9 and abs(extreme.actions["intensive"].p_high_stress - 0.96) < 1e-9
        else "fail",
        "Lowest tabulated success and highest tabulated post-action stress.",
    )

    invalid_status = "pass"
    invalid_message = ""
    try:
        evaluate(("medium", "easy", "easy"), (None, None, None), "later", "low")
        invalid_status = "fail"
        invalid_message = "invalid difficulty was accepted"
    except ValueError as exc:
        invalid_message = str(exc)
    record(
        "Invalid probability distributions / invalid states",
        {"difficulty": "medium"},
        {"rejected": True},
        {"rejected": invalid_status == "pass", "message": invalid_message},
        0.0 if invalid_status == "pass" else 1.0,
        invalid_status,
        "The planner rejects states outside the declared domains. CPT construction also rejects a non-normalized probe in the mathematics section.",
    )

    prior_query = get_engine("balanced").query(["Mastery1"], evidence={}, show_progress=False)
    prior_high = float(prior_query.values[1])
    posterior = evaluate(("easy", "easy", "easy"), (None, None, None), "later", "low")
    record(
        "Changes in prior probabilities",
        {"query": "Mastery1", "sequence": "unconditional prior, then easy difficulty"},
        {"unconditional_high": 0.525, "posterior_high_given_easy": 0.80},
        {"unconditional_high": prior_high, "posterior_high_given_easy": posterior.mastery["Mastery1"]["high"]},
        max(abs(prior_high - 0.525), abs(posterior.mastery["Mastery1"]["high"] - 0.80)),
        "pass" if abs(prior_high - 0.525) < 1e-9 and abs(posterior.mastery["Mastery1"]["high"] - 0.80) < 1e-9 else "fail",
        "Root difficulty starts uniform. Observing easy difficulty replaces that prior for the mastery query.",
    )

    balanced = evaluate(("easy", "easy", "easy"), ("high", "low", "high"), "near", "low")
    focused = evaluate(("easy", "easy", "easy"), ("high", "low", "high"), "near", "low", model_name="exam_focus")
    sensitive = evaluate(("hard", "hard", "hard"), ("low", "low", "low"), "later", "high", model_name="stress_sensitive")
    base_sensitive = evaluate(("hard", "hard", "hard"), ("low", "low", "low"), "later", "high")
    record(
        "Changes in conditional probabilities",
        {"balanced_vs_exam_focus": "near exam, one low mastery", "stress_sensitive": "later exam, high current stress"},
        {"exam_focus_raises_intensive_success": True, "stress_sensitive_raises_intensive_stress": True},
        {
            "balanced_p_success_intensive": balanced.actions["intensive"].p_success,
            "exam_focus_p_success_intensive": focused.actions["intensive"].p_success,
            "balanced_winner": _winner(balanced),
            "exam_focus_winner": _winner(focused),
            "balanced_p_high_stress_intensive": base_sensitive.actions["intensive"].p_high_stress,
            "stress_sensitive_p_high_stress_intensive": sensitive.actions["intensive"].p_high_stress,
        },
        focused.actions["intensive"].p_success - balanced.actions["intensive"].p_success,
        "pass"
        if focused.actions["intensive"].p_success > balanced.actions["intensive"].p_success
        and sensitive.actions["intensive"].p_high_stress > base_sensitive.actions["intensive"].p_high_stress
        else "fail",
        "Exam Focus and Stress-Sensitive change authored CPT entries, not the graph.",
    )

    simultaneous = evaluate(("easy", "hard", "easy"), ("high", "low", None), "near", "high")
    record(
        "Multiple simultaneous observations",
        {"difficulties": ["easy", "hard", "easy"], "masteries": ["high", "low", None], "days": "near", "stress": "high"},
        {"mastery1": 1.0, "mastery2": 0.0, "mastery3_high": 0.80},
        {
            "mastery1_high": simultaneous.mastery["Mastery1"]["high"],
            "mastery2_high": simultaneous.mastery["Mastery2"]["high"],
            "mastery3_high": simultaneous.mastery["Mastery3"]["high"],
            "winner": _winner(simultaneous),
            "eu": {action: simultaneous.actions[action].expected_utility for action in ACTION_STATES},
        },
        max(
            abs(simultaneous.mastery["Mastery1"]["high"] - 1.0),
            abs(simultaneous.mastery["Mastery2"]["high"] - 0.0),
            abs(simultaneous.mastery["Mastery3"]["high"] - 0.80),
        ),
        "pass"
        if simultaneous.mastery["Mastery1"]["high"] == 1.0
        and simultaneous.mastery["Mastery2"]["high"] == 0.0
        and abs(simultaneous.mastery["Mastery3"]["high"] - 0.80) < 1e-9
        else "fail",
        "Observed masteries stay fixed. The unobserved third mastery is inferred from easy difficulty.",
    )

    certain = evaluate(("hard", "hard", "hard"), ("low", "low", "low"), "later", "low")
    uncertain = evaluate(("hard", "hard", "hard"), (None, None, None), "later", "low")
    record(
        "Sensitivity to uncertain evidence",
        {"same_hard_difficulties": True, "mastery": ["observed low", "unobserved"]},
        {"unobserved_raises_p_high_mastery": True},
        {
            "observed_mastery1_high": certain.mastery["Mastery1"]["high"],
            "unobserved_mastery1_high": uncertain.mastery["Mastery1"]["high"],
            "observed_eu_intensive": certain.actions["intensive"].expected_utility,
            "unobserved_eu_intensive": uncertain.actions["intensive"].expected_utility,
            "observed_winner": _winner(certain),
            "unobserved_winner": _winner(uncertain),
        },
        uncertain.mastery["Mastery1"]["high"] - certain.mastery["Mastery1"]["high"],
        "pass" if uncertain.mastery["Mastery1"]["high"] > certain.mastery["Mastery1"]["high"] else "fail",
        "Removing observed low mastery lets the hard-difficulty CPT put P(high)=0.25 instead of 0.",
    )
    return scenarios


def _sample_mastery(rng: np.random.Generator, difficulty: str) -> str:
    return "high" if rng.random() < P_MASTERY_HIGH[difficulty] else "low"


def _sample_outcome(rng: np.random.Generator, n_low: int, days: str, stress: str, action: str) -> str:
    joint = joint_outcome(n_low, days, stress, action)
    draw = rng.random()
    cumulative = 0.0
    for state in OUTCOME_STATES:
        cumulative += joint[state]
        if draw <= cumulative:
            return state
    return OUTCOME_STATES[-1]


def run_simulations() -> dict:
    rng = np.random.default_rng(SEED)
    theoretical_mastery_high = 0.5 * P_MASTERY_HIGH["easy"] + 0.5 * P_MASTERY_HIGH["hard"]
    theoretical_success = p_success(3, "near", "low", "intensive")
    experiments = []
    convergence = {"mastery_high": [], "success_intensive": []}
    for n in SAMPLE_SIZES:
        tracemalloc.start()
        started = time.perf_counter()
        mastery_high = 0
        success = 0
        high_stress = 0
        for _ in range(n):
            difficulty = "easy" if rng.random() < 0.5 else "hard"
            mastery = _sample_mastery(rng, difficulty)
            if mastery == "high":
                mastery_high += 1
            outcome = _sample_outcome(rng, 3, "near", "low", "intensive")
            if outcome.startswith("success"):
                success += 1
            if outcome.endswith("high_stress"):
                high_stress += 1
        elapsed = time.perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        working_set = process_working_set_bytes()
        p_mastery = mastery_high / n
        p_success_hat = success / n
        se_mastery = math.sqrt(theoretical_mastery_high * (1 - theoretical_mastery_high) / n)
        se_success = math.sqrt(theoretical_success * (1 - theoretical_success) / n)
        experiments.append(
            {
                "n": n,
                "seed_stream": SEED,
                "p_mastery1_high": p_mastery,
                "p_success_intensive_nlow3_near_low": p_success_hat,
                "p_high_stress_intensive_nlow3_near_low": high_stress / n,
                "mastery_abs_error": abs(p_mastery - theoretical_mastery_high),
                "success_abs_error": abs(p_success_hat - theoretical_success),
                "mastery_ci95": [p_mastery - 1.96 * se_mastery, p_mastery + 1.96 * se_mastery],
                "success_ci95": [p_success_hat - 1.96 * se_success, p_success_hat + 1.96 * se_success],
                "elapsed_seconds": elapsed,
                "peak_traced_bytes": peak,
                "process_working_set_bytes": working_set,
                "samples_per_second": n / elapsed if elapsed else None,
            }
        )
        convergence["mastery_high"].append(p_mastery)
        convergence["success_intensive"].append(p_success_hat)

    # Calibration of the sampler: bin theoretical P(success) against simulated frequency.
    rng_cal = np.random.default_rng(SEED + 1)
    bins = []
    n_cal = 2000
    for n_low in range(4):
        for action in ACTION_STATES:
            theoretical = p_success(n_low, "later", "low", action)
            hits = 0
            for _ in range(n_cal):
                outcome = _sample_outcome(rng_cal, n_low, "later", "low", action)
                if outcome.startswith("success"):
                    hits += 1
            bins.append(
                {
                    "n_low": n_low,
                    "action": action,
                    "theoretical_p_success": theoretical,
                    "simulated_p_success": hits / n_cal,
                    "n": n_cal,
                    "abs_error": abs(hits / n_cal - theoretical),
                }
            )

    exact_started = time.perf_counter()
    evaluate(("hard", "hard", "hard"), ("low", "low", "low"), "near", "low")
    exact_elapsed = time.perf_counter() - exact_started
    return {
        "seed": SEED,
        "theoretical_mastery1_high": theoretical_mastery_high,
        "theoretical_success_intensive": theoretical_success,
        "sample_experiments": experiments,
        "calibration_bins": bins,
        "exact_evaluate_seconds": exact_elapsed,
        "convergence": convergence,
    }


def sensitivity_table() -> list[dict]:
    rows = []
    base = evaluate(("hard", "hard", "hard"), ("low", "low", "low"), "near", "low")
    variants = [
        ("flip mastery1 to high", ("hard", "hard", "hard"), ("high", "low", "low"), "near", "low"),
        ("flip all mastery to high", ("hard", "hard", "hard"), ("high", "high", "high"), "near", "low"),
        ("move exam later", ("hard", "hard", "hard"), ("low", "low", "low"), "later", "low"),
        ("raise current stress", ("hard", "hard", "hard"), ("low", "low", "low"), "near", "high"),
        ("make concepts easy, mastery unobserved", ("easy", "easy", "easy"), (None, None, None), "near", "low"),
    ]
    for label, difficulties, masteries, days, stress in variants:
        result = evaluate(difficulties, masteries, days, stress)
        rows.append(
            {
                "label": label,
                "eu_intensive": result.actions["intensive"].expected_utility,
                "delta_eu_intensive": result.actions["intensive"].expected_utility - base.actions["intensive"].expected_utility,
                "p_success_intensive": result.actions["intensive"].p_success,
                "winner": _winner(result),
            }
        )
    return rows


def make_figures(math_results: dict, scenarios: list[dict], simulations: dict, sensitivity: list[dict], coverage: dict) -> list[str]:
    FIGURES.mkdir(parents=True, exist_ok=True)
    written = []

    fig, ax = plt.subplots(figsize=(11, 6.5))
    positions = {
        "Difficulty1": (0.12, 0.82),
        "Difficulty2": (0.32, 0.82),
        "Difficulty3": (0.52, 0.82),
        "DaysToExam": (0.72, 0.82),
        "CurrentStress": (0.90, 0.82),
        "Mastery1": (0.12, 0.48),
        "Mastery2": (0.32, 0.48),
        "Mastery3": (0.52, 0.48),
        "Action": (0.90, 0.48),
        "Outcome": (0.52, 0.16),
    }
    edges = [(f"Difficulty{i}", f"Mastery{i}") for i in (1, 2, 3)] + [(parent, "Outcome") for parent in OUTCOME_PARENTS]
    for source, target in edges:
        x1, y1 = positions[source]
        x2, y2 = positions[target]
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops={"arrowstyle": "->", "color": "#243126"})
    for name, (x, y) in positions.items():
        ax.scatter([x], [y], s=2200, color="#f4efe6", edgecolors="#243126", zorder=3)
        ax.text(x, y - 0.09, name, ha="center", va="top", fontsize=8, zorder=4)
    ax.set_title("Bayesian network used by the study planner")
    ax.set_xlabel("Horizontal layout coordinate (dimensionless)")
    ax.set_ylabel("Vertical layout coordinate (dimensionless)")
    ax.set_xlim(0, 1.02)
    ax.set_ylim(0, 1)
    fig.tight_layout()
    path = FIGURES / "network_graph.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    written.append(path.name)

    fig, ax = plt.subplots(figsize=(8, 5))
    labels = ["Unconditional\nP(Mastery1=high)", "Posterior | easy", "Posterior | hard"]
    prior = [
        math_results["prior_mastery1_high"]["inferred"],
        math_results["prior_mastery1_high"]["inferred"],
        math_results["prior_mastery1_high"]["inferred"],
    ]
    posterior = [
        math_results["prior_mastery1_high"]["inferred"],
        math_results["posterior_mastery1_high_given_easy"]["inferred"],
        math_results["posterior_mastery1_high_given_hard"]["inferred"],
    ]
    x = np.arange(len(labels))
    ax.bar(x - 0.18, prior, 0.36, label="Prior / unconditional", color="#8aa399")
    ax.bar(x + 0.18, posterior, 0.36, label="Posterior after difficulty evidence", color="#243126")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Probability (unit interval)")
    ax.set_ylim(0, 1)
    ax.set_title("Prior versus posterior probability for Mastery1")
    ax.legend()
    fig.tight_layout()
    path = FIGURES / "prior_vs_posterior.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    written.append(path.name)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5))
    success_grid = np.array(
        [
            [SUCCESS["later"]["low"][action][n] for n in range(4)]
            for action in ACTION_STATES
        ]
    )
    stress_grid = np.array(
        [
            [POST_STRESS["later"]["low"][action][n] for n in range(4)]
            for action in ACTION_STATES
        ]
    )
    for ax, grid, title in (
        (axes[0], success_grid, "P(success | later, low stress, action, n_low)"),
        (axes[1], stress_grid, "P(high post-action stress | later, low stress)"),
    ):
        image = ax.imshow(grid, cmap="YlGn", vmin=0, vmax=1, aspect="auto")
        ax.set_xticks(range(4), ["0", "1", "2", "3"])
        ax.set_yticks(range(3), list(ACTION_STATES))
        ax.set_xlabel("Number of low-mastery concepts (count)")
        ax.set_ylabel("Action")
        ax.set_title(title)
        for i in range(3):
            for j in range(4):
                ax.text(j, i, f"{grid[i, j]:.2f}", ha="center", va="center", color="black")
        fig.colorbar(image, ax=ax, fraction=0.046, label="Probability")
    fig.tight_layout()
    path = FIGURES / "cpt_heatmaps.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    written.append(path.name)

    fig, ax = plt.subplots(figsize=(8, 5))
    ns = [row["n"] for row in simulations["sample_experiments"]]
    ax.plot(ns, [simulations["theoretical_mastery1_high"]] * len(ns), "--", label="Theoretical P(Mastery1=high)=0.525")
    ax.plot(ns, [row["p_mastery1_high"] for row in simulations["sample_experiments"]], "o-", label="Simulated frequency")
    ax.plot(ns, [simulations["theoretical_success_intensive"]] * len(ns), "--", label="Theoretical P(success | intensive, n_low=3)")
    ax.plot(ns, [row["p_success_intensive_nlow3_near_low"] for row in simulations["sample_experiments"]], "s-", label="Simulated success frequency")
    ax.set_xscale("log")
    ax.set_xlabel("Sample size (draws)")
    ax.set_ylabel("Probability (unit interval)")
    ax.set_title("Theoretical probabilities versus Monte Carlo frequencies")
    ax.legend(fontsize=8)
    fig.tight_layout()
    path = FIGURES / "theoretical_vs_simulated.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    written.append(path.name)

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(ns, [row["mastery_abs_error"] for row in simulations["sample_experiments"]], "o-", label="|P_hat - 0.525| for mastery")
    ax.plot(ns, [row["success_abs_error"] for row in simulations["sample_experiments"]], "s-", label="|P_hat - 0.76| for success")
    ax.set_xscale("log")
    ax.set_xlabel("Sample size (draws)")
    ax.set_ylabel("Absolute error (probability)")
    ax.set_title("Monte Carlo convergence toward theoretical probabilities")
    ax.legend()
    fig.tight_layout()
    path = FIGURES / "convergence.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    written.append(path.name)

    fig, ax = plt.subplots(figsize=(9, 5))
    labels = [row["label"] for row in sensitivity]
    deltas = [row["delta_eu_intensive"] for row in sensitivity]
    ax.barh(labels, deltas, color="#243126")
    ax.axvline(0, color="#8aa399")
    ax.set_xlabel("Change in intensive-study expected utility (utility points)")
    ax.set_ylabel("Evidence change from the baseline")
    ax.set_title("Sensitivity of intensive-study expected utility")
    fig.tight_layout()
    path = FIGURES / "sensitivity.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    written.append(path.name)

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(ns, [row["elapsed_seconds"] for row in simulations["sample_experiments"]], "o-")
    ax.set_xscale("log")
    ax.set_xlabel("Sample size (draws)")
    ax.set_ylabel("Wall-clock time (seconds)")
    ax.set_title("Forward-sampling execution time versus sample size")
    fig.tight_layout()
    path = FIGURES / "execution_time.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    written.append(path.name)

    fig, ax = plt.subplots(figsize=(6.5, 6))
    xs = [row["theoretical_p_success"] for row in simulations["calibration_bins"]]
    ys = [row["simulated_p_success"] for row in simulations["calibration_bins"]]
    ax.plot([0, 1], [0, 1], "--", color="#8aa399", label="Perfect sampler calibration")
    ax.scatter(xs, ys, color="#243126")
    ax.set_xlabel("Theoretical P(success) (unit interval)")
    ax.set_ylabel("Simulated success frequency (unit interval)")
    ax.set_title("Sampler calibration against authored success probabilities")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.legend()
    fig.tight_layout()
    path = FIGURES / "calibration.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    written.append(path.name)

    fig, ax = plt.subplots(figsize=(8, 4.5))
    names = list(coverage["modules"].keys())
    values = [coverage["modules"][name] for name in names]
    ax.barh(names, values, color="#243126")
    ax.axvline(80, color="#8aa399", linestyle="--", label="80% target")
    ax.set_xlabel("Statement coverage (percent)")
    ax.set_ylabel("Module")
    ax.set_xlim(0, 100)
    ax.set_title("Automated test coverage for Bayesian-network modules")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.18), ncol=1)
    fig.tight_layout()
    path = FIGURES / "coverage.png"
    fig.savefig(path, dpi=140)
    plt.close(fig)
    written.append(path.name)
    return written


def load_coverage() -> dict:
    coverage_path = ROOT / "coverage.json"
    if not coverage_path.exists():
        return {"total_percent": None, "modules": {}}
    payload = json.loads(coverage_path.read_text(encoding="utf-8"))
    wanted = [
        "study_planner\\bayes.py",
        "study_planner\\decision.py",
        "study_planner\\planner.py",
        "study_planner\\config.py",
    ]
    modules = {}
    files = payload.get("files", {})
    for key, info in files.items():
        normalized = key.replace("/", "\\")
        if normalized in wanted or key.replace("\\", "/") in {item.replace("\\", "/") for item in wanted}:
            modules[Path(key).name] = round(info["summary"]["percent_covered"], 2)
    return {
        "total_percent": round(payload["totals"]["percent_covered"], 2),
        "modules": modules,
    }


def main() -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    math_results = validate_mathematics()
    scenarios = run_scenarios()
    simulations = run_simulations()
    sensitivity = sensitivity_table()
    coverage = load_coverage()
    figures = make_figures(math_results, scenarios, simulations, sensitivity, coverage)
    payload = {
        "seed": SEED,
        "mathematics": math_results,
        "scenarios": scenarios,
        "simulations": simulations,
        "sensitivity": sensitivity,
        "coverage": coverage,
        "figures": figures,
        "models": {
            name: {
                "success_near_low_intensive": list(tables_for(name)[0]["near"]["low"]["intensive"]),
                "stress_later_high_intensive": list(tables_for(name)[1]["later"]["high"]["intensive"]),
            }
            for name in ("balanced", "exam_focus", "stress_sensitive")
        },
        "constants": {
            "utility_success": UTILITY_SUCCESS,
            "utility_stress_penalty": UTILITY_STRESS_PENALTY,
            "p_mastery_high": P_MASTERY_HIGH,
        },
    }
    RESULTS.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {RESULTS}")
    print(f"Figures: {', '.join(figures)}")
    failed = [row["name"] for row in scenarios if row["status"] != "pass"]
    print("Failed scenarios:" if failed else "All recorded scenarios passed.")
    for name in failed:
        print(f"  - {name}")


if __name__ == "__main__":
    main()

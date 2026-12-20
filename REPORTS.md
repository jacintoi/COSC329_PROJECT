# Bayesian Network Evaluation Report

This report evaluates the discrete Bayesian network used by the COSC329 study planner. Every numerical result below comes from an executed run of `reports/evaluate_network.py` on 19 December 2026, plus the automated test suite that produced `coverage.json`. Raw measurements are stored in `reports/results.json`. Figures are stored in `reports/figures/`.

The probabilities in this network are hand-authored. They were not fitted to student exam records. Mathematical consistency with those authored tables is the claim this report can support. Real-world predictive accuracy is a separate question and is not established here.

## How to reproduce

From the repository root, with the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pytest --cov=study_planner --cov-report=json:coverage.json
.\.venv\Scripts\python.exe reports\evaluate_network.py
```

The evaluation seed is `329`. Sampling uses `numpy.random.default_rng(329)` for the sample-size experiments and `default_rng(330)` for the calibration bins.

---

## A. Model overview

### Purpose

The network scores three study actions for one exam: intensive study, light review, and rest. For each action it returns the probability of exam success, the probability of high stress after the action, and an expected utility. The planner then chooses the feasible action with the highest expected utility.

The network answers a decision question: given the current evidence about three concepts, days remaining, and current stress, which action has the best trade-off between passing and post-action stress?

### Random variables, nodes, and states

The network has 10 discrete nodes.

| Node | Role | States |
| --- | --- | --- |
| `Difficulty1`, `Difficulty2`, `Difficulty3` | Observed concept difficulty | `easy`, `hard` |
| `Mastery1`, `Mastery2`, `Mastery3` | Mastery of each concept | `low`, `high` |
| `DaysToExam` | Time remaining | `near` (0–2 local days), `later` (3 or more) |
| `CurrentStress` | Stress before studying | `low`, `high` |
| `Action` | Candidate being scored | `intensive`, `light`, `rest` |
| `Outcome` | Joint exam and stress result | `success_low_stress`, `success_high_stress`, `fail_low_stress`, `fail_high_stress` |

### Directed edges and conditional dependencies

```mermaid
flowchart TD
  Difficulty1 --> Mastery1
  Difficulty2 --> Mastery2
  Difficulty3 --> Mastery3
  Mastery1 --> Outcome
  Mastery2 --> Outcome
  Mastery3 --> Outcome
  DaysToExam --> Outcome
  CurrentStress --> Outcome
  Action --> Outcome
```

Each mastery node depends only on the matching difficulty node. `Outcome` depends on the three mastery nodes, `DaysToExam`, `CurrentStress`, and `Action`. There is no edge from difficulty to outcome. Once mastery is observed, difficulty is screened off from the outcome.

The three concept pairs are exchangeable in the outcome table: the outcome CPT uses the count of low-mastery concepts, `n_low` in `{0, 1, 2, 3}`, rather than a separate parameter for each named concept.

### Prior probability distributions

Root priors used by `build_model()`:

| Node | Prior |
| --- | --- |
| `Difficulty1`, `Difficulty2`, `Difficulty3` | `P(easy) = 0.50`, `P(hard) = 0.50` |
| `DaysToExam` | `P(near) = 0.50`, `P(later) = 0.50` |
| `CurrentStress` | `P(low) = 0.50`, `P(high) = 0.50` |
| `Action` | `P(intensive) = P(light) = P(rest) = 1/3` |

The `Action` prior is a library placeholder. A decision query sets `Action` as evidence and does not average over that prior.

Mastery is not a root. Its unconditional probability follows from the difficulty prior and the mastery CPT:

`P(Mastery1 = high) = 0.5 × 0.80 + 0.5 × 0.25 = 0.525`

### Conditional probability tables

Mastery CPT, identical for concepts 1–3:

| Difficulty | `P(Mastery = low)` | `P(Mastery = high)` |
| --- | ---: | ---: |
| easy | 0.20 | 0.80 |
| hard | 0.75 | 0.25 |

`Outcome` has 96 parent columns: `2 × 2 × 2 × 2 × 2 × 3`. Each column is the product of a success probability and a post-action stress probability. The Balanced success table is `P(success | days, current stress, action)[n_low]`:

| Days | Stress | Action | n_low=0 | 1 | 2 | 3 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| later | low | rest | 0.90 | 0.68 | 0.42 | 0.20 |
| later | low | light | 0.95 | 0.84 | 0.56 | 0.34 |
| later | low | intensive | 0.96 | 0.90 | 0.78 | 0.70 |
| later | high | rest | 0.84 | 0.62 | 0.36 | 0.16 |
| later | high | light | 0.88 | 0.76 | 0.50 | 0.30 |
| later | high | intensive | 0.90 | 0.82 | 0.70 | 0.62 |
| near | low | rest | 0.82 | 0.56 | 0.30 | 0.12 |
| near | low | light | 0.88 | 0.78 | 0.52 | 0.30 |
| near | low | intensive | 0.93 | 0.88 | 0.80 | 0.76 |
| near | high | rest | 0.76 | 0.50 | 0.24 | 0.08 |
| near | high | light | 0.80 | 0.70 | 0.46 | 0.26 |
| near | high | intensive | 0.86 | 0.80 | 0.72 | 0.66 |

The Balanced post-action stress table is `P(high stress afterward | days, current stress, action)[n_low]`:

| Days | Stress | Action | n_low=0 | 1 | 2 | 3 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| later | low | rest | 0.08 | 0.10 | 0.12 | 0.14 |
| later | low | light | 0.26 | 0.28 | 0.32 | 0.36 |
| later | low | intensive | 0.58 | 0.62 | 0.66 | 0.72 |
| later | high | rest | 0.30 | 0.32 | 0.36 | 0.40 |
| later | high | light | 0.50 | 0.52 | 0.56 | 0.60 |
| later | high | intensive | 0.80 | 0.84 | 0.88 | 0.92 |
| near | low | rest | 0.16 | 0.20 | 0.26 | 0.32 |
| near | low | light | 0.34 | 0.36 | 0.42 | 0.46 |
| near | low | intensive | 0.68 | 0.72 | 0.76 | 0.80 |
| near | high | rest | 0.40 | 0.44 | 0.50 | 0.56 |
| near | high | light | 0.58 | 0.60 | 0.66 | 0.70 |
| near | high | intensive | 0.88 | 0.90 | 0.94 | 0.96 |

Two named variants keep the same graph and change selected CPT entries:

- **Exam Focus** raises intensive-study success by 0.08 when the exam is near and `n_low ≥ 1`, capped at 0.97, and never below light review. Measured near/low/intensive success became `[0.93, 0.96, 0.88, 0.84]`.
- **Stress-Sensitive** raises intensive-study high-stress probability by 0.12 when current stress is already high, capped at 0.99. Measured later/high/intensive stress became `[0.92, 0.96, 0.99, 0.99]`.

### Mathematical assumptions

1. All variables are discrete and finite.
2. The graph is a directed acyclic graph. The joint distribution factors as the product of the CPTs.
3. Exam success and high post-action stress are conditionally independent given the outcome parents. Each outcome row is therefore a product of those two Bernoulli probabilities.
4. Concepts are exchangeable given `n_low`. Two assignments with the same low-mastery count share one outcome row.
5. Difficulty affects the outcome only through mastery.
6. Root variables are mutually independent under the authored priors.
7. Utility is linear in the two binary events: `U = 100 × I(success) − 40 × I(high post-action stress)`.
8. The authored probabilities are modeling assumptions. They are not estimated from a labeled exam dataset.

### Inference algorithms

Production inference is exact variable elimination, implemented with pgmpy `VariableElimination`. Each decision query sets the observed difficulties, any observed masteries, days, current stress, and one candidate action, then queries `Outcome`.

Two additional algorithms were executed as consistency checks:

- Belief propagation, pgmpy `BeliefPropagation`, on the same evidence.
- Monte Carlo forward sampling from the same CPTs, used only in this evaluation.

When mastery is unobserved, variable elimination returns the posterior implied by difficulty. When mastery is observed, the planner records that observation as a point mass.

### Decision-making mechanisms

For each action the planner computes

`EU(action) = 100 × P(success | evidence, action) − 40 × P(high stress afterward | evidence, action)`

The four outcome utilities are therefore `100`, `60`, `0`, and `−40`. The decision module selects the feasible action with the highest expected utility. Ties, after rounding to 6 decimal places, prefer rest, then light review, then intensive study. Calendar feasibility can override the probability ranking: rest is always feasible, light review needs a 1-hour free block, and intensive study needs a 5-hour free block.

---

## B. Mathematical validation

All checks in this section were executed against the live Balanced model.

### Probability normalization

Every CPT column was summed. Root and mastery columns summed to 1 with absolute error `0.0`. The 96 outcome columns had a maximum absolute column-sum error of `2.220446049250313e-16`, which is floating-point noise around machine epsilon. All 10 CPTs passed the `1e-8` tolerance.

The 96 authored outcome joints were also summed. The maximum absolute joint-sum error was `1.1102230246251565e-16`.

### Conditional independence assumptions

The authored independence statement is

`P(success, high stress | parents) = P(success | parents) × P(high stress | parents)`

Across all 96 parent assignments, the maximum absolute difference between `joint["success_high_stress"]` and `P(success) × P(high stress)` was `0.0`.

A second independence check used conflicting difficulty evidence with observed mastery. With masteries all `high`, days `later`, and stress `low`, intensive-study expected utility was `72.8` for all-hard difficulties and `72.8` for all-easy difficulties. The absolute difference was `0.0`. Observed mastery screened the outcome off from difficulty, as the graph requires.

### Joint probability distributions

The full joint factors as

```
P(D1, D2, D3, M1, M2, M3, Days, Stress, Action, Outcome)
  = P(D1) P(D2) P(D3) P(Days) P(Stress) P(Action)
    × P(M1 | D1) P(M2 | D2) P(M3 | D3)
    × P(Outcome | M1, M2, M3, Days, Stress, Action)
```

Reference assignment: all masteries `low`, exam `near`, current stress `low`, action `intensive`. Then `n_low = 3`, `P(success) = 0.76`, and `P(high stress afterward) = 0.80`.

Manual joint:

| Outcome state | Manual product | Computed joint |
| --- | ---: | ---: |
| success_low_stress | `0.76 × 0.20 = 0.152` | `0.15199999999999997` |
| success_high_stress | `0.76 × 0.80 = 0.608` | `0.6080000000000001` |
| fail_low_stress | `0.24 × 0.20 = 0.048` | `0.04799999999999999` |
| fail_high_stress | `0.24 × 0.80 = 0.192` | `0.192` |

The four computed values sum to 1. Variable elimination on the same evidence returned the same four probabilities.

### Marginal probabilities

Manual marginal:

`P(Mastery1 = high) = 0.5 × 0.80 + 0.5 × 0.25 = 0.525`

Variable elimination with empty evidence returned `0.525`. Absolute error: `0.0`.

### Posterior probability calculations

| Query | Manual value | Computed value | Absolute error |
| --- | ---: | ---: | ---: |
| `P(Mastery1 = high \| Difficulty1 = easy)` | 0.80 | 0.80 | 0.0 |
| `P(Mastery1 = high \| Difficulty1 = hard)` | 0.25 | 0.25 | 0.0 |

Observing easy difficulty raises `P(Mastery1 = high)` from the unconditional `0.525` to `0.80`. Observing hard difficulty lowers it to `0.25`.

### Bayes' theorem calculations

Manual inversion:

`P(Difficulty1 = easy | Mastery1 = high) = P(Mastery1 = high | Difficulty1 = easy) P(Difficulty1 = easy) / P(Mastery1 = high)`

`= (0.80 × 0.50) / 0.525 = 0.40 / 0.525 = 0.7619047619047619`

Variable elimination returned `0.7619047619047619`. Absolute error: `0.0`.

### Exact and approximate inference consistency

On the fully observed struggling-student evidence, variable elimination and belief propagation agreed to a maximum absolute difference of `2.7755575615628914e-17`. Both returned the reference joint above. Belief propagation is an exact algorithm on this tree-like query once the six outcome parents are observed; the comparison checks implementation consistency.

Monte Carlo sampling is the approximate method in this evaluation. Section E compares those frequencies with the same theoretical probabilities. The planner itself uses exact variable elimination, so production scores do not depend on sampling error.

Exact inference versus the authored joint, across 96 assignments and 4 outcome states, produced:

| Metric | Value |
| --- | ---: |
| Maximum absolute error | `1.1102230246251565e-16` |
| MAE | `6.342582709040201e-18` |
| RMSE | `2.3761596044604436e-17` |

### Manual expected values versus computational results

Manual expected utility for the reference assignment:

`EU = 0.152×100 + 0.608×60 + 0.048×0 + 0.192×(−40) = 15.2 + 36.48 − 7.68 = 44.0`

Shortcut form: `100 × 0.76 − 40 × 0.80 = 76 − 32 = 44.0`

The program returned `44.0`. Across all 96 fully observed parent assignments, program expected utility versus the manual joint calculation had:

| Metric | Value |
| --- | ---: |
| MAE | `1.7023419710919068e-15` |
| RMSE | `4.945168153041043e-15` |
| Maximum absolute error | `2.1316282072803006e-14` |

These errors are floating-point residuals. They are far below any decision threshold used by the planner.

### Invalid distribution probe

A probe CPT with values `0.7` and `0.7` has column sum `1.4000`. pgmpy accepted construction of that table, then `check_model()` rejected it with: `Sum or integral of conditional probabilities for node Probe is not equal to 1.` The live planner model passed `check_model()`.

---

## C. Experimental design

### Test datasets and sources

| Dataset | Source | Kind |
| --- | --- | --- |
| Authored CPTs in `study_planner/bayes.py` and `study_planner/config.py` | Hand-written course model | Synthetic / authored |
| 96 fully observed parent assignments | Enumerated from the declared state spaces | Synthetic exhaustive grid |
| Nine decision scenarios in Section D | Constructed evidence tuples | Synthetic scenarios |
| Monte Carlo draws | Forward samples from the authored CPTs | Synthetic simulation |
| README demo evidence | Documented planner examples | Synthetic scenarios |
| Automated tests in `tests/` | Unit and integration checks of the same model | Software tests |
| Statement coverage | `pytest --cov=study_planner` | Software measurement |

No real student exam outcomes, practice scores, or calendar histories were used as labels. The repository fixtures are offline calendars and Canvas payloads for application tests. They are not a ground-truth dataset for exam success.

### Sample sizes

| Experiment | Size |
| --- | --- |
| CPT / joint exhaustive check | 96 parent assignments |
| Inference-versus-joint comparison | 96 × 4 = 384 outcome probabilities |
| Decision scenarios | 9 recorded scenarios |
| Sensitivity variants | 5 evidence changes from one baseline |
| Forward sampling | 100; 1,000; 10,000; 100,000 draws |
| Sampler calibration | 12 bins × 2,000 draws = 24,000 draws |
| Automated tests | 100 pytest cases |

### Input parameters

Default model: `balanced`. Utility weights: success reward `100`, stress penalty `40`. Mastery CPT: `P(high | easy) = 0.80`, `P(high | hard) = 0.25`. Absolute pass tolerance for exact checks: `1e-8`, except scenario comparisons that used `1e-9` against tabulated decimals.

### Random seeds

| Stream | Seed | Use |
| --- | ---: | --- |
| Sample-size experiments | 329 | One continuous `default_rng(329)` stream across 100, then 1,000, then 10,000, then 100,000 draws |
| Calibration bins | 330 | `default_rng(329 + 1)` |

Re-running the script with the same seed reproduced the same frequencies: mastery high rates `0.54`, `0.534`, `0.5316`, `0.5259` and success rates `0.74`, `0.773`, `0.757`, `0.75932`.

### Simulation methodology

Each draw for the mastery experiment sampled difficulty as a fair coin, then sampled mastery from the matching CPT row. Each draw for the success experiment sampled one of the four outcome states from the authored joint for `n_low = 3`, days `near`, stress `low`, action `intensive`. Frequencies were compared with the theoretical probabilities `0.525` and `0.76`.

Calibration bins fixed `days = later` and `current stress = low`, then simulated success frequency for every pair of `n_low` and action.

### Experimental assumptions

- The authored CPTs are the reference distribution.
- Exact variable elimination is the computational gold standard for planner queries.
- Sampling error is binomial. The reported 95% intervals use `p̂ ± 1.96 × sqrt(p(1 − p) / n)` with the theoretical `p`.
- Wall-clock times are single-run measurements on the evaluation machine and will vary with load.
- Process working set includes the Python interpreter, pgmpy, NumPy, and Matplotlib already loaded by the evaluation script.

### Evaluation criteria

A mathematical check passes when the absolute error is at most `1e-8`. A scenario passes when its stated expected relation holds. A sampling experiment is consistent when the theoretical probability lies inside the reported 95% interval and absolute error shrinks as `n` grows. Coverage is reported against the repository target of 80%.

### Baseline models

The Balanced authored tables are the baseline. Exam Focus and Stress-Sensitive are CPT perturbations of that baseline. For sampling, the theoretical CPT probabilities are the baseline. There is no fitted frequentist or machine-learning baseline, because there is no labeled training set.

### Synthetic data versus real-world observations

Every probability, scenario, and sample in this report is synthetic or hand-authored. The evaluation measures whether the software implements the authored Bayesian network correctly. It does not measure whether those authored probabilities match real exam outcomes.

---

## D. Test scenarios

All nine required scenario types were executed. All nine passed.

| Scenario | Input | Expected result | Actual result | Numerical error | Status |
| --- | --- | --- | --- | ---: | --- |
| Normal operating conditions | difficulties hard/hard/hard; masteries low/low/low; days near; stress low | `P(success \| intensive) = 0.76`; winner intensive; `EU = 44` | `P(success) = 0.76`; winner intensive; EU intensive `44.0`, light `11.6`, rest `-0.8000000000000065` | 0.0 | pass |
| Missing observations | difficulties hard/easy/easy; all masteries unobserved; days later; stress low | `P(Mastery1=high)=0.25`; `P(Mastery2=high)=0.80`; `P(Mastery3=high)=0.80` | `0.25`, `0.80`, `0.80`; winner light | 0.0 | pass |
| Conflicting evidence | masteries high/high/high; compare all-hard vs all-easy difficulties; days later; stress low | outcome independent of difficulty; EU difference `0` | intensive EU `72.8` in both cases; winner rest in both cases | 0.0 | pass |
| Extreme probability values | masteries low/low/low; days near; stress high | `P(success \| rest) = 0.08`; `P(high stress \| intensive) = 0.96` | `0.08` and `0.96`; rest EU `-14.400000000000004`; winner intensive | 0.0 | pass |
| Invalid probability distributions / invalid states | difficulty `medium`; probe CPT `0.7/0.7` | query rejected; non-normalized CPT rejected by model check | `ValueError: Difficulty must be easy or hard.`; probe column sum `1.4000` failed `check_model()` | 0.0 | pass |
| Changes in prior probabilities | query `Mastery1` with no evidence, then with `Difficulty1 = easy` | unconditional `0.525`; posterior `0.80` | `0.525` then `0.80` | 0.0 | pass |
| Changes in conditional probabilities | Balanced vs Exam Focus on near exam with one low mastery; Balanced vs Stress-Sensitive on later exam with high current stress | Exam Focus raises intensive success; Stress-Sensitive raises intensive high-stress probability | success `0.88 → 0.96`; winner light → intensive; high-stress `0.92 → 0.99` | 0.08 | pass |
| Multiple simultaneous observations | difficulties easy/hard/easy; masteries high/low/unobserved; days near; stress high | mastery highs `1.0`, `0.0`, `0.80` | `1.0`, `0.0`, `0.80`; winner intensive; EU intensive `42.080000000000005`, light `40.72`, rest `26.720000000000006` | 0.0 | pass |
| Sensitivity to uncertain evidence | hard/hard/hard; compare observed low masteries with unobserved masteries; days later; stress low | unobserved mastery raises `P(Mastery1=high)` | observed `0.0`, unobserved `0.25`; intensive EU `41.2` vs `49.45625`; winner intensive in both cases | 0.25 | pass |

Notes on selected scenarios:

- The normal-operating rest utility printed as `-0.8000000000000065` because of floating-point summation. The intended value is `-0.80`.
- The CPT-change error of `0.08` is the authored Exam Focus increment, which is the expected change.
- The uncertain-evidence error of `0.25` is the expected rise from a hard observation of low mastery to the hard-difficulty posterior `0.25`.
- Invalid input is rejected before inference. The planner never scores a `medium` difficulty.

The existing automated suite also passed: 100 pytest cases, including CPT normalization, missing mastery, screening-off of difficulty, and the expected-utility identity.

---

## E. Simulation experiments

Forward sampling was executed at 100, 1,000, 10,000, and 100,000 draws. 100,000 draws completed in `0.488` seconds, so the largest size was computationally practical.

Theoretical targets: `P(Mastery1 = high) = 0.525`, `P(success | intensive, n_low = 3, near, low stress) = 0.76`.

| n | Simulated P(Mastery1=high) | Mastery abs. error | Mastery 95% CI | Simulated P(success) | Success abs. error | Success 95% CI | Time (s) | Draws/s |
| ---: | ---: | ---: | --- | ---: | ---: | --- | ---: | ---: |
| 100 | 0.54 | 0.015 | [0.4421, 0.6379] | 0.74 | 0.020 | [0.6563, 0.8237] | 0.000389 | 257,136 |
| 1,000 | 0.534 | 0.009 | [0.5030, 0.5650] | 0.773 | 0.013 | [0.7465, 0.7995] | 0.004595 | 217,609 |
| 10,000 | 0.5316 | 0.0066 | [0.5218, 0.5414] | 0.757 | 0.003 | [0.7486, 0.7654] | 0.047796 | 209,221 |
| 100,000 | 0.5259 | 0.0009 | [0.5228, 0.5290] | 0.75932 | 0.00068 | [0.7567, 0.7620] | 0.488394 | 204,753 |

Simulated high-stress frequencies for the same success experiment were `0.86`, `0.794`, `0.8044`, and `0.80038`, against the theoretical value `0.80`.

### Convergence

Absolute error fell as sample size grew. From 100 to 100,000 draws, mastery error fell from `0.015` to `0.0009`, and success error fell from `0.020` to `0.00068`. That is the expected Monte Carlo pattern: error shrinks on the order of `1/sqrt(n)`. The success frequency at 1,000 draws overshot to `0.773` and then moved back toward `0.76`. That overshoot is ordinary sampling variability; `0.76` remained inside the 1,000-draw interval.

### Sampling variability

Every theoretical target lay inside its reported 95% interval. Interval width shrank as `n` grew. At 100 draws the success interval spanned about `0.167`. At 100,000 draws it spanned about `0.0053`.

### Computational performance

Sampling time grew nearly linearly with `n` after the first small runs. Throughput stayed near 205,000–257,000 draws per second. One cached exact `evaluate()` call for the struggling-student evidence took `0.000858` seconds.

### Consistency with theoretical distributions

At 100,000 draws the simulated mastery frequency `0.5259` and success frequency `0.75932` sit next to `0.525` and `0.76`. The sampler is consistent with the authored Bernoulli and categorical distributions. That consistency checks the sampling code and the CPT values. It does not show that the authored values match real students.

---

## F. Performance evaluation

### Inference accuracy against known reference values

Exact variable elimination matched the authored joints on all 96 parent assignments. Maximum absolute probability error: `1.1102230246251565e-16`. This metric is relevant because the planner’s scores are those outcome probabilities. If inference drifted from the CPT, every expected-utility ranking would be suspect.

### Mean absolute error and root mean squared error

| Comparison | MAE | RMSE | Why it is relevant |
| --- | ---: | ---: | --- |
| Exact inference vs authored joint, 384 probabilities | `6.34e-18` | `2.38e-17` | Average and squared-error size of implementation drift |
| Program EU vs manual EU, 96 assignments | `1.70e-15` | `4.95e-15` | Decision scores must match the utility formula |
| Sampling mastery error across 4 sizes | `0.007875` | — | Average Monte Carlo deviation from `0.525` |
| Sampling success error across 4 sizes | `0.009170` | — | Average Monte Carlo deviation from `0.76` |
| Calibration-bin success frequency vs authored P(success) | `0.004792` | `0.007073` | Sampler agreement across 12 authored success probabilities |

MAE is the average absolute miss. RMSE penalizes larger misses more heavily. Both are appropriate for probability error. They are computed against authored reference values, not against student labels.

### Brier score and log loss

Brier score and log loss need labeled outcomes: for each case, a predicted probability and a realized 0/1 result. This repository has no labeled exam-success or post-action-stress outcomes. Those classification metrics are therefore not reported. Reporting them against synthetic draws from the same CPTs would only restate sampler calibration, and reporting them against invented labels would fabricate evidence.

The calibration plot in Section G is the available substitute: it compares authored success probabilities with simulated frequencies.

### Probability calibration

Twelve authored success probabilities, each simulated 2,000 times with seed 330, produced frequencies that stayed close to the diagonal. Mean absolute calibration error was `0.004792`. The largest bin error was `0.019`, for `n_low = 2`, action intensive, theoretical `0.78`, simulated `0.799`. That gap is compatible with binomial noise at `n = 2000` (`sqrt(0.78 × 0.22 / 2000) ≈ 0.0093`). This calibration checks the sampler against the authored model. It is not a reliability diagram for real exam predictions.

### Execution time

| Work | Time |
| --- | ---: |
| Exact evaluate, cached model, struggling-student evidence | 0.000858 s |
| 100 samples | 0.000389 s |
| 1,000 samples | 0.004595 s |
| 10,000 samples | 0.047796 s |
| 100,000 samples | 0.488394 s |

Exact inference is the right production choice for this 10-node network: one decision query is cheaper than a large Monte Carlo run and has no sampling error.

### Memory usage

| n | tracemalloc peak of the sampling loop | Process working set |
| ---: | ---: | ---: |
| 100 | 176 bytes | 233,713,664 bytes (222.89 MiB) |
| 1,000 | 304 bytes | 233,713,664 bytes (222.89 MiB) |
| 10,000 | 304 bytes | 233,713,664 bytes (222.89 MiB) |
| 100,000 | 304 bytes | 233,717,760 bytes (222.89 MiB) |

The sampling loop stores running counts, so traced allocations stay tiny and do not grow with `n`. The process working set is about 223 MiB because the interpreter and scientific libraries are already loaded. Working set rose by 4,096 bytes between 10,000 and 100,000 draws.

### Convergence rate

Success absolute error fell from `0.020` at `n = 100` to `0.00068` at `n = 100,000`, a factor of about 29.4. `sqrt(100000 / 100) = 31.6`, so the observed reduction is close to the Monte Carlo `1/sqrt(n)` rate. Mastery error fell from `0.015` to `0.0009`, a factor of about 16.7, in the same direction with more sampling noise at the smaller sizes.

### Statistical uncertainty and confidence intervals

The 95% intervals in Section E use the theoretical success probability and the usual binomial standard error. They describe uncertainty in the Monte Carlo frequency, not uncertainty in a real exam. At every sample size, the authored probabilities `0.525` and `0.76` lay inside those intervals.

### Automated test coverage

The coverage run recorded 85.85% statement coverage for `study_planner`. Modules closest to the network:

| Module | Statement coverage |
| --- | ---: |
| `bayes.py` | 96.79% |
| `config.py` | 100.00% |
| `decision.py` | 95.83% |
| `planner.py` | 98.39% |

Coverage shows that the tests execute most of the decision-network code. It does not measure predictive accuracy.

---

## G. Data visualization

All figures were generated from the executed evaluation and saved under `reports/figures/`. Paths below are relative to this file.

### Bayesian network graph

![Bayesian network used by the study planner](reports/figures/network_graph.png)

**Caption.** Directed graph of the 10 planner variables. Horizontal and vertical axes are dimensionless layout coordinates.

**Explanation.** Difficulty nodes point only to their matching mastery nodes. Outcome receives edges from the three mastery nodes, days to exam, current stress, and action. The missing difficulty-to-outcome edges are the visual form of the screening-off assumption tested in Section D.

### Prior versus posterior probability distributions

![Prior versus posterior probability for Mastery1](reports/figures/prior_vs_posterior.png)

**Caption.** Unconditional `P(Mastery1 = high)` compared with the posterior after easy or hard difficulty evidence. The vertical axis is probability on the unit interval.

**Explanation.** The unconditional probability is `0.525`. Easy difficulty raises the posterior to `0.80`. Hard difficulty lowers it to `0.25`. The first pair of bars is equal because the first category is the unconditional query itself.

### Conditional probability heatmaps

![Conditional probability heatmaps for later exam and low current stress](reports/figures/cpt_heatmaps.png)

**Caption.** Balanced CPT slices for a later exam and low current stress. The horizontal axis is the count of low-mastery concepts. Color and cell labels are probabilities on the unit interval.

**Explanation.** Success falls as `n_low` rises, and intensive study keeps the highest success probability in each column. High post-action stress rises with `n_low` and is highest for intensive study. These cells are the authored table values, not estimated frequencies.

### Theoretical versus simulated probabilities

![Theoretical probabilities versus Monte Carlo frequencies](reports/figures/theoretical_vs_simulated.png)

**Caption.** Theoretical probabilities `0.525` and `0.76` against simulated frequencies at 100, 1,000, 10,000, and 100,000 draws. The horizontal axis is sample size on a log scale. The vertical axis is probability on the unit interval.

**Explanation.** Both simulated series move toward their theoretical lines as the sample grows. The success series overshoots at 1,000 draws and then returns toward `0.76`.

### Convergence plots

![Monte Carlo convergence toward theoretical probabilities](reports/figures/convergence.png)

**Caption.** Absolute error of the simulated mastery and success frequencies versus sample size. The horizontal axis is draws on a log scale. The vertical axis is absolute probability error.

**Explanation.** Error declines as `n` increases. At 100,000 draws both errors are below `0.001`. The decline is consistent with Monte Carlo convergence to the authored probabilities.

### Sensitivity analysis charts

![Sensitivity of intensive-study expected utility](reports/figures/sensitivity.png)

**Caption.** Change in intensive-study expected utility after each evidence change from the baseline of hard concepts, low mastery, near exam, and low current stress. The horizontal axis is utility points.

**Explanation.** Flipping all three masteries to high raised intensive EU by `21.8` points and changed the winner to rest. Raising current stress lowered intensive EU by `16.4` points. Making the concepts easy with unobserved mastery raised intensive EU by `17.536` points and changed the winner to light review. Flipping only Mastery1 to high raised intensive EU by `5.6` points. Moving the exam later lowered intensive EU by `2.8` points. Mastery count and current stress move the intensive score more than the near/later change in this baseline.

### Execution time versus sample size

![Forward-sampling execution time versus sample size](reports/figures/execution_time.png)

**Caption.** Wall-clock time of the forward sampler against sample size. The horizontal axis is draws on a log scale. The vertical axis is seconds.

**Explanation.** Time grows with sample size and stays under half a second at 100,000 draws. The planner’s exact query is faster still, at under one millisecond on the cached model.

### Calibration plots

![Sampler calibration against authored success probabilities](reports/figures/calibration.png)

**Caption.** Simulated success frequency against theoretical `P(success)` for 12 authored bins, 2,000 draws each. Both axes are probabilities on the unit interval. The dashed line is perfect sampler calibration.

**Explanation.** The points lie close to the diagonal. This shows that the sampler reproduces the authored success probabilities. It is not a calibration plot against real exam results, because those labels are not in the dataset.

### Test coverage summary

![Automated test coverage for Bayesian-network modules](reports/figures/coverage.png)

**Caption.** Statement coverage for the four modules that define, score, and apply the network. The horizontal axis is coverage in percent. The dashed line is the repository 80% target.

**Explanation.** `config.py` is at 100%. `planner.py` is at 98.39%. `bayes.py` is at 96.79%. `decision.py` is at 95.83%. All four modules sit above the 80% target. The package total from the same run was 85.85%.

---

## H. Results and interpretation

### Mathematical consistency

The executed checks support mathematical consistency of the implemented network with its authored tables. CPT columns normalize. Outcome rows equal the conditional-independence product. Variable elimination matches those rows. Belief propagation matches variable elimination. Bayes inversion matches the manual calculation `0.7619047619047619`. Expected utility matches the manual value `44.0` on the README struggling-student case. Exact errors are at floating-point scale.

That consistency means the software computes the authored Bayesian network correctly. It does not mean the authored probabilities are true of real students.

### How new evidence affects posterior probabilities

Evidence changes the queried probabilities in the directions encoded by the CPTs:

- Easy difficulty raises unobserved mastery from `0.525` to `0.80`. Hard difficulty lowers it to `0.25`.
- Observing low mastery sets that mastery probability to `0` or `1` and removes the influence of difficulty on the outcome.
- A near exam and high current stress move the outcome toward lower success and higher post-action stress.
- Setting `Action` as evidence produces three different outcome distributions, which is what the utility comparison needs.
- Exam Focus and Stress-Sensitive change selected CPT entries and can change the winning action. On the recorded near-exam case with one low mastery, Exam Focus raised intensive success from `0.88` to `0.96` and changed the winner from light review to intensive study.

### Variables with the greatest influence on predictions

On the sensitivity baseline, the largest intensive-EU movements came from flipping all three masteries to high (`+21.8` utility points) and from making the concepts easy with unobserved mastery (`+17.536`). Raising current stress moved intensive EU by `-16.4`. Moving the exam later moved it by `-2.8`. In this authored model, mastery evidence and current stress dominate the near/later change for that baseline. Action remains decisive because the three actions have different success and stress rows even when the other evidence is fixed.

These rankings describe the authored utility surface. They are not estimates of causal effects in a classroom.

### Simulation convergence

The sampling experiments converged toward the theoretical probabilities. At 100,000 draws, mastery frequency was `0.5259` against `0.525`, and success frequency was `0.75932` against `0.76`. Absolute errors fell as `n` grew, and every theoretical target stayed inside its 95% interval. The sampler and the exact model describe the same authored distribution.

### Unexpected results and failed experiments

No recorded scenario failed. A few numerical details are worth recording:

- Rest expected utility in the normal-operating scenario printed as `-0.8000000000000065` rather than exactly `-0.80`.
- Belief propagation and variable elimination differed by `2.78e-17` on one outcome state.
- The outcome CPT column-sum error reached `2.22e-16`.
- The success sampler overshot to `0.773` at 1,000 draws before returning toward `0.76`.
- The largest calibration-bin miss was `0.019` at `n = 2000`.
- pgmpy allowed construction of a `0.7/0.7` probe table and rejected it only at `check_model()`.
- `tracemalloc` reported only a few hundred bytes for the sampling loop, because that loop does not store the draws. Process working set is the more meaningful memory figure, about 223 MiB.

None of these items changed a pass/fail decision.

### Model limitations and potential improvements

The network uses three binary-difficulty concepts, binary mastery, binary days, binary current stress, and a four-state outcome. Real preparation is finer than those states. The CPTs are hand-authored, so they can encode a teaching story without being calibrated to outcomes. Success and post-action stress are forced to be independent given the parents. Concepts are treated as exchangeable given `n_low`. The Action prior is unused during decisions. Utility weights `100` and `40` are design choices.

Useful next steps, if real data become available, would be to record actual mastery observations, study actions, exam results, and post-study stress; estimate or revise the CPTs from those records; hold out later exams for calibration and Brier/log-loss scoring; and test whether the independence and exchangeability assumptions survive that comparison. Until such labels exist, this report should be read as a verification of the implemented probability model.

Mathematical correctness of inference is established by the executed checks above. Proven real-world predictive accuracy is not established by those checks.

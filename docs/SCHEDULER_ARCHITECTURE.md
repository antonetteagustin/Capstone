# Scheduler Architecture

This document outlines the internal architecture, heuristics, and diagnostics of the Class Scheduling Engine.

## System Overview

The scheduler operates in a deterministic two-phase pipeline:
1. **Day Distribution (`dynamic_days_pools`)**: Assigns subjects to specific days of the week based on global load, section capacity, and teacher availability.
2. **Backtracking Solver (`solve_day_sequence`)**: Places the day's subjects into exact time slots using a backtracking CSP (Constraint Satisfaction Problem) solver.

---

## 1. Day Distribution Phase

Before exact time slots are chosen, subjects are binned into days. 

### Cross-Section Teacher Saturation Penalty
To prevent "Day Concentration Collapse" (where all sections independently decide Tuesday is the optimal day for a subject, thereby saturating the teacher pool), the distributor consults the global `t_busy` map.
It computes the average load of eligible teachers on a given day across *all previously scheduled sections*. If the day is heavily saturated, the day's score receives a massive penalty, forcing the scheduler to spread the load to other days.

### Pre-Emptive Zero Slack
If a section's curriculum demand for a day exceeds the physical duration of the shift, the distributor will trim non-core subjects pre-emptively (prioritizing the removal of shortest-duration, non-structural subjects) to ensure the CSP solver does not waste time attempting an impossible state.

---

## 2. CSP Solver Phase (`solve_day_sequence`)

This is the core backtracking engine. It assigns exact start/end times.

### Weighted Composite MRV (Minimum Remaining Values)
Instead of a naive domain sort, the scheduler re-orders subjects at each decision node using a weighted heuristic:
*   **Structural Bonus (-50)**: Core subjects (Math, Science, English, etc.) are heavily prioritized to secure large contiguous blocks early.
*   **Duration Weight (-2 * mins)**: Longest Processing Time (LPT) logic. Longer subjects are placed before shorter ones to minimize fragmentation.
*   **Domain Size (+5 * domain)**: Preserves the traditional MRV logic to protect subjects with very few eligible teachers.

*Note: TLE is treated specially. Its structural bonus is only applied if a clean, contiguous block of its full duration still exists. If the day is already fragmented, TLE loses its priority to prevent it from failing via forward-check pruning.*

### Forward Check Lookahead
Before placing a subject, the solver scans ahead to ensure that *every* remaining subject still has at least one valid slot and one eligible teacher. If any subject's domain reaches zero, the current branch is pruned immediately (`FORWARD_CHECK_PRUNE`).

### Non-Destructive Second-Pass Retry
To eliminate the "Last-Section Ordering Artifact" (where the final section inherits a highly fragmented availability state), the engine runs a post-solve repair pass.
It identifies any `TEACHER_EXHAUSTED` failures, reconstructs the true, globally-accurate teacher availability from the committed best solution, and attempts to re-splice the failed placements into the schedule. This is non-destructive and never un-schedules existing placements.

---

## 3. Pre-Flight Dataset Validation

Before generation begins, the `dataset_validator.py` script checks the database for structural flaws:
1.  **Structural Feasibility:** Warns if a section's weekly curriculum demand exceeds 90% of its physical shift capacity.
2.  **Day Distribution Risk:** Warns if a subject's weekly frequency × section count will saturate the available teacher pool.
3.  **Teacher Pool Adequacy:** Blocks generation if a subject-grade combination has 0 eligible teachers.
4.  **Fragmentation Risk:** Warns if a single subject block occupies more than 40% of a daily shift.

---

## 4. Quality Scoring & Diagnostics

The engine emits a comprehensive `diagnostic_report` serialized into the database for UI rendering.

### Performance Telemetry
*   **First-Pass Yield:** The percentage of slots successfully filled before the retry pass.
*   **Retry Recovery Rate:** The success rate of the second-pass repair loop.
*   **Speed/Section:** Computation time normalized per section.

### Schedule Quality Score (0-100)
A post-generation heuristic evaluates the "feel" of the schedule:
*   **Teacher Contiguity (45%)**: Penalizes schedules with isolated 1-period blocks and long idle gaps for teachers.
*   **Day Balance (35%)**: Penalizes sections with high variance in daily load (e.g., 8 hours on Monday, 2 hours on Tuesday).
*   **Room Stability (20%)**: Penalizes schedules that force a section to change rooms multiple times in a single day.

---

## 5. Usage Rules & Guardrails

The solver is currently in a frozen, stable baseline state (`v1.0-stable-scheduler`). Any future modifications must adhere to the following guardrails:

1.  **Do Not Touch the MRV Weights Naively:** The current `(-50, -2, +5)` weighting for structural, duration, and domain variables is precisely tuned to prevent fragmentation while protecting scarce teachers. If these are modified, the regression suite (`tests/test_regression.py`) MUST pass first.
2.  **Dataset Pre-Requisites:** Before modifying the solver code for failing schedules, ALWAYS run the Dataset Validation Gate. If the validation gate flags a dataset as `[FAIL]` or `[RISK]`, fix the dataset configuration in the admin panel first. Do not bend the solver to accept structurally impossible datasets (e.g., >95% section capacity usage).
3.  **Additive Diagnostics:** Any new heuristics or constraint checks should log their pruning decisions clearly into the `diagnostics` dictionary and preserve their original string via `reason_raw` to maintain UI transparency.
4.  **No Mutation in Retry Pass:** The `_retry_recovered` second-pass block must remain strictly non-destructive. Do not introduce logic that un-schedules previously committed placements during this phase, as it breaks determinism.

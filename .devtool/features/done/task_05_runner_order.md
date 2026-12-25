---
id: "task_05_runner_order"
status: "done"
priority: "high"
assignee: null
epic: "gate_parity_round2"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T06:37:18Z"
completedAt: "2026-12-25T06:37:18Z"
labels: ["feature", "architecture"]
order: "a05"
review_tier: "full"
---

# Task 05: Runner Order

Epic: [gate_parity_round2](../../epic/gate_parity_round2/gate_parity_round2.md)

## Requirement Analysis

The runner starts the first wave without a look at the base, runs the smaller profile before the review and the full one after it (Units 1 and 2 of the spec). This task changes the order:

1. **Base gate before Wave 1**: the runner tests the base once. A red check without an owner stops it with `BASE_GATE_RED`. A base that cannot be read never stops it (`[SE-08]`).
2. **Full gate before the review**: the Pre-Review Gate runs the profile `epic` and marks the receipt `pre_review_complete`.
3. **After the review**: a receipt with this mark is completed when only metadata changed and the review record and the audit pass. Any code change leads to a second full gate.

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `scripts/resume_context.py`
- `tests/test_g4t_pre_review_gate.py` (amend) — the runner stub and three tests tell the two gates apart by `--profile pr`, which decision D2 ends
- `tests/test_dtrp_runner_critic_and_reports_integration.py` (amend) — three tests call the gate with the parameter `profile`, which `pre_review` replaces, or expect `--profile pr` in the brief
- `tests/test_pcb_runner_integration.py` (amend) — `test_pcb_fr_12_a_gate_4_that_cannot_be_recorded_halts_the_runner` calls `run_gate4(profile="epic")`
- `tests/test_gpr_runner_order_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_parity_round2/gate_parity_round2.md`
- `.devtool/epic/gate_parity_round2/bdd_scenarios.md`
- `.devtool/epic/gate_parity_round2/2026-12-25-gate-parity-round2-design.md`
- `skills/quality_check/resources/scripts/base_gate.py` (new)
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/gpr_support.py` (new)
- `tests/dtrp_support.py`
- `tests/vint_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The two gates now run the same steps, so one verifier brief serves both. Only the audit flag and the mark differ.
- The checks before a completed receipt are in `finalize_pre_review_receipt` (`task_03`). The runner calls it and does not repeat them (`LCD-3`).
- The runner decides with the values of `base_gate`; it does not start `d3nexus base-gate` as a process (`LCD-1`).
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` is not formatted on `main`. Do not run `ruff format` on it: a reformatted line is a change outside this task.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `0689f829`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: `_verify_polyglot_registry` (`L375-L379`, the new loader goes beside it), `LifecycleRunner.__init__` (`L1678-L1705`), `_back_pressure_gate` (`L2556-L2609`, `_base_gate_stop` goes before it), `_run_stages` (`L2638-L2777`), `_build_gate4_verifier_prompt` (`L5848-L5944`), `run_gate4` (`L5973-L6163`), `_try_fast_path_gate4_rebind` (`L7382-L7456`).
  - `scripts/resume_context.py`: `_BRIEF_ROLE_CONTRACTS` (`L3754-L3764`, entry `gate4-verifier`).
  - `tests/test_g4t_pre_review_gate.py`: `_runner_run` (`L406-L492`), `test_g4t_hp_11_runner_runs_profile_pr_before_review_and_profile_epic_once_after` (`L495-L511`), `test_g4t_st_07_pre_review_gate_is_a_state_update_and_gate_4_is_recorded_once` (`L514-L524`), `test_g4t_fr_06_failing_gate_4_after_convergence_does_not_finish_the_stage` (`L527-L541`).
  - `tests/test_dtrp_runner_critic_and_reports_integration.py`: `test_dtrp_st_09_a_production_fix_inside_the_gate_4_retry_loop_refreshes_the_critic_before_the_next_attempt` (`L151-L173`), `test_dtrp_st_09_only_the_pre_review_prompt_carries_critic_not_due` (`L176-L190`), `test_dtrp_st_09_the_gate4_verifier_brief_names_the_flag_for_the_pre_review_gate` (`L193-L221`).
  - `tests/test_pcb_runner_integration.py`: `test_pcb_fr_12_a_gate_4_that_cannot_be_recorded_halts_the_runner` (`L579-L604`).
- **Downstream Callers**: `run_gate4()` without an argument keeps its meaning for `_complete_post_review_gate4` and for the calls in `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_fpg_runner_personas.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_lifecycle_runner.py` and `tests/test_urc_lifecycle_runner_review_config.py`. Suites: the ones in the rows V3 to V6. `tests/test_fam_runner_arbiter.py` has a row of its own: on `main` one of its tests fails when another runner suite runs before it in the same process. Suites that name a changed symbol: `tests/test_fam_runner_arbiter.py`, `tests/test_lfwh_runner_worktree_and_release_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GPR-HP-05, GPR-EC-05, GPR-ST-05, GPR-AR-05, GPR-FR-05, GPR-FR-11

```gherkin
Scenario: [GPR-HP-05] [Tier C - Integration] a review without code changes needs no second gate
Given a runner at the stage "implementation" in the audited epic, whose implementation step commits the code and finishes the task, whose verifier stub does an epic run and writes the proof, and whose reviewer stub leaves a recorded review
When "LifecycleRunner.run" runs
Then it returns 0 at the stage "awaiting_finish"; the order of events is implementation, one verifier brief with "--critic-not-due", review, audit, ledger entry for Gate 4; the brief contains "--profile epic --execute"; and the receipt has "gate4_complete" and "pre_review_complete" true and a "rebound_from_sha"

Scenario: [GPR-EC-05] [Tier C - Integration] a base that cannot be read does not stop the runner
Given the runner of "GPR-HP-05" whose "base_gate_run" raises an OSError with the text "disk gone"
When "LifecycleRunner.run" runs
Then stdout contains "BASE_GATE: UNKNOWN (disk gone)", the implementation step runs, and the run returns 0 at the stage "awaiting_finish"

Scenario: [GPR-ST-05] [Tier C - Integration] a review that changes code leads to a second full gate
Given the runner of "GPR-HP-05" whose reviewer stub also commits a change to "src/app.py"
When "LifecycleRunner.run" runs
Then it returns 0; the order of events is implementation, verifier brief with "--critic-not-due", review, verifier brief without it, ledger entry for Gate 4; and the two briefs are equal except for " --critic-not-due" and the attempt number

Scenario: [GPR-AR-05] [Tier C - Integration] a red base with an owner does not stop the runner
Given the runner of "GPR-HP-05" in a repository whose check "test" fails until the task is done, and an HLD with "Base gate owner: python:test -> task_01"
When "LifecycleRunner.run" runs
Then stdout contains "BASE_GATE: RED python:test (owner task_01)", the implementation step runs, and the run returns 0 at the stage "awaiting_finish"

Scenario: [GPR-FR-05] [Tier C - Integration] a red base without an owner stops the runner before the first wave
Given a runner at the stage "implementation" in a quality repository whose check "test" fails on "main", and an HLD without an owner line
When "LifecycleRunner.run" runs
Then it returns 1 with the halt reason "BASE_GATE_RED", the implementation step does not run, no verifier brief is sent, and the pending decision of the epic has the kind "blocker" and contains "python:test is red on the base and has no owner"

Scenario: [GPR-FR-11] [Tier C - Integration] a gate before the review that cannot be marked starts no review
Given the runner of "GPR-HP-05" whose verifier stub does the epic run and writes no proof
When "LifecycleRunner.run" runs
Then it returns 1, only verifier briefs with "--critic-not-due" were sent, no review started, and the receipt has no key "pre_review_complete"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_runner_order_integration.py::test_gpr_hp_05_a_review_without_code_changes_needs_no_second_gate` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_runner_order_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_pre_review_gate.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_pcb_runner_integration.py tests/test_lifecycle_runner.py tests/test_gfhs_fast_path_and_runner.py tests/test_vint_reports_and_briefs_integration.py tests/test_fpg_checkpoint_and_briefs.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_slqr_receipt_coverage_and_scaffolder.py tests/test_urc_lifecycle_runner_review_config.py tests/test_lfwh_runner_worktree_and_release_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_runner_personas.py tests/test_trc_runner_and_acceptance.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_runner_arbiter.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V7 | TIER-B | `ruff check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/resume_context.py tests/test_g4t_pre_review_gate.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_pcb_runner_integration.py tests/test_gpr_runner_order_integration.py && ruff format --check scripts/resume_context.py tests/test_g4t_pre_review_gate.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_pcb_runner_integration.py tests/test_gpr_runner_order_integration.py && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/resume_context.py tests/test_g4t_pre_review_gate.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_pcb_runner_integration.py tests/test_gpr_runner_order_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V8 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gpr-task-05.xml tests/test_gpr_runner_order_integration.py` | exit 0; results build/test-results/gpr-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`_base_gate() -> Any`)**: loads `skills/quality_check/resources/scripts/base_gate.py` with `_load_kit_module("base_gate", ...)`, like `_verify_polyglot_registry`.
- **New contract (`self.base_gate_run: Any = _base_gate().run_gate`)**: set in `LifecycleRunner.__init__` after `self.back_pressure_eval`. A test replaces it.
- **New contract (`LifecycleRunner._base_gate_stop(self) -> bool`)**: `True` means go on. It calls `self.base_gate_run(self.root, self.config.base_branch)`; a `RuntimeError` or `OSError` becomes `BaseState("unknown", detail=str(error))`. It reads the HLD text and the task stems with `epic_texts(self.root, self.epic_slug)`; a `RuntimeError` or `OSError` there gives an empty text and no stems. It prints the line of `judge`. Without problems it returns `True`. Otherwise it calls `_halt_with_decision(halt_reason="BASE_GATE_RED", checkpoint_event="runner_halted", decision_kind="blocker", decision_reason="\n".join([line, *problems]))` (`L2064-L2105`), sets `active_stage` to `implementation` again, saves the state and returns `False`.
- **Source (`_run_stages`, branch `implementation`)**: the condition before `self.step_implementation()` becomes `if not (self._back_pressure_gate() and self._base_gate_stop()): return 1`. The order matters: a queue stop costs nothing, a base run can take minutes. The base gate runs at every entry into this branch; the stored result makes a second call cheap.
- **Source (`_run_stages`, call before the review)**: `self.run_gate4(profile="pr")` becomes `self.run_gate4(pre_review=True)`.
- **Source (`_build_gate4_verifier_prompt(self, attempt_num, pre_review: bool = False)`)**: the parameter replaces `profile`. The audit line carries ` --critic-not-due` when `pre_review` is true, and the quality line always holds `--profile epic`. Nothing else of the brief changes.
- **Source (`run_gate4(self, pre_review: bool = False)`)**: the parameter replaces `profile`, and the early return for `pr` goes. A passing report is marked on the receipt with `pre_review=pre_review` added to the existing call of `mark_gate4_complete_on_receipt`; a refused mark is a failed attempt as today. After the mark a pre-review pass sets `last_commit_sha`, sets `last_verdict` to `Pre-Review Gate PASS (<first 7 characters>)`, saves the state and returns `(True, "Pre-Review Gate PASS")` without a ledger entry. The number of attempts does not change.
- **Source (`_try_fast_path_gate4_rebind`)**: a receipt whose `status` is not `PASS` still returns `(False, "gate4_incomplete")`. When its `gate4_complete` is not `True`, the function returns the result of `_verify_polyglot_registry().finalize_pre_review_receipt(self.root, epic_dir=self.epic_slug, base_ref=self.config.base_branch)`: `(True, <repository_sha>)` for `PASS`, else `(False, <reason>)`. The path for a receipt that is already `gate4_complete` does not change, with its review check, its audit and its rebind.
- **Source (`_complete_post_review_gate4`, `L7458`)**: it does not change. A refused completion leads to a full gate, as a refused rebind does today; after a code change that is the second full gate of `GPR-ST-05`.
- **New contract (brief `gate4-verifier` of `resume_context.py`)**: the sentence on the Pre-Review Gate becomes ``The Pre-Review Gate runs the same steps with `--critic-not-due` on the audit and ends with `verify_polyglot_registry.py --mark-pre-review-complete`; Gate 4 runs without the flag and ends with `--mark-gate4-complete`.``
- **Amended tests (`tests/test_g4t_pre_review_gate.py`)**: `_runner_run` tells the two briefs apart by `--critic-not-due` and records `brief:pre-review` and `brief:gate4`. The three tests expect these events, and the profile `epic` in both briefs. The functions keep their names, because the RED rows of the finished epic `gate4_throughput` name them. No other assertion changes.
- **Amended tests (`tests/test_dtrp_runner_critic_and_reports_integration.py`)**: `run_gate4(profile="epic")` becomes `run_gate4()`, `run_gate4(profile="pr")` becomes `run_gate4(pre_review=True)`; the parametrised test takes `pre_review: bool` with the ids `pre-review` and `gate4`; the brief test expects `--mark-pre-review-complete` instead of `` `--profile pr` ``.
- **Amended test (`tests/test_pcb_runner_integration.py`)**: `run_gate4(profile="epic")` becomes `run_gate4()`.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gpr_hp_05_...`) and in its docstring (`[GPR-HP-05] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). The repositories come from `audited_epic` of `tests/gpr_support.py` with `done=False`; the implementation step calls `finish_task` of `tests/vint_support.py`. The runner is real; only `_dispatch_persona`, the implementation step and the start of the reviewer are replaced. The verifier stub of a scenario really runs the `epic` profile and writes the proof receipt, the reviewer stub commits a record for HEAD, and the review check and the audit are the real scripts, so the marks are set by the production code. The event `audit` is recorded when a process with `audit_epic.py` starts.

## Definition of Done

- [x] A review without code changes leads to one verifier brief and a completed receipt (V2) — exit 0, 6 passed
- [x] A review that changes code leads to a second full gate with the same brief but for the flag (V2) — exit 0, 6 passed
- [x] A red check of the base stops the runner before the first wave unless a task owns it (V2) — exit 0, 6 passed
- [x] A base that cannot be read is reported and does not stop the runner (V2) — exit 0, 6 passed
- [x] A gate whose receipt cannot be marked starts no review (V2) — exit 0, 6 passed
- [x] The brief of `resume_context.py` names both marks (V3) — exit 0, 238 passed
- [x] The suites of the runner pass with the amended tests (V3, V4, V5, V6) — exit 0, 238, 64, 25 and 39 passed
- [x] The static checks pass on the files of this task, and `lifecycle_runner.py` is not reformatted (V7) — exit 0, ruff check, ruff format and mypy clean
- [x] The six assigned scenarios pass with a fresh JUnit report at `build/test-results/gpr-task-05.xml` (V8) — exit 0, 6 passed, build/test-results/gpr-task-05.xml written

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/gate_parity_round2/task_01_base_gate.md)
- Blocked by: [Task 03](../../epic/gate_parity_round2/task_03_pre_review_receipt.md)

## References & Rollback

- Reference HLD: [gate_parity_round2.md](../../epic/gate_parity_round2/gate_parity_round2.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_parity_round2/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

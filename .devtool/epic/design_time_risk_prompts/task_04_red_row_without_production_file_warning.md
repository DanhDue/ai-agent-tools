---
id: "task_04_red_row_without_production_file_warning"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T21:37:31Z"
completedAt: "2026-12-13T21:37:31Z"
labels: ["quality_gate"]
order: "a04"
review_tier: "full"
---

# Task 04: Design-Time Warning for a RED Row With No Production File

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

`check_task_contract.py --design` accepts a RED row on a task whose `Allowed files` are all tests. Such a row cannot fail for the right reason, because the task changes nothing the test depends on (observation 2398). This task adds one design-time warning for it. The spec also requires that the warning fire on no fixture of a pre-existing test, so it is added only when the run reports no problem ([SE-19](design_time_risk_prompts.md#spec-errata)).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `tests/test_dtrp_red_row_hint_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/test_check_task_contract.py`
- `tests/test_vint_amend_and_test_lock_integration.py`
- `tests/test_slqr_task_and_plan_contracts.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- It is a warning and not an error: a characterization task may legitimately hold tests only, and the fix is the author's choice between `RED: n/a` and naming the production file.
- It is added only when the run reports no problem: the fixtures of pre-existing tests that the rule would otherwise match are negative fixtures of other rules, and the spec narrows the rule instead of amending them (SE-19).
- The second form the spec measured (RED and GREEN rows that run different commands) is rejected and is not built.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/check_task_contract.py` (3588 lines): `Checker` (L126), `_is_test_path` (L1038-L1060), the uses of `entry.new` and `entry.pattern` (L1240-L1245), the design loop in `main` (L3505-L3545) and its cross-task checks `check_exclusive_ownership` and `check_r2_r3_parity` (L3533-L3534), `_rows` (L3579).
  - `tests/test_dtrp_red_row_hint_integration.py` (new).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_check_task_contract.py`, `tests/test_plq_task_contract_polyglot.py`, `tests/test_stack_lifecycle_registry.py`, `tests/test_vint_amend_and_test_lock_integration.py`, `tests/test_slqr_receipt_coverage_and_scaffolder.py`, `tests/test_slqr_task_and_plan_contracts.py`, and `check_epic_readiness.py`, which runs the script in design mode.
- **Cross-Platform Bridges**: the `warnings` list of `check_task_contract.py --design --json`.
- **Target Coverage Threshold**: the warning, and each of the three cases that must not warn, have a test; a regression test shows that none of the three pre-existing fixtures the unnarrowed rule matches gets the warning, and V7 shows that both true cases the spec cites still do.

### BDD SCENARIOS

Covers: DTRP-EC-08

```gherkin
Scenario: [DTRP-EC-08] [Tier C - Integration] A RED row on a test-only task warns at design time
Given an epic whose task "task_01_alpha" allows only "tests/test_calc.py (new)" and has a RED row, whose task "task_02_beta" allows only "tests/test_fmt.py (new)" and writes "RED: n/a — characterization" under its table, and whose task "task_03_gamma" allows "src/calc.py" and "tests/test_gamma.py (new)" with a RED row
When "check_task_contract.py --design --json" runs for the epic
Then "warnings" contains exactly one entry beginning "warning: task_01_alpha: RED row has no production file to fail on"
And no entry of "warnings" names "task_02_beta" or "task_03_gamma" and the exit code is the same as without the rule
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_red_row_hint_integration.py::test_dtrp_ec_08_a_red_row_on_a_test_only_task_warns_at_design_time` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_red_row_hint_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_task_contract.py tests/test_plq_task_contract_polyglot.py tests/test_stack_lifecycle_registry.py tests/test_vint_amend_and_test_lock_integration.py tests/test_slqr_receipt_coverage_and_scaffolder.py tests/test_slqr_task_and_plan_contracts.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_dtrp_red_row_hint_integration.py && ruff format --check skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_dtrp_red_row_hint_integration.py && mypy skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_dtrp_red_row_hint_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-04.xml tests/test_dtrp_red_row_hint_integration.py` | exit 0; results build/test-results/dtrp-task-04.xml | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_red_row_hint_integration.py::test_dtrp_ec_08_no_pre_existing_fixture_gets_the_warning` | exit 0; contains "3 passed" | — |
| V7 | GREEN | `python3 skills/dev-implementation/resources/scripts/check_task_contract.py --design --allow-existing-done-new --json --hld .devtool/epic/gate4_throughput/gate4_throughput.md --tasks .devtool/epic/gate4_throughput/task_01_restore_green_baseline.md && python3 skills/dev-implementation/resources/scripts/check_task_contract.py --design --allow-existing-done-new --json --hld .devtool/epic/lifecycle_telemetry_and_stage_progress_ui/lifecycle_telemetry_and_stage_progress_ui.en.md --tasks .devtool/epic/lifecycle_telemetry_and_stage_progress_ui/task_04_integration_and_cdp_acceptance_verification.md` | exit 0; contains "warning: task_01_restore_green_baseline: RED row has no production file to fail on"; contains "warning: task_04_integration_and_cdp_acceptance_verification: RED row has no production file to fail on" | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`check_task_contract.py`)**: `Checker` (L126) collects `problems` and `warnings`; `--json` prints both. `_is_test_path(path: str) -> bool` (L1038) classifies one `Allowed files` pattern. The design loop in `main` iterates over `tasks.items()` and has the parsed `Allowed files` entries (`entry.pattern`, `entry.new`) and the Verification rows of each task; its last design checks are `check_exclusive_ownership(check, tasks)` and `check_r2_r3_parity(check, args.hld, tasks)` (L3533-L3534), and `_rows(text)` (L3579) returns a task's parsed Verification rows.
- **New contract**: in design mode only, and only when the run reports no problem, append to `Checker.warnings`, once per task, the line `warning: <task_stem>: RED row has no production file to fail on; use "RED: n/a — <reason>" or list the production file whose change the test needs` when the task has at least one row whose phase is `RED` and every `Allowed files` entry satisfies `_is_test_path(entry.pattern)`. `main` evaluates it for every task after `check_r2_r3_parity`, while `Checker.problems` is empty, with `tc.parse_allowed_files(text)` and `_rows(text)`; `check_task` does not call it, because a problem found later in the run must still suppress it.
- **New contract — cases that do not warn**: a task with no `Allowed files` entry; a task with no `RED` row, which includes every task that writes `RED: n/a`; a task with at least one entry that is not a test path; every task of a run that reports a problem. The warning changes no exit code and is not emitted outside design mode.
- **Pre-existing fixtures (SE-19)**: without the condition on problems the rule matches three fixtures, each in a run that reports a problem: `tests/test_vint_amend_and_test_lock_integration.py` L561-L577 (`task_01_demo` in `test_vint_ec_10_a_red_row_with_another_green_command_raises_no_warning`), and `tests/test_slqr_task_and_plan_contracts.py` L703-L718 (`task_02_forbid` in `test_slqr_fr_04_design_fails_closed_on_each_independent_shift_left_violation`) and L868-L883 (`task_01_canon` in `test_canonical_test_glob_base_ref_historical_done_and_check_plan_edge_cases`). Neither file is edited.
- **Regression test**: `test_dtrp_ec_08_no_pre_existing_fixture_gets_the_warning`, parametrized over the three fixtures, rebuilds each with the owning suite's module-level builders (`import test_vint_amend_and_test_lock_integration as vint` and `import test_slqr_task_and_plan_contracts as slqr` at module top, as `tests/test_ohk_revise_and_replay.py` imports `test_check_epic_readiness`), using the same files, arguments and rows as the pre-existing test. It runs `check_task_contract.py --design --json` on the rebuilt fixture and asserts that no `warnings` entry contains `RED row has no production file to fail on`. Its docstring starts `[DTRP-EC-08] [Tier C - Integration]`.
- **True cases**: the two tasks the spec cites, `gate4_throughput/task_01_restore_green_baseline.md` and `lifecycle_telemetry_and_stage_progress_ui/task_04_integration_and_cdp_acceptance_verification.md`, report no problem and warn under `--design --allow-existing-done-new`, the flag that `check_epic_readiness.py --post-design` passes (V7). Under plain `--design` their finished epics also report the `(new)` files of done tasks as existing, so no warning is expected there.
- `tests/test_plq_task_contract_polyglot.py` asserts `warnings == []` (L587) for a task whose only entry is `lib/cart.dart`, which is not a test path; it stays true.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] A test-only task with a RED row produces exactly one warning that names the task (V2) — exit 0, 8 passed
- [x] A `RED: n/a` task, a task with a production file and a task with no `Allowed files` entry produce none, and the exit code is unchanged (V2) — exit 0, 8 passed
- [x] Every existing task-contract suite passes (V3) — exit 0, 204 passed
- [x] Lint, format and type checks pass on both files (V4) — exit 0, ruff clean, mypy no issues in 2 source files
- [x] The assigned scenario passes with a fresh JUnit report (V5) — exit 0, 8 passed, build/test-results/dtrp-task-04.xml
- [x] No fixture of a pre-existing test gets the warning (V6) — exit 0, 3 passed
- [x] Both true cases the spec cites still get the warning (V7) — exit 0, both warnings printed

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/check_task_contract.py` and delete `tests/test_dtrp_red_row_hint_integration.py`.

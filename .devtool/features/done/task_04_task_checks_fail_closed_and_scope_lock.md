---
id: "task_04_task_checks_fail_closed_and_scope_lock"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T08:16:06Z"
completedAt: "2026-12-13T08:16:06Z"
labels: ["quality_gate", "verification"]
order: "a04"
review_tier: "full"
---

# Task 04: Fail RED Rows That Cannot Run, Enforce the Existing-Test Lock in the SCOPE Row and Print a Verdict Line

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

`run_task_checks.py` accepts exit 127 as a valid RED failure for every non-pytest command, and its SCOPE row lets an implementer rewrite an old test as long as the file is in `Allowed files`. This task closes both and adds the `TASK_CHECKS:` verdict line.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `tests/test_vint_task_checks_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `tests/vint_support.py` (new)
- `skills/dev-implementation/resources/scripts/test_run_task_checks.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The SCOPE row has no base ref, so it compares the working tree with `HEAD` (HLD SE-02). The audit remains the authority for the whole epic range.
- The opt-in cannot be self-granted: `Files` is inside `core_sections`, so editing the features copy raises `TASK_TAMPERED_ERROR` before any row runs.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_task_checks.py` (1005 lines): `run_row` (L634-L684), `scope_row` (L721-L747), `run` (L831-L954).
  - `tests/test_vint_task_checks_integration.py` (new).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `tests/test_tsl_test_state_lock.py`, `tests/test_hwt_wait_telemetry.py`, `tests/test_task_contract_ergonomics_e2e.py`, `tests/test_g4t_pre_review_gate.py`.
- **Cross-Platform Bridges**: the stdout contract of `run_task_checks.py` read by implementer and reviewer briefs.
- **Target Coverage Threshold**: both new failure reasons and the verdict line in `red`, `measure` and `verify` modes have a test.

### BDD SCENARIOS

Covers: VINT-HP-08, VINT-EC-11, VINT-AR-04

```gherkin
Scenario: [VINT-HP-08] [Tier C - Integration] run_task_checks prints one verdict line
Given a task with one GREEN row and one TIER-B row that both pass
When "run_task_checks.py verify <task mirror>" runs
Then it exits with code 0 and the last stdout line is "TASK_CHECKS: mode=verify result=PASS passed=3 failed=0 blocked=0 failing=none"

Scenario: [VINT-EC-11] [Tier C - Integration] A RED row whose command cannot run fails
Given a task whose RED row V1 has command "definitely-not-a-command --version" and Expect "exit non-zero"
When "run_task_checks.py red <task mirror>" runs
Then it exits with code 1 and stdout contains "V1 RED FAIL command could not run (exit 127)"

Scenario: [VINT-AR-04] [Tier C - Integration] The SCOPE row rejects an unauthorised edit and the opt-in cannot be self-granted
Given a task whose Allowed files list "tests/test_legacy.py" without (amend) and a working tree that changes an assertion in that pre-existing file
When "run_task_checks.py verify <task mirror>" runs
Then it exits with code 1 and stdout contains "existing test modified without (amend): tests/test_legacy.py"
And when the implementer adds "(amend) — because" to the bullet in ".devtool/features/<task>.md" only, the next run exits with code 2 and stderr contains "TASK_TAMPERED_ERROR"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_task_checks_integration.py::test_vint_ec_11_red_row_with_missing_command_fails` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_task_checks_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_task_checks.py tests/test_tsl_test_state_lock.py tests/test_hwt_wait_telemetry.py tests/test_task_contract_ergonomics_e2e.py tests/test_g4t_pre_review_gate.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_task_checks.py tests/test_vint_task_checks_integration.py && ruff format --check skills/dev-implementation/resources/scripts/run_task_checks.py tests/test_vint_task_checks_integration.py && mypy skills/dev-implementation/resources/scripts/run_task_checks.py tests/test_vint_task_checks_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-04.xml tests/test_vint_task_checks_integration.py` | exit 0; results build/test-results/vint-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/run_task_checks.py`)**: `run_row` sets `reason` from `mismatch(row, code, text)` and, for RED rows, from `validate_pytest_red`, which returns `None` for non-pytest commands (L209-L228). `scope_row(layout, allowed_patterns)` (L721) returns a record with `violations`. `run` prints one line per record, then `Result:` and `Evidence:` (L905-L910). In `verify` mode the records are the rows in `VERIFY_PHASES` plus the SCOPE record.
- **New contract — RED rows**: in `run_row`, when `row.phase == "RED"` and `task_contract.red_command_could_not_run(code)`, set the reason to `command could not run (exit <code>)`. This replaces any other reason and applies to every command.
- **New contract — SCOPE row**: `scope_row(layout, allowed_patterns, *, amend_patterns: Sequence[str] = ())`. After the existing loop, for each `ExistingTestChange` from `existing_test_modifications(layout.root, "HEAD", None)` whose path no pattern in `amend_patterns` matches (`path_matches`), build the text `existing test modified without (amend): <path>`. When `integrity_mode(layout.root)` is `enforce`, append it to `violations`; when it is `report`, append it to a new record key `disclosed` and leave the outcome unchanged. `run` passes the patterns of the entries with `amend=True`.
- **New contract — verdict line**: in `run`, after the `Evidence:` line, print `TASK_CHECKS: mode=<mode> result=<PASS|FAIL> passed=<n> failed=<n> blocked=<n> failing=<ids|none>`. The counts are over all records of the run, including SCOPE; `failing` is the comma-separated ids of the records with outcome `FAIL` in run order, or `none`. The `status` mode prints no such line. The `Result:` and `Evidence:` lines do not change.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] A RED row that exits 126 or 127 is `FAIL` with `command could not run (exit <n>)` (V2) — exit 0, 14 passed
- [x] The SCOPE row fails on a changed assertion in a tracked test without `(amend)`, passes with it, and only discloses in `report` mode (V2) — exit 0, 14 passed
- [x] Adding `(amend)` to the features copy alone stops the run with `TASK_TAMPERED_ERROR` (V2) — exit 0, 14 passed
- [x] `red`, `measure` and `verify` end with one `TASK_CHECKS:` line whose counts match the printed records (V2) — exit 0, 14 passed
- [x] Existing task-check suites pass (V3) — exit 0, 133 passed, 26 subtests passed
- [x] Lint, format and type checks pass on both files (V4) — exit 0, ruff clean, mypy no issues in 2 source files
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 14 passed, build/test-results/vint-task-04.xml fresh

## Dependencies & Blockers

- Blocked by [Task 03](../../epic/verification_integrity/task_03_amend_grammar_and_existing_test_detector.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/run_task_checks.py` and delete `tests/test_vint_task_checks_integration.py`.

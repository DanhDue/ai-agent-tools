---
id: "task_07_prove_epic_tests_classification"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T08:18:08Z"
completedAt: "2026-12-13T08:18:08Z"
labels: ["quality_gate", "verification"]
order: "a07"
review_tier: "full"
---

# Task 07: Prove RED Rows With a Control Run and a Revert Run and Write the Receipt

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

This task adds the proof itself: for every RED row of every done task it runs the row's command at HEAD and again without the production change, classifies the pair of results, and writes a receipt bound to the code tree. Receipt reuse, precondition refusals, probe handling, ad hoc mode and the `d3nexus` subcommand are Task 08.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (new)
- `tests/test_vint_prove_classification_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/proof_revert.py` (new)
- `skills/dev-implementation/resources/scripts/proof_workspace.py` (new)
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/vint_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The control run is what separates a valid failure from an environment failure: a command that cannot run, or a test that fails at HEAD, fails the control and can never be counted as proof.
- All control runs happen before the single revert, so the tree changes state once and compiled stacks build at most two states.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (new): `ProofUnit`, `RunResult`, `collect_units`, `rows_digest`, `classify`, `prove_epic`, `main`.
  - `tests/test_vint_prove_classification_integration.py` (new).
  - Read only: `skills/dev-implementation/resources/scripts/run_task_checks.py` `run_command` (L563-L602) and `mismatch` (L603-L612); `skills/dev-implementation/resources/scripts/audit_epic.py` `marked_done` (L81-L86) and `show` (L67-L72); `skills/quality_check/resources/scripts/verify_polyglot_registry.py` `compute_code_tree_fingerprint` (L1002-L1036).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `skills/dev-implementation/resources/scripts/test_run_task_checks.py` (modules this script imports).
- **Cross-Platform Bridges**: the receipt `build/quality/negative_proof.json`, read by Tasks 09, 10 and 11.
- **Target Coverage Threshold**: every row of the status table has a test.

### BDD SCENARIOS

Covers: VINT-HP-01, VINT-EC-01, VINT-EC-02, VINT-EC-03, VINT-EC-06, VINT-EC-13, VINT-EC-14, VINT-AR-03, VINT-FR-01, VINT-FR-02

```gherkin
Scenario: [VINT-HP-01] [Tier C - Integration] A genuine RED row is proven and a receipt is written
Given the fixture epic adds "src/calc.py" defining "add" and "tests/test_calc.py" defining "test_add" that asserts add(2, 3) == 5
And task "task_01_calc" has RED row V1 with command "python3 -m pytest -q tests/test_calc.py::test_add"
When "prove_epic_tests.py --epic-dir demo --base main" runs in the epic worktree
Then it exits with code 0 and stdout contains the line "task_01_calc V1 PROVEN"
And the last stdout line is "NEGATIVE_PROOF: status=PASS mode=enforce proven=1 not_proven=0 unprovable=0 blocked=0 exempt=0 cached=no"
And "build/quality/negative_proof.json" has "status" "PASS", rows[0].control_exit 0 and rows[0].revert_exit not equal to 0

Scenario: [VINT-EC-01] [Tier C - Integration] A vacuous test is reported as not proven
Given the fixture epic adds "src/calc.py" and "tests/test_calc.py" whose "test_add" contains only "assert True"
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then it exits with code 1 and stdout contains "task_01_calc V1 NOT_PROVEN"
And the last stdout line contains "status=FAIL" and "not_proven=1"

Scenario: [VINT-EC-02] [Tier C - Integration] A row that needs a live environment is never executed
Given task "task_01_calc" has RED row V1 whose command appends a line to "<tmp>/ran.log" and whose Needs cell is "TEST_DATABASE_URL"
And the environment variable TEST_DATABASE_URL is set
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then stdout contains "task_01_calc V1 UNPROVABLE needs live environment"
And "<tmp>/ran.log" does not exist and the last stdout line contains "status=PASS" and "unprovable=1"

Scenario: [VINT-EC-03] [Tier C - Integration] A task without RED rows is exempt
Given task "task_03_rename" has no RED row and the line "RED: n/a — pure rename, no behaviour change" under its Verification table
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then stdout contains "task_03_rename - EXEMPT pure rename, no behaviour change" and the last stdout line contains "exempt=1"

Scenario: [VINT-EC-06] [Tier C - Integration] A test that disappears with the code is unprovable, never proven
Given the fixture epic adds "src/calc.py" containing both "add" and a function "test_add_inline"
And task "task_01_calc" has RED row V1 with command "python3 -m pytest -q src/calc.py::test_add_inline"
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then stdout contains "task_01_calc V1 UNPROVABLE tests removed with the code"
And the last stdout line contains "status=PASS", "proven=0" and "unprovable=1"

Scenario: [VINT-EC-13] [Tier A - Unit] A control run that ran no tests is blocked, never proven
Given a proof unit with command "cargo test --lib vint_no_match"
And a control result built from the fixture "cargo_test_no_match.txt" (exit 0) and a revert result built from the fixture "cargo_test_compile_error.txt" (exit 101)
When "prove_epic_tests.classify" classifies the unit
Then it returns status "BLOCKED" with detail "control ran no tests"

Scenario: [VINT-EC-14] [Tier A - Unit] A Rust row is unprovable when an unsplittable file was reverted whole
Given a proof unit with command "cargo test -p cart --lib pricing", a control result with exit 0 whose output contains "running 2 tests", and a revert result built from the fixture "cargo_test_compile_error.txt" (exit 101)
When "prove_epic_tests.classify" classifies the unit with unsplittable paths ["src/pricing.rs"]
Then it returns status "UNPROVABLE" with detail "unsplittable inline tests reverted: src/pricing.rs"
And with no unsplittable path the same inputs return status "PROVEN"
And a unit with command "python3 -m pytest -q tests/test_calc.py::test_add", control exit 0 and revert exit 1 returns status "PROVEN" for unsplittable paths ["src/pricing.rs"]

Scenario: [VINT-AR-03] [Tier C - Integration] All control runs finish before the tree is reverted
Given three done tasks, each with one RED row whose command appends its row label and the output of "test -f src/calc.py && echo present || echo absent" to "<tmp>/order.log"
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then "<tmp>/order.log" has six lines where the first three end with "present" and the last three end with "absent"

Scenario: [VINT-FR-01] [Tier C - Integration] A command that cannot run is blocked, never proven
Given task "task_01_calc" has RED row V1 with command "definitely-not-a-command tests/test_calc.py"
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then it exits with code 1 and stdout contains "task_01_calc V1 BLOCKED control failed: exit 127"
And the last stdout line contains "status=BLOCKED", "proven=0" and "blocked=1"

Scenario: [VINT-FR-02] [Tier C - Integration] A row that exceeds its timeout is blocked
Given task "task_01_calc" has RED row V1 with command "sleep 30"
When "prove_epic_tests.py --epic-dir demo --base main --row-timeout 1" runs
Then it finishes in under 15 seconds and stdout contains "task_01_calc V1 BLOCKED control failed: timeout after 1 s"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_prove_classification_integration.py::test_vint_ec_01_vacuous_test_is_reported_as_not_proven` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_prove_classification_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_audit_epic.py skills/dev-implementation/resources/scripts/test_run_task_checks.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/prove_epic_tests.py tests/test_vint_prove_classification_integration.py && ruff format --check skills/dev-implementation/resources/scripts/prove_epic_tests.py tests/test_vint_prove_classification_integration.py && mypy skills/dev-implementation/resources/scripts/prove_epic_tests.py tests/test_vint_prove_classification_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-07.xml tests/test_vint_prove_classification_integration.py` | exit 0; results build/test-results/vint-task-07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: `run_task_checks.run_command(command, root, timeout, phase=None, wait_stats=None) -> tuple[int | None, bytes]` returns `None` as the exit code when the process group was killed on timeout. `audit_epic.marked_done(root, mirror, text)` decides whether a task is done. `task_contract.parse_verification(text)` returns `(rows, red_na_reason)`.
- **New contract — command line**: `prove_epic_tests.py --epic-dir <epic_dir> --base <base_ref> [--row-timeout 600]`, run inside the candidate worktree. An unknown base, a missing epic directory or no task mirror prints `error: <text>` on stderr and exits 2 without writing a receipt.
- **New contract — units**: `collect_units(root: Path, epic_dir: str) -> list[ProofUnit]` with `ProofUnit(task: str, row: str, command: str, needs: tuple[str, ...], expect_text: str, exempt_reason: str | None)`. It reads the task mirrors at HEAD under `.devtool/epic/<epic_dir>/`, keeps those that are done and have a `## Verification` section, and yields one unit per RED row. A task with `RED: n/a` yields one unit with `row="-"` and the reason; a done task with no RED row and no `RED: n/a` yields one with the reason `no RED row`. `rows_digest(units) -> str` is the SHA-256 of the sorted lines `<task>\t<row>\t<command>`.
- **New contract — classification**: `RunResult(exit_code: int | None, output: str, seconds: float)` and the pure function `classify(unit: ProofUnit, control: RunResult | None, revert: RunResult | None, *, timeout: int, unsplittable: Sequence[str] = ()) -> tuple[str, str]`, which returns `(status, detail)` by the first matching rule:

  | Condition | Status | Detail |
  |---|---|---|
  | `exempt_reason` set | `EXEMPT` | the reason |
  | `needs` not empty | `UNPROVABLE` | `needs live environment` |
  | control exit is `None` | `BLOCKED` | `control failed: timeout after <t> s` |
  | `no_tests_ran(command, control exit, control output)` | `BLOCKED` | `control ran no tests` |
  | control exit is not 0 | `BLOCKED` | `control failed: exit <n>` |
  | revert exit is `None` | `BLOCKED` | `timeout after <t> s` |
  | `no_tests_ran(command, revert exit, revert output)` | `UNPROVABLE` | `tests removed with the code` |
  | revert exit is 0 | `NOT_PROVEN` | `passes without the change` |
  | `unsplittable` is not empty and `proof_revert.row_stack(command) == "rust"` | `UNPROVABLE` | `unsplittable inline tests reverted: <first path>`, followed by ` (+<n> more)` when there are more |
  | otherwise | `PROVEN` | empty |

  The fourth rule: `cargo test` exits 0 when its filter matches nothing, so a passing control proves nothing unless tests ran (HLD SE-15). The ninth rule: `prove_epic` passes `RevertOutcome.unsplittable`; when a file with inline tests was reverted whole, a failing `rust` row may have lost its test together with the code, so it is never `PROVEN` (HLD SE-16). A row that passes in the revert state is still `NOT_PROVEN`. Rows with a `needs` cell are never executed. Units with an identical command are executed once and share the result. The row's own `Expect` is not enforced on the revert run; `matches_red_expect` records `run_task_checks.mismatch(...) is None` for information.
- **New contract — sequence**: resolve `merge_base = git merge-base <base> HEAD`; enter `proof_worktree(root, epic_dir)`; run every control with `run_command(command, workspace.path, timeout)`; call `compute_revert_set(root, merge_base)` and `apply_revert(workspace.path, plan)` once; run the revert command for each row whose control exited 0; leave the context; print; write the receipt.
- **New contract — output**: one line per unit, `<task> <row> <STATUS> <detail>` with single spaces and no trailing space when the detail is empty. Aggregate status: `FAIL` when any row is `NOT_PROVEN`, otherwise `BLOCKED` when any row is `BLOCKED`, otherwise `PASS`. Last stdout line: `NEGATIVE_PROOF: status=<S> mode=<enforce|report> proven=<n> not_proven=<n> unprovable=<n> blocked=<n> exempt=<n> cached=no`. Exit code 0 for `PASS`, and for any status when `task_contract.integrity_mode(root)` is `report`; otherwise 1.
- **New contract — receipt**: `<root>/build/quality/negative_proof.json` with exactly the keys of the HLD example (`schema`, `status`, `mode`, `head_sha`, `code_tree_sha`, `merge_base_sha`, `rows_digest`, `cache_seed`, `cache_mounts`, `revert_set`, `rows`). Each row has `task`, `row`, `command`, `status`, `detail`, `control_exit`, `revert_exit`, `matches_red_expect`, `control_seconds`, `revert_seconds` and `output_tail` (the last 20 non-empty lines of the revert run, or of the control run when there was no revert run). It is written to a temporary file in the same directory and moved into place as the last step.
- The script imports `audit_epic`, `task_contract`, `run_task_checks`, `proof_revert` and `proof_workspace` from its own directory, and `compute_code_tree_fingerprint` from `skills/quality_check/resources/scripts` relative to the kit root.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies. The commands under proof in these tests are `python3 -m pytest` on files of the fixture and shell built-ins.

## Definition of Done

- [x] A real test is `PROVEN`, a vacuous test is `NOT_PROVEN` and fails the proof (V2) — exit 0, 31 passed
- [x] A missing command, a timeout and a control run that ran no tests are `BLOCKED`, never `PROVEN` (V2) — exit 0, 31 passed
- [x] A failing `rust` row is `UNPROVABLE` when an unsplittable file was reverted whole, and `PROVEN` otherwise (V2) — exit 0, 31 passed
- [x] A row with `Needs` is `UNPROVABLE` without being executed, an inline test removed with the code is `UNPROVABLE`, and a `RED: n/a` task is `EXEMPT` (V2) — exit 0, 31 passed
- [x] All control runs finish before the tree is reverted (V2) — exit 0, 31 passed
- [x] The receipt and the `NEGATIVE_PROOF:` line match the HLD contract (V2) — exit 0, 31 passed
- [x] Audit and task-check suites pass (V3) — exit 0, 73 passed, 36 subtests passed
- [x] Lint, format and type checks pass on both files (V4) — exit 0, ruff and mypy clean
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 31 passed, build/test-results/vint-task-07.xml

## Dependencies & Blockers

- Blocked by [Task 02](../../epic/verification_integrity/task_02_registry_runner_signals_and_rust_splitter.md), [Task 03](../../epic/verification_integrity/task_03_amend_grammar_and_existing_test_detector.md), [Task 05](../../epic/verification_integrity/task_05_proof_revert_set_and_adapters.md) and [Task 06](../../epic/verification_integrity/task_06_proof_workspace.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Delete `skills/dev-implementation/resources/scripts/prove_epic_tests.py` and `tests/test_vint_prove_classification_integration.py`.

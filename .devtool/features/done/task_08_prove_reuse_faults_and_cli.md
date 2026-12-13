---
id: "task_08_prove_reuse_faults_and_cli"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T08:58:28Z"
completedAt: "2026-12-13T08:58:28Z"
labels: ["quality_gate", "verification", "cli"]
order: "a08"
review_tier: "full"
---

# Task 08: Add Receipt Reuse, Precondition Refusals, Probe Handling, Ad Hoc Mode and the prove-tests Subcommand

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

The proof from Task 07 runs every time and assumes a clean candidate. This task makes it reuse a receipt that still matches, refuse a dirty candidate, block rows when the reverted workspace is invalid, leave nothing behind on a crash, and prove one command without task contracts so that the cost can be measured on a real repository.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py`
- `bin/d3nexus`
- `tests/test_vint_prove_reuse_and_faults_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/proof_revert.py` (new)
- `skills/dev-implementation/resources/scripts/proof_workspace.py` (new)
- `tests/vint_support.py` (new)
- `tests/test_vint_prove_classification_integration.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Receipt reuse keeps the Code-Tree Equivalence Fast-Path intact: a metadata-only commit after Gate 4 does not rerun any test.
- Ad hoc mode exists for Task 13. It writes no receipt, so it cannot certify anything.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (created by Task 07): `prove_epic`, `main`; new `prove_command` for ad hoc mode.
  - `bin/d3nexus` (82 lines): `SUBCOMMANDS` (L14-L70).
  - `tests/test_vint_prove_reuse_and_faults_integration.py` (new).
- **Downstream Callers**: `tests/test_vint_prove_classification_integration.py`, `tests/test_awso_end_to_end_acceptance.py` (exercises `bin/d3nexus` dispatch).
- **Cross-Platform Bridges**: the `d3nexus prove-tests` command named in Gate 4 briefs.
- **Target Coverage Threshold**: reuse, dirty refusal, probe failure, crash path and ad hoc mode each have a test.

### BDD SCENARIOS

Covers: VINT-HP-02, VINT-ST-07, VINT-FR-05, VINT-FR-06, VINT-FR-07

```gherkin
Scenario: [VINT-HP-02] [Tier C - Integration] A metadata-only commit reuses the receipt without creating a worktree
Given the proof of VINT-HP-01 has written a receipt
And a commit that changes only ".devtool/epic/demo/review_results.md" is added to the epic branch
When "prove_epic_tests.py --epic-dir demo --base main" runs again
Then it exits with code 0 and the last stdout line ends with "cached=yes"
And no directory "<repo>/.worktrees/demo-proof" was created during the run

Scenario: [VINT-ST-07] [Tier C - Integration] A blocked receipt is never reused
Given the proof of VINT-FR-06 has written a receipt with status "BLOCKED" for a dirty epic worktree
And the uncommitted change is discarded, so HEAD and the task rows are the same as in that run
When "prove_epic_tests.py --epic-dir demo --base main" runs again
Then the last stdout line contains "status=PASS" and ends with "cached=no"
And "build/quality/negative_proof.json" has "status" "PASS"

Scenario: [VINT-FR-05] [Tier C - Integration] An exception during the runs still removes the worktree and writes no receipt
Given the revert step raises an unexpected OSError
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then it exits with a non-zero code, "<repo>/.worktrees/demo-proof" does not exist and "build/quality/negative_proof.json" does not exist

Scenario: [VINT-FR-06] [Tier C - Integration] A dirty candidate worktree is refused
Given the epic worktree has an uncommitted change to "src/calc.py"
When "prove_epic_tests.py --epic-dir demo --base main" runs
Then it exits with code 1, the last stdout line contains "status=BLOCKED" and stdout contains "working tree not clean"
And no directory "<repo>/.worktrees/demo-proof" was created

Scenario: [VINT-FR-07] [Tier C - Integration] A failed state probe blocks every row of that stack
Given a revert adapter whose state probe exits with code 1 after the revert is applied
When "prove_epic_tests.py --epic-dir demo --base main" runs on an epic with two RED rows of that stack
Then both rows are reported "BLOCKED revert state invalid" and no revert run is executed
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_prove_reuse_and_faults_integration.py::test_vint_fr_06_dirty_candidate_worktree_is_refused` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_prove_reuse_and_faults_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_prove_classification_integration.py tests/test_awso_end_to_end_acceptance.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/prove_epic_tests.py tests/test_vint_prove_reuse_and_faults_integration.py && ruff format --check skills/dev-implementation/resources/scripts/prove_epic_tests.py tests/test_vint_prove_reuse_and_faults_integration.py && mypy skills/dev-implementation/resources/scripts/prove_epic_tests.py tests/test_vint_prove_reuse_and_faults_integration.py --ignore-missing-imports --follow-imports=silent && python3 bin/d3nexus prove-tests --help` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-08.xml tests/test_vint_prove_reuse_and_faults_integration.py` | exit 0; results build/test-results/vint-task-08.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: `bin/d3nexus` maps a subcommand to a script path in `SUBCOMMANDS`, for example `"audit-epic": "skills/dev-implementation/resources/scripts/audit_epic.py"`.
- **New contract — reuse**: before creating a workspace, read `build/quality/negative_proof.json`. When it parses, has `schema` 1, its `code_tree_sha`, `merge_base_sha` and `rows_digest` equal the values computed now, its `status` is not `BLOCKED` and none of its rows has the status `BLOCKED`, print its rows and the verdict line with `cached=yes`, create no worktree, leave the file untouched, and exit by the same rule as a fresh run. `--no-cache` skips this step. An unreadable or mismatching receipt is ignored. A blocked receipt is never reused, because it records the environment of one run (a dirty tree, a full disk, a missing command, a timeout) and none of the three keys changes when that environment recovers (HLD SE-17).
- **New contract — clean candidate**: in epic mode, when `git status --porcelain` has an entry outside `.devtool/` and `build/quality/`, print `- - BLOCKED working tree not clean`, write a receipt with status `BLOCKED`, an empty `rows` list and the extra key `blocked_reason`, print the verdict line with `status=BLOCKED`, and exit 1 (0 in `report` mode). No worktree is created. `ProofBlocked` from `proof_worktree` is handled the same way with its `reason` as the text.
- **New contract — probes**: after `apply_revert`, a row whose `proof_revert.row_stack(command)` is a key of `probe_failures` gets `BLOCKED` with the detail `revert state invalid` and has no revert run.
- **New contract — crash safety**: an unexpected exception propagates with a non-zero exit after the context manager has removed the worktree. No receipt is written or replaced on that path.
- **New contract — ad hoc mode**: `prove_epic_tests.py --command "<cmd>" --base <base_ref> [--repo <path>] [--row-timeout 600] [--measure-out <file>]`. `--command` and `--epic-dir` are mutually exclusive and one is required. The source worktree is `--repo` or the current git top level; the workspace name is `adhoc`; the single unit is task `adhoc`, row `C1`. A dirty source prints `warning: working tree not clean; proving HEAD` on stderr and continues. The verdict line has `mode=adhoc`. No receipt is written. Exit code 0 when the row is `PROVEN` and, if `--measure-out` was given, the proof worktree no longer exists after cleanup; otherwise 1.
- **New contract — `--measure-out`**: a JSON object with `schema` 1, `head_sha`, `merge_base_sha`, `command`, `status`, `detail`, `control_exit`, `revert_exit`, `control_seconds`, `revert_seconds`, `cache_seed`, `cache_mounts`, `revert_set_size`, `control_compiling` and `revert_compiling` (the names captured by `^\s*Compiling\s+(\S+)\s+v` in each run's output), `proof_worktree_apparent_bytes` (sum of `st_blocks * 512` over regular files, symlinks not followed, measured before removal), `free_bytes_before`, `free_bytes_after_runs`, `free_bytes_after_cleanup`, and `worktree_removed`. The file contains no absolute path.
- **New contract — subcommand**: add `"prove-tests": "skills/dev-implementation/resources/scripts/prove_epic_tests.py"` to `SUBCOMMANDS`, in alphabetical position.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies. VINT-FR-07 registers a failing probe in `proof_revert.STATE_PROBES` and its programs in `PROBE_PROGRAMS` for the duration of the test.

## Definition of Done

- [x] A matching receipt is reused with `cached=yes` and no worktree is created; a `BLOCKED` receipt with the same keys is computed again (V2) — exit 0, 44 passed
- [x] A dirty candidate and a blocked disk budget yield a `BLOCKED` receipt without a worktree (V2) — exit 0, 44 passed
- [x] A failed state probe blocks the rows of its stack without running them (V2) — exit 0, 44 passed
- [x] An exception leaves no proof worktree and no new receipt (V2) — exit 0, 44 passed
- [x] Ad hoc mode proves one command, writes no receipt and writes the measurement file (V2) — exit 0, 44 passed
- [x] `d3nexus prove-tests` dispatches to the script; classification and CLI suites pass (V3) — exit 0, 37 passed
- [x] Lint, format and type checks pass and `d3nexus prove-tests --help` exits 0 (V4) — exit 0, ruff, mypy and --help clean
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 44 passed, build/test-results/vint-task-08.xml

## Dependencies & Blockers

- Blocked by [Task 07](../../epic/verification_integrity/task_07_prove_epic_tests_classification.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/prove_epic_tests.py` to its Task 07 state and `bin/d3nexus`, and delete `tests/test_vint_prove_reuse_and_faults_integration.py`.

---
id: "task_04_readiness_links_baseline_and_traceability"
status: "done"
priority: "high"
assignee: null
epic: "readiness_packaging_and_contract_parser_hardening"
dueDate: null
created: "2026-12-21T20:45:00+07:00"
modified: "2026-12-21T16:31:04Z"
completedAt: "2026-12-21T16:31:04Z"
labels: ["feature", "readiness"]
order: "a04"
review_tier: "full"
---

# Task 04: Readiness Hardening — Tracked Links, Baseline Parity, Traceability, and Wave Order

Epic: [readiness_packaging_and_contract_parser_hardening](../../epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md)

## Requirement Analysis

Resolve eight readiness, baseline, and traceability defects (`#2163`, `#2364`, `#2412`, `#2100`, `#2365`, `#2413`, `#2468`, `#2472`; `LCD-3`):

1. **Deduplicate `parse_integration_test_roots` (`#2163`)**: Remove the duplicate `parse_integration_test_roots` definition in `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (`L69-L74`) and call `tc.parse_integration_test_roots(hld_text)` directly so backticks never silently disable R6.
2. **Wire `--check-tracked-links` into R1 (`#2364`)**: In `check_preflight()` (`L199-L236`), pass `--check-tracked-links` to `check_document.py` for HLD/BDD/spec, `handoff.md`, and `task_*.md` so untracked local links fail R1 before worktree creation.
3. **Baseline `.devtool/` dirty tolerance, `(new)` glob skip, and worker env parity (`#2412`, `#2100`)**:
   - In `check_baseline()` (`L810-L855`), inspect `git status --porcelain` paths; skip with `R8 WARN baseline skipped: dirty tree` only when any dirty path lies outside `.devtool/`.
   - Skip any baseline row whose command path tokens match any `(new)` entry via `tc.path_matches` (in addition to raw substring match).
   - Execute baseline rows under the dispatched worker environment (`agy_dispatch._isolate_launch_env(ctx.root, dict(os.environ))`, falling back to `rtc.kit_env()`) so `CARGO_BUILD_JOBS` and shared toolchain vars match worker execution.
4. **Spec-clause traceability and wave-order inversion checks (`#2365`, `#2413`, `#2468`, `LCD-3`)**:
   - Scan the epic's design spec for explicit requirement/acceptance IDs (`REQ-\d+`, `AC-\d+`) and any HLD `## Spec Requirements` table: emit `R6 WARN` when an explicit spec ID is referenced by no task, and `R6 FAIL` when an HLD `## Spec Requirements` table row has an empty scenario/task mapping.
   - Build the task dependency DAG from `Blocked by` references: emit `R6 FAIL` when a task's `Verification` row or covered BDD scenario invokes a `(new)` script/CLI path owned by a later (non-ancestor) task, and `R6 WARN` when a covered scenario explicitly references a new symbol owned by a downstream dependent task.
5. **Quiet-on-success script stdout mismatch (`#2472`, `LCD-3`)**:
   - When a task's `Verification` row runs a `(new)` script created by another task whose contract states it prints nothing on success (`prints nothing`, `silent on success`, `no stdout on success`) and the row's `Expect` has `exit 0` with non-empty `contains`, emit `R6 WARN` naming the producer task and stdout mismatch.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py` (amend) — `#2364` stages English epic link targets in `build_ready_epic` fixture while preserving untracked-link rejection coverage
- `tests/test_rpcph_readiness_traceability_and_baseline_integration.py` (new)

Read-only context:
- `.devtool/epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md`
- `.devtool/epic/readiness_packaging_and_contract_parser_hardening/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `scripts/agy_dispatch.py`
- `scripts/dev_config.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Keeping Task 04 scoped strictly to `check_epic_readiness.py` gives zero file overlap with Task 03 (`check_task_contract.py` + `verification-rows.md`), enabling parallel Wave 2 execution.
- Restricting new traceability/quiet-stdout checks to explicit triggers (`LCD-3`) preserves `Result: 0 FAIL, 0 WARN — PASS` on legacy readiness fixtures (`test_check_epic_readiness.py:L513`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (`1238` lines): `load_context` (`L77-L118`), `check_preflight` (`L128-L238`), `check_gate4_coverage` (`L666-L717`), `check_baseline` (`L810-L855`), plus new `_baseline_worker_env`, new `_check_spec_clause_traceability`, new `_check_wave_order_inversion`, and new `_check_quiet_script_stdout`.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RPCPH-HP-04, RPCPH-EC-04, RPCPH-ST-04, RPCPH-AR-04, RPCPH-FR-04

```gherkin
Scenario: [RPCPH-HP-04] [Tier C - Integration] check_epic_readiness strips backticks from R6 roots and runs --baseline cleanly under worker env when only .devtool/ is dirty
Given a temporary git repository with a valid epic whose HLD writes "Integration test roots: `tests/integration/`" (with backticks), an uncommitted file inside ".devtool/epic/demo/notes.md", and a GREEN row echoing "$CARGO_BUILD_JOBS" expecting "exit 0"
When "check_epic_readiness.py demo --baseline" executes
Then R6 parses "tests/integration/" without backticks and reports "R6 PASS", and R8 executes the baseline row (not skipped as dirty tree) with "CARGO_BUILD_JOBS" populated from the worker environment and reports "R8 PASS"

Scenario: [RPCPH-EC-04] [Tier C - Integration] check_epic_readiness --baseline skips (new) glob targets cleanly and still skips dirty trees when non-.devtool files are modified
Given a temporary git repository with a task declaring "- `src/new_mod/**` (new)" and a TIER-B row referencing "src/new_mod/a.py"
When "check_epic_readiness.py demo --baseline" runs first on a clean tree and second after modifying "README.md"
Then the first run skips the row referencing "src/new_mod/a.py" without warning and reports "R8 PASS", and the second run emits "R8 WARN baseline skipped: dirty tree"

Scenario: [RPCPH-ST-04] [Tier C - Integration] check_epic_readiness detects untraced spec AC/REQ clauses, wave-order inversions, and quiet-script stdout expectations
Given a temporary git repository with a design spec defining "AC-01" and "AC-02", an HLD with a "## Spec Requirements" table leaving "AC-02" unmapped, Task 01 (Wave 1) whose Verification row runs "scripts/later_cli.py" created "(new)" by Task 02 (Wave 2), and Task 02 whose Verification row runs a quiet-on-success script created by Task 01 ("prints nothing on success") while expecting 'exit 0; contains "snapshot"'
When "check_epic_readiness.py demo" runs
Then readiness reports a FAIL for the unmapped "AC-02" HLD requirement row, a FAIL for the wave-order inversion referencing "scripts/later_cli.py", and a WARN for the quiet-on-success stdout mismatch

Scenario: [RPCPH-AR-04] [Tier C - Integration] check_epic_readiness.py delegates parse_integration_test_roots to task_contract with zero duplicate definition and wires --check-tracked-links in R1
Given "skills/dev-implementation/resources/scripts/check_epic_readiness.py" on disk and a temporary git repository whose spec links to an untracked local file "data/untracked.csv"
When "check_epic_readiness.py" source is inspected and executed on the temporary repository
Then "check_epic_readiness.py" does not define its own "def parse_integration_test_roots" function, and R1 exits 1 with a "check_document.py" finding flagging the untracked link target

Scenario: [RPCPH-FR-04] [Tier C - Integration] check_epic_readiness R6 fails when a backticked Integration test roots entry hides an uncovered TIER-C test file
Given a temporary git repository whose HLD declares "Integration test roots: `tests/integration/`" and "Integration results: pytest tests/integration/test_covered.py -> build/out.xml", and a task whose TIER-C row runs "tests/integration/test_missing.py"
When "check_epic_readiness.py demo" executes
Then readiness exits 1 with "R6 FAIL" naming "tests/integration/test_missing.py is in no Integration results command"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_readiness_traceability_and_baseline_integration.py::test_rpcph_hp_04_backtick_roots_and_baseline_worker_env` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_readiness_traceability_and_baseline_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_epic_readiness.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_rpcph_readiness_traceability_and_baseline_integration.py && ruff format --check skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_rpcph_readiness_traceability_and_baseline_integration.py && mypy skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_rpcph_readiness_traceability_and_baseline_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rpcph-task-04.xml tests/test_rpcph_readiness_traceability_and_baseline_integration.py` | exit 0; results build/test-results/rpcph-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/check_epic_readiness.py:69-118, 199-236`)**:
  - Delete `def parse_integration_test_roots` (`L69-L74`) and call `tc.parse_integration_test_roots(hld_text)` in `load_context`.
  - Add `"--check-tracked-links"` to `doc_flags`, `cmd_handoff`, and `cmd_tasks` in `check_preflight()`.
- **Source (`skills/dev-implementation/resources/scripts/check_epic_readiness.py:810-855`)**:
  - In `check_baseline()`, parse each non-empty line of `git status --porcelain` (taking path after the 3-char status prefix, handling `old -> new` renames); only emit `R8 WARN baseline skipped: dirty tree` when at least one dirty path does not start with `".devtool/"`.
  - Skip a row when any `(new)` pattern `np` matches a token in `ctc.command_paths(row.command)[0]` via `tc.path_matches(np, p)` or `np in row.command`.
  - Add `_baseline_worker_env(root: Path) -> dict[str, str]` loading `scripts/agy_dispatch.py` and calling `_isolate_launch_env(root, dict(os.environ))` (falling back to `rtc.kit_env()`). Wrap `rtc.run_command(row.command, ctx.root, ctx.row_timeout)` inside a `try/finally` context manager that temporarily merges `_baseline_worker_env(ctx.root)` into `os.environ` and restores prior `os.environ` keys on exit — preserving 100% of `rtc.run_command`'s `kit_env(root, command)` command-specific isolation, `state_lock`, `heavy_slot`, `bash -o pipefail`, and `os.killpg` timeout cleanup without modifying `run_task_checks.py`.
  - In `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py:37-195` (`build_ready_epic`), stage (`git add`) the generated English epic docs so R1 `--check-tracked-links` passes on committed/staged fixture links while keeping baseline `.devtool/` dirty tests and separate untracked-link rejection tests intact.
- **Source (`skills/dev-implementation/resources/scripts/check_epic_readiness.py:666-717`, `LCD-3`)**:
  - `_check_spec_clause_traceability(ctx)`: if a design spec exists, extract explicit `\b(?:REQ|AC)-\d+\b` IDs and warn (`R6 WARN`) for any ID absent from all task texts; if HLD has `## Spec Requirements` table rows where the scenario/task cell is empty or `"—"`/`"-"`, emit `R6 FAIL`.
  - `_check_wave_order_inversion(ctx)`: parse `Blocked by` links across tasks to compute transitive ancestors; if task A's Verification row or covered scenario references a `(new)` script path owned by task B where B is neither A nor an ancestor of A, emit `R6 FAIL`.
  - `_check_quiet_script_stdout(ctx)`: for any `(new)` script whose owning task text matches `r"prints nothing|silent on success|no stdout on success"` (case-insensitive), if another task's Verification row invokes that script with `row.expect.exit_code == 0` and non-empty `row.expect.contains`, emit `R6 WARN`.

## Definition of Done

- [x] `check_epic_readiness.py` delegates `parse_integration_test_roots` to `task_contract.py` and wires `--check-tracked-links` into R1 (V2, V3) — exit 0, V2 6 passed, V3 17 passed
- [x] `--baseline` runs when only `.devtool/` is dirty, skips `(new)` glob targets cleanly, and executes commands under worker env parity (`CARGO_BUILD_JOBS`, etc.) (V2, V3) — exit 0, V2 6 passed, V3 17 passed
- [x] Spec-clause traceability, wave-order inversion, and quiet-on-success script stdout checks report accurate findings while keeping legacy fixtures at `0 FAIL, 0 WARN` (V2, V3) — exit 0, V2 6 passed, V3 17 passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, ruff check clean, 3 files formatted, mypy no issues
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/rpcph-task-04.xml` (V5) — exit 0, 6 passed, build/test-results/rpcph-task-04.xml

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/readiness_packaging_and_contract_parser_hardening/task_01_parser_builtin_and_kit_cli_flags.md), [Task 02](../../epic/readiness_packaging_and_contract_parser_hardening/task_02_packaging_gate1_and_dispatch_env.md)

## References & Rollback

- Reference HLD: [readiness_packaging_and_contract_parser_hardening.md](../../epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md)

---
id: "task_06_readiness_and_landing"
status: "done"
priority: "high"
assignee: null
epic: "gate_parity_round2"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T06:37:23Z"
completedAt: "2026-12-25T06:37:23Z"
labels: ["feature", "contract"]
order: "a06"
review_tier: "full"
---

# Task 06: Readiness and Landing

Epic: [gate_parity_round2](../../epic/gate_parity_round2/gate_parity_round2.md)

## Requirement Analysis

The result of the base has to be visible at Gate 2 and stored at the landing (Unit 1 of the spec), and `verify-tier` has to say when the base has moved (Unit 8):

1. **`R11`**: readiness prints the stored `BASE_GATE:` line. It fails on a red check without an owner and on an owner line that names no task of the epic. It never runs a check.
2. **Landing**: after a merge, `land` stores the certified receipt as the result of the new base. A failure is a warning, and a base run in another worktree does not hold the landing up.
3. **`base_behind`**: `verify-tier` reports how many commits of the base the branch lacks, and warns when there are any.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`
- `tests/test_gpr_readiness_and_landing_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_parity_round2/gate_parity_round2.md`
- `.devtool/epic/gate_parity_round2/bdd_scenarios.md`
- `.devtool/epic/gate_parity_round2/2026-12-25-gate-parity-round2-design.md`
- `skills/quality_check/resources/scripts/base_gate.py` (new)
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/gpr_support.py` (new)
- `tests/dtrp_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Readiness must stay fast and free of side effects, so it reads the store only (`LCD-1`). `UNKNOWN` is a note, because Stage 3 runs the check before Wave 1.
- The merge is done when the result is stored. No error of the store may change the exit code of `land`.
- `R11` stands apart from the block `R1` to `R9`, like `R10`, because texts and tests quote that block.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `0689f829`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py`: the new functions after `L1661`, `CHECKS` (`L1664-L1675`), `render_report` (`L1715-L1771`).
  - `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`: `cmd_verify_tier` (`L761-L793`), `cmd_land` (`L822-L902`), `check_landed` (`L1014-L1032`, read only).
- **Downstream Callers**: `package_epic.py`, `run_external_review.py` and `lifecycle_runner.py` start readiness; the finishing skill and `lifecycle_runner.py` start `integrate_branch.py`. Suites: the ones in the rows V3 to V5. Suites that name a changed symbol: `tests/test_dtrp_readiness_r9_integration.py`, `tests/test_htr_host_tuning.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GPR-HP-06, GPR-EC-06, GPR-ST-06, GPR-ST-10, GPR-AR-06, GPR-FR-06

```gherkin
Scenario: [GPR-HP-06] [Tier C - Integration] readiness shows the stored result of the base
Given an epic that passes readiness, and three states of the store: no result, a stored PASS, and a stored result with the red check "python:test" while the HLD holds "Base gate owner: python:test -> task_02"
When "check_epic_readiness.py demo" runs in each state
Then each run exits 0 and prints "R11 PASS", followed by "R11 NOTE BASE_GATE: UNKNOWN (no stored result for this code)", "R11 NOTE BASE_GATE: PASS" and "R11 NOTE BASE_GATE: RED python:test (owner task_02)" in this order of the states

Scenario: [GPR-EC-06] [Tier C - Integration] readiness refuses a red check without a real owner
Given an epic that passes readiness, and three cases: a stored red "python:test" and no owner line; the same with "Base gate owner: python:test -> task_09", a task that does not exist; and a stored PASS with that same line
When "check_epic_readiness.py demo" runs in each case
Then each run exits 1; the first prints "R11 FAIL python:test is red on the base and has no owner", and the other two print "R11 FAIL python:test: owner task_09 is not a task of this epic"

Scenario: [GPR-ST-06] [Tier C - Integration] a landing stores the result for the next epic
Given the epic branch with a passing epic run, the proof and a receipt marked with "--mark-gate4-complete"
When "integrate_branch.py land --base main --verified <HEAD> --format json" runs and then "base-gate show" runs
Then the landing exits 0 with "base_gate" equal to "base-gate: stored", "base-gate show" prints "BASE_GATE: PASS", and the stored file has "source" equal to "land" and "base_sha" equal to the new commit of "main"

Scenario: [GPR-ST-10] [Tier C - Integration] a landing neither waits for a base run nor replaces a newer result
Given the epic branch with a passing epic run, the proof and a receipt marked with "--mark-gate4-complete", and a "base-gate run --base epic/demo" in a second worktree of the same commit, whose check waits for a flag file
When "integrate_branch.py land --base main --verified <HEAD> --format json" runs, the flag file is created, the base run ends, and "base-gate store --base main" runs
Then the landing exits 0 with "base_gate" equal to "base-gate: a run for the code of main is in progress" while the check still waits, the one stored result has "source" equal to "run", and the last command exits 0 and prints "base-gate: a newer result is stored"

Scenario: [GPR-AR-06] [Tier C - Integration] verify-tier reports how far the base has moved and keeps the tier
Given the epic branch, first level with "main" and then with one newer commit on "main"
When "integrate_branch.py verify-tier --base main --format json" runs in each case
Then both exit 0 with the same tier; the first has "base_behind" equal to 0 and no warning; the second has "base_behind" equal to 1 and the warning "main has 1 commit(s) that epic/demo lacks; run preflight and rebase again before you verify"

Scenario: [GPR-FR-06] [Tier C - Integration] a landing stays valid when its result cannot be stored
Given the epic branch with a passing epic run and the proof, once with a receipt that has no mark, and once with a complete receipt and a plain file at the path of the store
When "integrate_branch.py land --base main --verified <HEAD> --format json" runs in each case
Then both exit 0 and "main" holds the merge; "base_gate" is "base-gate: no complete receipt" in the first and starts with "warning: not stored: " in the second
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_readiness_and_landing_integration.py::test_gpr_hp_06_readiness_shows_the_stored_result_of_the_base` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_readiness_and_landing_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_epic_readiness.py skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py skills/dev-implementation/resources/scripts/test_replay_and_measure.py tests/test_dtrp_readiness_r9_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_ocl_readiness_and_audit_integration.py tests/test_rpcph_readiness_traceability_and_baseline_integration.py tests/test_dtrp_design_risk_consumers_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py tests/test_epic_closure_guard.py tests/test_phase2b_cli_and_stage4.py tests/test_qpbs_stage4_conflicts_and_sdd_integration.py tests/test_qpbs_e2e_acceptance_integration.py tests/test_slqr_receipt_coverage_and_scaffolder.py tests/test_htr_host_tuning.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rsdh_orchestration.py tests/test_tpdr_revise_links_and_readiness_integration.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/finishing-a-development-branch/resources/scripts/integrate_branch.py tests/test_gpr_readiness_and_landing_integration.py && ruff format --check skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/finishing-a-development-branch/resources/scripts/integrate_branch.py tests/test_gpr_readiness_and_landing_integration.py && mypy skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/finishing-a-development-branch/resources/scripts/integrate_branch.py tests/test_gpr_readiness_and_landing_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gpr-task-06.xml tests/test_gpr_readiness_and_landing_integration.py` | exit 0; results build/test-results/gpr-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`base_gate_module() -> Any` in `check_epic_readiness.py`)**: appends `skills/quality_check/resources/scripts` (found from `SCRIPTS_DIR.parents[2]`) to `sys.path` when it is missing and returns `importlib.import_module("base_gate")`.
- **New contract (`check_base_gate(ctx) -> list[Finding]`)**: `resolve_base(ctx.root, None)` and `read_state(ctx.root, base)`; a `RuntimeError` gives `BaseState("unknown", detail=str(error))`. Then `judge(state, ctx.hld_text, [p.stem for p in ctx.tasks])`. The result is `Finding("R11", "NOTE", line)` and one `Finding("R11", "FAIL", problem)` for each problem. The entry `("R11", check_base_gate)` is the last of `CHECKS`.
- **New contract (`render_report`)**: after the lines of `R10` it prints `R11 PASS` when no `R11` finding is a `FAIL`, and then each finding as `R11 <severity> <message>`. The note is printed in both cases.
- **New contract (`verify-tier`)**: the key `base_behind` holds `int(git rev-list --count <head>..<base>)`, or `0` when the base has no tip. When it is not `0`, `warnings` gains `<base> has <n> commit(s) that <branch> lacks; run preflight and rebase again before you verify`. The tier and the exit code do not change.
- **New contract (`store_base_gate(base: str) -> str` in `integrate_branch.py`)**: starts `base_gate.py store --base <base>` with the interpreter of the script and a time limit of 60 seconds. It returns the printed line on exit `0`, and `warning: not stored: <text>` on another exit code, an `OSError` or a `subprocess.SubprocessError`. `BASE_GATE_SCRIPT` is the path found from `Path(__file__).resolve().parents[3]`.
- **Source (`cmd_land`)**: it calls `store_base_gate(args.base)` after `check_landed` and before the pool clean-up, and returns the text under the key `base_gate`, beside `pool_cleanup` and `warnings`. The exit code stays `0`, and `warnings` keeps its meaning.
- **Source (`base_gate.py store`, from `task_01`)**: without `--receipt` it reads `build/quality/gate4_receipt.json` of the folder it runs in, which is the epic worktree during a landing. It prints `base-gate: no complete receipt` when the receipt has no `gate4_complete`, `base-gate: a run for the code of <base> is in progress` when another process holds the lock, and `base-gate: a newer result is stored` when a later run has written one. Each of them exits `0`, so `store_base_gate` returns the line as it is, and the landing does not wait.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gpr_hp_06_...`) and in its docstring (`[GPR-HP-06] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). The base of a readiness fixture holds only `.agents/quality/check_quality.json` with an empty provider list, and the test writes the stored result with `put_state` of `tests/gpr_support.py`; the epic itself comes from `make_design_repo`, `readiness` and `feature_hld` of `tests/dtrp_support.py`. The landing tests use `epic_repo`, `epic_run` and `receipt` of `tests/gpr_support.py`; its task files keep the status `todo`, because `land` refuses a finished epic that nobody closed. `GPR-ST-10` uses `start`, `until` and `waiting_check` of the same file; the flag file exists during the epic run that certifies the receipt and is removed before the base run starts.

## Definition of Done

- [x] Readiness prints the stored state and passes on `UNKNOWN`, `PASS` and an owned `RED` (V2) — exit 0, 6 passed (GPR-HP-06)
- [x] Readiness fails on a red check without an owner, and on an owner line that names no task, also with a stored `PASS` (V2) — exit 0, 6 passed (GPR-EC-06)
- [x] A landing stores the result for the new base commit (V2) — exit 0, 6 passed (GPR-ST-06)
- [x] A landing keeps exit code `0` when nothing can be stored (V2) — exit 0, 6 passed (GPR-FR-06)
- [x] A landing does not wait for a running base run, and a later result is not replaced (V2) — exit 0, 6 passed (GPR-ST-10)
- [x] `verify-tier` reports `base_behind` and keeps the tier (V2) — exit 0, 6 passed (GPR-AR-06)
- [x] The suites of the callers pass (V3, V4, V5) — exit 0, 102 + 169 + 32 passed
- [x] The static checks pass on the files of this task (V6) — exit 0, ruff check, ruff format --check and mypy clean on 3 files
- [x] The six assigned scenarios pass with a fresh JUnit report at `build/test-results/gpr-task-06.xml` (V7) — exit 0, 6 passed

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/gate_parity_round2/task_01_base_gate.md)
- Blocked by: [Task 04](../../epic/gate_parity_round2/task_04_task_list_checks.md)

## References & Rollback

- Reference HLD: [gate_parity_round2.md](../../epic/gate_parity_round2/gate_parity_round2.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_parity_round2/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

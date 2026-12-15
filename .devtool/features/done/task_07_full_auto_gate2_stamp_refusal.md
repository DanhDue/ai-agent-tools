---
id: "task_07_full_auto_gate2_stamp_refusal"
status: "done"
priority: "high"
assignee: null
epic: "project_charter_backpressure"
dueDate: null
created: "2026-12-14T16:30:00+07:00"
modified: "2026-12-15T12:51:18Z"
completedAt: "2026-12-15T12:51:18Z"
labels: ["architecture", "contract", "charter"]
order: "a07"
review_tier: "full"
---

# Task 07: Full Auto May Not Stamp Gate 2 of a Load-Bearing Epic on the Strict Tier

Epic: [project_charter_backpressure](../../epic/project_charter_backpressure/project_charter_backpressure.md)

## Requirement Analysis

Under Full Auto Mode Role 2.1 stamps Gate 2 in place of Role 1.0. On tier `client-production` that must not happen for an epic whose tasks may edit a load-bearing path. This task adds the refusal at the one place that accepts or refuses a `--by full-auto` stamp.

## Files

Allowed files:
- `scripts/resume_context.py`
- `tests/test_pcb_full_auto_stamp_integration.py` (new)

Read-only context:
- `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md`
- `.devtool/epic/project_charter_backpressure/bdd_scenarios.md`
- `scripts/project_charter.py` (new)
- `scripts/full_auto_mode.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/full-auto-on/arbiter-and-queue-protocol.md`
- `tests/pcb_support.py` (new)
- `tests/dtrp_support.py`
- `tests/test_dtrp_full_auto_design_pass_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The stamp is the enforcement point the previous epic chose for the design-pass rule, because the lifecycle runner never executes Stage 2.
- An invalid charter refuses the stamp on every tier: a charter that cannot be read never falls back to defaults.
- A `--by developer` stamp is never checked; Role 1.0 stamping Gate 2 is the intended way through.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/resume_context.py` (4693 lines): `_load_critic_review` (L128-L138), `_find_epic_dir` (L1968-L1980), `_design_pass_refusal` (L1994-L2042), `validate_full_auto_gate_approval` (L2045-L2112, the Gate 2 block at L2104-L2110); new `_load_bearing_stamp_refusal`.
- **Downstream Callers**: `record_gate_approval` (calls `validate_full_auto_gate_approval`), `full_auto_mode.py` and the lifecycle runner through `resume_context.py --gate 2 --by full-auto`.
- **Cross-Platform Bridges**: the error text of a refused stamp; `.devtool/state/gate_ledger.jsonl`.
- **Target Coverage Threshold**: the refusal has a test on the strict tier, on a lenient tier, with an invalid charter and for a developer stamp.

### BDD SCENARIOS

Covers: PCB-AR-05, PCB-FR-05

```gherkin
Scenario: [PCB-AR-05] [Tier C - Integration] Full Auto cannot stamp Gate 2 of a load-bearing epic on the strict tier
Given the fixture repository with the strict charter, Full Auto Mode armed for "demo", a design pass outcome on record for the current design, and "task_02_beta.md" allowing "src/pay/ledger.py"
When "resume_context.py --gate 2 --epic demo --approved '[FULL-AUTO] Design approved' --by full-auto" runs
Then it exits with a non-zero code, prints "Gate 2 --by full-auto refused: tier client-production and load-bearing paths in task_02_beta; Role 1.0 stamps Gate 2 for this epic" and the gate ledger holds no Gate 2 entry for "demo"
When "resume_context.py --gate 2 --epic demo --approved 'Design approved' --by developer" runs
Then it exits with code 0 and the gate ledger holds a Gate 2 entry for "demo"
Given the same repository with the oss charter in place of the strict charter
When "resume_context.py --gate 2 --epic demo --approved '[FULL-AUTO] Design approved' --by full-auto" runs
Then it exits with code 0

Scenario: [PCB-FR-05] [Tier C - Integration] An invalid charter refuses the Full Auto stamp
Given the fixture repository whose charter is the text "not json", Full Auto Mode armed for "demo" and a design pass outcome on record for the current design
When "resume_context.py --gate 2 --epic demo --approved '[FULL-AUTO] Design approved' --by full-auto" runs
Then it exits with a non-zero code and prints "Gate 2 --by full-auto refused: charter: charter is not valid JSON"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_full_auto_stamp_integration.py::test_pcb_ar_05_full_auto_cannot_stamp_gate_2_of_a_load_bearing_epic_on_the_strict_tier` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_full_auto_stamp_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_state_and_ledger.py tests/test_fam_runner_arbiter.py tests/test_fam_lifecycle_hooks.py tests/test_fam_end_to_end_acceptance.py tests/test_fam_skill_contracts.py scripts/test_resume_context.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dtrp_critic_design_pass_integration.py tests/test_dtrp_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check scripts/resume_context.py tests/test_pcb_full_auto_stamp_integration.py && ruff format --check scripts/resume_context.py tests/test_pcb_full_auto_stamp_integration.py && mypy scripts/resume_context.py tests/test_pcb_full_auto_stamp_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/pcb-task-07.xml tests/test_pcb_full_auto_stamp_integration.py` | exit 0; results build/test-results/pcb-task-07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`resume_context.py`)**: `validate_full_auto_gate_approval(root, epic_slug, gate, approved, by, *, worktree_root=None) -> tuple[bool, str]` returns `(True, "")` unless `by` is `full-auto`. It refuses Gate 5, an expired or unarmed state, and an `approved` text without `[FULL-AUTO]`. Its last block reads: when `gate == 2` and `check_gate_approval(root, epic_slug, 2, worktree_root=worktree_root)` is None, a non-empty `_design_pass_refusal(root, epic_slug, worktree_root)` is returned as the refusal. `_design_pass_refusal` finds the epic with `roots = [*([worktree_root] if worktree_root else []), root, primary_root]` and `_find_epic_dir(roots, epic_slug) or (root, epic_slug)`. `_load_critic_review` loads a skill script by path. A refused stamp makes `record_gate_approval` raise `ValueError`, which the CLI prints before it exits with a non-zero code.
- **New contract — `_load_bearing_stamp_refusal(root: Path, epic_slug: str, worktree_root: Path | None) -> str`**: import `project_charter` as a sibling module. Find `(epic_root, epic_dir)` as `_design_pass_refusal` does. `load_charter(epic_root)`: None returns `""`; `CharterError` returns `f"Gate 2 --by full-auto refused: charter: {error}"`; a tier other than `client-production` returns `""`. Otherwise read every `task_*.md` of `epic_root/.devtool/epic/<epic_dir>/` in sorted order, leaving out every name that ends with `.vi.md`, parse its `Allowed files` with `task_contract.parse_allowed_files` (load `task_contract` the way `_load_critic_review` loads `critic_review`), list the tracked files with `git -C <epic_root> ls-files`, and collect the stems for which `first_load_bearing` is not None. No stem: `""`. Otherwise `f"Gate 2 --by full-auto refused: tier client-production and load-bearing paths in {', '.join(stems)}; Role 1.0 stamps Gate 2 for this epic"`.
- **New contract — `validate_full_auto_gate_approval`**: after the existing Gate 2 block and before `return True, ""`, when `gate == 2`, return `(False, refusal)` for a non-empty `_load_bearing_stamp_refusal(root, epic_slug, worktree_root)`. The check runs on every `--by full-auto` stamp of Gate 2, a re-stamp included.
- **Decision — fixtures**: `pcb_support.design_repo(tmp_path, charter=pcb_support.charter_text(tier="client-production"), tasks=...)` with `dtrp_support.task_text("task_02_beta", allowed=["src/pay/ledger.py"])`; record Gate 1 first (`--gate 1 --epic demo --by developer --approved "Spec ok"`), arm with `dtrp_support.arm_full_auto(repo)`, then put a design pass outcome on record with `dtrp_support.commit_critic_record(repo, target="design")`. This sequence was run at HEAD: without the record the stamp is refused, with it the stamp is accepted. Run `scripts/resume_context.py` of the kit as a subprocess with `cwd=repo` and the home directories inside `tmp_path`; a refused stamp exits with code 2 and prints `error: <message>` on standard error. Read the ledger from `repo/.devtool/state/gate_ledger.jsonl`. For the last step of PCB-AR-05 build a second repository with the oss charter.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_pcb_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[PCB-EC-04] [Tier C - Integration]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies and give read-only git fixtures module scope.

## Definition of Done

- [x] On `client-production` a Full Auto stamp of Gate 2 is refused with the message that names the tasks, and no Gate 2 entry is written (V2) — exit 0, 8 passed
- [x] The same stamp by the developer is accepted, and a Full Auto stamp on tier `oss` is accepted (V2) — exit 0, 8 passed
- [x] An invalid charter refuses the Full Auto stamp with `charter: charter is not valid JSON` (V2) — exit 0, 8 passed
- [x] The Full Auto and gate-ledger suites pass unchanged (V3, V4) — exit 0, 120 passed (V3) and 58 passed (V4)
- [x] Lint, format and type checks pass on both files (V5) — exit 0, ruff check, ruff format --check, mypy clean
- [x] The assigned scenarios pass with a fresh JUnit report (V6) — exit 0, 8 passed, build/test-results/pcb-task-07.xml fresh

## Dependencies & Blockers

- Blocked by [Task 01](task_01_charter_module.md).

## References & Rollback

- Reference HLD: [project_charter_backpressure.md](../../epic/project_charter_backpressure/project_charter_backpressure.md)
- Rollback: Revert `scripts/resume_context.py`; delete `tests/test_pcb_full_auto_stamp_integration.py`.

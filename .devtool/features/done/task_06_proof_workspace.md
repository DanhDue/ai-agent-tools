---
id: "task_06_proof_workspace"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T07:02:41Z"
completedAt: "2026-12-13T07:02:41Z"
labels: ["quality_gate", "worktree", "concurrency"]
order: "a06"
review_tier: "full"
---

# Task 06: Create and Remove the Proof Worktree With Disk Budget and Cache Seeding

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

The proof must not run in the candidate worktree and must not start a cold build. This task adds a context manager that creates one detached worktree under `.worktrees/`, seeds its build caches with the helper the worker pool already uses, and removes it on every exit path.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/proof_workspace.py` (new)
- `tests/test_vint_proof_workspace_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `scripts/_worktree_storage.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `tests/vint_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:using-git-worktrees` and `d3nexus:python-quality-check`.
- The location under `.worktrees/` keeps the proof on the same device as the epic worktree, which copy-on-write cloning needs, and inside the directory the ghost sweep and `worktree-gc` already scan.
- Whether the seeded cache is actually warm on a large Rust workspace is measured in Task 13, not assumed here.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/proof_workspace.py` (new): `ProofBlocked`, `ProofWorkspace`, `proof_worktree`.
  - `tests/test_vint_proof_workspace_integration.py` (new).
  - Read only: `skills/dev-implementation/resources/scripts/manage_worker_pool.py` `link_shared_caches` (L165-L191); `scripts/_worktree_storage.py` `DiskBudget` (L103-L111) and `check_disk_budget` (L837-L900); `skills/dev-implementation/resources/scripts/run_task_checks.py` `_load_worktree_storage` (L79-L103).
- **Downstream Callers**: `tests/test_plq_worker_pool_polyglot.py` (the helper this module calls).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: creation, stale replacement, disk block, cold seed and removal on exception each have a test.

### BDD SCENARIOS

Covers: VINT-AR-01, VINT-AR-02, VINT-FR-03, VINT-FR-04

```gherkin
Scenario: [VINT-AR-01] [Tier C - Integration] The proof worktree lives under .worktrees and is gone afterwards
Given a repository with an epic worktree at "<repo>/.worktrees/demo"
When the "proof_worktree" context manager is entered for epic "demo" and then exited
Then inside the context the worktree path is "<repo>/.worktrees/demo-proof" and its HEAD equals the epic HEAD in detached state
And after exit "git worktree list" shows no path ending in "demo-proof" and the directory does not exist
And "git -C <repo>/.worktrees/demo status --porcelain" is empty with HEAD unchanged

Scenario: [VINT-AR-02] [Tier C - Integration] Caches are seeded from the epic worktree through the pool helper
Given "link_shared_caches" is replaced by a spy that records its arguments and returns ["target"]
When the "proof_worktree" context manager is entered
Then the spy was called exactly once with the epic worktree as source and "<repo>/.worktrees/demo-proof" as destination
And the yielded workspace reports cache_seed "seeded" and cache_mounts ["target"]
And when the spy returns an empty list, the workspace reports cache_seed "cold" and stderr contains "proof cache seed is cold"

Scenario: [VINT-FR-03] [Tier C - Integration] A blocked disk budget stops before any worktree exists
Given "check_disk_budget" reports status "BLOCK" for the repository
When the "proof_worktree" context manager is entered
Then it raises ProofBlocked with reason "disk budget" and "git worktree list" is unchanged

Scenario: [VINT-FR-04] [Tier C - Integration] A worktree left by a crashed run is replaced
Given a registered worktree already exists at "<repo>/.worktrees/demo-proof" at an older commit with an untracked file inside
When the "proof_worktree" context manager is entered
Then the old worktree is removed and a new detached worktree at the current epic HEAD exists at the same path without the untracked file
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_proof_workspace_integration.py::test_vint_ar_01_proof_worktree_lives_under_worktrees_and_is_removed` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_proof_workspace_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_plq_worker_pool_polyglot.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/proof_workspace.py tests/test_vint_proof_workspace_integration.py && ruff format --check skills/dev-implementation/resources/scripts/proof_workspace.py tests/test_vint_proof_workspace_integration.py && mypy skills/dev-implementation/resources/scripts/proof_workspace.py tests/test_vint_proof_workspace_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-06.xml tests/test_vint_proof_workspace_integration.py` | exit 0; results build/test-results/vint-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: `manage_worker_pool.link_shared_caches(main_wt: Path, slot_wt: Path) -> list[str]` returns the sorted relative paths it mounted and `[]` when it mounted nothing. `_worktree_storage.check_disk_budget(path) -> DiskBudget`, whose `status` is `"OK"`, `"WARN"` or `"BLOCK"`.
- **New contract**: `ProofBlocked(Exception)` with attribute `reason: str`. `ProofWorkspace(path: Path, head_sha: str, cache_seed: str, cache_mounts: tuple[str, ...])`, frozen. `proof_worktree(source_wt: Path, name: str) -> Iterator[ProofWorkspace]`, a `contextlib.contextmanager`:
  1. `name` must match `^[A-Za-z0-9_.-]+$`, otherwise `ValueError`.
  2. The primary checkout is the parent of `git -C <source_wt> rev-parse --path-format=absolute --git-common-dir`. The proof path is `<primary>/.worktrees/<name>-proof`.
  3. `check_disk_budget(primary)`; status `BLOCK` raises `ProofBlocked("disk budget")` before anything is created.
  4. When the proof path already exists: `git worktree remove --force <path>` if it is a registered worktree, `shutil.rmtree` otherwise, then `git worktree prune`.
  5. `git worktree add --detach <path> <HEAD sha of source_wt>`.
  6. Call `manage_worker_pool.link_shared_caches(source_wt, path)`, looked up on the module at call time so a test can replace it. A non-empty return gives `cache_seed="seeded"`. An empty return or an exception gives `cache_seed="cold"`, `cache_mounts=()` and the stderr line `warning: proof cache seed is cold`.
  7. Yield the workspace. In a `finally` block run `git worktree remove --force <path>`, remove the directory if it still exists, and run `git worktree prune`.
- The module loads `_worktree_storage` the way `run_task_checks._load_worktree_storage` does and imports `manage_worker_pool` from its own directory. It has no command-line interface and never changes `source_wt`.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] The worktree is created detached at the source HEAD under `.worktrees/<name>-proof` and is gone after normal exit and after an exception (V2) — exit 0, 17 passed
- [x] The source worktree has the same HEAD and an empty `git status --porcelain` afterwards (V2) — exit 0, 17 passed
- [x] A `BLOCK` disk budget raises `ProofBlocked` and leaves `git worktree list` unchanged (V2) — exit 0, 17 passed
- [x] A stale proof worktree is replaced (V2) — exit 0, 17 passed
- [x] `cache_seed` is `seeded` or `cold` from the helper's return value (V2) — exit 0, 17 passed
- [x] The worker pool suite passes (V3) — exit 0, 8 passed
- [x] Lint, format and type checks pass on both files (V4) — exit 0, ruff clean, 2 files formatted, mypy no issues in 2 source files
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 17 passed, build/test-results/vint-task-06.xml

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/verification_integrity/task_01_runner_output_fixtures_and_test_support.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Delete `skills/dev-implementation/resources/scripts/proof_workspace.py` and `tests/test_vint_proof_workspace_integration.py`.

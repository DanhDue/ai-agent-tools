---
id: "task_04_review_copy"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T18:00:45Z"
completedAt: "2026-12-25T18:00:45Z"
labels: ["feature", "concurrency", "security"]
order: "a04"
review_tier: "full"
---

# Task 04: Only a Dead Review Loses Its Copy

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

The start of a review removes every worktree whose name ends in `-review-<number>` when no process has this number. A worktree of a person was lost that way (observation 2573). The copy also loses its marker before its content, so a kill can leave secret files that no later run removes.

1. **Marker**: it names the owner with its process number and start time, and it is written before the caches and secret files arrive.
2. **Proof**: `is_dead_review_copy` is the one place that decides, for the review start and for `worktree-gc`.
3. **Order**: a copy is emptied first. The marker and `.git` go last.
4. **Foreign folder**: a review that finds a folder in its place stops and does not replace it.
5. **Dashboard**: cancelling an epic keeps a worktree in use and says so.

## Files

Allowed files:
- `scripts/_worktree_usage.py`
- `scripts/worktree_gc.py`
- `skills/dev-implementation/resources/scripts/proof_workspace.py`
- `skills/check-tasks/resources/scripts/tasks_server.py`
- `skills/check-tasks/resources/dashboard/tasks_dashboard.html`
- `tests/test_rvi_review_copy_integration.py` (new)
- `tests/test_dspf_argv_tree_and_worktree_gc_integration.py` (amend) — a copy without a marker is no longer removed, so the re-seeded copy gets one; the start time in the marker is left out of the comparison
- `tests/test_erif_worktree_and_bookkeeping_integration.py` (amend) — a folder without a marker in the place of the copy is now refused; the test covers this and the copy of a dead review whose process number is used again

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `scripts/_worker_records.py`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `tests/rvi_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- A name proves nothing: people use names such as `login-review-2`. Only the marker inside the folder proves an owner.
- A process number can be given to another program. The start time tells the two apart. An old marker without it is judged by the number alone.
- The marker and `.git` go last, so that a copy which was only partly removed is still recognised and still known to git.
- A check of the epic may take the write permission of a folder away. The removal gives it back once and tries again (`[SE-07]`).
- Between `git worktree add` and the marker the copy has no caches and no secret file. A kill there leaves a harmless folder, and `worktree-gc` lists it.
- `worktree-gc` keeps its other rules. A folder `*-review-<number>` of a living process stays protected without a marker (`[SE-08]`).
- The dashboard asks the same function as the pool, with the same doubt (`LCD-2`). When the module cannot be loaded, the worktree stays.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/_worktree_usage.py`: new functions behind `recent_activity`, and the import of `_worker_records`.
  - `scripts/worktree_gc.py`: the constants `REVIEW_WORKTREE_MARKER` and `_DEAD_REVIEW_WT_RE` (`L44-L45`), the review rule (`3.5`) in `_classify_unused` (before Task 02 in `classify_entry`, `L265-L444`), `_apply_removals_unlocked` (`L725-L820`, the branch for `stale_dead_pid_review_worktree`). `_is_review_owner_pid_dead` (`L245-L257`) and `_has_review_worktree_marker` (`L260-L262`) stay.
  - `skills/dev-implementation/resources/scripts/proof_workspace.py`: imports (`L14`, `L30`), constants (`L36`, `L38`), `_is_pid_dead` (`L183-L195`, removed), `prune_dead_review_worktrees` (`L227-L301`), `review_worktree` (`L305-L343`).
  - `skills/check-tasks/resources/scripts/tasks_server.py`: a new function (`L111`), `_cleanup_epic_worktrees_if_clean` (`L1798-L1886`), `set_epic_execution_state_for_repo` (`L2061-L2132`).
  - `skills/check-tasks/resources/dashboard/tasks_dashboard.html`: the message after a change of the epic state (`L5345-L5355`).
  - `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`: `test_dspf_ar_01_review_worktree_and_worktree_gc_prune_dead_pid_orphans_safely` (`L549-L707`).
  - `tests/test_erif_worktree_and_bookkeeping_integration.py`: `test_erif_hp_01_review_worktree_cold_linked_stale_and_exception_cleanup` (`L250-L296`).
- **Downstream Callers**: `review_worktree` and `prune_dead_review_worktrees` are called by `run_external_review.py`; `REVIEW_WORKTREE_MARKER` of `proof_workspace.py` and `worktree_gc.py` is read by tests; `set_epic_execution_state_for_repo` by the HTTP handler of the dashboard. Suites that name them: the ones in the rows V3 to V5. `proof_worktree` and `_replace_stale` keep their behaviour. Suites that run the changed code: `tests/test_erif_worktree_and_bookkeeping_integration.py`, `tests/test_vint_proof_workspace_integration.py`, `tests/test_vint_prove_reuse_and_faults_integration.py`, `tests/test_vint_e2e_acceptance.py`, `tests/test_tpdr_provenance_and_c2_integration.py`, `tests/test_erif_e2e_acceptance_integration.py`, `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py`, `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_dwpc_worktree_gc_and_acceptance.py`, `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`, `tests/test_rvi_worktree_in_use_integration.py`, `tests/test_tasks_ui_epic_execution_tabs.py`, `tests/test_tasks_ui_enhancements.py`, `tests/test_check_tasks_cli.py`, `tests/test_fpg_dashboard_sync.py`, `tests/test_erif_runner_isolation_and_preflight_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-04, RVI-EC-04, RVI-EC-06, RVI-ST-05, RVI-FR-05

```gherkin
Scenario: [RVI-HP-04] [Tier C - Integration] a worktree that only looks like a review copy stays
Given a repository with the detached worktree ".worktrees/login-review-2" that has no marker and holds the uncommitted file "notes.txt"
When a review copy is created and removed with "review_worktree", and "worktree-gc --apply --quiet-hours 0" runs
Then "notes.txt" still holds its text, the worktree is still registered, and the report lists it as "DIRTY_PROTECTED" with the reason "uncommitted_changes"

Scenario: [RVI-EC-04] [Tier C - Integration] only a marker that proves a dead owner makes a folder a dead review copy
Given a folder "e-review-<pid>" of an ended process with these markers: complete; without "owner_started"; "kind" equal to "other"; the number of another ended process; "not json"; a link to a complete marker; and a folder "e-review-<pid>" of a running process with the right start time, with another start time, and with a start time that cannot be read
When "is_dead_review_copy" judges each folder
Then it returns True for the complete marker, for the one without "owner_started" and for the running process with another start time, and False for the others; and the review start and "worktree-gc" both call this function

Scenario: [RVI-EC-06] [Tier C - Integration] a review does not replace a folder that is not its own
Given a repository whose folder ".worktrees/demo-review-<pid of the test>" exists without a marker and holds "notes.txt"
When "review_worktree" starts for the name "demo"
Then it raises "ProofBlocked" with a text that names the folder and ends with "exists and is not a review copy", and "notes.txt" still holds its text

Scenario: [RVI-ST-05] [Tier C - Integration] a killed review always leaves a copy that the next review removes
Given a main checkout with "secureFiles/key.jks", and a process that creates a review copy with caches and is killed right after "git worktree add", right after the marker, right after the caches, and in the middle of the removal
When "review_worktree" starts and ends after each kill
Then after each of the last three kills the copy of the killed process is gone; and after the first kill the folder stays and holds no file from "secureFiles"

Scenario: [RVI-FR-05] [Tier C - Integration] cancelling an epic in the dashboard keeps a worktree in use
Given an epic with a clean worktree in which a process works
When the dashboard cancels the epic with "remove_worktree", and does it again after the process has ended
Then the first answer has an entry with the path of the worktree and "in use by <pid> (<program>)" under "skipped_in_use" of "worktree_cleanup", and the folder is there; the second answer has it under "removed", and the folder is gone
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_review_copy_integration.py::test_rvi_hp_04_a_worktree_that_only_looks_like_a_review_copy_stays` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_review_copy_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_worktree_and_bookkeeping_integration.py tests/test_vint_proof_workspace_integration.py tests/test_vint_prove_reuse_and_faults_integration.py tests/test_vint_e2e_acceptance.py tests/test_tpdr_provenance_and_c2_integration.py tests/test_erif_e2e_acceptance_integration.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_worktree_gc_and_disk_guard.py tests/test_dwpc_worktree_gc_and_acceptance.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py tests/test_rvi_worktree_in_use_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tasks_ui_epic_execution_tabs.py tests/test_tasks_ui_enhancements.py tests/test_check_tasks_cli.py tests/test_fpg_dashboard_sync.py tests/test_erif_runner_isolation_and_preflight_integration.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check scripts/_worktree_usage.py scripts/worktree_gc.py skills/dev-implementation/resources/scripts/proof_workspace.py skills/check-tasks/resources/scripts/tasks_server.py tests/test_rvi_review_copy_integration.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py tests/test_erif_worktree_and_bookkeeping_integration.py && ruff format --check scripts/_worktree_usage.py scripts/worktree_gc.py skills/dev-implementation/resources/scripts/proof_workspace.py skills/check-tasks/resources/scripts/tasks_server.py tests/test_rvi_review_copy_integration.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py tests/test_erif_worktree_and_bookkeeping_integration.py && mypy --ignore-missing-imports --follow-imports=silent scripts/_worktree_usage.py scripts/worktree_gc.py skills/dev-implementation/resources/scripts/proof_workspace.py skills/check-tasks/resources/scripts/tasks_server.py tests/test_rvi_review_copy_integration.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py tests/test_erif_worktree_and_bookkeeping_integration.py` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-04.xml tests/test_rvi_review_copy_integration.py` | exit 0; results build/test-results/rvi-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`_worktree_usage.py`)**: `REVIEW_WORKTREE_MARKER = ".d3nexus_review_worktree"` and `REVIEW_COPY_NAME = re.compile(r"^.+?-review-(\d+)$")`. The module puts its own folder on `sys.path` and imports `_worker_records`.
- **New contract (`write_review_marker(copy: Path) -> None`)**: writes one line of JSON with `kind` equal to `review_worktree`, `owner_pid` and `owner_started`, the result of `_worker_records.process_start_time(os.getpid())`.
- **New contract (`is_dead_review_copy(folder: Path) -> bool`)**: `True` only when the name matches `REVIEW_COPY_NAME`, neither the folder nor the marker is a link, the marker is a JSON object with `kind` `review_worktree` and a whole number `owner_pid` above `1` that equals the number in the name, and the owner is gone. The owner is gone when `_worker_records._is_gone(pid)` says so, or when the marker has a start time, the start time of the running process can be read and the two differ. Everything else is `False`.
- **New contract (`remove_review_copy(folder: Path, git: Callable[..., object]) -> bool`)**: removes every entry except the marker and `.git`. A folder that remains gets the permission `0o700` on all its folders and is removed again. When an entry is still there, it returns `False` and leaves marker and `.git`. Otherwise it calls `git("worktree", "remove", "--force", str(folder))`, removes what is left and returns whether the folder is gone. The helper for one entry is `_remove(path: Path) -> None`; a link is removed itself.
- **Source (`scripts/_worker_records.py:44` and `:204`)**: `process_start_time(pid) -> str` (empty when unknown) and `_is_gone(pid) -> bool`.
- **New contract (`proof_workspace.py`)**: `REVIEW_WORKTREE_MARKER` is the constant of `_worktree_usage`, which is imported behind `manage_worker_pool`, because that import puts `scripts/` on `sys.path`. `prune_dead_review_worktrees` skips an entry unless `is_dead_review_copy(entry)` is true and the entry has no branch in `registered`, and removes it with `remove_review_copy`. `review_worktree` raises `ProofBlocked(f"{path} exists and is not a review copy")` when its folder exists after the pruning, writes the marker right behind `git worktree add` and the ignore rule, and removes the copy in its `finally` block with `remove_review_copy`. When that returns `False`, it prints `warning: the review copy <path> could not be removed; the next review tries again` to stderr.
- **New contract (`worktree_gc.py`)**: `REVIEW_WORKTREE_MARKER` and the name pattern come from `_worktree_usage`. The review rule returns the existing entry `stale_dead_pid_review_worktree` when `is_dead_review_copy(child)` is true, returns the existing entry `live_review_worktree` when the number belongs to a running process, and otherwise goes on to the next rules. The removal of such an entry calls `remove_review_copy` with a function that runs `_run_git(repo_root, *args)`; the action is `removed` or `failed:remove:still_there`.
- **New contract (`tasks_server.py`)**: `_worktree_in_use(wt_path: Path) -> str | None` loads `_worktree_usage` with `check_tasks._load_kit_module("_worktree_usage", "scripts", "_worktree_usage.py")` and returns `in_use(wt_path)`; an exception gives `cannot check: <exception>`. `_cleanup_epic_worktrees_if_clean` asks it right before `git worktree remove` and adds `{"path": ..., "reason": ...}` to the new list `skipped_in_use`. Both places that build the result have the new key.
- **New contract (dashboard page)**: when no worktree was dirty and `skipped_in_use` has entries, the warning reads `kept <n> worktree(s) in use` in the pattern of the message for dirty worktrees (`[SE-17]`).
- **New contract (`RVI-ST-05`)**: a child process runs `review_worktree` and ends itself with SIGKILL inside a replaced function: in `write_review_marker` before it writes, at the start of `_seed_caches`, at the end of `_seed_caches`, and in `_remove` after the first entry. The parent then runs `review_worktree` once and looks at the folders.
- **New contract (`RVI-FR-05`)**: the test imports `check_tasks` first, loads `tasks_server.py` by its path and calls `set_epic_execution_state_for_repo(<folder of the repository>, <name of the repository>, "demo", "cancelled", "probe", remove_worktree=True)`.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_rvi_hp_04_...`) and in its docstring (`[RVI-HP-04] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] A worktree of a person whose name ends in `-review-2` survives a review and `worktree-gc` (V2) — V2 exit 0, 8 passed; RVI-HP-04 passes (`notes.txt` kept, `DIRTY_PROTECTED` / `uncommitted_changes`)
- [x] Only a marker that proves a dead owner counts, and both callers use the same function (V2) — V2 exit 0, 8 passed; RVI-EC-04 passes (12 folder cases, spy sees `is_dead_review_copy` from `classify_worktrees` and `prune_dead_review_worktrees`)
- [x] A review does not replace a folder in its place (V2) — V2 exit 0, 8 passed; RVI-EC-06 passes (`ProofBlocked`, `notes.txt` kept)
- [x] After each kill the next review removes the copy, or the copy holds no secret file (V2) — V2 exit 0, 8 passed; RVI-ST-05 passes at all 4 kill points
- [x] The dashboard keeps a worktree in use and removes it later (V2) — V2 exit 0, 8 passed; RVI-FR-05 passes (`skipped_in_use`, then `removed`)
- [x] The suites of the review copies, of `worktree-gc` and of the dashboard pass (V3, V4, V5) — V3 exit 0, V4 exit 0, V5 exit 0 (`run_task_checks.py verify`, passed=7 failed=0)
- [x] The static checks pass on the files of this task (V6) — V6 exit 0 (ruff check, ruff format --check, mypy: 7 files, no issues)
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-04.xml` (V7) — V7 exit 0, 8 tests, 0 failures, report written 2026-12-26 00:41

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/reviewer_isolation/task_02_worktree_in_use.md)
- Blocked by: [Task 03](../../epic/reviewer_isolation/task_03_quota_server.md)

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

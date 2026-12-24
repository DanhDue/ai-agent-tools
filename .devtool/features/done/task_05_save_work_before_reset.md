---
id: "task_05_save_work_before_reset"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_truthfulness"
dueDate: null
created: "2026-12-24T09:00:00Z"
modified: "2026-12-24T14:29:01Z"
completedAt: "2026-12-24T14:29:01Z"
labels: ["feature", "architecture"]
order: "a05"
review_tier: "full"
---

# Task 05: Save the Work Before a Forced Reset

Epic: [dispatch_truthfulness](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)

## Requirement Analysis

A slot that holds unfinished work halts the run, and the only command offered wipes that work (Unit 6 of the spec, backlog card `task_03`, decision D1 option 3):

1. **Save, then reset**: before a reset that would drop work, the slot's commits, changes and new files are stored as one commit under `refs/d3nexus/saved/<epic>/<task>/<time>`.
2. **One command back**: the output names the ref and `git merge --squash <ref>`.
3. **Both halt messages** say that the forced reset saves the work first.
4. **The next brief** of the task names the newest saved ref and warns that the work may not be right.
5. **Work that cannot be saved is not wiped**: the reset stops with `SLOT_SAVE_FAILED`.

## Files

Allowed files:
- `scripts/_slot_snapshot.py` (new)
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `scripts/resume_context.py`
- `tests/test_dtf_saved_work_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_truthfulness/dispatch_truthfulness.md`
- `.devtool/epic/dispatch_truthfulness/bdd_scenarios.md`
- `.devtool/epic/dispatch_truthfulness/2026-12-24-dispatch-truthfulness-design.md`
- `tests/test_dspf_pool_slug_and_observations_integration.py`
- `tests/test_awso_worktree_gc_and_disk_guard.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- A commit under a private ref keeps the work safe from `git gc`, needs no second copy on disk, and is not published by a normal push.
- The temporary index is the method of `capture_slot_tree_sha`: the slot's own index and files are not touched while the tree is built.
- The save runs before every reset that would drop work, not only a forced one (`[SE-09]`). A second condition would leave one more way to lose work.
- Refs are never deleted by the kit. The output prints the command that deletes one.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `2bdb4ccb`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py`: the sibling import (`L47`), `init_slots` (message `L1144-L1150`), `sync_slot` (block message `L1438-L1442`, reset `L1444-L1468`), the help text of `--force-reset` (`L4325-L4328`), `_resolve_cli_epic` (`L4184`).
  - `scripts/resume_context.py`: the `brief` mode (`L4097-L4290`; `resolved_task_id` `L4118`, `extra_block` `L4128`, write-mode block `L4245`).
- **Downstream Callers**: `sync_slot` and `init_slots` are called by the lifecycle runner and by the pool CLI; the brief is read by every implementer. Suites: `tests/test_dspf_pool_slug_and_observations_integration.py`, `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_lfwh_runner_worktree_and_release_integration.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_lifecycle_runner.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`, `tests/test_ohk_worktree_and_pool.py`, `tests/test_phase1b_pool_and_envelopes.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_v142_pool_and_rust_cache.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: DTF-HP-05, DTF-EC-05, DTF-ST-05, DTF-AR-05, DTF-FR-05

```gherkin
Scenario: [DTF-HP-05] [Tier C - Integration] a forced reset saves commits, changes and new files, and one command brings them back
Given the slot with one commit that adds "a.txt", a staged change of "b.txt", an unstaged change of "c.txt", a deleted "d.txt" and an untracked "e.txt", and the heartbeat status "failed" for the task "task_02_x"
When "manage_worker_pool.py sync --slot 1 --status idle --force-reset" runs, and then "git merge --squash" runs in the slot with the printed ref
Then the command exits 0, its output contains "saved: refs/d3nexus/saved/demo_epic/task_02_x/" and "git merge --squash refs/d3nexus/saved/demo_epic/task_02_x/", the slot is clean and at the epic branch before the merge, and after it the slot holds the five changes with their content

Scenario: [DTF-EC-05] [Tier C - Integration] a slot without work saves nothing, and ignored files and shared caches are left out
Given a clean slot in a first case, and in a second a slot with an untracked "e.txt", an ignored "build/out.bin" and a "node_modules" link to the epic worktree
When "manage_worker_pool.py sync --slot 1 --status idle --force-reset" runs in each case
Then the first case creates no ref under "refs/d3nexus/saved/" and prints no "saved:" line; the second creates one ref whose tree holds "e.txt" and neither "build/out.bin" nor "node_modules", and its output contains "files that git ignores were not saved"

Scenario: [DTF-ST-05] [Tier C - Integration] the next brief of the task names the newest saved work
Given two saved refs of the task "task_02_x" and one of the task "task_03_y" in the epic "demo_epic"
When "resume_context.py --emit-prompt brief --brief-role task-implementer" runs for "task_02_x", for "task_02", for "task_04_z", and for "task_02_x" with the role "task-reviewer"
Then the first two outputs contain "SAVED WORK OF AN EARLIER ATTEMPT", the newer ref of "task_02_x" and "do not assume that it works" and not the older ref, and the last two contain no "refs/d3nexus/saved/"

Scenario: [DTF-AR-05] [Tier C - Integration] saved work stays on the machine and both halt messages name the way out
Given a saved ref in a repository whose remote is a bare repository, and a slot that holds failed work
When "git push origin main" runs, and "init_slots" and "sync_slot" without a forced reset both refuse the slot
Then the bare repository has no ref under "refs/d3nexus/", the author address of the saved commit is "d3nexus@example.invalid", and both errors have the code "SLOT_PRESERVED_FAILED" and contain "--force-reset" and "saves the work first under refs/d3nexus/saved/"

Scenario: [DTF-FR-05] [Tier C - Integration] work that cannot be saved is not wiped
Given the slot with an untracked "e.txt" and "_slot_snapshot.save_work" replaced by a function that raises "RuntimeError('disk full')"
When "manage_worker_pool.main" runs with "sync --slot 1 --status idle --force-reset"
Then it returns 1, stderr contains "SLOT_SAVE_FAILED" and "disk full", "e.txt" is still in the slot, and the heartbeat status of the slot is unchanged
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_saved_work_integration.py::test_dtf_hp_05_forced_reset_saves_everything_and_one_command_brings_it_back` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_saved_work_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_pool_slug_and_observations_integration.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_lfwh_runner_worktree_and_release_integration.py tests/test_vint_reports_and_briefs_integration.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_lifecycle_runner.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py tests/test_ohk_worktree_and_pool.py tests/test_phase1b_pool_and_envelopes.py tests/test_plq_worker_pool_polyglot.py tests/test_trc_worker_pool_triage.py tests/test_v142_pool_and_rust_cache.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check scripts/_slot_snapshot.py scripts/resume_context.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dtf_saved_work_integration.py && ruff format --check scripts/_slot_snapshot.py scripts/resume_context.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dtf_saved_work_integration.py && mypy scripts/_slot_snapshot.py scripts/resume_context.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dtf_saved_work_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtf-task-05.xml tests/test_dtf_saved_work_integration.py` | exit 0; results build/test-results/dtf-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`scripts/_slot_snapshot.py`)**: standard library only. Every git command runs with `stdin=subprocess.DEVNULL`, and a failing one raises `RuntimeError` with the first 300 characters of its stderr.
  - `worktree_tree(root: Path, exclude: Sequence[str] = ()) -> str`: copies the index of `root` (`git rev-parse --git-path index`) to a temporary folder, runs `git add -A` and, for each excluded path, `git rm -r -q --cached --ignore-unmatch` with `GIT_INDEX_FILE` set to the copy, and returns `git write-tree`. `task_06` uses it too.
  - `save_work(slot: Path, *, epic: str, task: str, exclude: Sequence[str] = ()) -> str`: `git commit-tree <tree> -p HEAD` with the author and committer `d3nexus <d3nexus@example.invalid>` and the message `Saved work of <task> from <slot folder>`, then `git update-ref <ref> <sha> ""`, which refuses to overwrite a ref. It returns the ref `refs/d3nexus/saved/<epic>/<task>/<YYYYmmddTHHMMSSffffffZ>`. Each part is reduced to letters, digits and `_` (so `-` becomes `_`); an empty part is `unknown`.
  - `saved_refs(repo: Path, *, epic: str, task: str) -> list[str]`: the refs of the epic whose task part equals the given task, or extends it, or is extended by it at a `_`; newest first.
- **Source (`manage_worker_pool.py:47`)**: import the module by name, `import _slot_snapshot as _ss`, beside `import _worktree_storage as _ws`. Loading it by file path breaks the tests that copy a part of the kit; the prototype showed this.
- **Source (`manage_worker_pool.py:1444-1468`)**: directly after `_require_own_worktree(slot_path)` and before the fetch: when `_slot_has_dirty_or_unmerged_work(slot_path, target_ref, main_wt=main_wt)` is true, `save_work` runs with `epic=epic_dir`, `exclude=_get_excluded_mounts(main_wt, slot_path)` and as task the `task_id` of the slot's heartbeat entry, else an empty task, which gives `unknown` (`SE-13`). A change of `.vscode/settings.json` that holds only the window title is restored first and is no work. `RuntimeError` and `OSError` become `PoolError(f"SLOT_SAVE_FAILED: slot {slot}: {exc}; nothing was reset", code="SLOT_SAVE_FAILED")`. On success three lines go to stderr: `saved: <ref>`, `bring it back with: git merge --squash <ref> (drop it with: git update-ref -d <ref>)`, and `files that git ignores were not saved`.
- **Source (`manage_worker_pool.py:1144-1150`, `:1438-1442`)**: the first message ends with `` then run `sync --slot {slot} --status idle --force-reset`, which saves the work first under refs/d3nexus/saved/, before init ``; the second is `SLOT_PRESERVED_FAILED: slot {block}; inspect it or pass --force-reset, which saves the work first under refs/d3nexus/saved/`. The code `SLOT_PRESERVED_FAILED` and the reason text stay. The help of `--force-reset` says the same.
- **Source (`manage_worker_pool.py:4184`)**: `mypy` reports one old error here. The third argument becomes `raw_epic or ""`. The behaviour stays, because the guard above ends the command when both names are missing.
- **Source (`resume_context.py:4097-4290`)**: only for the role `task-implementer`, a block is added to `extra_block` when `saved_refs(project_root, epic=target_dir, task=resolved_task_id)` is not empty. Its first line is `SAVED WORK OF AN EARLIER ATTEMPT:`; it names the first ref only, says to inspect it with `git show --stat <ref>`, to bring it back with `git merge --squash <ref>` or to reuse parts of it, and to `do not assume that it works`. The module is imported inside this branch, and any exception means no block: a brief never fails because of saved work.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_dtf_hp_0N_...`) and in its docstring (`[DTF-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). The repository of the suite has a worktree `.worktrees/demo_epic` on the branch `epic/demo-epic` and a slot worktree beside it, as `init_slots` creates them.

## Definition of Done

- [x] A reset that would drop work first stores commits, staged, unstaged, deleted and new files under one ref (V2) — exit 0, 5 passed (DTF-HP-05)
- [x] `git merge --squash <ref>` in the slot brings every change back (V2) — exit 0, 5 passed (DTF-HP-05: A a/e, M b/c, D d with content)
- [x] A clean slot saves nothing; ignored files and shared caches are left out and the output says so (V2) — exit 0, 5 passed (DTF-EC-05)
- [x] The next implementer brief names the newest ref of its task, and no other brief does (V2) — exit 0, 5 passed (DTF-ST-05)
- [x] Both halt messages name the way out, and a normal push publishes no saved ref (V2) — exit 0, 5 passed (DTF-AR-05)
- [x] A failed save stops the reset with `SLOT_SAVE_FAILED` and leaves the slot as it was (V2) — exit 0, 5 passed (DTF-FR-05)
- [x] The suites of the callers pass (V3, V4, V5) — exit 0 each; per-file runs 165 + 67 + 39 passed
- [x] The static checks pass on the files of this task (V6) — ruff check, ruff format --check, mypy: exit 0
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/dtf-task-05.xml` (V7) — exit 0, 5 passed, 0 failed, report fresh

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/dispatch_truthfulness/task_02_external_review_refusal.md)

## References & Rollback

- Reference HLD: [dispatch_truthfulness.md](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/dispatch_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

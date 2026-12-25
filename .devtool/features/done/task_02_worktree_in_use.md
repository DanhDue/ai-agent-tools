---
id: "task_02_worktree_in_use"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T17:25:25Z"
completedAt: "2026-12-25T17:25:25Z"
labels: ["feature", "concurrency"]
order: "a02"
review_tier: "full"
---

# Task 02: Ask Who Uses a Worktree

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

The pool cleanup and `worktree-gc` remove a clean, merged worktree without asking whether somebody works in it (Unit 3 of the spec). A test run or a second agent then loses the folder under its feet.

1. **Question**: `scripts/_worktree_usage.py` asks `lsof` for open files and `ps` for command lines, and answers with the process that uses a worktree.
2. **Quiet period**: a worktree whose HEAD moved less than 6 hours ago counts as in use for `worktree-gc`, because a job may know it only through a variable.
3. **Pool cleanup**: it takes the write lock of a slot first, asks right before the removal, and reports the slots that it kept.
4. **`worktree-gc`**: a free worktree that is in use goes to the new bucket `IN_USE_PROTECTED`, and the question is asked again right before the removal.
5. **One order**: the question comes last. No other command runs between it and the removal.
6. **No answer means no**: when `lsof` or `ps` gives no usable answer, nothing is removed.

## Files

Allowed files:
- `scripts/_worktree_usage.py` (new)
- `scripts/worktree_gc.py`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `tests/test_rvi_worktree_in_use_integration.py` (new)
- `tests/test_awso_worktree_gc_and_disk_guard.py` (amend) — the test worktrees are minutes old, so the calls get `--quiet-hours 0` or `quiet_hours=0`
- `tests/test_dwpc_worktree_gc_and_acceptance.py` (amend) — the same reason, and `test_dwpc_fr_02_...` gets a stand-in for `in_use` that answers `None`: the test itself holds the writer lock, so it has a file open in the worktree and the worktree would count as in use
- `tests/test_dspf_argv_tree_and_worktree_gc_integration.py` (amend) — the same reason, and the list of buckets has a sixth entry
- `tests/test_dwpc_worker_pool_codegen_and_cleanup.py` (amend) — the cleanup report has the new key `preserved_in_use`

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `scripts/_worker_records.py`
- `scripts/_worktree_storage.py`
- `tests/rvi_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `lsof` runs once for all files, not once for each worktree. `lsof +D` reads the whole folder and takes minutes on a build cache.
- A path matches by its whole name: `.worktrees/epic` must not match `.worktrees/epic-slot-1`. Both the given path and the real path count, because macOS writes `/private/var` for `/var` and a repository can be reached through a link.
- The asking process and its parents name the worktree in their own command lines. Their command lines are left out, and their open files and working folders still count (`RVI-EC-03`).
- A report holds the process number and the program name. A command line can hold a secret and is never shown.
- A snapshot in which the asking process itself is missing is not usable. `lsof` can exit `0` with a part of the answer. What a good snapshot still cannot see is the doubt of `LCD-2`: files of other users, and a job that knows the worktree only through a variable. The quiet period covers most of the second case.
- The write lock of the slot comes before the state lock of the pool. A dispatch holds the first one while it works and takes the second one at its end.
- The quiet period is judged once, at the listing. The later check compares HEAD with the listed one, so a new commit is still noticed (`[SE-08]`).
- Reported caches of a used slot stay as well (`[SE-08]`). The caches of a slot in its quiet period stay too.
- The question comes right before each cache removal as well, after the check for a writer lock. That check opens the lock file and closes it again, so `worktree-gc` does not find itself. The checkout of the repository itself is not asked about: the caller works there, and `--prune-cache-dir` names its caches on purpose.
- `test_dwpc_fr_02_...` keeps every assertion about the writer lock. The lock still matters for a writer that `lsof` cannot show, such as one of another user.
- A program that starts between the question and the removal is not seen (`LCD-2`). Moving the folder away first would close the gap, but it would pull the folder from under a program that the first question missed. The question therefore stays as close to the removal as it can.
- This task leaves the rule for review copies in `worktree_gc.py` as it is. Task 04 replaces it.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/_worktree_usage.py`: new file.
  - `scripts/worktree_gc.py`: imports (`L31`), `BUCKETS` (`L33-L39`), a new constant behind `_DEAD_REVIEW_WT_RE` (`L45`), `classify_entry` (`L265-L444`), `classify_worktrees` (`L447-L482`), `_reclassify_matches` (`L485-L505`), `_is_eligible_for_named_cache_prune` (`L608-L633`), `_build_parser` (`L925-L983`), `main` (`L986-L1121`).
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py`: imports (`L49`), `cleanup_slots_report` (`L3706-L3873`), `main` (`L4386-L4817`, the output of `cleanup`).
  - `tests/test_awso_worktree_gc_and_disk_guard.py`: `_run_gc` (`L129-L142`), `test_awso_st_06_worktree_gc_revalidates_before_mutating` (`L571-L623`), `test_awso_st_07_pool_serialization_and_no_force_on_late_edit` (`L647-L651`), `test_worktree_gc_unknown_registration_and_heartbeat_stem_window` (`L974-L1029`), `test_unregistered_initializing_slot_protected_in_gc_and_pool_sweep` (`L1111-L1215`).
  - `tests/test_dwpc_worktree_gc_and_acceptance.py`: `test_dwpc_ec_04_prune_cache_dir_rejects_invalid_and_preserves_live_slots` (`L325-L443`), `test_dwpc_fr_02_apply_prune_caches_reaps_merged_derived_data_and_honors_writer_locks` (`L445-L533`).
  - `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`: `test_dspf_ar_01_review_worktree_and_worktree_gc_prune_dead_pid_orphans_safely` (`L549-L707`).
  - `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`: `test_cleanup_slots_report_path_scoped_ide_restore_and_reaps_orphaned_derived_data` (`L799-L941`).
- **Downstream Callers**: `cleanup_slots_report` is called by `cleanup_slots` and `main` of the same file, `classify_worktrees` and `classify_entry` by `main`, `_reclassify_matches` and tests. Suites that name them: the ones in the rows V3 to V6. `tests/test_awso_end_to_end_acceptance.py`, `tests/test_rsdh_orchestration.py` and `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` pass without a change. Suites that run the changed code: `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_dwpc_worktree_gc_and_acceptance.py`, `tests/test_awso_end_to_end_acceptance.py`, `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`, `tests/test_rsdh_orchestration.py`, `tests/test_dspf_pool_slug_and_observations_integration.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-02, RVI-EC-02, RVI-EC-03, RVI-ST-02, RVI-ST-03, RVI-AR-02, RVI-FR-03

```gherkin
Scenario: [RVI-HP-02] [Tier C - Integration] every kind of use of a worktree is found
Given the worktree and four processes that run one after another: one that works in it, one that works in "/" and has the file "job.log" open there, a program that was compiled into the worktree and works in "/", and one that works in "/" and has the arguments "hunter2" and the absolute path of the worktree
When "in_use" asks about the worktree while each process runs, and once more after each has ended
Then the four answers are "in use by <pid> (<program>)" with the process number and the program name of the process, none contains "hunter2" or a "/", and each answer after the end is None

Scenario: [RVI-EC-02] [Tier C - Integration] only the exact path of a worktree matches
Given the folders ".worktrees/epic", ".worktrees/epic-slot-1", ".worktrees/my job" and ".worktrees/dự án" of a repository, a link to the repository, and one process each that works in "epic-slot-1", in "my job" through the link, and in "dự án"
When "in_use" asks about each of the four folders
Then "epic" gives None, and each of the others gives "in use by" with the number of its own process

Scenario: [RVI-EC-03] [Tier C - Integration] a caller is not taken for a user because it names the worktree
Given a Python process that asks "in_use" about the worktree whose absolute path is one of its own arguments
When it runs in the repository, and again in the worktree
Then the first answer is None, and the second is "in use by" with its own process number

Scenario: [RVI-ST-02] [Tier C - Integration] a process that starts after the listing protects its worktree
Given two merged, clean worktrees whose entries "worktree-gc" has already classified as "MERGED_CLEAN", and stand-ins for "lsof", "ps" and "git" that write each call to one log and then start the real program
When a process starts to work in the first one and "apply_removals" runs with both entries
Then the folder and the branch of the first are still there, and the actions of its entry are "skipped:changed_since_classification"; the second is gone, and in the log the two calls right before its "git worktree remove" are "lsof" and "ps"

Scenario: [RVI-ST-03] [Tier C - Integration] a merged worktree is removed only after a quiet period
Given three repositories with a merged, clean worktree whose HEAD moved 1 hour ago, 7 hours ago and 1 hour ago
When "worktree-gc --apply" runs in the first two, and "worktree-gc --apply --quiet-hours 0" in the third
Then the first worktree stays with the bucket "IN_USE_PROTECTED" and the reason "HEAD moved 60 min ago", and the other two are removed

Scenario: [RVI-AR-02] [Tier C - Integration] the pool cleanup asks for the slot before it removes it
Given a merged, clean slot in four situations: its write lock is held by another process, a process works in it, the same with "--discard-unmerged", and nobody uses it; and stand-ins for "lsof", "ps" and "git" that write each call to one log and then start the real program
When the pool cleanup runs in each situation
Then the first three exit with a code other than 0, keep the folder and the branch, and print "Preserved slot(s) in use: epic/demo-slot-1: " followed by "another write-mode dispatch holds this checkout" in the first and by "in use by <pid> (<program>)" in the other two; and the fourth exits 0, removes both and prints no such line, and in its log the two calls right before "git worktree remove" are "lsof" and "ps"

Scenario: [RVI-FR-03] [Tier C - Integration] a worktree stays when the system gives no usable answer
Given a stub "lsof" that prints a list without the asking process and exits 0, prints nothing and exits 1, prints a list and exits 1, or runs longer than the limit; a "PATH" without "lsof"; and a stub "ps" that exits 1
When "worktree-gc --apply --quiet-hours 0" runs on a merged, clean worktree in each case
Then the worktree stays with the bucket "IN_USE_PROTECTED" and a reason that starts with "cannot check: ", and each stub was called twice
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_worktree_in_use_integration.py::test_rvi_hp_02_every_kind_of_use_of_a_worktree_is_found` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_worktree_in_use_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_worktree_gc_and_disk_guard.py tests/test_dwpc_worktree_gc_and_acceptance.py tests/test_awso_end_to_end_acceptance.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py tests/test_rsdh_orchestration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_pool_slug_and_observations_integration.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V7 | TIER-B | `ruff check scripts/_worktree_usage.py scripts/worktree_gc.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_rvi_worktree_in_use_integration.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_dwpc_worktree_gc_and_acceptance.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py && ruff format --check scripts/_worktree_usage.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_rvi_worktree_in_use_integration.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_dwpc_worktree_gc_and_acceptance.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py && mypy --ignore-missing-imports --follow-imports=silent scripts/_worktree_usage.py scripts/worktree_gc.py skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_rvi_worktree_in_use_integration.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_dwpc_worktree_gc_and_acceptance.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py` | exit 0 | — |
| V8 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-02.xml tests/test_rvi_worktree_in_use_integration.py` | exit 0; results build/test-results/rvi-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`_worktree_usage.py`, constants and types)**: `QUIET_HOURS = 6.0`, `_ASK_TIMEOUT_SECONDS = 10`; `@dataclass(frozen=True) class Snapshot` with `processes: dict[int, _Process]` and `problem: str = ""`; a process has `pid`, `name`, `parent`, `cwd`, `command` and the set `paths`. The module imports only the standard library and has no command line.
- **New contract (`take_snapshot() -> Snapshot`)**: runs `lsof -w -n -P -F pcfn` and then `ps -axww -o pid=,ppid=,command=`, both with `LC_ALL=en_US.UTF-8`, no input and a limit of `_ASK_TIMEOUT_SECONDS`. `lsof` writes other bytes as `\xNN`; both the raw and the decoded path count. A problem is one of `<tool> not found`, `<tool> gave no answer in 10 s`, `<tool> exit <n>`, `<tool>: <system error>`, `lsof does not list this process` and `ps does not list this process`. After a problem the whole question is asked once more, and the second answer counts.
- **New contract (`Snapshot.user_of(worktree) -> str | None`)**: `"<pid> (<program>)"` of the user with the lowest process number. A process uses the worktree when one of its open files, its working folder or its program lies in it, or when its command line contains the absolute path (as given or resolved). It also uses it when it works in the repository and its command line contains `.worktrees/<name>` as a relative path, with or without `./`. A path ends where the next characters cannot continue its last name: `(?![\w\-]|\.\w)`. The command lines of the asking process and of its parents do not count.
- **New contract (`in_use(worktree, snapshot=None) -> str | None`)**: `cannot check: <problem>`, `in use by <pid> (<program>)` or `None`. Without a snapshot it takes a new one.
- **New contract (`last_move(worktree) -> float | None`)**: the time in the last line of `logs/HEAD` in the git folder of the worktree (`git rev-parse --absolute-git-dir`); `None` when there is none.
- **New contract (`recent_activity(worktree, quiet_hours, *, now=None) -> str | None`)**: `HEAD moved <n> min ago` when the last move is less than `quiet_hours` ago, with `<n>` rounded down and never below zero; `None` otherwise, for `quiet_hours <= 0` and for an unknown time.
- **New contract (`worktree_gc.py`)**: `BUCKETS` gets the sixth entry `IN_USE_PROTECTED`. The body of `classify_entry` becomes `_classify_unused` with the same result. `classify_entry` gets the keyword parameters `quiet_hours: float = _worktree_usage.QUIET_HOURS` and `usage: Snapshot | None = None`. It calls `_classify_unused`, and for the buckets `GHOST_UNREGISTERED`, `MERGED_CLEAN` and `INACTIVE_UNMERGED` it asks `in_use`, then for a registered entry `recent_activity`; an answer sets the bucket `IN_USE_PROTECTED` and the reason. An entry with the reason `stale_dead_pid_review_worktree` is not asked. `classify_worktrees` takes one snapshot for all entries and passes `quiet_hours` on. `_reclassify_matches` calls `classify_entry` with `quiet_hours=0` and without a snapshot, so each removal asks again; a changed bucket gives the existing action `skipped:changed_since_classification`. `_is_eligible_for_named_cache_prune` also needs `in_use(entry.path) is None` and refuses the bucket `IN_USE_PROTECTED`. `_prune_caches_unlocked` and `_prune_named_cache_dirs_unlocked` ask `in_use(<worktree>)` once more right before each removal, after `probe_active_writer_lock` and not in a dry run; an answer adds the action `skipped:in_use:<cache>` or `skipped:in_use:<label>:<cache>` and keeps the cache. The label `repo_root` is not asked. `_apply_removals_unlocked` asks again after `restore_ide_title_noise`, because the restore runs git after the first question. The option `--quiet-hours N` (`float`, default `6`) reaches `classify_worktrees` from `main`.
- **New contract (`cleanup_slots_report`)**: `stale_only` keeps every slot whose folder exists, as today (`manage_worker_pool.py:3750`), so it takes no lock and asks nothing. In every other mode, for each candidate whose folder exists, it enters `_worker_records.checkout_guard(wt_path, real_home=None)` before `_pool_state_lock`, both on one `contextlib.ExitStack`, and holds them until folder and branch are gone. `CheckoutBusy` adds `<branch>: <message>` to the new list `preserved_in_use`. Right before `git worktree remove` it asks `in_use(wt_path)`, and an answer adds `<branch>: <answer>`. This also holds for `discard_unmerged`. Nothing runs between this question and the removal. The report gets the sorted key `preserved_in_use`, `ok` is false when the list is not empty, and the number in `last_event` includes it. `main` prints `Preserved slot(s) in use: <entries joined with ", ">` to stderr.
- **Source (`scripts/_worker_records.py:275`)**: `checkout_guard(cwd, *, real_home)` raises `CheckoutBusy` with `another write-mode dispatch holds this checkout`.
- **New contract (`RVI-HP-02`)**: the compiled program is built with `cc` from three lines of C that sleep. A copy of `/bin/sleep` does not work, because macOS ends a copied system program. The test is skipped with a reason when `cc` is missing.
- **New contract (`RVI-ST-03`)**: the time of the last move is set by rewriting the time in the last line of `logs/HEAD` in the git folder of the worktree.
- **New contract (`RVI-FR-03`)**: the stubs for `lsof` and `ps` count their calls in a file outside the repository. The slow stub ends by itself after the limit; the test replaces `_ASK_TIMEOUT_SECONDS` through a small wrapper program, so that it does not wait 20 seconds.
- **New contract (test of the caches)**: `test_a_cache_stays_while_its_worktree_is_in_use` in `tests/test_rvi_worktree_in_use_integration.py` carries no scenario id. It uses an unmerged, clean worktree with an untracked `target` folder and two cases. A process works in the worktree before `worktree-gc --apply --quiet-hours 0 --prune-caches --prune-cache-dir target` runs: the bucket is `IN_USE_PROTECTED` and the folder stays. A process starts after `classify_worktrees`, between the check for the writer lock and the removal: `prune_caches` and `prune_named_cache_dirs` keep the folder and give `skipped:in_use:target` and `skipped:in_use:<label>:target`. After the process has ended, the folder is removed.
- **New contract (`test_dwpc_fr_02_...`)**: only two additions, `--quiet-hours 0` and `monkeypatch.setattr(gc._worktree_usage, "in_use", lambda *a, **k: None)`. Its assertions stay as they are.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_rvi_hp_02_...`) and in its docstring (`[RVI-HP-02] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] Each kind of use is found, and the answer holds no argument and no path (V2) — exit 0, 8 passed (RVI-HP-02)
- [x] Names with a common start, with a space and with letters outside ASCII are told apart (V2) — exit 0, 8 passed (RVI-EC-02)
- [x] The asking process is not taken for a user, and it is one when it works in the worktree (V2) — exit 0, 8 passed (RVI-EC-03)
- [x] A process that starts after the listing keeps its worktree (V2) — exit 0, 8 passed (RVI-ST-02)
- [x] The caches of a used worktree stay, also when the use starts after the listing (V2) — exit 0, 8 passed (test_a_cache_stays_while_its_worktree_is_in_use)
- [x] The quiet period keeps a young worktree, and `--quiet-hours 0` turns it off (V2) — exit 0, 8 passed (RVI-ST-03)
- [x] The pool cleanup keeps a locked and a used slot, also with `--discard-unmerged`, and says so (V2) — exit 0, 8 passed (RVI-AR-02)
- [x] Without a usable answer of `lsof` or `ps` nothing is removed (V2) — exit 0, 8 passed (RVI-FR-03)
- [x] The suites of `worktree-gc` and of the pool pass (V3, V4, V5, V6) — exit 0, 48 + 34 + 26 + 39 passed
- [x] The static checks pass on the files of this task (V7) — exit 0, ruff clean, mypy no issues in 8 files
- [x] The seven assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-02.xml` (V8) — exit 0, 8 passed (7 scenarios + the cache test)

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/reviewer_isolation/task_01_host_isolation.md)

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

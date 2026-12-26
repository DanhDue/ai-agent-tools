---
id: "task_08_concurrent_work"
status: "done"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T13:55:50Z"
completedAt: "2026-12-26T13:55:50Z"
labels: ["feature", "concurrency"]
order: "a08"
review_tier: "full"
---

# Task 08: Parallel Work Comes from Git

Epic: [gate_message_truthfulness](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

`check-conflicts` reads active tasks and every plan file that was ever written. It does not see a branch of another session, and it keeps silent about the order of the queue when it finds a conflict (Unit 8 of the spec, observations 2132 and 2187, decision `D4`).

1. **Branches**: each unmerged local branch that changed a file of the epic is a note.
2. **Worktrees**: each worktree with changes that are not committed, in a file of the epic, is a note.
3. **Plans**: only plans of the last 14 days count.
4. **Before an epic exists**: `check-conflicts --files <path>...` asks the same question for a list of paths.
5. **The notes always appear**, also when an active task gives exit code 1.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `tests/test_gmt_concurrent_work_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `scripts/_worktree_usage.py`
- `tests/dtrp_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `LCD-3`: git shows who works on the same files today. A plan of three months ago does not. Attack this first.
- A branch or a worktree is a note and never a failure, so nobody is stopped by a branch that somebody forgot.
- `promote_epic_tasks` uses `check_epic_file_conflicts` to refuse a promotion. That function keeps its meaning, so the new sources stand in another function.
- A git call that fails must not look like "no conflicts". It becomes a note that says what was not checked.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/sync_task_status.py`: a new function `git_overlaps` beside `_collect_off_board_overlaps` (`L2171-L2213`), which changes for the age of a plan; `analyze_epic_conflicts` (`L2279-L2422`); the parser of `check-conflicts` (about `L2617`) and its output (about `L2773-L2805`) in `main` (`L2553-L2817`). It uses `parse_worktree_list` (`L199-L213`) and `_epic_branch_refs` (`L273-L284`). It does not use `checkout_roots` (`L262-L270`), which leaves out every worker slot and does not change. `check_epic_file_conflicts` (`L1962-L2026`) and `promote_epic_tasks` (`L2425-L2467`) keep their results.
- **Downstream Callers**: `analyze_epic_conflicts` is called by the command only. `check_epic_file_conflicts` is called by `analyze_epic_conflicts` and `promote_epic_tasks`; `package_epic.py` uses the promotion. The command is named in the texts of `dev-designer`, `dev-implementation` and `dev-lifecycle`. The two suites `tests/test_qpbs_*` read the JSON. `test_concurrent_epic_backlog.py` and `tests/test_multi_epic_governance_acceptance.py` hold the first line `0 conflicts — safe for concurrent execution`, which stays, so they do not change. Suites that run or read the changed code: `skills/dev-implementation/resources/scripts/test_concurrent_epic_backlog.py`, `skills/dev-implementation/resources/scripts/test_sync_task_status.py`, `tests/test_multi_epic_governance_acceptance.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py`, `tests/test_qpbs_e2e_acceptance_integration.py`, `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py`, `skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-09, GMT-HP-10, GMT-EC-13, GMT-EC-14, GMT-EC-15, GMT-ST-06, GMT-FR-06

```gherkin
Scenario: [GMT-HP-09] [Tier C - Integration] a branch and a worktree that change the same files are named
Given the demo epic with the Allowed files "src/app.py" and "src/util.py", an unmerged branch "feature/other" that changed "src/app.py", a worktree ".worktrees/dirty" with a change in "src/util.py" that is not committed, and the same in the worker slot ".worktrees/other-slot-1" of another epic, whose branch has no commit of its own
When "sync_task_status.py check-conflicts demo" runs
Then it exits 0, the first line is "0 conflicts — safe for concurrent execution", and there is one note that names "feature/other" with "src/app.py", one that names ".worktrees/dirty" with "src/util.py" and one that names ".worktrees/other-slot-1" with "src/util.py"

Scenario: [GMT-HP-10] [Tier C - Integration] the conflict check works before an epic exists
Given a repository without any epic and with the branch and the worktree of the scenario before
When "sync_task_status.py check-conflicts --files src/app.py src/util.py" runs, and then the command with an epic folder and "--files", and the command with neither
Then the first run exits 0 with the same two notes, and the two others exit 2 with a usage error

Scenario: [GMT-EC-13] [Tier C - Integration] finished, old and own branches are left out
Given branches that all changed "src/app.py": one merged, one whose commit is on "main" as a cherry-pick, one whose last commit is 20 days old, "backup/feature-x", "epic/demo" with its worktree and a worker slot, and one that is 20 days old and has a worktree
When "check-conflicts demo" runs
Then only the last one is named

Scenario: [GMT-EC-14] [Tier C - Integration] names with spaces and long lists stay readable
Given an unmerged branch that changed "src/a file.py", "src/büro.py" and seven files under "src/many/", and the demo epic with the Allowed files "src/a file.py", "src/büro.py" and "src/many/**"
When "check-conflicts demo" runs
Then its one line for the branch names five files, among them "src/a file.py" and "src/büro.py" as written here, and ends with "and 4 more"

Scenario: [GMT-EC-15] [Tier C - Integration] only recent plans count
Given three plans under "docs/superpowers/plans/" that all name "src/app.py": one last committed 20 days ago, one committed 2 days ago, and one that is not tracked
When "check-conflicts demo" runs
Then the notes name the second and the third plan and not the first

Scenario: [GMT-ST-06] [Tier C - Integration] the order of the queue is printed also when files conflict
Given the active epic "epic_beta" whose task changes "src/app.py" and whose HLD says "demo runs after epic_beta", and the unmerged branch of GMT-HP-09
When "check-conflicts demo" runs, and again after the task of "epic_beta" went back to the backlog
Then the first run exits 1, names the conflict on stderr and prints the note about the order with the status of "epic_beta" and the note about the branch, without a line "0 conflicts", and the second exits 0 with "0 conflicts — safe for concurrent execution" as its first line and the same two notes

Scenario: [GMT-FR-06] [Tier C - Integration] a question that git cannot answer becomes a note
Given a repository without a base branch that git can name, and another in which the comparison of the branch "feature/broken" fails while "feature/other" changed "src/app.py"
When "check-conflicts demo" runs in both
Then both exit 0, the first says that branches were not checked, and the second says so for "feature/broken" only and names "feature/other" with "src/app.py"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_concurrent_work_integration.py::test_gmt_hp_09_a_branch_and_a_worktree_that_change_the_same_files_are_named` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_concurrent_work_integration.py::test_gmt_hp_10_the_conflict_check_works_before_an_epic_exists` | exit 1; contains "FAILED" | — |
| V3 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_concurrent_work_integration.py::test_gmt_st_06_the_order_of_the_queue_is_printed_also_when_files_conflict` | exit 1; contains "FAILED" | — |
| V4 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_concurrent_work_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_concurrent_epic_backlog.py skills/dev-implementation/resources/scripts/test_sync_task_status.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_multi_epic_governance_acceptance.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_e2e_acceptance_integration.py tests/test_qpbs_stage4_conflicts_and_sdd_integration.py skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py` | exit 0; contains "passed" | — |
| V10 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py tests/test_fpg_acceptance.py tests/test_trc_runner_and_acceptance.py` | exit 0; contains "passed" | — |
| V11 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_fpg_runner_personas.py tests/test_dtf_reviewer_asked_again_integration.py` | exit 0; contains "passed" | — |
| V8 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_gmt_concurrent_work_integration.py && ruff format --check skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_gmt_concurrent_work_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_gmt_concurrent_work_integration.py` | exit 0 | — |
| V9 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-08.xml tests/test_gmt_concurrent_work_integration.py` | exit 0; results build/test-results/gmt-task-08.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`git_overlaps(root: Path, patterns: Sequence[str], epic_dir: str | None) -> tuple[dict[str, list[str]], dict[str, list[str]], list[str]]`)**: the overlaps of branches by branch name, those of worktrees by path, and the notes about what was not checked. Paths are compared with the patterns by `tc.path_matches` in both directions, as for active tasks.
- **New contract (base)**: `resolve_default_base_ref` of `verify_polyglot_registry.py`, loaded by its path like `prove_epic_tests.py` does, with the registry of the repository when there is one. Without a base: one note `branches were not checked: <reason>`. Worktrees and plans are still checked.
- **New contract (branches, `LCD-3`)**: `git for-each-ref refs/heads --no-merged=<base>` with the date of the last commit. Left out are: branches below `backup/`; the branches of the epic itself (`_epic_branch_refs`) and of its worker slots (`epic/<slug>-slot-<n>`, `worker/<slug>/slot-<n>`); the branch of the current checkout when it is not the base (`[SE-08]`); branches whose last commit is more than 14 days old and that have no worktree; and branches for which `git cherry <base> <branch>` prints no line that starts with `+`. The files of a branch are `git diff --name-only --no-renames -z <merge base> <branch>`.
- **New contract (worktrees)**: `git status --porcelain -z -uall` in each checkout that `git worktree list --porcelain` names, the main one included, without the filter of `checkout_roots`. Left out are the current checkout, the worktree of the epic and its own slots `.worktrees/<epic_dir>-slot-<n>`, copies for a review (they hold the file `.d3nexus_review_worktree`, `REVIEW_WORKTREE_MARKER` in `scripts/_worktree_usage.py`), detached worktrees whose name ends in `-proof`, folders that do not exist, and folders without a `.git` entry (a bare repository, or a worktree that lost its link), because git would answer there for another checkout or not at all. Worker slots of other epics count (`GMT-HP-09`): their changes are often not committed anywhere. The path is printed relative to the root of the main checkout when it lies below it.
- **New contract (a failing call)**: a git call that fails for one branch or worktree gives the note `<branch or path> was not checked: <first line of the error>`, and the others are checked. Each call has a limit of 30 seconds.
- **New contract (plans)**: a file below `docs/superpowers/plans/` counts when `git log --since=14.days --name-only` for this folder names it, or when it is changed or not tracked. The state files below `.devtool/state/` count as today. When git cannot answer, all plans count as today.
- **New contract (output)**: with a conflict, the lines `conflict with <epic>: <patterns>` go to stderr and the exit code is 1. Without one, the first line of stdout is `0 conflicts — safe for concurrent execution`. In both cases all notes follow on stdout: `note: branch <name> changes <files>`, `note: worktree <path> has uncommitted changes in <files>`, then the notes and warnings of today in their order, then `note: <what was not checked>`. A list names five files in alphabetical order and ends with `and <n> more` for longer lists. Names are printed as they are, also with spaces and with letters outside of ASCII.
- **New contract (`--files`)**: `check-conflicts [epic_dir] [--files PATH ...]` needs exactly one of the two, else the usage error of the parser with exit code 2. With `--files` each path becomes one pattern. It is taken relative to the current folder, or as it is when it is absolute, `.` and `..` are resolved in the text, and it is made relative to the root of the repository; only when it then lies outside of it, the links in its folder part are followed as well. A path that ends in `/` or names an existing folder gets `/**` behind it, and the root itself is `**`. A star stays a star. A path outside the repository is the usage error of the parser with exit code 2, which names the path. `--files a --files b` checks both. The order of the queue and the shared surfaces are left out (`[SE-07]`), and active tasks of every epic count.
- **New contract (a pattern that ends in `/`)**: for branches and worktrees it counts like the same pattern with `**` behind it. Active tasks are compared as today.
- **New contract (a script without its neighbours)**: the runner also starts copies of `skills/dev-implementation` that have no `scripts/` folder and no `skills/quality_check` beside them. A missing `_worktree_usage` gives the marker name `.d3nexus_review_worktree` instead of an error, and a missing `verify_polyglot_registry` gives the note `branches were not checked: <error>`; every command of the script works as before.
- **New contract (JSON)**: all keys stay. `branch_overlaps`, `worktree_overlaps` and `notes` are new. With `--files`, `epic_dir` is `null`. The exit code follows the same rule.
- **New contract (tests)**: each repository is new, with its own user name and with `GIT_CONFIG_GLOBAL=/dev/null`. The age of a commit comes from `GIT_AUTHOR_DATE` and `GIT_COMMITTER_DATE`, relative to now. `GMT-FR-06` breaks one branch through a wrapper for `git` on `PATH` that fails for the comparison of this branch only.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_09_...`) and in its docstring (`[GMT-HP-09] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] A branch, a worktree and a worker slot of another epic with the same files are named, and the exit code stays 0 (V4) — exit 0, 7 passed
- [x] Merged, cherry-picked, old, backup and own branches are left out; an old branch with a worktree is named (V4) — exit 0, 7 passed
- [x] Names with spaces and long lists are readable (V4) — exit 0, 7 passed
- [x] `--files` works in a repository without an epic (V4) — exit 0, 7 passed
- [x] The order of the queue is printed also when an active task conflicts (V4) — exit 0, 7 passed
- [x] What git cannot answer is a note, and the promotion of tasks does not change (V4, V5, V6, V7) — exit 0; 7, 77 (and 5 subtests), 47 and 21 passed; the copies of the script also run (V10: 52 and 4 subtests, V11: 117 passed)
- [x] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1, V2, V3) — exit 1, 1 failed in each row on the unchanged script
- [x] The static checks pass on the files of this task (V8) — exit 0; ruff check, ruff format --check and mypy clean
- [x] The 7 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-08.xml` (V9) — exit 0, 7 passed, report fresh

## Dependencies & Blockers

- Blocked by: [Task 07](../../epic/gate_message_truthfulness/task_07_red_kind.md)

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

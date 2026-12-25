---
id: "task_05_stage4_one_epic"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T18:00:49Z"
completedAt: "2026-12-25T18:00:49Z"
labels: ["feature", "concurrency"]
order: "a05"
review_tier: "full"
---

# Task 05: Stage 4 Touches One Epic

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

Stage 4 of one epic changes the files of others (Unit 5 of the spec). `archive-done` archives every finished epic, a landing refuses because of ledger rows of another epic, and the merge of the base into a branch has a subject outside the commit format. The landing also removes slots in which somebody works (Unit 3).

1. **`archive-done`**: archives the named epic, the epic of the branch, or the only finished one. `--all` archives every one.
2. **`land`**: sets the uncommitted ledger rows of others aside, merges, and puts them back. It loses no row, also after a kill.
3. **`restore-ledgers`**: puts back the rows that a killed landing left.
4. **`rebase --strategy merge`**: the subject is `[<EPIC>] Merge <base> into <branch>`.
5. **Slots**: the landing keeps a slot in use and lists it.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`
- `skills/finishing-a-development-branch/resources/scripts/_ledger_set_aside.py` (new)
- `tests/test_rvi_stage4_integration.py` (new)
- `tests/test_phase2b_cli_and_stage4.py` (amend) — `test_c5_worktree_local_ledgers_and_land_collision_warning` expected a refusal for foreign rows; the approved design lands and keeps them

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `scripts/_worktree_usage.py` (new)
- `scripts/_worker_records.py`
- `scripts/resume_context.py`
- `tests/rvi_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The ledgers only grow, line by line. A row that the main checkout adds can therefore be taken out and added again without a judgement about its meaning (`LCD-3`).
- Nothing overwrites a ledger that somebody else changed. After the merge the saved rows are joined with the current file, and the result is compared row by row before it replaces the file.
- The bytes of the ledgers are saved, with a manifest and a checksum, before the first ledger is touched. The manifest is deleted first at the end. A folder without a manifest therefore has nothing to give back (`[SE-10]`).
- The locks are the two of `resume_context.py`, in the same order: `.devtool/.memory.lock`, then `.devtool/state/gate_ledger.jsonl`. They are held for the set-aside and for the return, and not while the merge runs, because hooks of the repository may write to the ledgers.
- A failure after the merge is a warning. The merge is done and correct, and the rows are safe in the set-aside.
- `land` looks for a left-over set-aside before it does anything else, so a second landing never mixes with the first.
- The files `.devtool/state/` and the lock are not tracked, so the locks change nothing in the status of the checkout.
- The landing asks for users of a slot with the functions of Task 02, with the doubt of `LCD-2`. A kept slot costs disk space only, and the next cleanup removes it.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/sync_task_status.py`: a new function before `archive_all_done_epics` (`L1161`), `main` (`L2522-L2767`: the sub-command at `L2549`, its branch at `L2668`).
  - `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`: the text of the module (`L15`), imports (`L38`, `L47`), `cmd_rebase` (`L625-L704`), `cmd_land` (`L858-L940`), `cleanup_landed_worker_branches` (`L943-L992`), `_uncommitted_ledger_collisions` (`L995-L1026`, removed), `guard_checkout` (`L1029-L1049`), `build_parser` (`L1099-L1125`), `COMMANDS` (`L1133`).
  - `skills/finishing-a-development-branch/resources/scripts/_ledger_set_aside.py`: new file.
  - `tests/test_phase2b_cli_and_stage4.py`: `test_c5_worktree_local_ledgers_and_land_collision_warning` (`L552-L727`).
- **Downstream Callers**: `guard_checkout`, `cleanup_landed_worker_branches` and `_uncommitted_ledger_collisions` are called only in `integrate_branch.py`. `archive-done` is called by the finishing skill, by `dev-implementation` and by the `stage4-integrator` brief; Task 10 changes these texts. Suites that call the two scripts: the ones in the rows V3 and V4. `tests/test_ohk_worktree_and_pool.py` calls `archive-done` on an epic branch and passes. Suites that run the changed code: `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py`, `tests/test_epic_closure_guard.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py`, `tests/test_gpr_readiness_and_landing_integration.py`, `skills/dev-implementation/resources/scripts/test_sync_task_status.py`, `tests/test_ohk_worktree_and_pool.py`, `tests/test_rsdh_orchestration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-05, RVI-HP-06, RVI-EC-07, RVI-ST-06, RVI-ST-07, RVI-ST-08, RVI-AR-04, RVI-FR-06, RVI-FR-07, RVI-FR-08

```gherkin
Scenario: [RVI-HP-05] [Tier C - Integration] a landing keeps the ledger rows of other epics out of its commit
Given a verified branch that adds one row to each of the two ledgers, and a main checkout with two foreign rows in the first ledger and one in the second, where the branch also contains one of the two rows
When "land" runs
Then it exits 0, each foreign row stands exactly once in its ledger, the uncommitted change of the main checkout consists of the two rows that the branch lacks, the merge commit contains neither of them, and the set-aside folder is empty

Scenario: [RVI-HP-06] [Tier C - Integration] a merge of the base into the branch follows the commit format
Given the branch "epic/demo_feature" and one newer commit on "main"
When "integrate_branch.py rebase --strategy merge --base main --no-fetch" runs in the worktree of the branch
Then it exits 0, and the subject of HEAD is "[DEMO_FEATURE] Merge main into epic/demo_feature"

Scenario: [RVI-EC-07] [Tier C - Integration] archive-done archives the epic it is called for
Given the epics "alpha" and "beta", which both have all tasks in ".devtool/features/done/", in a new repository for each of five calls
When "sync_task_status.py archive-done" runs on the branch "epic/alpha", on "main", on "main" with "--epic-dir beta", on "main" with "--all", and on "main" after the tasks of "beta" are removed
Then the first archives "alpha" only; the second exits 1, archives nothing and prints "error: 2 epics are finished: alpha, beta. Name one with --epic-dir, or pass --all." on stderr; the third archives "beta" only; the fourth archives both; and the fifth archives "alpha"

Scenario: [RVI-ST-06] [Tier C - Integration] a row that another program adds during a landing is kept
Given a main checkout with a foreign row, and a hook of the repository that appends another row to the same ledger while the merge runs
When "land" runs
Then it exits 0, and the ledger holds the rows of the branch, the foreign row and the new row exactly once each

Scenario: [RVI-ST-07] [Tier C - Integration] a killed landing loses no ledger row
Given a main checkout with a foreign row, and a landing that is killed after the rows are set aside, after the merge, and after the rows are back but before the set-aside is deleted
When "land" runs again after each kill, and then "restore-ledgers --base main"
Then "land" exits 3 each time with "run restore-ledgers --base main"; "restore-ledgers" exits 0 and leaves the set-aside folder empty; in the first case the ledger has the same SHA-256 as before the landing; and in the other two it holds all rows of the branch and the foreign row exactly once each

Scenario: [RVI-ST-08] [Tier C - Integration] a slot that is still used survives the landing and goes away later
Given a verified branch "epic/demo" and its merged, clean slot "epic/demo-slot-1", in whose worktree a process works
When "land" runs, the process ends, and the pool cleanup runs
Then the landing exits 0 and lists "epic/demo-slot-1: in use by <pid> (<program>)" under "preserved_in_use" of its "pool_cleanup", the folder and the branch are still there, and after the cleanup both are gone

Scenario: [RVI-AR-04] [Tier C - Integration] a rejected merge leaves the ledgers byte for byte
Given a main checkout with foreign rows in both ledgers, and a "commit-msg" hook that rejects the merge
When "land" runs
Then it exits 1, HEAD of "main" has not moved, both ledgers have the same SHA-256 as before, and the set-aside folder is empty

Scenario: [RVI-FR-06] [Tier C - Integration] a failed check after the merge puts everything back
Given a main checkout with foreign rows in both ledgers, and a check of the merged tree that is made to fail
When "land" runs
Then it exits 4, "main" points to its old commit, and both ledgers have the same SHA-256 as before

Scenario: [RVI-FR-07] [Tier C - Integration] land changes nothing when a condition for the ledger rows is broken
Given a main checkout in twelve situations: a committed row is changed, a committed row is deleted, a change is staged, the ledger is a link, the ledger has CR line ends, a byte order mark, invalid UTF-8, a NUL byte or no final line break, another file collides as well, a set-aside is left over, and another process holds ".devtool/.memory.lock"
When "land" runs in each situation
Then it exits 3 each time, "main" has not moved, every file of the main checkout is unchanged, and the message names the condition: "was changed, moved or deleted" for the first two, "has staged changes", "is not a regular file", "has CR line ends", "starts with a byte order mark", "is not UTF-8", "contains a NUL byte", "has no final line break", "is not a ledger", "run restore-ledgers" and "another command holds .devtool/.memory.lock"

Scenario: [RVI-FR-08] [Tier C - Integration] rows that cannot be put back are reported and kept
Given a main checkout with a foreign row, and a ledger that a hook damages with a NUL byte while the merge runs
When "land" runs
Then it exits 0, a warning names the folder of the set-aside and "run restore-ledgers", and the folder holds the original bytes of the ledger
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_stage4_integration.py::test_rvi_hp_05_a_landing_keeps_the_ledger_rows_of_other_epics_out_of_its_commit` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_stage4_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py tests/test_epic_closure_guard.py tests/test_phase2b_cli_and_stage4.py tests/test_qpbs_stage4_conflicts_and_sdd_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_readiness_and_landing_integration.py skills/dev-implementation/resources/scripts/test_sync_task_status.py tests/test_ohk_worktree_and_pool.py tests/test_rsdh_orchestration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/finishing-a-development-branch/resources/scripts/integrate_branch.py skills/finishing-a-development-branch/resources/scripts/_ledger_set_aside.py skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_rvi_stage4_integration.py tests/test_phase2b_cli_and_stage4.py && ruff format --check skills/finishing-a-development-branch/resources/scripts/integrate_branch.py skills/finishing-a-development-branch/resources/scripts/_ledger_set_aside.py skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_rvi_stage4_integration.py tests/test_phase2b_cli_and_stage4.py && mypy --ignore-missing-imports --follow-imports=silent skills/finishing-a-development-branch/resources/scripts/integrate_branch.py skills/finishing-a-development-branch/resources/scripts/_ledger_set_aside.py skills/dev-implementation/resources/scripts/sync_task_status.py tests/test_rvi_stage4_integration.py tests/test_phase2b_cli_and_stage4.py` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-05.xml tests/test_rvi_stage4_integration.py` | exit 0; results build/test-results/rvi-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`skills/dev-implementation/resources/scripts/sync_task_status.py`)**: `archive-done` takes `--epic-dir NAME` or `--all`, not both. `_epics_to_archive(root, finished, named) -> list[str]` decides when `--all` is not given: a name on the command line; else the name behind `refs/heads/epic/` of the current branch; else the only finished epic. A name matches an epic when `_epic_branch_refs` of the name shares an entry with that of the epic folder or of its slug. With several finished epics and no name it prints `error: <n> epics are finished: <names joined with ", ">. Name one with --epic-dir, or pass --all.` to stderr and exits `1`. A name without a finished epic archives nothing and exits `0`.
- **New contract (`_ledger_set_aside.py`, surface)**: `LEDGER_PATTERN = ".devtool/*LEDGER.md"`, `FOLDER = Path("d3nexus") / "ledger-set-aside"`, `MANIFEST = "manifest.json"`, `LOCK_WAIT_SEC = 10.0`, `class LedgerProblem(Exception)`; `left_over(checkout) -> list[Path]`, the folders below `<git common dir>/d3nexus/ledger-set-aside`, oldest first; `plan(checkout, collisions, base, verified) -> list[str]`; `set_aside(checkout, files, base, verified) -> Path`; `put_back(folder) -> list[str]`. Standard library only.
- **New contract (`plan`)**: returns the files when all conditions hold, else raises `LedgerProblem`: `<files> is not a ledger`, `<file> is not a regular file`, `<file> is not tracked`, and for each of the three versions (committed on the base, on the branch, in the checkout) `contains a NUL byte`, `starts with a byte order mark`, `has CR line ends`, `has no final line break` and `is not UTF-8`, and `a committed row was changed, moved or deleted` when the committed rows are not all in the checkout in their order.
- **New contract (`set_aside`)**: under the two locks it calls `plan` again, creates the folder `<YYYYmmddTHHMMSS>-<pid>`, saves the bytes of each file with its SHA-256, writes the manifest with `checkout`, `base`, `verified` and `files` (`path`, `saved_as`, `sha256`), restores each file with `git restore --source <base> --worktree -- <file>` and compares the bytes with the committed ones. An exception puts the saved bytes back, removes the folder and is raised again.
- **New contract (`put_back`)**: a folder without a manifest is deleted, and the answer is empty. Otherwise, under the two locks: check the checksums; join each file; refuse when the checkout has staged changes, when HEAD moved or when a file changed in the meantime; write the files in one step each; delete the manifest and then the folder.
- **New contract (join)**: a file that still equals its committed version gets the saved bytes. A file that equals the saved bytes stays. Otherwise the added rows of the saved version that the current file already has are left out, blank rows apart, and `git merge-file -p --union` joins the rest. The result must contain every current row in its order, and each row as often as the current file and the missing rows together; else `LedgerProblem` with `joining the rows did not give each row once`.
- **New contract (locks)**: `fcntl.flock` without waiting, repeated every 0.1 seconds for `LOCK_WAIT_SEC`; then `another command holds <relative path>`.
- **New contract (`cmd_land`)**: before the check of `--verified`, a left-over set-aside refuses with `ledger rows of an earlier landing wait in <folder>; run restore-ledgers --base <base>` (exit `3`). `guard_checkout(checkout, touched, base_sha, candidate_sha) -> list[str]` returns the ledgers to set aside, or an empty list. For a collision without a ledger it refuses with the existing text. For one with a ledger that `plan` refuses it adds `; the ledger rows cannot be set aside: <reason>. To keep them out of this epic's commit, copy the file outside the repository, restore it, land, and add the rows again`. The rows are put back after a failed merge, after a failed check of the merged tree (exit `4` stays) and after a good landing. A failure to put them back adds the warning `ledger rows of other epics are still in <folder> (<reason>); run restore-ledgers`.
- **New contract (`restore-ledgers [--base develop]`)**: finds the checkout of the base, puts every left-over set-aside back and prints the files as `restored`; `<base> is not checked out` and each `LedgerProblem` exit `3`. It has the option `--format` like the other commands, and no fetch.
- **New contract (`cmd_rebase` with `--strategy merge`)**: `git merge --no-ff -m "[<SCOPE>] Merge <base> into <branch>" <base>`; the scope is the branch without `epic/`, in capitals, with `_` for every character outside `A-Z0-9_-`.
- **New contract (`cleanup_landed_worker_branches`)**: removes a slot only while it holds `_worker_records.checkout_guard(wt, real_home=None)` and after `_worktree_usage.in_use(wt)` said `None`. Otherwise it adds `<branch>: <reason>` to the new list `preserved_in_use` of the result and leaves the branch.
- **New contract (`RVI-ST-07`)**: the landing runs in a child process that replaces one function of `_ledger_set_aside` or `integrate_branch` and ends itself with SIGKILL there: behind `set_aside`, behind the merge, and in `put_back` before the manifest is deleted.
- **New contract (hooks in `RVI-ST-06`, `RVI-AR-04` and `RVI-FR-08`)**: the hook is a file in `.git/hooks` of the temporary repository. The one that adds a row and the one that damages the ledger are `post-merge` or `prepare-commit-msg` hooks, which run while `git merge` runs.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_rvi_hp_05_...`) and in its docstring (`[RVI-HP-05] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] A landing with foreign rows succeeds, keeps each row once and commits none of them (V2) — exit 0, 10 passed (RVI-HP-05)
- [x] The subject of a base merge follows the commit format (V2) — exit 0, 10 passed (RVI-HP-06)
- [x] `archive-done` archives one epic, and refuses when it cannot tell which (V2) — exit 0, 10 passed (RVI-EC-07)
- [x] A row that arrives during the landing is kept (V2) — exit 0, 10 passed (RVI-ST-06)
- [x] After a kill at each of three points `restore-ledgers` gives every row back once (V2) — exit 0, 10 passed (RVI-ST-07)
- [x] A used slot survives the landing and goes away with a later cleanup (V2) — exit 0, 10 passed (RVI-ST-08)
- [x] A rejected merge and a failed check leave the ledgers byte for byte (V2) — exit 0, 10 passed (RVI-AR-04, RVI-FR-06)
- [x] Each broken condition stops the landing with its own text and changes nothing (V2) — exit 0, 10 passed (RVI-FR-07)
- [x] Rows that cannot be put back are reported and kept (V2) — exit 0, 10 passed (RVI-FR-08)
- [x] The suites of the landing and of the task status pass (V3, V4) — exit 0, 38 + 53 + 14 + 9 + 6 + 73 + 5 + 18 passed
- [x] The static checks pass on the files of this task (V5) — exit 0, ruff clean, mypy no issues in 5 files
- [x] The ten assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-05.xml` (V6) — exit 0, 10 passed (10 scenarios)

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/reviewer_isolation/task_02_worktree_in_use.md)
- Blocked by: [Task 03](../../epic/reviewer_isolation/task_03_quota_server.md)

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

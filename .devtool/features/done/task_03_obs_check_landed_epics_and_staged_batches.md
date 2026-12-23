---
id: "task_03_obs_check_landed_epics_and_staged_batches"
status: "done"
priority: "high"
assignee: null
epic: "observation_closure_loop"
dueDate: null
created: "2026-12-23T17:40:00+07:00"
modified: "2026-12-23T12:16:54Z"
completedAt: "2026-12-23T12:16:54Z"
labels: ["feature", "observation-log"]
order: "a03"
review_tier: "full"
---

# Task 03: obs-check Reports Missed Closes and Staged Batches

Epic: [observation_closure_loop](../../epic/observation_closure_loop/observation_closure_loop.md)

## Requirement Analysis

Make `d3nexus obs-check` the net for a missed close and for a staged batch that nobody installs (`#2505`, `#2506`):

1. **Landed epics**: for each HLD under `.devtool/epic/` of the checkout the command runs from whose `Status` starts with `done`, print one warning for each `resolved` id that is still in the active directory, and one warning when its table is malformed.
2. **Staged batches**: for each folder `skill-updates/<YYYY-MM-DD>/` beside the log directory, print its age in days and, when the folder is inside a git repository, one warning for each staged skill whose live directory has a commit on a later calendar day (`LCD-3`).
3. **Warnings only**: the lines never change the exit code, and `observation_log_tools.py check --warn-only` (which `scripts/verify.sh` runs) never prints them.

## Files

Allowed files:
- `scripts/observation_log_tools.py`
- `tests/test_ocl_check_reports_integration.py` (new)

Read-only context:
- `.devtool/epic/observation_closure_loop/observation_closure_loop.md`
- `.devtool/epic/observation_closure_loop/bdd_scenarios.md`
- `.devtool/epic/observation_closure_loop/2026-12-23-observation-closure-loop-design.md`
- `tests/test_kfhm_observation_log_tooling_integration.py`
- `tests/test_observation_log_hygiene.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The warnings are printed by the `obs-check` branch of `main`, not by `check_observation_log`, so the repository-local `check` keeps its output and `scripts/verify.sh` is unaffected.
- `obs-check` reads the HLD files of the checkout, not a base branch: it is a reminder, and the command it prints (`obs-close-epic`) does the strict check.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/observation_log_tools.py`: the check branch of the CLI entry point (`L1179-L1198`), plus new `landed_epic_warnings` and new `staged_batch_warnings`. The parser and the two helpers of Task 02 are called and not changed.
- **Downstream Callers**: `tests/test_kfhm_observation_log_tooling_integration.py` (`L255`, `L260` assert the summary line with `in`), `tests/test_observation_log_hygiene.py`, `scripts/verify.sh` (runs `check --warn-only`).
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: OCL-HP-03, OCL-EC-03, OCL-ST-03, OCL-AR-03, OCL-FR-03

```gherkin
Scenario: [OCL-HP-03] [Tier C - Integration] obs-check warns for an open observation that a Done epic lists as resolved
Given a temporary git repository holding ".devtool/epic/demo/demo.md" with "- **Status**: Done" and the table row "2600 | resolved |", and a temporary log in which entry 2600 has "status: open"
When "observation_log_tools.py obs-check" runs from the repository root
Then stdout contains the line "  WARN landed epic demo lists #2600 as resolved but it is open: run d3nexus obs-close-epic demo", stdout contains "ok   checked 1 active observation files", and the command exits 0

Scenario: [OCL-EC-03] [Tier C - Integration] obs-check gives no landed-epic warning for the five cases that are not a missed close
Given a temporary git repository with five epics: "nosection" (Done, no Observations Addressed section), "inflight" (Status "In Progress", row "2600 | resolved |"), "partialonly" (Done, row "2601 | partial | Rest is open."), "archived" (Done, row "2602 | resolved |") and "lowercase" (Status "done", row "2603 | resolved |"), and a temporary log in which 2600, 2601 and 2603 are open and 2602 is in "archive/"
When "observation_log_tools.py obs-check" runs from the repository root
Then stdout contains exactly one line that contains "landed epic", that line names "lowercase" and "#2603", and the command exits 0

Scenario: [OCL-ST-03] [Tier C - Integration] obs-check reports the age of a staged batch and names only the staged skill whose live directory changed on a later day
Given a temporary git repository holding "skills/alpha/SKILL.md" and "skills/beta/SKILL.md" committed with the committer date "2026-11-10T12:00:00", one more commit to "skills/alpha/SKILL.md" with the committer date "2026-11-20T12:00:00", an untracked folder "skill-observations/skill-updates/2026-11-18/" holding the sub-folders "alpha", "beta" and "gamma", and the log directory "skill-observations/observation-log/" with one open entry
When "observation_log_tools.py obs-check --log-dir skill-observations/observation-log" runs from the repository root
Then stdout contains "  WARN staged batch 2026-11-18 is <n> days old" where <n> is the number of days from 2026-11-18 to today, stdout contains "  WARN staged batch 2026-11-18: live skills/alpha changed after staging", stdout contains no line that names "skills/beta" or "skills/gamma", and the command exits 0

Scenario: [OCL-AR-03] [Tier C - Integration] the new warnings belong to obs-check only and never change an exit code
Given a temporary git repository with a Done epic that lists the open entry 2600 as resolved, a staged batch folder "skill-observations/skill-updates/2026-11-18/alpha/", and a second entry whose frontmatter has an invalid status
When "observation_log_tools.py check --warn-only --log-dir <log>" runs and "observation_log_tools.py obs-check --log-dir <log>" runs
Then the first command prints no line that contains "landed epic" or "staged batch" and exits 0, and the second command prints one "landed epic" line and one "staged batch 2026-11-18 is" line and exits 1 because of the invalid status only

Scenario: [OCL-FR-03] [Tier C - Integration] obs-check survives a malformed table, a log outside git and folders that are not batches
Given a temporary git repository with a Done epic "broken" whose table has the row "2600 | fixed |", a staged folder "skill-observations/skill-updates/" holding "PENDING.md", a sub-folder "notes" and a sub-folder "2026-11-18" with the skill folder "alpha" whose live "skills/alpha" was last committed with the committer date "2026-11-18T23:00:00", and a second log directory under a temporary folder that is not inside a git repository with a sibling "skill-updates/2026-11-18/alpha/"
When "obs-check" runs on each log
Then the first run prints "  WARN landed epic broken: malformed Observations Addressed table", prints the age line of "2026-11-18" and no line that contains "changed after staging", "notes" or "PENDING", and exits 0, and the second run prints the age line only and exits 0
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_check_reports_integration.py::test_ocl_hp_03_obs_check_warns_for_open_id_of_done_epic` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_check_reports_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_observation_log_hygiene.py tests/test_kfhm_observation_log_tooling_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/observation_log_tools.py tests/test_ocl_check_reports_integration.py && ruff format --check scripts/observation_log_tools.py tests/test_ocl_check_reports_integration.py && mypy scripts/observation_log_tools.py tests/test_ocl_check_reports_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/ocl-task-03.xml tests/test_ocl_check_reports_integration.py` | exit 0; results build/test-results/ocl-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`scripts/observation_log_tools.py`, `landed_epic_warnings(repo_root: Path | None, log_dir: Path) -> list[str]`)**:
  - Returns an empty list when `repo_root` is `None` or `repo_root / ".devtool" / "epic"` is not a directory.
  - For each sub-directory `<d>` of `.devtool/epic/`, in sorted order, read `<d>/<d>.md`, else `<d>/<d>.en.md`; skip the directory when neither exists.
  - Skip the HLD unless `hld_status(text).lower()` starts with `done`. Skip it when `parse_observations_addressed(text).declared` is false.
  - When the parser returns errors, add `  WARN landed epic <d>: malformed Observations Addressed table`.
  - Otherwise, for each `resolved` id in ascending order whose `observation_state(log_dir, id)` is `active`, add `  WARN landed epic <d> lists #<id:04d> as resolved but it is open: run d3nexus obs-close-epic <d>`. A `partial` id and an archived id add nothing.
- **New contract (`scripts/observation_log_tools.py`, `staged_batch_warnings(log_dir: Path, *, today: date) -> list[str]`)**:
  - The staging folder is `log_dir.parent / "skill-updates"`. Returns an empty list when it is not a directory.
  - A batch is a sub-directory whose name matches `^\d{4}-\d{2}-\d{2}$` and is a valid calendar date; other entries (`PENDING.md`, a folder `notes`) are ignored. Batches are handled in sorted order.
  - For each batch add `  WARN staged batch <date> is <n> days old`, with `<n>` equal to `(today - date).days`.
  - The repository is `git -C <log_dir.parent> rev-parse --show-toplevel`; when that command fails, no staleness line is added.
  - For each sub-directory `<name>` of the batch, in sorted order, for which `<repository>/skills/<name>` is a directory: collect the output lines of `git -C <repository> log --format=%cs -- skills/<name>`; when the greatest value is greater than `<date>` (string comparison of `YYYY-MM-DD`), add `  WARN staged batch <date>: live skills/<name> changed after staging`.
- **Source (`scripts/observation_log_tools.py:1179-1198`)**: in the `check` / `obs-check` branch, when `pinned` is true and the log directory was resolved, print every line of `landed_epic_warnings(<root>, log_dir)` and then of `staged_batch_warnings(log_dir, today=date.today())` before the call of `check_observation_log`. `<root>` is `git rev-parse --show-toplevel` of the working directory, or `None` when that fails. The return value of the branch stays the return value of `check_observation_log`.
- **Source (`scripts/observation_log_tools.py:999`)**: the summary line `  ok   checked <n> active observation files` keeps its text.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_ocl_hp_0N_...`) and in its docstring (`[OCL-HP-0N]`). Every test builds its git repository and its observation log under `tmp_path` and either passes `--log-dir` or sets `D3NEXUS_OBS_DIR` to a folder under `tmp_path`; no test reads `skill-observations/` of the kit checkout. Every subprocess environment removes `D3NEXUS_OBS_LOG`, which the resolver reads before `D3NEXUS_OBS_DIR` (`scripts/observation_log_tools.py:120-122`). Commands run as subprocesses of `sys.executable`. Commits that need a date set both `GIT_AUTHOR_DATE` and `GIT_COMMITTER_DATE`.

## Definition of Done

- [x] `obs-check` prints one line for each open `resolved` id of a `Done` epic and none for the five cases of `OCL-EC-03` (V2) — V2 exit 0, 8 passed
- [x] `obs-check` prints the age of each staged batch and names only a staged skill whose live directory changed on a later day (V2) — V2 exit 0, 8 passed
- [x] The new lines are absent from `check --warn-only` and never change an exit code (V2, V3) — V2 exit 0, 8 passed; V3 exit 0
- [x] `ruff check`, `ruff format --check` and `mypy` pass on all Allowed files (V4) — V4 exit 0
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/ocl-task-03.xml` (V5) — V5 exit 0, 8 passed, report written

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/observation_closure_loop/task_02_observations_addressed_table_and_obs_close_epic.md)

## References & Rollback

- Reference HLD: [observation_closure_loop.md](../../epic/observation_closure_loop/observation_closure_loop.md)
- Reference BDD: [bdd_scenarios.md](../../epic/observation_closure_loop/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; no data migration is needed.

---
id: "task_01_obs_close_status_and_parked_condition"
status: "done"
priority: "high"
assignee: null
epic: "observation_closure_loop"
dueDate: null
created: "2026-12-23T17:40:00+07:00"
modified: "2026-12-23T11:34:49Z"
completedAt: "2026-12-23T11:34:49Z"
labels: ["feature", "observation-log"]
order: "a01"
review_tier: "standard"
---

# Task 01: obs-close Takes a Status and Keeps the Parked Condition

Epic: [observation_closure_loop](../../epic/observation_closure_loop/observation_closure_loop.md)

## Requirement Analysis

Make `d3nexus obs-close` the one command that writes any resolved status (`#2509`):

1. **`--status`**: `observation_log_tools.py close` accepts `--status actioned|declined|superseded`, default `actioned`. The argument parser rejects any other value with exit `2`.
2. **Parked condition kept**: when the closed entry has `status: parked`, the command prints `note: #<id:04d> was parked until: <condition>` and stores the resolution as `<resolution> (was parked until: <condition>)`. The key `parked_until` is still emptied, because the schema requires an empty value for a resolved status.
3. **Nothing else changes**: the batch is validated before any file is changed, the file is rewritten and moved to `archive/` in one call, and only the lines of the keys `status`, `parked_until`, `resolved` and `resolution` are rewritten.

## Files

Allowed files:
- `scripts/observation_log_tools.py`
- `tests/test_observation_log_hygiene.py` (amend) — `test_obs_close_updates_frontmatter_clears_parked_moves_and_bumps_id_floor` asserts that the parked condition text is absent from the archived file; with this task the text is part of `resolution`. One type annotation is added so that `mypy` passes on the file
- `tests/test_ocl_close_status_and_parked_integration.py` (new)

Read-only context:
- `.devtool/epic/observation_closure_loop/observation_closure_loop.md`
- `.devtool/epic/observation_closure_loop/bdd_scenarios.md`
- `.devtool/epic/observation_closure_loop/2026-12-23-observation-closure-loop-design.md`
- `scripts/resume_context.py`
- `tests/test_kfhm_observation_log_tooling_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The new parameter is keyword-only with the default `actioned`, so `resume_context.py --close-obs` and every existing test keep their behaviour.
- The note is printed inside `close_observations`, so both callers (the CLI and `resume_context.py --close-obs`) show it.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/observation_log_tools.py`: `update_frontmatter_for_close` (`L590-L635`), `close_observations` (`L734-L824`), the close sub-parser (`L1031-L1056`), the close branch of the CLI entry point (`L1133-L1150`), plus new `RESOLVED_STATUSES`.
  - `tests/test_observation_log_hygiene.py`: `test_obs_close_updates_frontmatter_clears_parked_moves_and_bumps_id_floor` (`L351-L405`), `test_obs_check_is_strict_and_reads_the_pinned_log` (`L815-L831`).
- **Downstream Callers**: `scripts/resume_context.py` (`--close-obs`, `L5119-L5145`), `tests/test_observation_log_hygiene.py`, `tests/test_kfhm_observation_log_tooling_integration.py`, `tests/test_asdl_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: OCL-HP-01, OCL-EC-01, OCL-ST-01, OCL-AR-01, OCL-FR-01

```gherkin
Scenario: [OCL-HP-01] [Tier C - Integration] obs-close --status declined archives an open entry with the declined status and prints only temporary paths
Given a temporary observation log holding "2600-open-entry.md" with "status: open" and "D3NEXUS_OBS_DIR" set to the parent of that log
When "observation_log_tools.py close 2600 --status declined --resolution 'Not a kit defect'" runs
Then the command exits 0, "2600-open-entry.md" is absent from the log directory, "archive/2600-open-entry.md" contains "status: declined", "resolved: <today>" and 'resolution: "Not a kit defect"', and every path printed on stdout starts with the temporary directory

Scenario: [OCL-EC-01] [Tier C - Integration] obs-close keeps actioned as the default, accepts superseded and rejects a status that is not a resolved one
Given a temporary log holding the open entries 2600, 2601 and 2602
When "close 2600 --resolution 'Fixed in abc1234'" runs, then "close 2601 --status superseded --resolution 'by #2600'" runs, then "close 2602 --status open --resolution 'x'" runs
Then "archive/2600-*.md" contains "status: actioned", "archive/2601-*.md" contains "status: superseded" and 'resolution: "by #2600"', the third command exits 2 with "invalid choice" on stderr, and entry 2602 is still in the log directory with "status: open"

Scenario: [OCL-ST-01] [Tier C - Integration] closing a parked entry prints its condition, keeps it in the resolution and leaves a log that passes the strict check
Given a temporary log holding "2080-parked-entry.md" with "status: parked" and 'parked_until: "Wait for upstream merge"'
When "close 2080 --resolution 'Delivered in abc1234'" runs and then "obs-check --log-dir <log>" runs
Then the first command prints "note: #2080 was parked until: Wait for upstream merge", "archive/2080-parked-entry.md" contains "status: actioned", the line "parked_until:" with no value, and 'resolution: "Delivered in abc1234 (was parked until: Wait for upstream merge)"', and the second command exits 0

Scenario: [OCL-AR-01] [Tier C - Integration] a close rewrites four frontmatter keys and nothing else, for each resolved status
Given a temporary log holding an open entry whose frontmatter has the keys "id", "title", "status", "type", "skill", "siblings_checked", "date", "parked_until", "resolved", "resolution" and "reference", and whose body is "**Issue:** Keep body verbatim."
When "close <id> --status <status> --resolution 'Done'" runs once for each of "actioned", "declined" and "superseded" on a fresh copy of the entry
Then in each archived file the lines of the keys "id", "title", "type", "skill", "siblings_checked", "date" and "reference" are identical to the original lines, the body is identical to the original body, and only the lines of "status", "parked_until", "resolved" and "resolution" differ

Scenario: [OCL-FR-01] [Tier C - Integration] a batch with one unknown id changes no file, whatever status was asked
Given a temporary log holding the open entries 2600 and 2601 and no entry 2999
When "close 2600,2999,2601 --status declined --resolution 'x'" runs
Then the command exits 2, stderr contains "#2999 not found", entries 2600 and 2601 are still in the log directory and byte-for-byte unchanged, and "archive/" holds no file whose name starts with "2600" or "2601"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_close_status_and_parked_integration.py::test_ocl_hp_01_close_status_declined_archives_open_entry` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_close_status_and_parked_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_observation_log_hygiene.py tests/test_kfhm_observation_log_tooling_integration.py tests/test_asdl_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/observation_log_tools.py tests/test_observation_log_hygiene.py tests/test_ocl_close_status_and_parked_integration.py && ruff format --check scripts/observation_log_tools.py tests/test_observation_log_hygiene.py tests/test_ocl_close_status_and_parked_integration.py && mypy scripts/observation_log_tools.py tests/test_observation_log_hygiene.py tests/test_ocl_close_status_and_parked_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/ocl-task-01.xml tests/test_ocl_close_status_and_parked_integration.py` | exit 0; results build/test-results/ocl-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/observation_log_tools.py:22-25`)**: add `RESOLVED_STATUSES: tuple[str, ...] = ("actioned", "declined", "superseded")` directly below `ACTIVE_ROOT_STATUSES`.
- **Source (`scripts/observation_log_tools.py:590-635`)**: the signature becomes `update_frontmatter_for_close(text: str, *, resolved_date: str, resolution: str, status: str = "actioned") -> str`. The replacement line of the key `status` becomes `f"status: {status}"`. The other three replacement lines (`"parked_until:"`, `f"resolved: {resolved_date}"`, `f"resolution: {resolution_yaml}"`) and the loop are unchanged.
- **Source (`scripts/observation_log_tools.py:734-824`)**: the signature becomes `close_observations(ids_raw, *, resolution, log_dir, resolved_date=None, source=None, status: str = "actioned") -> list[Path]`.
  - Raise `ValueError(f"Invalid close status {status!r} (expected one of {list(RESOLVED_STATUSES)})")` before the batch is planned.
  - In the write loop, for a file that is not yet archived: parse the frontmatter with `parse_frontmatter_fields(current_text)` (`L273`). When the field `status` has the `scalar_value` `parked` and the field `parked_until` is not empty (`_is_empty_yaml_value`, `L346`), set `condition` to the `scalar_value` of `parked_until`, print `note: #{obs_id:04d} was parked until: {condition}` on stdout, and pass `f"{clean_resolution} (was parked until: {condition})"` as the resolution of that file only.
  - The pre-validation block (`L759-L795`) is unchanged; an unknown id still raises `FileNotFoundError("Observation #2999 not found in ...")` before any file is changed.
- **Source (`scripts/observation_log_tools.py:1031-1056`)**: add `close_p.add_argument("--status", choices=RESOLVED_STATUSES, default="actioned", help=...)`. The `close` branch of `main` passes `status=args.status`. An invalid value ends in the standard `argparse` error (exit `2`, `invalid choice` on stderr).
- **Source (`tests/test_observation_log_hygiene.py:351-405`)**: replace the assertion `"Wait for upstream merge" not in arch_2080` with an assertion that the `resolution` line of the archived file ends with `(was parked until: Wait for upstream merge)"`. The assertion `"parked_until:\n" in arch_2080` stays.
- **Source (`tests/test_observation_log_hygiene.py:818`)**: `mypy` reports three errors in this file before the task (`L820`, `L824`, `L829`: `dict[str, str]` passed where `dict[str, str | None]` is expected). Annotate the variable at `L818` as `pinned: dict[str, str | None]`, so the type-check row passes. No other line of that test changes.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_ocl_hp_0N_...`) and in its docstring (`[OCL-HP-0N]`). Every test builds its git repository and its observation log under `tmp_path` and either passes `--log-dir` or sets `D3NEXUS_OBS_DIR` to a folder under `tmp_path`; no test reads `skill-observations/` of the kit checkout. Every subprocess environment removes `D3NEXUS_OBS_LOG`, which the resolver reads before `D3NEXUS_OBS_DIR` (`scripts/observation_log_tools.py:120-122`). Commands run as subprocesses of `sys.executable`.

## Definition of Done

- [x] `obs-close --status` writes `actioned`, `declined` or `superseded`, defaults to `actioned` and rejects any other value with exit `2` (V2, V3) — V2 exit 0, 7 passed; V3 exit 0, 60 passed
- [x] Closing a parked entry prints the note line, keeps the condition in `resolution` and leaves a log that passes `obs-check` (V2, V3) — V2 exit 0, 7 passed; V3 exit 0, 60 passed
- [x] A close rewrites four frontmatter lines and nothing else, and a batch with an unknown id changes no file (V2) — V2 exit 0, 7 passed
- [x] `ruff check`, `ruff format --check` and `mypy` pass on all Allowed files (V4) — V4 exit 0, mypy: no issues in 3 source files
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/ocl-task-01.xml` (V5) — V5 exit 0, 7 passed, report written

## Dependencies & Blockers

- Blocked by: none

## References & Rollback

- Reference HLD: [observation_closure_loop.md](../../epic/observation_closure_loop/observation_closure_loop.md)
- Reference BDD: [bdd_scenarios.md](../../epic/observation_closure_loop/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; no data migration is needed.

---
id: "task_02_observations_addressed_table_and_obs_close_epic"
status: "done"
priority: "high"
assignee: null
epic: "observation_closure_loop"
dueDate: null
created: "2026-12-23T17:40:00+07:00"
modified: "2026-12-23T11:51:55Z"
completedAt: "2026-12-23T11:51:55Z"
labels: ["feature", "observation-log", "architecture"]
order: "a02"
review_tier: "full"
---

# Task 02: The Observations Addressed Table and obs-close-epic

Epic: [observation_closure_loop](../../epic/observation_closure_loop/observation_closure_loop.md)

## Requirement Analysis

Give an epic a table that tools read, and a command that closes what the table lists after the epic has landed (`#2505`):

1. **One parser**: `parse_observations_addressed(text)` reads the section `## Observations Addressed` of an HLD. The body is the single line `None.` or one table with the header `Observation | Outcome | Still open`.
2. **`obs-close-epic`**: `observation_log_tools.py close-epic <epic_dir> [--base <branch>] [--dry-run] [--log-dir <dir>]` reads the HLD from the base branch with `git show`, refuses an epic that has not landed, closes each `resolved` id and appends a status note to each `partial` id.
3. **No-op for `None.`**: an epic that declares `None.` exits `0` with one line and does not need the observation log (Gate 1 condition 1).
4. **Kit CLI**: `bin/d3nexus` routes `obs-close-epic` to the sub-command `close-epic`.
5. **Shared helpers** for Tasks 03 and 04: `hld_status`, `observation_state` and `pinned_log_dir`.

## Files

Allowed files:
- `scripts/observation_log_tools.py`
- `bin/d3nexus`
- `tests/test_ocl_addressed_table_and_close_epic_integration.py` (new)

Read-only context:
- `.devtool/epic/observation_closure_loop/observation_closure_loop.md`
- `.devtool/epic/observation_closure_loop/bdd_scenarios.md`
- `.devtool/epic/observation_closure_loop/2026-12-23-observation-closure-loop-design.md`
- `tests/test_kfhm_e2e_acceptance_integration.py`
- `tests/test_lfwh_e2e_acceptance.py`
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The landed state is read from the base branch and never from the files of the checkout (`LCD-1`): `integrate_branch.py land` can move the base with `update-ref`, so the checkout may still show the old HLD.
- Every row is validated before a file is changed, as `close_observations` does for its own batch: a missing id, an id shared by two files and a file without frontmatter are all refused before the first write, and the `resolved` ids are closed in one batch call.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/observation_log_tools.py`: the CLI parser (`L1003-L1100`) and the CLI entry point (`L1102-L1200`) gain the sub-command; plus new `ObservationsAddressed`, new `parse_observations_addressed`, new `hld_status`, new `observation_state` and new `pinned_log_dir`. Existing functions are called and not changed.
  - `bin/d3nexus`: `SUBCOMMANDS` (`L32-L36`), `SUBCOMMAND_PREFIX_ARGS` (`L54-L58`).
- **Downstream Callers**: `tests/test_kfhm_e2e_acceptance_integration.py` (alphabetical order of `SUBCOMMANDS`, `L232-L233`), `tests/test_lfwh_e2e_acceptance.py`, `tests/test_vint_prove_reuse_and_faults_integration.py`, `tests/test_observation_log_hygiene.py`, `tests/test_kfhm_observation_log_tooling_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: OCL-HP-02, OCL-EC-02, OCL-ST-02, OCL-AR-02, OCL-FR-02

```gherkin
Scenario: [OCL-HP-02] [Tier C - Integration] obs-close-epic closes the resolved id and notes the partial id of an epic whose HLD is Done on the base branch
Given a temporary git repository whose branch "main" holds ".devtool/epic/demo/demo.md" with "- **Status**: Done" and an Observations Addressed table with the rows "2600 | resolved |" and "2601 | partial | The check runs for Python tasks only.", and a temporary log holding open entries 2600 and 2601
When "observation_log_tools.py close-epic demo --base main" runs
Then the command exits 0, "archive/2600-*.md" contains "status: actioned" and a resolution that starts with "Resolved by epic demo, on main at ", entry 2601 stays in the log directory with "status: open", and its body ends with a paragraph that starts with "**Status note (" and contains "epic demo" and "Partly delivered. Still open: The check runs for Python tasks only."

Scenario: [OCL-EC-02] [Tier C - Integration] obs-close-epic exits 0 with one line for an epic that declares None and does not need the observation log
Given a temporary git repository whose branch "main" holds a Done HLD whose Observations Addressed section body is the single line "None.", and "D3NEXUS_OBS_DIR" set to a folder that does not exist
When "observation_log_tools.py close-epic demo --base main" runs
Then the command exits 0, stdout is exactly the one line "obs-close-epic: epic demo declares no observations; nothing to close", and stderr is empty

Scenario: [OCL-ST-02] [Tier C - Integration] obs-close-epic changes nothing on a dry run, is safe to run twice and leaves a parked partial entry parked
Given a temporary git repository whose branch "main" holds a Done HLD with the rows "2600 | resolved |" and "2601 | partial | Rest is open.", and a temporary log in which 2600 is open and 2601 is parked with 'parked_until: "Upstream ships"'
When "close-epic demo --base main --dry-run" runs, then "close-epic demo --base main" runs twice
Then after the dry run both files are byte-for-byte unchanged and stdout names "2600" and "2601", after the first real run 2600 is in "archive/" and 2601 still has "status: parked" and 'parked_until: "Upstream ships"', the second real run exits 0 and prints "#2600 is already archived", and the body of 2601 contains the text "**Status note (" exactly once

Scenario: [OCL-AR-02] [Tier C - Integration] obs-close-epic decides from the base branch and never from the files of the checkout, and the kit CLI routes the command
Given a temporary git repository in which "main" holds a Done HLD with the row "2600 | resolved |", the checkout is on branch "work" where the committed HLD says "- **Status**: In Progress", and a second repository in which "main" holds "- **Status**: In Progress" while the working file of the checkout was edited to "Done" and not committed
When "close-epic demo --base main" runs in each repository, and the tables "SUBCOMMANDS" and "SUBCOMMAND_PREFIX_ARGS" of "bin/d3nexus" are loaded
Then the first run exits 0 and archives 2600, the second run exits 2 with "Status" on stderr and leaves 2600 open, "SUBCOMMANDS" maps "obs-close-epic" to "scripts/observation_log_tools.py" with its keys in alphabetical order, and "SUBCOMMAND_PREFIX_ARGS" maps "obs-close-epic" to ["close-epic"]

Scenario: [OCL-FR-02] [Tier C - Integration] obs-close-epic refuses each invalid input with exit 2 and changes nothing
Given a temporary git repository, a temporary log holding the open entry 2600, and one variant per case: base "epic/demo"; no HLD on the base; a Done HLD with no Observations Addressed section; a section whose body is the text "See below."; the rows "abc | resolved |", "2600 | resolved |" twice, "2600 | fixed |", "2600 | partial |" and "2600 | resolved | Some text."; and a valid row "2999 | resolved |" for an id that is in neither directory
When "close-epic demo --base <base>" runs for each variant
Then every run exits 2, stderr names the reason (the base, the missing HLD, the missing section, or the row), and entry 2600 is byte-for-byte unchanged after every run
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_addressed_table_and_close_epic_integration.py::test_ocl_hp_02_close_epic_closes_resolved_and_notes_partial` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_addressed_table_and_close_epic_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_observation_log_hygiene.py tests/test_kfhm_observation_log_tooling_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_e2e_acceptance_integration.py tests/test_lfwh_e2e_acceptance.py tests/test_vint_prove_reuse_and_faults_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check bin/d3nexus && ruff check scripts/observation_log_tools.py tests/test_ocl_addressed_table_and_close_epic_integration.py && ruff format --check scripts/observation_log_tools.py tests/test_ocl_addressed_table_and_close_epic_integration.py && mypy scripts/observation_log_tools.py tests/test_ocl_addressed_table_and_close_epic_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/ocl-task-02.xml tests/test_ocl_addressed_table_and_close_epic_integration.py` | exit 0; results build/test-results/ocl-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`scripts/observation_log_tools.py`, parser)**:
  - `@dataclass(frozen=True) class ObservationsAddressed` with the fields `declared: bool`, `resolved: tuple[int, ...]`, `partial: tuple[tuple[int, str], ...]` and `errors: tuple[str, ...]`.
  - `parse_observations_addressed(text: str) -> ObservationsAddressed`. The section starts at a line that is exactly `## Observations Addressed` and ends before the next line that starts with `## `, or at the end of the text. A heading line inside a fenced code block is not a heading. Without the section the result is `declared=False` with three empty tuples.
  - The body, without blank lines, is either the one line `None.` (result: `declared=True`, three empty tuples) or exactly one table: the header row `| Observation | Outcome | Still open |` (cells compared after `strip()`), one separator row, and one or more data rows. Any other body records the error `section body must be 'None.' or one table with the header 'Observation | Outcome | Still open'`.
  - A data row has three cells. The id cell matches `#?\d+`. `Outcome` is `resolved` or `partial`. Errors, with `<n>` the 1-based number of the data row: `row <n>: expected 3 cells`, `row <n>: observation id '<cell>' is not a number`, `row <n>: observation #<id> is listed twice`, `row <n>: unknown outcome '<cell>' (expected resolved or partial)`, `row <n>: partial needs text in 'Still open'`, `row <n>: resolved must leave 'Still open' empty`. When `errors` is not empty, `resolved` and `partial` are empty.
- **New contract (`scripts/observation_log_tools.py`, helpers)**:
  - `hld_status(text: str) -> str`: the value of the first line that matches `^- \*\*Status\*\*:\s*(.*)$` (the pattern of `check_epic_readiness.py:1247`), with `*`, `_` and backticks removed and stripped; empty when the line is absent.
  - `observation_state(log_dir: Path, obs_id: int) -> str`: `"active"` when `log_dir` holds a file `f"{obs_id:04d}-*.md"`, else `"archived"` when `log_dir / "archive"` holds one, else `"missing"`. File names that end in `.vi.md` are skipped, as in `close_observations` (`L762-L767`).
  - `pinned_log_dir() -> Path | None`: the directory that `_resolve_log_dir_with_source(None, allow_pinned_fallback=True)` returns when it is a directory, else `None`.
- **New contract (`scripts/observation_log_tools.py`, CLI `close-epic`, alias `obs-close-epic`)**: arguments `epic_dir`, `--base`, `--dry-run`, `--log-dir`. Every refusal writes one or more lines that start with `obs-close-epic: ` to stderr, changes nothing and returns `2`. The steps, in this order:
  1. The repository root is `git rev-parse --show-toplevel` of the working directory. `--base` defaults to `git symbolic-ref --short HEAD`; a detached `HEAD` without `--base` is refused.
  2. A base that starts with `epic/` is refused: `base '<base>' is an epic branch; pass the branch the epic landed on`.
  3. The HLD text is `git show <base>:.devtool/epic/<epic_dir>/<epic_dir>.md`, then the same path with `.en.md`. When neither exists: `no HLD for epic <epic_dir> on <base>`.
  4. When `hld_status(text).lower()` does not start with `done`: `Status of epic <epic_dir> on <base> is '<status>'; the epic has not landed on <base>`.
  5. When the parser returns `declared=False`: `the HLD of epic <epic_dir> on <base> has no '## Observations Addressed' section`. When it returns errors: one line for each error.
  6. When the section is `None.`: print exactly `obs-close-epic: epic <epic_dir> declares no observations; nothing to close` on stdout and return `0`. The observation log is not resolved in this case.
  7. Resolve the log as the `close` branch does (`_resolve_log_dir_with_source(args.log_dir, allow_pinned_fallback=True)`, then `validate_resolved_log_dir`); a failure is refused with the message of the exception.
  8. Every row is validated before any file is changed, for `resolved` and `partial` ids alike. An id whose `observation_state` is `missing` is refused: `#<id:04d> is in neither observation-log/ nor archive/`. An id that more than one active file carries is refused with the message of `close_observations` (`observation id <id:04d> is shared by <names>; renumber all but one before closing`, `L768-L773`). An active file without a YAML frontmatter block (`FRONTMATTER_BLOCK_RE`) is refused: `<name>: missing YAML frontmatter`. The step keeps the one validated path of each active id for steps 10 and 11.
  9. With `--dry-run`: print `would close #<id:04d>` for each active `resolved` id and `would note #<id:04d>` for each active `partial` id, change nothing, return `0`.
  10. The `resolved` ids: for each `archived` id print `#<id:04d> is already archived`. All `active` ids are closed by one call of `close_observations` with the whole list, `status="actioned"` and the resolution `Resolved by epic <epic_dir>, on <base> at <short sha>` (`git rev-parse --short <base>`), so the batch validation of that function covers them together; then print `closed #<id:04d> -> <archived path>` for each.
  11. Each `partial` id: when `archived`, print `#<id:04d> is already archived`. When the body already has a line that starts with `**Status note (` and contains `epic <epic_dir>,`, print `#<id:04d> already has a status note of epic <epic_dir>`. Otherwise write, with `_atomic_write_text`, the file text with trailing newlines removed, then a blank line, then the paragraph `**Status note (<YYYY-MM-DD of today>, epic <epic_dir>, <short sha>):** Partly delivered. Still open: <text>` and one newline; print `noted #<id:04d>: partly delivered`. The frontmatter is not touched.
  12. Return `0`.
- **Source (`bin/d3nexus:32-36`, `:54-58`)**: add `"obs-close-epic": "scripts/observation_log_tools.py"` between `"obs-close"` and `"obs-new"` in `SUBCOMMANDS`, and `"obs-close-epic": ["close-epic"]` at the same place in `SUBCOMMAND_PREFIX_ARGS`.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_ocl_hp_0N_...`) and in its docstring (`[OCL-HP-0N]`). Every test builds its git repository and its observation log under `tmp_path` and either passes `--log-dir` or sets `D3NEXUS_OBS_DIR` to a folder under `tmp_path`; no test reads `skill-observations/` of the kit checkout. Every subprocess environment removes `D3NEXUS_OBS_LOG`, which the resolver reads before `D3NEXUS_OBS_DIR` (`scripts/observation_log_tools.py:120-122`). Commands run as subprocesses of `sys.executable`. Each temporary repository sets `user.name` and `user.email` with `git config` in that repository.

## Definition of Done

- [x] `parse_observations_addressed` returns the declared ids for a valid table and for `None.`, and one error for each malformed form (V2) — exit 0, 44 passed (V2)
- [x] `obs-close-epic` closes `resolved` ids and notes `partial` ids of an epic that is `Done` on the base branch, is safe to run twice, and changes nothing with `--dry-run` (V2) — exit 0, 44 passed (V2)
- [x] `obs-close-epic` exits `0` with one line for `None.` without the observation log, and exits `2` with nothing changed for every refusal case (V2) — exit 0, 44 passed (V2)
- [x] `bin/d3nexus` routes `obs-close-epic` and keeps its command table in alphabetical order (V2, V4) — exit 0, 44 passed (V2); exit 0, 54 passed (V4)
- [x] The existing observation-log suites pass (V3) — exit 0, 55 passed (V3)
- [x] `ruff check`, `ruff format --check` and `mypy` pass on the Allowed Python files, and `ruff check` passes on `bin/d3nexus` (V5) — exit 0 (V5)
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/ocl-task-02.xml` (V6) — exit 0, 44 passed, fresh build/test-results/ocl-task-02.xml (V6)

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/observation_closure_loop/task_01_obs_close_status_and_parked_condition.md)

## References & Rollback

- Reference HLD: [observation_closure_loop.md](../../epic/observation_closure_loop/observation_closure_loop.md)
- Reference BDD: [bdd_scenarios.md](../../epic/observation_closure_loop/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; no data migration is needed.

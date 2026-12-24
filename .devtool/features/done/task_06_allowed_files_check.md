---
id: "task_06_allowed_files_check"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_truthfulness"
dueDate: null
created: "2026-12-24T09:00:00Z"
modified: "2026-12-24T15:02:01Z"
completedAt: "2026-12-24T15:02:01Z"
labels: ["feature", "architecture"]
order: "a06"
review_tier: "full"
---

# Task 06: Changed Files Against Allowed Files

Epic: [dispatch_truthfulness](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)

## Requirement Analysis

agy write mode keeps its permission flag (decision of 2026-12-23), so the kit has to look at what a worker changed (Unit 8 of the spec):

1. **Before and after**: a write dispatch takes a tree snapshot before and after the run. The paths that differ are compared with the allowed list. Committed, uncommitted and new files count; changes from before the run do not.
2. **The list** comes from the task file that `--epic` and `--task` name, or from repeated `--allowed <glob>` options.
3. **Outside the list**: `status: "scope_violation"`, exit code `1`, and the report names the paths. Nothing is reverted.
4. **Honest about gaps**: without a list, or when a snapshot fails, the result says `scope: "not_checked"` and why.
5. **Every launch path** is covered: the leased pool, the direct launch and the runner's own launch.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/dispatch_scope.py` (new)
- `scripts/agy_dispatch.py`
- `scripts/dev_config.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_dtf_scope_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_truthfulness/dispatch_truthfulness.md`
- `.devtool/epic/dispatch_truthfulness/bdd_scenarios.md`
- `.devtool/epic/dispatch_truthfulness/2026-12-24-dispatch-truthfulness-design.md`
- `scripts/_slot_snapshot.py` (new)
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Comparing two trees finds a change however it was made: a worker that commits first is not missed, and a change from before the run is not blamed on it.
- The parser and the path rules are those of the `SCOPE` row (`task_contract.parse_allowed_files`, `path_matches`, `run_task_checks.protected_patterns`), so the two checks cannot disagree about a pattern.
- The check is a wrapper under `_ledgered`, so the ledger and the caller see one final status.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `2bdb4ccb`; an earlier task may have moved them, the symbol names stay):
  - `scripts/agy_dispatch.py`: `DispatchResult` (`L207-L218`), `_ledgered` (`L2420-L2430`), the decorator of `run_on_pool` (`L2433-L2434`).
  - `scripts/dev_config.py`: `cmd_dispatch` (`L2314-L2385`), `_run_dispatch` (`L2422-L2477`), `_wave_child_argv` (`L2562-L2614`), `cmd_dispatch_wave` (`L2766-L2826`), the two parsers (`L3096-L3213`), the routing (`L3422-L3457`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: `ModelDispatcher.dispatch` as `task_04` leaves it.
- **Downstream Callers**: `run_on_pool` is called by `scripts/dev_config.py` and the lifecycle runner. Suites: `tests/test_fpg_agy_dispatch.py`, `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`, `tests/test_pwd_dispatch_wave.py`, `tests/test_lte_headless_flags.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_awso_subprocess_env_isolation.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_fpg_set_provider_model_profile.py`, `tests/test_lte_token_report.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_trc_runner_and_acceptance.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: DTF-HP-06, DTF-EC-06, DTF-ST-06, DTF-AR-06, DTF-FR-06

```gherkin
Scenario: [DTF-HP-06] [Tier C - Integration] changes inside the task's Allowed files pass, however they were made
Given a task file with the allowed files "src/a.py" and "tests/**" and the evidence file "build-report.json", and a stub "claude" that commits a change of "src/a.py", stages "tests/test_a.py", leaves "build-report.json" untracked, edits ".devtool/state.md" and ".vscode/settings.json", and prints "Done."
When "dev_config.py dispatch --mode write --epic demo-epic --task task_01" runs in the checkout, whose epic folder is ".devtool/epic/demo_epic" with the one task file "task_01_a.md"
Then the command exits 0 with "status" equal to "ok" and "scope" equal to "ok"

Scenario: [DTF-EC-06] [Tier C - Integration] earlier changes do not count, and deletions and protected files do
Given a checkout that already holds an uncommitted change of "docs/x.md", the allowed file "src/a.py", and the protected path ".devtool/epic/demo_epic/bdd_scenarios.md"
When three dispatches run with stubs that print "Done.": one writes "src/a.py" and an ignored file, one deletes "docs/y.md", and one edits the protected file
Then the first has "scope" equal to "ok"; the second has "status" equal to "scope_violation", exit code 1 and a report with the line "outside Allowed files: docs/y.md"; the third has "status" equal to "scope_violation" and a report that names the protected file; and "docs/x.md" is in no report

Scenario: [DTF-ST-06] [Tier C - Integration] a committed change outside the list is reported and nothing is undone
Given the allowed file "src/a.py" and a stub "claude" that commits "src/b.py" and prints "Done.", and in a second case one that commits "src/b.py" and prints nothing
When "dev_config.py dispatch" runs in write mode with an owner that names the epic in each case
Then the first exits 1 with "status" equal to "scope_violation" and "scope" equal to "violation"; the second exits 1 with "status" equal to "no_output", "scope" equal to "violation" and a report that contains "outside Allowed files: src/b.py"; the commit of the stub is still HEAD in both; and the ledger records the two statuses

Scenario: [DTF-AR-06] [Tier C - Integration] every launch path checks the list, and a caller can pass it
Given the allowed file "src/a.py" for the task, a stub "claude" that writes "src/b.py" and prints "Done.", and a wave file with one job
When "ModelDispatcher.dispatch" runs in write mode for the task, "dev_config.py dispatch" runs without a task and with "--allowed 'src/*.py' --allowed docs/x.md", "dev_config.py dispatch-wave" runs with "--allowed src/a.py", and "dev_config.py dispatch" runs in read-only mode
Then the first returns exit code 1 and a stderr that starts with "scope_violation: " and names "src/b.py"; the second has "scope" equal to "ok"; the result of the job in the third has "status" equal to "scope_violation"; and the fourth has "scope" equal to null

Scenario: [DTF-FR-06] [Tier C - Integration] a check that did not run is never claimed
Given three write dispatches with a stub that prints "Done.": one without a task and without "--allowed", one whose task has no file, and one with "--allowed src/a.py" in a folder that is not a git repository
When "dev_config.py dispatch" runs for each
Then each exits 0 with "status" equal to "ok" and "scope" equal to "not_checked", and "scope_note" is "no task file and no --allowed", "no task file for task_09" and a text that starts with "git " in this order
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_scope_integration.py::test_dtf_st_06_committed_change_outside_the_list_is_reported` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_scope_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_agy_dispatch.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_pwd_dispatch_wave.py tests/test_lte_headless_flags.py tests/test_v142_task_contract_and_dispatch.py tests/test_urc_dev_config_cli.py tests/test_awso_subprocess_env_isolation.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_fpg_set_provider_model_profile.py tests/test_lte_token_report.py tests/test_phase2b_cli_and_stage4.py tests/test_phase3_watchdog_se12_and_c7.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_fpg_runner_personas.py tests/test_trc_runner_and_acceptance.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/dispatch_scope.py scripts/agy_dispatch.py scripts/dev_config.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_dtf_scope_integration.py && ruff format --check skills/dev-implementation/resources/scripts/dispatch_scope.py scripts/dev_config.py tests/test_dtf_scope_integration.py && mypy skills/dev-implementation/resources/scripts/dispatch_scope.py scripts/agy_dispatch.py scripts/dev_config.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_dtf_scope_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtf-task-06.xml tests/test_dtf_scope_integration.py` | exit 0; results build/test-results/dtf-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`dispatch_scope.py`)**: imports `task_contract`, `run_task_checks` and `_slot_snapshot` by name; its own folder and `scripts/` are put on `sys.path` when missing.
  - `find_task_file(root: Path, epic: str, task: str) -> Path | None`: looks in `.devtool/epic/<epic>/` and, with `-` replaced by `_`, in `.devtool/epic/<epic_dir>/`, for `<task>.md`, else for exactly one `<task>_*.md`. A name that ends with `.vi.md` never counts.
  - `ScopePlan`: a frozen dataclass with `root`, `allowed`, `explicit`, `programs`, `before` and `ignore`.
  - `plan_scope(cwd: Path, *, epic: str, task: str, allowed: Sequence[str], ignore: Sequence[str]) -> tuple[ScopePlan | None, str | None]`: returns the plan, or `None` and the note. The notes are `no task file and no --allowed` (no task name and no option), `no task file for <task>`, `no Allowed files in <file name>`, and for a failed git command or snapshot `git <reason>` in one line. The root is `git rev-parse --show-toplevel` of `cwd`. With `allowed` given, the task file's list is not used. The list of a task file is its `Allowed files` plus its `Evidence files`. The protected patterns come from `run_task_checks.protected_patterns(task_contract.epic_layout(...), root)` whenever the folder of the epic exists.
  - `check_scope(plan: ScopePlan) -> list[str]`: the sorted paths of `git diff-tree -r --name-only -z --no-renames <before> <after>` that are outside. A protected path is outside unless the list names it exactly. Another path is skipped when it is in `ignore` or under `.devtool/`, and is outside when no pattern of the list matches it.
- **Source (`agy_dispatch.py:207-218`)**: `DispatchResult` gains, at its end, `scope: str | None = None` and `scope_note: str | None = None`. `_run_dispatch` prints the result with `asdict`, so both reach the JSON.
- **New contract (`agy_dispatch._scope_checked`)**: a decorator between `_ledgered` and `run_on_pool`; `run_on_pool` gains the keyword `allowed: Sequence[str] = ()`. For `mode != "write"` it calls through and both fields stay `None`. Else it plans with the owner's `epic` and `task` (both empty when `owner` is a text) and the ignore list `.vscode/settings.json` and the repository path of the log, runs the dispatch, and checks. A violation sets `scope="violation"`; when the status was `ok` it becomes `scope_violation` with exit code `1` and reason `outside_allowed_files`; the report starts with `scope_violation: <n> paths outside Allowed files` and one line `outside Allowed files: <path>` for each path, followed by the earlier lines. With another status the status, the exit code and the reason stay, and only the path lines are added. No violation gives `scope="ok"`, and no plan or a failed check gives `scope="not_checked"` with the note. No exception of the check leaves the decorator.
- **New contract (`scripts/dev_config.py`)**: `--allowed` (`action="append"`, metavar `GLOB`) on `dispatch` and `dispatch-wave`, passed through `cmd_dispatch`, `_run_dispatch`, `cmd_dispatch_wave` and `_wave_child_argv` like `--require-json`. `_run_dispatch` returns `1` for `scope_violation`.
- **New contract (`ModelDispatcher.dispatch`)**: for a write call without a pool result, the same plan and check run around `_dispatch_direct`, with the epic and task of the context's owner. A violation of a successful call returns `(1, stdout, "scope_violation: ...")` with the lines of the report. A blank answer keeps its `no_output` text, and the path lines are added after it. `not_checked` is printed as one line on stderr of the runner: `[lifecycle-runner] scope not checked: <note>`. A result of the pool was checked by `run_on_pool`.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_dtf_hp_0N_...`) and in its docstring (`[DTF-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). The task files of the suite are small fixtures with an `Allowed files:` list; the overview file of `demo_epic` carries the line `Protected paths: .devtool/epic/demo_epic/bdd_scenarios.md`.

## Definition of Done

- [x] Committed, staged, unstaged, deleted and new files outside the list give `scope_violation` and exit code `1`, and nothing is reverted (V2) — exit 0, 5 passed (DTF-ST-06: five paths, HEAD unchanged; DTF-EC-06)
- [x] Changes from before the run, ignored files, `.devtool/` files and evidence files are not reported; a protected path is (V2) — exit 0, 5 passed (DTF-HP-06, DTF-EC-06)
- [x] All three launch paths check, and `--allowed` replaces the task file's list (V2) — exit 0, 5 passed (DTF-AR-06)
- [x] `no_output` stays the status when both apply, and the report names the paths (V2) — exit 0, 5 passed (DTF-ST-06)
- [x] Without a list or a repository the result says `not_checked` with the reason (V2) — exit 0, 5 passed (DTF-FR-06)
- [x] The dispatch ledger records the final status (V2) — exit 0, 5 passed (DTF-ST-06: scope_violation, no_output)
- [x] The suites of the callers pass (V3, V4, V5) — exit 0 each in verify; per-file runs 283 + 100 + 39 passed
- [x] The static checks pass on the files of this task (V6) — ruff check, ruff format --check, mypy: exit 0
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/dtf-task-06.xml` (V7) — exit 0, 5 passed, 0 failed, report fresh

## Dependencies & Blockers

- Blocked by: [Task 04](../../epic/dispatch_truthfulness/task_04_worker_records_and_orphans.md)
- Blocked by: [Task 05](../../epic/dispatch_truthfulness/task_05_save_work_before_reset.md)

## References & Rollback

- Reference HLD: [dispatch_truthfulness.md](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/dispatch_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

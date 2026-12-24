---
id: "task_01_answers_and_empty_replies"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_truthfulness"
dueDate: null
created: "2026-12-24T09:00:00Z"
modified: "2026-12-24T13:07:43Z"
completedAt: "2026-12-24T13:07:43Z"
labels: ["feature", "architecture"]
order: "a01"
review_tier: "full"
---

# Task 01: Empty and Missing Answers

Epic: [dispatch_truthfulness](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)

## Requirement Analysis

A dispatch that exits 0 is reported as `ok` without a look at its output (Unit 1 of the spec). This task makes the answer count:

1. **A blank answer is a failure**: status `no_output`, exit code `1`, for every CLI. The reason is `permission_denied` when either stream holds agy's refusal line, else `empty_reply`. The report quotes the stderr tail.
2. **`--require-json`**: an answer without a JSON object is `no_summary`, exit code `1`. The caller asks for it; nothing asks by default.
3. **One recogniser and one wording**: the refusal text and the read-only rule for agy live in one module that the dispatcher, the lifecycle runner and, from `task_02` on, the external review use.
4. **The runner's own launch path** (`claude`, `codex`, `kiro` started by the lifecycle runner) follows the same rule (`[SE-01]`).
5. **Test isolation**: the shared fixture gives each test its own lock folder and worker folder, so no test touches `~/.d3nexus/` of the host (`[SE-03]`).

This task carries `LCD-1`: that no CLI ends a successful run with a blank stdout is measured on one host only.

## Files

Allowed files:
- `scripts/_dispatch_answer.py` (new)
- `scripts/agy_dispatch.py`
- `scripts/dev_config.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/conftest.py` (amend) — the shared fixture gains `D3NEXUS_LOCK_DIR` and `D3NEXUS_WORKER_DIR`
- `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` (amend) — two stubs print one line, because a silent run no longer counts as `ok`; two tests that look for locks in their own home remove `D3NEXUS_LOCK_DIR`
- `tests/test_fpg_agy_dispatch.py` (amend) — both stubs of one test print one line, because a silent run no longer counts as `ok`
- `tests/test_dtf_answers_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_truthfulness/dispatch_truthfulness.md`
- `.devtool/epic/dispatch_truthfulness/bdd_scenarios.md`
- `.devtool/epic/dispatch_truthfulness/2026-12-24-dispatch-truthfulness-design.md`
- `scripts/persona_config.py`
- `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py`
- `tests/test_pwd_dispatch_wave.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The rule looks at both streams, because one CLI version prints the refusal on stdout and another on stderr. A stdout that holds only the refusal line counts as blank.
- The profile is not rotated and the task is not retried: a worker that answered nothing may still have changed files.
- The status is set where the two `ok` results are built, so the log trailer, the lease and the quota state are handled as today.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `2bdb4ccb`; an earlier task may have moved them, the symbol names stay):
  - `scripts/agy_dispatch.py`: sibling loading (`L66-L71`), `_dispatch_direct_non_pool` (`L1695-L1860`, `ok` result `L1806-L1816`), `_run_leased_attempt` (`L1862-L2153`, `ok` result `L2034-L2049`), `_dispatch_direct_agy_locked` (`L2208-L2340`), `run_on_pool` (`L2434-L2783`).
  - `scripts/dev_config.py`: `cmd_dispatch` (`L2314-L2385`), `_run_dispatch` (`L2422-L2477`), `_wave_child_argv` (`L2562-L2614`), `cmd_dispatch_wave` (`L2766-L2826`), the two parsers (`L3096-L3213`), the routing (`L3422-L3457`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: the kit loaders (`L330-L390`), `ModelDispatcher.dispatch` (`L1319-L1556`), `_build_task_reviewer_prompt` (`L3111-L3118`), `_evaluate_task_reviewer_output` (`L3302-L3305`).
  - `tests/conftest.py`: `_aeh_host_state_isolation` (`L109-L117`).
  - `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`: `test_dspf_st_03_direct_agy_cloexec_host_lock_and_nested_fast_fail` (`L531-L719`), `test_dspf_st_03_direct_agy_lock_timeout_and_dead_pid_marker_ignored` (`L1303-L1400`), `test_running_worker_survives_a_single_failed_disk_check` (`L1883-L1938`), `test_explicit_zero_disk_floor_stays_off_for_the_whole_run_despite_the_environment_floor` (`L2071-L2082`).
  - `tests/test_fpg_agy_dispatch.py`: `test_fpg_hp_12_profiles_cli_and_dispatch_with_stub_clis` (`L358-L562`).
- **Downstream Callers**: `run_on_pool` is called by `scripts/dev_config.py` and the lifecycle runner; `ModelDispatcher.dispatch` by every stage of the runner. Suites: `tests/test_fpg_agy_dispatch.py`, `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`, `tests/test_pwd_dispatch_wave.py`, `tests/test_lte_headless_flags.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_awso_subprocess_env_isolation.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_fpg_set_provider_model_profile.py`, `tests/test_lte_token_report.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py`, `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_trc_runner_and_acceptance.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: DTF-HP-01, DTF-EC-01, DTF-ST-01, DTF-AR-01, DTF-FR-01

```gherkin
Scenario: [DTF-HP-01] [Tier C - Integration] an answer passes, with and without the JSON requirement
Given a persona bound to "claude" and a stub "claude" that exits 0 and prints a fenced "json" block with {"status": "DONE"} in a first case, the bare text '{"status": "DONE"}' in a second and "All checks passed." in a third
When "dev_config.py dispatch" runs with "--require-json" in the first two cases and without it in the third
Then each command exits 0 and its stdout parses to an object with "status" equal to "ok", "exit_code" equal to 0 and "reason" equal to null

Scenario: [DTF-EC-01] [Tier C - Integration] a blank answer is no_output for every CLI, and the reason names a refusal
Given bindings for "claude", "codex", "kiro" and "agy" with an empty pool, an "agy" binding with a pool of one profile, and a launcher that returns exit 0 with four outputs in turn: stdout " \n\t\n" and stderr "boom detail"; stdout "" and stderr the refusal line; stdout the refusal line and stderr ""; stdout "Done." and stderr the refusal line
When "agy_dispatch.run_on_pool" runs for each binding and each output
Then the first output gives "no_output", exit code 1, the reason "empty_reply" and a report that contains "boom detail"; the second and third give "no_output", exit code 1, the reason "permission_denied" and a report that contains "jetski: no output produced"; the fourth gives "ok" and exit code 0

Scenario: [DTF-ST-01] [Tier C - Integration] a blank answer from a pool profile is neither rotated nor retried
Given a pool with the profiles "prof_a" and "prof_b", both with quota, an owner that names the epic "demo_epic", and a launcher that counts its calls and returns exit 0 with empty output
When "agy_dispatch.run_on_pool" runs in write mode
Then the launcher was called once, the result has "attempts" equal to 1 and "status" equal to "no_output", no profile holds a lease afterwards, and the last record of the epic's dispatch ledger has "status" equal to "no_output" and "exit_code" equal to 1

Scenario: [DTF-AR-01] [Tier C - Integration] one module knows the refusal text and every test has its own lock and worker folder
Given the Python files under "scripts/" and "skills/" that are not test files, and a test that sets neither "D3NEXUS_LOCK_DIR" nor "D3NEXUS_WORKER_DIR"
When the files are searched for "no output produced", a task-reviewer prompt is built for an "agy" binding, and the test reads both variables
Then only "scripts/_dispatch_answer.py" contains the text, the prompt contains the value of "_dispatch_answer.AGY_READ_ONLY_RULE", and both variables name folders under the base temporary directory of the test session

Scenario: [DTF-FR-01] [Tier C - Integration] the runner's own launch path applies the same rule, and prose is refused only when JSON was required
Given a "ModelDispatcher" whose stub "claude" exits 0 with empty stdout and stderr "boom detail", then a stub that prints "Waiting for the test run." and exits 0
When "ModelDispatcher.dispatch('claude', [], 'brief')" runs with the first stub, and "dev_config.py dispatch" runs with the second stub once with "--require-json" and once without
Then the first call returns exit code 1 and a stderr that starts with "no_output: empty_reply" and contains "boom detail"; the command with "--require-json" exits 1 with "status" equal to "no_summary" and "reason" equal to "no_json_object"; the command without it exits 0 with "status" equal to "ok"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_answers_integration.py::test_dtf_ec_01_blank_answer_is_no_output_for_every_cli` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_answers_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_agy_dispatch.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_pwd_dispatch_wave.py tests/test_lte_headless_flags.py tests/test_v142_task_contract_and_dispatch.py tests/test_urc_dev_config_cli.py tests/test_awso_subprocess_env_isolation.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_fpg_set_provider_model_profile.py tests/test_lte_token_report.py tests/test_phase2b_cli_and_stage4.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_fpg_runner_personas.py tests/test_trc_runner_and_acceptance.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check scripts/_dispatch_answer.py scripts/agy_dispatch.py scripts/dev_config.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/conftest.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_fpg_agy_dispatch.py tests/test_dtf_answers_integration.py && ruff format --check scripts/_dispatch_answer.py scripts/dev_config.py tests/conftest.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_fpg_agy_dispatch.py tests/test_dtf_answers_integration.py && mypy scripts/_dispatch_answer.py scripts/agy_dispatch.py scripts/dev_config.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/conftest.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_fpg_agy_dispatch.py tests/test_dtf_answers_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtf-task-01.xml tests/test_dtf_answers_integration.py` | exit 0; results build/test-results/dtf-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`scripts/_dispatch_answer.py`)**: standard library only.
  - `REFUSAL_MARKER = "jetski: no output produced"`.
  - `AGY_READ_ONLY_RULE`: one paragraph that starts with `Headless agy plan-mode rule (HARD PROHIBITION):`, contains `NEVER invoke shell/command tools`, names `run_command`, `bash`, `git` and `python3` as refused, says that one refused call ends the run with an empty answer, and names `read_file` and `grep` as the tools that work.
  - `refusal_line(*streams: str) -> str` returns the first line of the streams that contains `REFUSAL_MARKER`, stripped, else `""`.
  - `has_json_object(text: str) -> bool` is true when a fenced `json` block or the whole stripped text parses to a JSON object.
  - `classify_answer(out: str, err: str, *, require_json: bool = False) -> tuple[str, str | None]` returns `("no_output", "permission_denied")`, `("no_output", "empty_reply")`, `("no_summary", "no_json_object")` or `("ok", None)`. A stdout whose non-blank lines all contain `REFUSAL_MARKER` is blank.
  - `failure_report(status: str, reason: str, err: str) -> list[str]` returns `["<status>: <reason>", ...]` followed by the last ten non-blank lines of `err`; for `permission_denied` the refusal line is in the list even when it was on stdout (pass `out` and `err` joined).
- **Source (`scripts/agy_dispatch.py:66-71`)**: load the module with `_load_module_by_path("_dispatch_answer", _SCRIPTS_DIR / "_dispatch_answer.py")`, as the other siblings.
- **Source (`scripts/agy_dispatch.py:1806-1816`, `:2034-2049`)**: both `if rc == 0` branches call `classify_answer(out, err, require_json=require_json)`. For `ok` the result is unchanged. Else `status` and `reason` are the returned pair, `exit_code` is `1`, and `report` is `[*failure_report(...), *teardown_warnings]`. In `_run_leased_attempt` the returned tuple keeps `None` as its rotate kind and `1` as its exit code, so nothing rotates.
- **New contract (`run_on_pool`)**: a keyword parameter `require_json: bool = False`, passed to `_dispatch_direct_non_pool`, `_dispatch_direct_agy_locked` and `_run_leased_attempt`, each with the same default. `_run_single_attempt` keeps its signature.
- **New contract (`scripts/dev_config.py`)**: `--require-json` (`store_true`) on `dispatch` and `dispatch-wave`; `cmd_dispatch`, `_run_dispatch`, `cmd_dispatch_wave` and `_wave_child_argv` take `require_json: bool = False`; the wave passes the flag to each child. `_run_dispatch` returns `1` for both new statuses, as its last line does today. The help text says: an answer without a JSON object is reported as `no_summary`.
- **New contract (`ModelDispatcher.dispatch`)**: today's body becomes `_dispatch_direct(self, cli, args, prompt)`, and `dispatch` calls it. When `_dispatch_direct` returned exit code `0`, no pool result was stored in this thread (`self._ctx_local.last_result is None`; the shared attribute can be changed by another pool thread) and `classify_answer(stdout, stderr)` is not `ok`, `dispatch` returns `(1, stdout, "\n".join(failure_report(...)))`. A result of the pool is left alone, because `run_on_pool` has judged it. `require_json` is not used by the runner. The mode and owner of a launch come from `self._ctx_local.context`; `_resolve_pool_metadata` must not be called for a CLI other than `agy`, because it raises `PersonaConfigError` for a call without context.
- **Source (`lifecycle_runner.py:3111-3118`, `:3302-3305`)**: `agy_plan_guard` becomes `"- " + AGY_READ_ONLY_RULE` followed by today's sentence ``Inspect ONLY the attached REVIEW DELTA, `.devtool/epic/*/evidence/<task_id>.json`, and files via read_file/grep.`` and a line end for an `agy` reviewer; that sentence belongs to this prompt and not to the shared rule; the test for the refusal text becomes `rev_summary is None and bool(refusal_line(rev_out or "", rev_err or ""))`. The key `permission_denied_plan_mode` and the retry note stay.
- **Source (`tests/conftest.py:109-117`)**: the fixture also sets `D3NEXUS_LOCK_DIR` and `D3NEXUS_WORKER_DIR` to the folders `locks` and `workers` of a folder that is unique for the test, beside the quota state folder. Neither folder is created. `D3NEXUS_WORKER_DIR` has no reader before `task_04`.
- **Amended tests**: `test_explicit_zero_disk_floor_stays_off_for_the_whole_run_despite_the_environment_floor` (three cases), `test_running_worker_survives_a_single_failed_disk_check` and `test_fpg_hp_12_profiles_cli_and_dispatch_with_stub_clis`: the stub prints one line. `test_dspf_st_03_direct_agy_cloexec_host_lock_and_nested_fast_fail` and `test_dspf_st_03_direct_agy_lock_timeout_and_dead_pid_marker_ignored`: `monkeypatch.delenv("D3NEXUS_LOCK_DIR", raising=False)`. No assertion changes.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_dtf_hp_0N_...`) and in its docstring (`[DTF-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). `DTF-AR-01` lists the files with `git ls-files`, leaves out names that start with `test_`, and compares the matches with the one expected path.

## Definition of Done

- [x] A blank answer is `no_output` with exit code `1` and the right reason for all four CLIs, direct and leased (V2) — V2 exit 0, 5 passed (`test_dtf_ec_01`, `test_dtf_st_01`)
- [x] `--require-json` turns an answer without a JSON object into `no_summary`; without the flag prose stays `ok` (V2) — V2 exit 0, 5 passed (`test_dtf_hp_01`, `test_dtf_fr_01`)
- [x] The runner's own launch path reports a blank answer as a failure with the reason (V2) — V2 exit 0, 5 passed (`test_dtf_fr_01`)
- [x] The refusal text occurs in one non-test Python file, and the reviewer prompt uses the shared rule (V2) — V2 exit 0, 5 passed (`test_dtf_ar_01`)
- [x] Every test under `tests/` has its own lock folder and worker folder (V2) — V2 exit 0, 5 passed (`test_dtf_ar_01`; fixture in `tests/conftest.py`)
- [x] The amended tests pass with their assertions unchanged (V3, V4) — V3 exit 0, V4 exit 0 (fpg 17 passed, dspf 39 passed, no assertion edited)
- [x] The suites of the callers pass (V3, V4, V5) — V3 exit 0, V4 exit 0, V5 exit 0 (`verify` run: PASS)
- [x] The static checks pass on the files of this task (V6) — V6 exit 0 (ruff check, ruff format --check, mypy: no issues in 8 files)
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/dtf-task-01.xml` (V7) — V7 exit 0, 5 tests 0 failures; build/test-results/dtf-task-01.xml

## Dependencies & Blockers

- None

## References & Rollback

- Reference HLD: [dispatch_truthfulness.md](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/dispatch_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

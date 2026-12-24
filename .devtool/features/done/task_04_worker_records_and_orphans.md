---
id: "task_04_worker_records_and_orphans"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_truthfulness"
dueDate: null
created: "2026-12-24T09:00:00Z"
modified: "2026-12-24T14:28:57Z"
completedAt: "2026-12-24T14:28:57Z"
labels: ["feature", "concurrency"]
order: "a04"
review_tier: "full"
---

# Task 04: Worker Records, Orphans and One Lock

Epic: [dispatch_truthfulness](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)

## Requirement Analysis

A worker whose supervisor was killed keeps writing into its checkout (Unit 7 of the spec, backlog card `task_04`, decision D2 option 1):

1. **A record per running worker**: process id and start time of the worker and of its supervisor, checkout, epic, task and slot. No profile name.
2. **The next write dispatch ends an orphan**: only when the supervisor is dead and the worker still has the recorded start time. A record whose start time does not match is dropped with a warning, and its process is left alone.
3. **`slot_busy`** when an orphan cannot be ended.
4. **One lock per checkout**: reading the records, ending an orphan and running the new worker happen under the lock that `dispatch` holds today; the lifecycle runner takes it too.

This task carries `LCD-3`: a process id and a start time with a resolution of one second identify a process.

## Files

Allowed files:
- `scripts/_worker_records.py` (new)
- `scripts/agy_dispatch.py`
- `scripts/dev_config.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_lifecycle_runner.py` (amend) — the suite runs under `unittest`, which does not load the shared fixture, so it sets the lock and worker folders itself
- `tests/test_dtf_worker_records_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_truthfulness/dispatch_truthfulness.md`
- `.devtool/epic/dispatch_truthfulness/bdd_scenarios.md`
- `.devtool/epic/dispatch_truthfulness/2026-12-24-dispatch-truthfulness-design.md`
- `scripts/_process_safety.py`
- `scripts/persona_config.py`
- `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Ending a process is the most dangerous step of this epic. Three facts must hold: the kit wrote the record, the start time matches, and the supervisor is dead. Names are never compared.
- The start time is read with `/bin/ps -o lstart=` under a fixed locale and time zone, so the text is equal whichever shell or profile asks.
- A record is removed when the root process of the worker has ended. Children that outlive an ended root are not tracked (`[SE-08]`).
- Read-only workers get a record too, but only a write dispatch looks for orphans: an unread reviewer does no harm to a checkout.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `2bdb4ccb`; an earlier task may have moved them, the symbol names stay):
  - `scripts/agy_dispatch.py`: sibling loading (`L66-L71`), `_execute_launch` (`L1220-L1545`, spawn `L1294-L1323`, `finally` `L1543-L1544`), its two callers `_dispatch_direct_non_pool` (`L1748-L1766`) and `_run_leased_attempt` (`L1938-L1964`), `_dispatch_direct_agy_locked` (`L2208-L2340`), `run_on_pool` (`L2434-L2783`).
  - `scripts/dev_config.py`: `cmd_dispatch` (`L2343-L2385`), `_acquire_cwd_write_lock` (`L2401-L2419`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: `ModelDispatcher.dispatch` and `_dispatch_direct` of `task_01` (`L1319-L1556`; the check for a mocked process at `L1395`).
- **Downstream Callers**: `run_on_pool` is called by `scripts/dev_config.py` and the lifecycle runner. Suites: `tests/test_fpg_agy_dispatch.py`, `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`, `tests/test_pwd_dispatch_wave.py`, `tests/test_lte_headless_flags.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_awso_subprocess_env_isolation.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_fpg_set_provider_model_profile.py`, `tests/test_lte_token_report.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`, `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_lfwh_runner_worktree_and_release_integration.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: DTF-HP-04, DTF-EC-04, DTF-ST-04, DTF-AR-04, DTF-FR-04

```gherkin
Scenario: [DTF-HP-04] [Tier C - Integration] a running worker has one record and a finished one has none
Given a stub "claude" that waits until a marker file exists, then prints "Done."
When "dev_config.py dispatch --mode write --epic demo_epic --task task_01_a --slot 1" runs in the checkout, and the test reads the workers folder before it creates the marker file and after the command ended
Then the first read finds one JSON file whose keys are "cwd", "epic", "pid", "slot", "started", "supervisor_pid", "supervisor_started" and "task", with "cwd" equal to the real path of the checkout and "task" equal to "task_01_a"; the second read finds no file; the command exits 0

Scenario: [DTF-EC-04] [Tier C - Integration] only a recorded worker with a matching start time and a dead supervisor is ended
Given four sleeping processes and one record for each: a start time one hour off with a dead supervisor; the right start time with the test process as supervisor; the right start time with a dead supervisor and another checkout; and the right start time with a dead supervisor and this checkout; and one more file in the workers folder that holds "not json"
When "_worker_records.end_orphans" runs for this checkout
Then the first three processes are alive and the fourth has ended, the first and fourth records are gone, the second and third remain, and stderr contains one warning that names the unreadable file and one that says "dropped worker record", names the first process id and says "start time changed"

Scenario: [DTF-ST-04] [Tier C - Integration] a worker whose supervisor was killed is ended by the next dispatch
Given a stub "claude" that sleeps for 5 seconds and then writes "late.txt" into the checkout, started through "dev_config.py dispatch" in write mode, whose process the test ends with SIGKILL while the stub sleeps
When a second "dev_config.py dispatch" in write mode with a stub that prints "Done." runs in the same checkout, and the test then waits until 7 seconds after the start of the first stub
Then the second command exits 0 with "status" equal to "ok", its stderr contains "ended orphan worker" and the process id of the first stub, that process has ended, "late.txt" does not exist, and the workers folder holds no record

Scenario: [DTF-AR-04] [Tier C - Integration] the runner and the dispatch command share one lock per checkout
Given a test that holds "_worker_records.checkout_guard" for the checkout
When "ModelDispatcher.dispatch" runs once in write mode and once in read-only mode, and "dev_config.py dispatch" runs in write mode
Then the first returns exit code 1 and a stderr that starts with "slot_busy: " and starts no process, the second starts its stub and returns 0, the third exits 1 with "status" equal to "slot_busy" and "reason" equal to "another write-mode dispatch holds this checkout", and the lock folder holds one file whose name starts with "dispatch-write-"

Scenario: [DTF-FR-04] [Tier C - Integration] an orphan that cannot be ended stops the dispatch
Given a record of a live process with a dead supervisor for this checkout, and "terminate_process_tree" replaced by a function that reports the process as surviving
When "dev_config.cmd_dispatch" runs in write mode with a launcher that counts its calls
Then it returns 1, prints "status" equal to "slot_busy" and a "reason" that contains "orphan worker" and the process id, the launcher was not called, and the record is still in the workers folder
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_worker_records_integration.py::test_dtf_st_04_orphan_of_a_killed_supervisor_is_ended_by_the_next_dispatch` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_worker_records_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_agy_dispatch.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_pwd_dispatch_wave.py tests/test_lte_headless_flags.py tests/test_v142_task_contract_and_dispatch.py tests/test_urc_dev_config_cli.py tests/test_awso_subprocess_env_isolation.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_fpg_set_provider_model_profile.py tests/test_lte_token_report.py tests/test_phase2b_cli_and_stage4.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_fpg_runner_personas.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_lfwh_runner_worktree_and_release_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m unittest tests/test_lifecycle_runner.py` | exit 0 | — |
| V7 | TIER-B | `ruff check scripts/_worker_records.py scripts/agy_dispatch.py scripts/dev_config.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_lifecycle_runner.py tests/test_dtf_worker_records_integration.py && ruff format --check scripts/_worker_records.py scripts/dev_config.py tests/test_lifecycle_runner.py tests/test_dtf_worker_records_integration.py && mypy scripts/_worker_records.py scripts/agy_dispatch.py scripts/dev_config.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_lifecycle_runner.py tests/test_dtf_worker_records_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V8 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtf-task-04.xml tests/test_dtf_worker_records_integration.py` | exit 0; results build/test-results/dtf-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`scripts/_worker_records.py`)**: standard library, `persona_config` and `_process_safety`, imported by name; the script's folder is put on `sys.path` when it is missing there.
  - `class CheckoutBusy(RuntimeError)`; its text is the reason that a caller prints.
  - `records_dir(real_home: Path | str | None) -> Path`: the value of `D3NEXUS_WORKER_DIR` when set and not empty, else `<real home>/.d3nexus/workers`.
  - `process_start_time(pid: int) -> str`: `/bin/ps -o lstart= -p <pid>` with `stdin=subprocess.DEVNULL`, a timeout of 5 seconds and the environment `LC_ALL=C`, `TZ=UTC0`; inner spaces reduced to one; `""` when the process does not exist or the command fails.
  - `write_record(pid: object, *, cwd: Path, owner: Mapping[str, Any], real_home) -> Path | None`: returns `None` for a pid that is not an `int` above 1 (a mocked process) and when the start time is empty. The folder is created with mode `0o700`. The file `<pid>.json` is written to a temporary name and moved into place. Its keys are `cwd` (`os.path.realpath`), `epic`, `pid`, `slot`, `started`, `supervisor_pid` (`os.getpid()`), `supervisor_started` and `task`. Every ordinary error (`Exception`) gives one line `warning: worker record not written: <error>` on stderr and `None`; a worker is never stopped because its record failed. `KeyboardInterrupt` and `SystemExit` pass through.
  - `remove_record(path: Path | None) -> None`: ignores a missing file.
  - `end_orphans(cwd: Path, *, real_home) -> list[int]`: goes through `*.json` in sorted order. An unreadable record gives one warning and is skipped. A record of another checkout is skipped. A supervisor whose current start time equals `supervisor_started` is alive, and the record is skipped. An empty start time alone proves nothing (`SE-12`): a process counts as gone only when `os.kill(pid, 0)` also raises `ProcessLookupError`. When the supervisor exists and its start time cannot be read, the record is skipped. When the worker is gone, the record is removed; when it exists and its start time cannot be read, the record stays and stderr gets `warning: kept worker record <pid>: its start time could not be read`. When the start time of the worker differs from `started`, the record is removed too, and stderr gets `warning: dropped worker record <pid>: start time changed`. No process is touched in any of these cases. Else `_process_safety.terminate_process_tree(pid)` runs. With `surviving_pids` it raises `CheckoutBusy("orphan worker <pid> could not be ended")` and keeps the record; otherwise the record is removed and stderr gets `ended orphan worker <pid> (epic=<epic> task=<task> slot=<slot>)`.
  - `checkout_guard(cwd: Path, *, real_home)`: a context manager. It opens `dispatch-write-<key>.lock` in `persona_config.resolve_persona_lock_dir(real_home)`, where `<key>` is the first 16 characters of the SHA-256 of the real path, exactly as `_acquire_cwd_write_lock` does, takes a non-blocking `flock`, calls `end_orphans`, yields, and closes the file. A held lock raises `CheckoutBusy("another write-mode dispatch holds this checkout")`.
- **Source (`scripts/dev_config.py:2343-2385`, `:2401-2419`)**: in write mode `cmd_dispatch` runs inside `checkout_guard`; `CheckoutBusy` prints today's JSON with `str(exc)` as `reason` and returns `1`. `_acquire_cwd_write_lock` is removed, because nothing else uses it.
- **Source (`scripts/agy_dispatch.py:1220-1323`, `:1543-1544`)**: `_execute_launch` gains `worker_owner: Mapping[str, Any] | None = None`. When it is not `None`, `write_record(proc.pid, ...)` is the first statement of the `try` block after the spawn, and the `finally` block calls `remove_record`. When it is `None` nothing is written, so `test_obs2319_dispatch_subprocesses_detach_stdin_with_devnull_when_not_feeding_prompt` stays as it is. `run_on_pool` passes its `owner` (an empty mapping when `owner` is a text) through `_dispatch_direct_non_pool`, `_dispatch_direct_agy_locked` and `_run_leased_attempt`. A call with a `launcher` starts no process and writes no record.
- **New contract (`ModelDispatcher.dispatch`)**: `mode` is `context["mode"]` when a context is set; else `read-only` when `args` holds `--sandbox`, `plan` or `read-only`, else `write`. In write mode the whole call runs inside `checkout_guard(self.worktree_dir, real_home=self.real_home)`, for `agy` too, because `run_on_pool` takes no lock itself. `CheckoutBusy` returns `(1, "", f"slot_busy: {exc}")`. `_dispatch_direct` writes a record after its spawn unless `is_mock_proc` is true, keeps its path in `self._ctx_local.record`, and `dispatch` removes it in a `finally` block.
- **Amended test (`tests/test_lifecycle_runner.py`)**: `setUpModule` sets `D3NEXUS_LOCK_DIR` and `D3NEXUS_WORKER_DIR` to a temporary folder and `tearDownModule` restores both. No test function changes.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_dtf_hp_0N_...`) and in its docstring (`[DTF-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). `DTF-ST-04` starts the first dispatch with `subprocess.Popen` in a session of its own and kills exactly that process id. The stub writes its own process id to a file, so the test can check it.

## Definition of Done

- [x] A record exists while a worker runs, holds no profile name, and is gone afterwards (V2) — exit 0, 15 passed (DTF-HP-04)
- [x] An orphan is ended only with a dead supervisor, a matching start time and the same checkout, and a record dropped for another start time gives a warning (V2) — exit 0, 15 passed (DTF-EC-04)
- [x] The next write dispatch ends the worker of a killed supervisor before it starts its own (V2) — exit 0, 15 passed (DTF-ST-04)
- [x] An orphan that cannot be ended gives `slot_busy`, and no worker starts (V2) — exit 0, 15 passed (DTF-FR-04)
- [x] The runner and `dispatch` share one lock per checkout; read-only runs take none (V2) — exit 0, 15 passed (DTF-AR-04)
- [x] `tests/test_lifecycle_runner.py` passes under `unittest` without touching the lock folder of the host (V6) — `python3 -m unittest` exit 0, 28 tests OK
- [x] The suites of the callers pass (V3, V4, V5, V6) — V3, V4, V5, V6 exit 0
- [x] The static checks pass on the files of this task (V7) — exit 0 (ruff check, ruff format --check, mypy: no issues in 6 files)
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/dtf-task-04.xml` (V8) — exit 0, 15 passed (the 5 scenarios and 10 fix-pass tests), report written

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/dispatch_truthfulness/task_01_answers_and_empty_replies.md)
- Blocked by: [Task 03](../../epic/dispatch_truthfulness/task_03_runner_asks_the_reviewer_again.md)

## References & Rollback

- Reference HLD: [dispatch_truthfulness.md](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/dispatch_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

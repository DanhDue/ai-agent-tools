# Fix plan: Pre-Review Gate `test` failed twice in a row (round 0)

## Context

The Pre-Review Gate (`pr`) check `test` failed for the second time in a row at HEAD `bb74f0a3`, with merge base `54d2ef73`. Three tests fail on HEAD. I read both versions of the code, and all three pass at the merge base, which confirms the verifier's claim. Failure 3 needs Python 3.15 or later; the gate runs Python 3.15.2. All three are compatibility breaks that the epic introduced in production code. Every fix stays inside a task's `Allowed files`, and no existing test changes.

Files the fixer changes:
- `skills/dev-implementation/resources/scripts/audit_epic.py` (task_04 Allowed files)
- `scripts/agy_dispatch.py` (task_03 Allowed files)
- `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` (new regression tests only)

## Root causes

### F1: `tests/test_pcb_audit_load_bearing_integration.py::test_pcb_ar_03_the_new_code_follows_the_integrity_codes_and_precedes_the_critic_code` (line 270)

- **Cause**: `audit_epic.py:719-724` (`main()`) appends `("Task review observations", obs_items)` after `Red-Team Review` and prints it even when it is empty (`None`). PCB-AR-03 is a frozen scenario (`.devtool/epic/project_charter_backpressure/bdd_scenarios.md:320-324`) that fixes the last three headings as `Gate 5 items`, `Load-bearing paths`, `Red-Team Review`.
- **Introduced by**: `287bfa81` (task_04).
- **What a user sees**: every Gate 4 audit report now ends with `### Task review observations` instead of the Red-Team Review block. A Gate 5 reader who expects the Red-Team block last sees a different layout. `Result:`, the exit code and `HUMAN_READ_REQUIRED` do not change.

### F2: `tests/test_dwpc_clean_tree_and_headless_env.py::...::test_dwpc_ar_02_agy_dispatch_single_attempt_passes_headless_pager_env_to_subprocess` (line 795)

- **Cause**: at `scripts/agy_dispatch.py:1471-1494`, task_03 made `model_id` a required keyword of `_run_single_attempt`. It also widened the return value from `(outcome, rc, preflight_ok)` to a five-tuple `(outcome, rc, preflight_ok, rotate_kind, interval)`. The test omits `model_id` and unpacks three values. Fixing only the `TypeError` would move the failure to the unpack (`ValueError: too many values to unpack`).
- **Introduced by**: `456c7f90` (task_03).
- **What a user sees**: no runtime defect. The only production caller, `run_on_pool` at L2240, passes `model_id`. What is lost is the DWPC-AR-02 contract test, which checks the headless pager env on the pooled-attempt path. Its second half covers the empty-pool direct path and no longer runs.

### F3: `tests/test_pwd_dispatch_wave.py::test_pwd_sigterm_on_direct_dispatch_kills_the_worker_process_group` (line 1090). The dispatcher really hangs.

The test's path is: claude persona → `dev_config.py dispatch` → `run_on_pool` → `_dispatch_direct_non_pool` → `_execute_launch`.

1. `agy_dispatch.py:965-966`: idle and min-disk are unset, so the main thread blocks in `proc.wait(timeout=None)`. In CPython 3.15, `Popen._wait(None)` holds `proc._waitpid_lock` across `os.waitpid(pid, 0)` (`subprocess.py:2354-2361`). That lock is a non-reentrant `threading.Lock`.
2. SIGTERM interrupts `waitpid` with EINTR. Python runs `_handle_signal` (`agy_dispatch.py:1275-1284`) on the main thread, inside that `with self._waitpid_lock` block.
3. The handler calls `_terminate_process_group` (L570), which calls `_ps.terminate_process_tree`. That function takes a snapshot, sends SIGTERM, waits at most 1.5 s, sends SIGKILL and returns promptly. `sleep` is dead. `sh` is a zombie, because nothing can reap it now. Discovery succeeds and nothing survives, so no warning is written.
4. **It blocks at `agy_dispatch.py:596`, `proc.wait(timeout=0.5)`.** In 3.15, `_wait(0.5)` calls `_wait_kqueue` on macOS (`_wait_pidfd` on Linux), which reports the exit at once. It then makes a blocking `with self._waitpid_lock:` (`subprocess.py:2310-2316`) on the lock that the interrupted frame from step 1 still holds. The thread deadlocks on itself. `contextlib.suppress(Exception)` never gets control, and `raise SystemExit(143)` (L1284) is never reached. A second SIGTERM re-enters the handler and deadlocks again at the same line; only SIGKILL ends the process. On Python 3.14 and older, `wait(timeout)` polled with `acquire(False)`, so this code only lost 0.5 s. I reproduced it in isolation with Python 3.15.2: a handler that calls `wait(timeout=0.5)` while the main thread is in `wait()` hung until `timeout 8` killed it (exit 124).
5. Nothing after that point runs:
   - `_execute_launch` `finally` (L1137-1138)
   - handler restore (L1580, L1382)
   - attempt-log close
   - direct-agy flock unlock (L1925-1930)
   - heartbeat stop and join (L1162-1164)
   - lease release (L1756)
   - the `cmd_dispatch` write-lock close (`dev_config.py:2386`)

- **Introduced by**: `456c7f90` (task_03). The pre-epic handler only called `poll()` (non-blocking), `killpg`, `terminate()` and `raise SystemExit`.
- **What a user sees on Python 3.15+**: something stops a dispatch, for example the orchestrator, `dispatch-wave` forwarding SIGTERM, a timeout wrapper, or SIGHUP when a terminal or IDE closes (SIGHUP is now handled too). The worker tree is killed, but the dispatcher hangs forever and keeps holding:
  - the per-checkout write lock, so the next write dispatch to that slot gets `slot_busy`;
  - the empty-pool `agy-direct-<host>.lock`, so every later direct agy dispatch on the host waits 1800 s and then fails with `direct_agy_lock_timeout`;
  - on the pooled path, the profile lease. The daemon heartbeat thread keeps refreshing it, so it never goes stale and the pool reports `pool_busy`.

  `dispatch-wave` then hangs in `communicate()` (`dev_config.py:2666`, `2722`). The runner's agy path goes through `run_on_pool` and has the same hang. No ledger row is written.
- **A second lock with the same cause**: the handler writes the cleanup warning with `log_stream.write_chunk` (L591-592). That method takes `_AttemptLogStream._lock`, a `threading.Lock` (L316). The main thread holds the same lock inside `write_chunk` at L1016, L1037, L1111 and L1133, and inside `_terminate_process_group` at L592. If a SIGTERM lands there while a warning is due, the thread deadlocks on itself in the same way, on any Python version.

### F4: `tests/test_mrtr_prompts_and_symmetry_integration.py::test_mrtr_hp_03_...` (fails only under load)

The epic does not cause this failure.
- `run_external_review.py:_resolve_report_path` (L2538-2591) uses the source checkout's `build/demo.xml` only if the file's mtime is within `_SOURCE_REPORT_COMMIT_SKEW_SECONDS = 5.0` (L2410) of the latest commit that is not review metadata (L2463-2500).
- The fixture writes `build/demo.xml` before the principal run.
- Its `Record principal review round 1` commit includes `.devtool/state/review_runtime.json`, which `update_sticky_review_config` writes (L398, L9088). `_is_review_metadata_path` (L2447-2460) does not count that file as metadata.
- On a loaded host the principal run takes more than 5 s, the report counts as stale, and `result_reports.report_files` raises `results path not found` (`result_reports.py:100`).

The epic does not touch `run_external_review.py`, `result_reports.py` or the fixture. Its only effect on this path is in `review_worktree()`, which now calls `prune_dead_review_worktrees`. That adds `git rev-parse --git-common-dir`, `git worktree list --porcelain`, an exclude-file write and a marker write. Under load this makes the window a little shorter, but it cannot cause the failure by itself. This plan changes nothing for F4.

## Fix (production): apply in this order

### Step 1, F1: `skills/dev-implementation/resources/scripts/audit_epic.py`, `main()` L719-724

Put the observations section before `Gate 5 items`. Leave `build_audit` alone, because `tests/test_vint_audit_and_flag_integration.py:720` checks its exact section list.

```python
    *audit_sections, gate5_section = sections
    sections = [
        *audit_sections,
        ("Task review observations", obs_items),
        gate5_section,
        ("Load-bearing paths", lb_items),
        ("Red-Team Review", review_items),
    ]
```

Keep the reason order (`obs_codes` still appended last) and the `None` rendering.

### Step 2, F2: `scripts/agy_dispatch.py`

- Rename `def _run_single_attempt(` (L1471) to `def _run_leased_attempt(`. Its body, signature and five-tuple return stay the same.
- Change the single call in `run_on_pool` (L2239-2263) to `_run_leased_attempt(`.
- Directly below `_run_leased_attempt`, add a thin wrapper that restores the pre-epic contract:

```python
def _run_single_attempt(
    *, model_id: str = "", **kwargs: Any
) -> tuple[DispatchResult | None, int, bool]:
    """Pre-rotation view of `_run_leased_attempt`: `(result_or_none_to_rotate, exit_code, preflight_ok)`."""
    outcome, rc, preflight_ok, _rotate_kind, _interval = _run_leased_attempt(
        model_id=model_id, **kwargs
    )
    return outcome, rc, preflight_ok
```

### Step 3, F3: `scripts/agy_dispatch.py`

3a. In `_terminate_process_group` (L595-596), replace

```python
    with contextlib.suppress(Exception):
        proc.wait(timeout=0.5)
```

with a bounded reap that never blocks:

```python
    # poll() never blocks on the Popen wait lock, which an interrupted wait() holds when
    # this runs from the SIGTERM/SIGHUP handler; wait(timeout) blocks on it from Python 3.15.
    reap_deadline = time.monotonic() + 0.5
    with contextlib.suppress(Exception):
        while proc.poll() is None and time.monotonic() < reap_deadline:
            time.sleep(0.02)
```

Keep the `_ps.terminate_process_tree(proc.pid, grace_seconds=..., root_command=...)` call exactly as it is, because DSPF-FR-03 monkeypatches it with that keyword set. Do not change `_handle_signal`.

3b. In `_AttemptLogStream.__init__` (L316), change `self._lock = threading.Lock()` to `self._lock = threading.RLock()`.

## Regression tests (new, only where no existing test catches the defect)

Add both tests to `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`.
- Reuse `_mods`, `_init_git_repo`, `_make_profile_dirs`, `_write_json`, `_pid_alive` and `SCRIPTS_DIR`.
- Use plain names and no bracketed scenario IDs.
- Each test runs the dispatcher in a child interpreter (`subprocess.Popen([sys.executable, "-c", script], ...)`) with `communicate(timeout=20)`, so a regression fails instead of hanging pytest. SIGKILL leftover PIDs in `finally`.

1. `test_sigterm_during_pooled_dispatch_reaps_the_worker_exits_143_and_releases_the_lease` covers F3 on the pooled path; the PWD test covers only the direct path.
   - Setup: `real_home` with a profile dir `p1` and `.d3nexus/agy_profiles.json` set to `{"schema_version": 1, "pool": [{"profile": "p1", "priority": 1}], "heartbeat_seconds": 30}`, as in DSPF-FR-03 part (c). Create the repo with `_init_git_repo`.
   - Stub `agy`, first on `PATH`: `#!/bin/sh` / `cat > /dev/null` / `sleep 300 &` / `echo $! > "$PWD/child.pid"` / `echo $$ > "$PWD/worker.pid"` / `wait`.
   - Child script: `sys.path.insert(0, SCRIPTS_DIR)`, then `agy_dispatch.run_on_pool(persona_config.resolve_persona("programmer", repo, real_home=real_home), "write", prompt_file=..., cwd=repo, log=..., owner={"repo": "repo", "epic": "sig-ep", "task": "t1", "slot": 1, "role": "runner"}, real_home=real_home, host_profile="p1", fetcher=lambda _p: {"status": "ACTIVE", "gemini5h": {"fraction": 0.9}, "geminiWeekly": {"fraction": 0.85}}, resident_probe=lambda _p: False)`.
   - Child env: the stub first on `PATH`; `HOME` and `REAL_HOME` set to `real_home`; `GIT_CONFIG_GLOBAL=/dev/null`; `GIT_CONFIG_NOSYSTEM=1`. Remove `D3NEXUS_AGY_DIRECT_LOCK_HELD`, `D3NEXUS_IDLE_TIMEOUT_SECONDS` and `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB`, so the main thread stays in `proc.wait()`, the state that deadlocks.
   - Wait for both PID files, then `send_signal(signal.SIGTERM)`.
   - Assert: `returncode == 143`; both PIDs are gone within the deadline; `pool.pool_status(real_home=real_home)["profiles"]` has no `leased_by` entry for `p1`.
2. `test_sigterm_handler_logs_the_cleanup_warning_while_the_log_lock_is_held` covers step 3b.
   - Child script:
     - Start `proc = subprocess.Popen(["sleep", "30"], start_new_session=True)`.
     - Replace `agy_dispatch._ps.terminate_process_tree` with a stub that calls `os.killpg(root_pid, signal.SIGKILL)` and returns `TreeTerminationResult(discovery_ok=False, used_pgid_fallback=True, surviving_pids=frozenset())`.
     - Open the log with `with agy_dispatch._open_attempt_log(log, first_attempt=True, profile_label="p1", launch_mode="direct") as stream:`.
     - Install the handler with `agy_dispatch._install_worker_sigterm_handler([proc], log_stream=stream, warnings_sink=[])`.
     - Then run `with stream._lock: os.kill(os.getpid(), signal.SIGTERM); time.sleep(10)`.
   - Assert: the child exits with 143 within the deadline, and the log contains `process_tree_discovery_incomplete: fallback=True`.

F1 and F2 need no new tests: PCB-AR-03 and DSPF-ST-04 already fix F1's behaviour, and DWPC-AR-02 fixes F2's.

## Compatibility with the HLD, BDD and Decisions Already Made

- **F1**: HLD §4 and task_04 L134 require the section, with `None` when the journal is absent. Both are kept, and neither sets a position. Two tests find the section by name and stay green: `test_dspf_st_04_sweep_observations_transitions_audit_epic_human_read_flag` and `test_dspf_edge_cases_crash_journal_resume_guards_and_audit_validation`. PCB-AR-03 turns green, and the VINT `build_audit` order does not change.
- **F2**: the task_03 Decision on rotation (L125) still holds. The rotation logic stays in the function that `run_on_pool` calls, now named `_run_leased_attempt`, and `_run_single_attempt` keeps its pre-epic contract. These tests check the behaviour:
  - `test_dspf_hp_03_pooled_required_model_and_runtime_unrecognized_rotation`
  - `test_dspf_ar_03_dispatch_ledger_exec_intervals_host_tuning_and_token_report`
  - `test_dspf_ar_03_live_dispatch_records_exec_intervals_and_queued_seconds`
  - `test_dspf_fr_03_min_free_disk_self_kill_suspected_and_ps_discovery_warning`
- **F3**: everything the task_03 Decision (L131) and HLD §3 Guardrail #2 require is kept:
  - the call `terminate_process_tree(proc.pid, grace_seconds=1.0, root_command=...)`;
  - handling of both SIGTERM and SIGHUP;
  - the cleanup warning in the attempt log and the report before the lease or host lock is released.

  The reap wait is not part of that contract. These tests check the behaviour:
  - `test_dspf_fr_03_min_free_disk_self_kill_suspected_and_ps_discovery_warning`, parts (c) and (e)
  - `test_dspf_ec_03_bounded_liveness_probe_pid_turnover_ide_noise_and_hung_kill`, the SIG_IGN hung-kill path
  - `test_dspf_st_03_direct_agy_cloexec_host_lock_and_nested_fast_fail`
  - `test_dspf_st_03_direct_agy_lock_timeout_and_dead_pid_marker_ignored`
  - `test_dspf_st_01_terminate_process_tree_reaps_sig_ign_flock_and_sigterm_forked_grandchild`
  - `test_dspf_st_05_model_dispatcher_empty_pool_agy_lock_log_path_and_tree_reap`

## Same-Family Enumeration (sweep of `git diff main...HEAD`)

### Audit heading order and output

- The only test that depends on heading order is `tests/test_pcb_audit_load_bearing_integration.py:270`.
- Two tests require `build_audit` to stay as it is: `tests/test_vint_audit_and_flag_integration.py:720` and `tests/test_phase2a_validator_parity.py:563`. Step 1 changes only `main()`.
- These tests find sections by heading, by `\n\n` or by the next `###`, so position does not matter to them:
  - `skills/dev-implementation/resources/scripts/test_audit_epic.py:107-124`
  - `tests/test_dtrp_audit_critic_integration.py:71-79`
  - `tests/test_mrtr_audit_and_fallback_integration.py:73-81`
  - `tests/test_pcb_classifier_integration.py:32-40`
  - `tests/test_dspf_pool_slug_and_observations_integration.py:1059,1119,1134`
  - `tests/test_tto_external_review.py:693`
- The checks on the last two output lines are unaffected: `tests/test_vint_audit_and_flag_integration.py:182,238,337,659,676`.
- No production code parses the heading order; `lifecycle_runner.py` reads the receipt instead.

### Private signatures changed in `agy_dispatch.py`

- `_run_single_attempt` is called at `agy_dispatch.py:2240` and `tests/test_dwpc_clean_tree_and_headless_env.py:795`. Only the test call broke, and step 2 fixes it.
- `_execute_launch` gained keyword-only parameters with defaults, which is compatible. Callers: `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py:449,485,1261`, `tests/test_lfwh_runner_worktree_and_release_integration.py:1149,1170` and `tests/test_v142_task_contract_and_dispatch.py:714,732`.
- `_install_worker_sigterm_handler` now returns a dict of the previous handlers. Only code inside `agy_dispatch.py` and the DSPF test at L1188 use it, and both handle the new return value.
- `_terminate_process_group` gained keyword defaults and now returns a result. Only `agy_dispatch.py` calls it.
- `_dispatch_direct_non_pool` gained keyword defaults. `tests/test_lte_headless_flags.py:601` monkeypatches it with `**kwargs`, which is compatible.
- `DispatchResult` gained trailing defaults, so positional constructions still work.

### Signal path (`_install_worker_sigterm_handler` → `_terminate_process_group`)

- `_dispatch_direct_non_pool` (L1356) serves non-agy CLIs and empty-pool agy through `_dispatch_direct_agy_locked`. It hangs today; the PWD test catches this.
- `_run_leased_attempt` (L1549) serves pooled agy. It has the same hang, and no test caught it until new test 1.
- `lifecycle_runner.ModelDispatcher._dispatch_via_pool` → `run_on_pool` (task_05) uses the same handler on the runner's main thread. The same change fixes it.
- `dev_config.py dispatch-wave` (`_forward_termination` L2673 → `_reap_wave_child` `communicate()` L2666) has no bug of its own. It hangs only because its child hangs.
- The `_execute_launch` abort branches (L1005, L1025, L1100, L1124) run on the main thread. Their behaviour does not change: `poll()` reaps within the same 0.5 s.
- `lifecycle_runner._terminate_pgid_safely` (L1215-1235, `proc.wait(timeout=0.5)`) is never called from a signal handler. Its callers at L1349 and L1419 run after a `communicate` timeout or after the poll loop, and the runner installs no handler. It is safe and stays unchanged.

### Outside the epic diff (reported, not fixed here)

`run_external_review.py:_review_signal_teardown_guard` (L1517-1551) calls its own `_terminate_process_group` (L1425). That function calls `process.wait(timeout=...)` from the handler, so it has the same Python 3.15 hazard. It predates the epic and is outside every task's `Allowed files`.

## Waits, locks and signal guards this plan changes

1. **The reap in `_terminate_process_group`** (guarded state: `Popen._waitpid_lock` and `returncode`).
   - Code that takes the lock or sets `returncode`:
     - `proc.wait()` at L966, on the main thread, holds the lock across a blocking `waitpid`.
     - `proc.poll()` at L1002 does a non-blocking acquire.
     - `_terminate_process_group` runs from the handler or from the main thread.
     - `Popen.__del__`.
   - `poll()` only ever calls `acquire(False)`. From the handler it returns `None`, and the loop ends after 0.5 s.
   - From the main-thread abort branches the lock is free, so `poll()` reaps exactly as `wait(timeout=0.5)` did, within the same budget.
   - On normal paths, `wait()` at L966 and L1122 still records the exit status.
2. **`_AttemptLogStream._lock` becomes an `RLock`.**
   - Code that takes the lock:
     - the pipe-reader threads (`write_chunk`, L830);
     - main-thread `write_chunk` calls (L893-898 on the launcher path, and L1016, L1037, L1111, L1133);
     - the warning write in `_terminate_process_group` (L592), from the main thread or the handler;
     - `finish` (L353), which runs after the handler has been restored (L1580, L1382) and after the readers have been joined.
   - Exclusion between threads stays the same. Only re-entry on the same thread, from the signal handler, changes: it now proceeds instead of deadlocking. At worst, the warning line appears in the middle of another write.
   - `close()` takes no lock, as before.
3. **The signal guard itself** (`_install_worker_sigterm_handler` and `_restore_worker_signal_handlers`) does not change. After the handler raises `SystemExit(143)`, these steps now run in order, and none of them takes a lock that the interrupted frame can hold:
   1. the `_execute_launch` `finally` (L1137-1138)
   2. handler restore (L1580, L1382)
   3. attempt-log close (L389-392)
   4. heartbeat stop and join, at most 2 s (L1162-1164)
   5. lease release (L1755-1756)
   6. direct-agy flock unlock and close (L1925-1930)
   7. the write-lock close in `cmd_dispatch` (`dev_config.py:2386`)

## Before/After Trace

- **F1**
  - Before: `... Commits outside tasks, Gate 5 items, Load-bearing paths, Red-Team Review, Task review observations`.
  - After: `... Commits outside tasks, Task review observations, Gate 5 items, Load-bearing paths, Red-Team Review`.
- **F2**
  - Before: `_run_single_attempt(**dwpc_kwargs)` raises `TypeError`, and would then fail the three-value unpack.
  - After: the wrapper calls `_run_leased_attempt(model_id="", ...)` and returns `(DispatchResult(status="ok"), 0, True)`. `run_on_pool` calls `_run_leased_attempt(model_id=binding.model_id, ...)` and gets the five-tuple as before.
- **F3**
  - Before: SIGTERM → handler → tree reaped → `proc.wait(0.5)` blocks forever on `_waitpid_lock` → the dispatcher hangs with its locks and lease held.
  - After: tree reaped → bounded `poll()` loop of at most 0.5 s → `SystemExit(143)` → the `finally` blocks release the write lock, the host lock and the lease → the process exits with 143 within about 2 s.

## Convergence Options

- **Recommended**: steps 1-3 as written above.
- **Rejected alternatives**:
  - Print the observations section only when it is non-empty. This breaks the DSPF-ST-04 `None` contract and HLD §4.
  - Give `model_id` a default but keep the five-tuple. DWPC still fails at the unpack.
  - Pass the rotation data out through a parameter of `_run_single_attempt`. That touches every return statement of a function about 280 lines long, with the same result.
  - Add a `reap=False` flag that only the handler sets. This leaves `wait(timeout)` in place for any future handler or thread caller. The poll loop is safe for every caller and keeps the call signature that DSPF-FR-03 monkeypatches.

## Verification (fixer)

```bash
python3 --version   # must report 3.15.x; F3 does not reproduce on 3.14 or older
env -u D3NEXUS_AGY_DIRECT_LOCK_HELD python3 -m pytest -q --tb=short -p no:cacheprovider \
  tests/test_pcb_audit_load_bearing_integration.py \
  tests/test_dwpc_clean_tree_and_headless_env.py \
  tests/test_pwd_dispatch_wave.py \
  tests/test_dspf_argv_tree_and_worktree_gc_integration.py \
  tests/test_dspf_full_auto_safety_integration.py \
  tests/test_dspf_dispatch_supervision_and_telemetry_integration.py \
  tests/test_dspf_pool_slug_and_observations_integration.py \
  tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py \
  tests/test_vint_audit_and_flag_integration.py \
  skills/dev-implementation/resources/scripts/test_audit_epic.py \
  tests/test_phase2a_validator_parity.py \
  tests/test_dtrp_audit_critic_integration.py \
  tests/test_mrtr_audit_and_fallback_integration.py \
  tests/test_pcb_classifier_integration.py \
  tests/test_tto_external_review.py \
  tests/test_fpg_agy_dispatch.py \
  tests/test_lte_headless_flags.py \
  tests/test_lfwh_runner_worktree_and_release_integration.py \
  tests/test_v142_task_contract_and_dispatch.py \
  tests/test_lifecycle_runner.py \
  tests/test_urc_dev_config_cli.py
ruff check scripts/agy_dispatch.py skills/dev-implementation/resources/scripts/audit_epic.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py \
  && ruff format --check tests/test_dspf_dispatch_supervision_and_telemetry_integration.py \
  && mypy scripts/agy_dispatch.py skills/dev-implementation/resources/scripts/audit_epic.py
```

- Expected result: every test passes and the linters exit 0.
- Why `env -u`: the fixer may itself be running inside an empty-pool direct-agy worker (see the first follow-up below).
- Optional evidence: undo step 3a locally and run again. New test 1 and the PWD test should time out after 20 s. Undo step 3b and new test 2 should time out. Restore both before committing.

Commit as `[DISPATCH_SUPERVISION_POOL_AND_FULL_AUTO_SAFETY] Fix audit section order, attempt wrapper and SIGTERM teardown hang`, with one bullet per step and no trailer lines.

## Follow-ups for Role 1.0 (not changed by this plan)

- **Inherited `D3NEXUS_AGY_DIRECT_LOCK_HELD`**: suppose the variable is inherited from an outer empty-pool direct-agy worker. Then pre-epic tests that call `run_on_pool` for agy with an empty pool return `slot_busy/nested_direct_agy_lock_held`, even with an isolated `REAL_HOME`. Examples are the second half of DWPC-AR-02 and LTE-EC-06. The cause is that the marker is `<host>:<pid>`, as task_03's Decision specifies, and does not name the lock file. If the Gate 4 verifier runs under such a worker, these tests fail. Either scope the marker to the lock directory (an HLD change) or scrub the variable in `verify.sh`.
- **`run_external_review.py` signal teardown**: it has the same `wait(timeout)`-in-handler hazard on Python 3.15. It predates the epic.
- **MRTR-HP-03 under load**: a timing flake between the fixture and the 5 s freshness skew. It predates the epic.

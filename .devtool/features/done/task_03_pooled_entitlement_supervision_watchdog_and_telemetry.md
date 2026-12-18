---
id: "task_03_pooled_entitlement_supervision_watchdog_and_telemetry"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety"
dueDate: null
created: "2026-12-18T10:30:00+07:00"
modified: "2026-12-18T07:03:20Z"
completedAt: "2026-12-18T07:03:20Z"
labels: ["architecture", "concurrency", "feature"]
order: "a03"
review_tier: "full"
---

# Task 03: Wire Pooled Entitlement Rotation, O_CLOEXEC Direct-AGY Lock, Bounded Liveness Probe, Disk Watchdog, and Queue Telemetry

Epic: [dispatch_supervision_pool_and_full_auto_safety](../../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)

## Requirement Analysis

Harden pooled and direct worker dispatch, supervision, disk safety, and concurrency telemetry across `scripts/agy_dispatch.py`, `scripts/agy_profile_pool.py`, `scripts/dev_config.py`, `scripts/host_tuning.py`, and `scripts/token_report.py` (`Obs 0025, 2056, 2221, 2228, 2234, 2349, 2428`; `LCD-2`):

1. **Pooled `required_model` entitlement & pre-work unrecognized-model rotation (`Obs 2056, 2039`)**: Pass `required_model=binding.model_id` into `agy_profile_pool.acquire()` in `dev_config._check_agy_pool_quota()` and `agy_dispatch.run_on_pool()` (plus `exclude_profiles=tried_profiles` in `run_on_pool()`). When a pooled attempt fails before git work (`not work_started`) with `persona_config.is_unrecognized_model_output(combined_out)`, release the profile lease without `mark_exhausted()`, record a per-profile skip diagnostic, and rotate across remaining pool profiles (preserving single-attempt `model_unavailable` exit `1` on `401 Unauthorized`).
2. **Empty-pool direct-`agy` `O_CLOEXEC` host lock & nested self-deadlock fast-fail (`Obs 0025`)**: When `binding.cli == "agy"` and `not pool_cfg["pool"]`, read `held_marker = (extra_env or {}).get("D3NEXUS_AGY_DIRECT_LOCK_HELD") or os.environ.get("D3NEXUS_AGY_DIRECT_LOCK_HELD", "")` (never `(extra_env or os.environ).get(...)`!) and fail fast in `0s` (`status="slot_busy", exit_code=1, reason="nested_direct_agy_lock_held"`) if an alive ancestor PID holds the same `<host_profile>` lock; otherwise serialize via non-inheritable (`O_CLOEXEC` + `os.set_inheritable(lock_fd, False)`) `<persona_lock_dir>/agy-direct-<host>.lock` released strictly *after* `terminate_process_tree()` in `finally:`.
3. **`setopt NO_MONITOR`, `SIGTERM`/`SIGHUP` tree reaping, bounded `liveness_probe`, `--min-free-disk` & `self_kill_suspected` (`Obs 2428, 2221, 2349`; `LCD-2`)**: Prepend `setopt NO_MONITOR; ` to `zsh -ic` strings; register `SIGTERM`+`SIGHUP` and reap via `_process_safety.terminate_process_tree(proc.pid)`; add a `5.0s`-throttled `liveness_probe` re-baselining `prev_cpu_seconds = snap.total_cpu_seconds` whenever `snap.live_pids` turns over and capping `cwd` `stat()` walks at `MAX_LIVENESS_STAT_FILES = 4000` while excluding `.vscode`, `.idea`, `.DS_Store`, and build caches; enforce `--min-free-disk` (`D3NEXUS_DISPATCH_MIN_FREE_DISK_GB`) returning `status="low_disk"` (exit `1`, `agy-low-disk-abort=1`); and classify non-timeout `137`/`143`/`-9`/`-15` pattern-kill exits as `reason="self_kill_suspected"`.
4. **`--wait` help text & per-attempt `dispatch_concurrency` telemetry (`Obs 2228, 2234`)**: Add explicit `help=` on `--wait` in `dev_config.py` (`dispatch` and `dispatch-wave`), add trailing `queued_seconds: float = 0.0` and `exec_intervals: tuple[tuple[str, str], ...] = ()` to `DispatchResult`, write `queued_seconds`, `ts_exec_start`, and per-attempt `exec_intervals` (`[[attempt_start_iso, attempt_end_iso], ...]`, excluding inter-attempt re-acquisition gaps) in `_record_dispatch()`, consume `exec_intervals` (fallback `ts_exec_start`/`ts_start`) in `host_tuning.py`, and add `"dispatch_concurrency"` to `token_report.py:build_report()`.

## Files

Allowed files:
- `scripts/agy_dispatch.py`
- `scripts/agy_profile_pool.py`
- `scripts/dev_config.py`
- `scripts/token_report.py`
- `scripts/host_tuning.py`
- `tests/test_lte_token_report.py` (amend) — Obs 2234 adds dispatch_concurrency to REPORT_KEYS at L41-51/L819 and queued_seconds/ts_exec_start/exec_intervals to dispatch ledger keys at L417-430
- `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md`
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/bdd_scenarios.md`
- `scripts/persona_config.py`
- `scripts/_process_safety.py`
- `tests/test_fpg_agy_dispatch.py`
- `tests/test_fpg_agy_profile_pool.py`
- `tests/test_urc_dev_config_cli.py`
- `tests/test_htr_host_tuning.py`
- `tests/test_fpg_runner_personas.py`
- `tests/test_lte_headless_flags.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Re-baselining `prev_cpu_seconds = snap.total_cpu_seconds` whenever `snap.live_pids` changes (`LCD-2`, `SE-01`) ensures CPU progress on newly spawned verification workers is detected immediately even when a previous high-CPU pytest worker just exited.
- Keeping `queued_seconds: float = 0.0` as an optional trailing field on `DispatchResult` preserves 100% positional-constructor compatibility across all 14 existing call sites in `test_fpg_runner_personas.py` and `test_lte_headless_flags.py`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/agy_dispatch.py` (`1328` lines): `DispatchResult` (`L164-L175`), `zsh -ic` preflight/launch (`L363`, `L927`), `_terminate_process_group` (`L405-L432`), `_execute_launch` (`L540-L628`), `_install_worker_sigterm_handler` (`L751-L773`), `_run_single_attempt` (`L980-L1055`), `_record_dispatch` (`L1063-L1095`), `_dispatch_direct_non_pool` (`L1150-L1204`), and `run_on_pool` (`L1205-L1325`).
  - `scripts/agy_profile_pool.py` (`2754` lines): `agy_profile_offers_model` (`L614-L642`) and `acquire` (`L1440-L1520`).
  - `scripts/dev_config.py` (`3437` lines): `_check_agy_pool_quota` (`L1623-L1638`), `cmd_dispatch` / `cmd_dispatch_wave` (`L2340-L2700`), and CLI parser `--wait` / `--min-free-disk` (`L3080-L3135`).
  - `scripts/host_tuning.py` (`577` lines): dispatch JSONL interval parser (`L125-L210`).
  - `scripts/token_report.py` (`430` lines): `build_report` and text formatter (`L210-L380`).
- **Downstream Callers**: `tests/test_fpg_agy_dispatch.py`, `tests/test_fpg_agy_profile_pool.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_lte_token_report.py`, `tests/test_htr_host_tuning.py`, `tests/test_fpg_runner_personas.py`, `tests/test_lte_headless_flags.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% branch coverage on `run_on_pool`, `_execute_launch` `liveness_probe` + disk watchdog, direct-`agy` lock + nested fast-fail, and `token_report` `dispatch_concurrency`.

### BDD SCENARIOS

Covers: DSPF-HP-03, DSPF-EC-03, DSPF-ST-03, DSPF-AR-03, DSPF-FR-03

```gherkin
Scenario: [DSPF-HP-03] [Tier C - Integration] Pooled quota-check and run_on_pool enforce required_model entitlement and rotate past runtime pre-work unrecognized-model errors without marking 5-hour quota exhausted
Given a 3-profile "agy" pool ("p1", "p2", "p3") in a temporary "REAL_HOME" where "p1" omits "gemini-4-neon-xhigh" from cached "availableModels", "p2" has uncached "availableModels" and its fake "agy" launcher exits 1 before git edits printing "Error: gemini-4-neon-xhigh is not recognized as a known model", and "p3" succeeds with exit 0
When "dev_config.py quota-check --personas programmer" and "agy_dispatch.run_on_pool()" execute for binding "gemini-4-neon-xhigh", and "dev_config.py dispatch --help" is inspected
Then "run_on_pool()" skips "p1" at preflight ("model_not_offered"), rotates past "p2" on runtime unrecognized-model stderr to complete on "p3" with "status == 'ok'" and "profile_used == 'p3'", leaves both "p1" and "p2" with "exhausted_until" unset in "agy_profile_leases.json", and "dispatch --help" states "--wait" bounds queue/lease wait only rather than "--timeout" execution runtime

Scenario: [DSPF-EC-03] [Tier C - Integration] Bounded liveness_probe survives short-lived child PID turnover via CPU re-baselining, ignores .vscode and .DS_Store background writes under a 4000-file cap, and kills genuinely hung workers
Given "idle_timeout_seconds=0.8" (with probe interval scaled for test hook) in "agy_dispatch._execute_launch()" inside a workspace containing 4500 files plus background threads touching ".vscode/settings.json" and ".DS_Store" every 0.05s
When worker A emits 0 stdout bytes for 1.5s while spawning sequential short-lived "start_new_session=True" children (where child 1 consumes CPU and exits, dropping live descendant CPU total before child 2 spawns and consumes CPU), and worker B emits 0 stdout bytes for 1.5s with zero descendant/evidence progress while ".vscode/settings.json" and ".DS_Store" keep changing
Then worker A re-baselines "prev_cpu_seconds" on "live_pids" turnover, refreshes "last_activity", caps each "cwd" scan at "<= 4000" "stat()" calls, and exits 0
And worker B ignores the ".vscode" and ".DS_Store" touches, triggers "idle_stall_timeout" (exit 124), and reaps its entire descendant tree

Scenario: [DSPF-ST-03] [Tier C - Integration] Empty-pool direct-agy dispatches serialize via O_CLOEXEC host lock while nested direct-agy dispatches fail fast in 0s even with non-empty extra_env
Given an empty "agy" profile pool in "REAL_HOME" and two concurrent top-level "agy_dispatch.run_on_pool()" workers targeting host profile "trananh", plus a nested "run_on_pool()" call passing non-empty "extra_env={'CUSTOM_FLAG': '1'}" while "os.environ['D3NEXUS_AGY_DIRECT_LOCK_HELD']" equals "'trananh:' + str(os.getpid())"
When the two top-level workers run concurrently (each checking open FDs inside the child to verify the lockfile FD was not inherited) and the nested call executes
Then the two top-level workers execute strictly one after another ("peak_concurrency == 1"), the second worker records "queued_seconds > 0", and zero child processes inherit the lockfile FD
And the nested call returns within "< 0.5s" with "status == 'slot_busy'", "exit_code == 1", and "reason == 'nested_direct_agy_lock_held'"

Scenario: [DSPF-AR-03] [Tier C - Integration] Dispatch ledger records queued_seconds and per-attempt exec_intervals and token_report.py and host_tuning.py exclude zero-spawn dispatches and retry acquisition gaps from execution concurrency
Given ".devtool/logs/dispatch_demo-epic.jsonl" containing a zero-attempt queued lock-timeout record ("status='slot_busy'", "exec_intervals=[]", "queued_seconds=15.0"), a preflight low-disk failure record ("status='low_disk'", "exec_intervals=[]"), a 2-attempt retrying worker with an inter-attempt pool re-acquisition gap ("exec_intervals=[['t1', 't2'], ['t3', 't4']]", "queued_seconds=12.0"), a worker active only during that re-acquisition gap ("['t2', 't3']"), and an overlapping pair executing simultaneously during "['t4', 't5']"
When "host_tuning.py" and "token_report.build_report()" evaluate the repository logs
Then zero-spawn "exec_intervals=[]" rows contribute zero execution intervals while still incrementing "dispatches" and "queued_seconds_total", neither initial queue wait nor the "['t2', 't3']" retry re-acquisition gap is counted as 2-worker overlap, and "token_report.build_report()" emits accurate "dispatch_concurrency" metrics ("dispatches", "queued_seconds_total", "queued_seconds_max", "peak_concurrency", "time_weighted_concurrency", "share_with_two_or_more")

Scenario: [DSPF-FR-03] [Tier C - Integration] --min-free-disk aborts low-disk runs exit 1, pattern-kill 137/143 exits classify as self_kill_suspected, and ps discovery failure reports incomplete cleanup before release
Given "agy_dispatch.run_on_pool()" configured (a) with "min_free_disk_gb=999999.0" (or mocked "shutil.disk_usage" breach), (b) with a worker stub logging "pkill -f pytest" before exiting 143 ("-15") outside supervisor timeout, and (c) with a timed-out worker whose teardown receives "discovery_ok=False" ("used_pgid_fallback=True")
When all three dispatches execute via "dev_config.cmd_dispatch" / "agy_dispatch.run_on_pool()"
Then (a) reaps the child tree, logs "agy-low-disk-abort=1", and returns "status == 'low_disk'", "reason == 'low_disk'", and CLI exit code 1 (never quota exit 2), (b) returns "status == 'task_failure'" and "reason == 'self_kill_suspected'" advising "timeout <s> <cmd>" or "$!" PID targeting, and (c) records an explicit incomplete-descendant-discovery warning in "report" before releasing ownership
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_dispatch_supervision_and_telemetry_integration.py::test_dspf_hp_03_pooled_required_model_and_runtime_unrecognized_rotation` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_agy_dispatch.py tests/test_fpg_agy_profile_pool.py tests/test_urc_dev_config_cli.py tests/test_lte_token_report.py tests/test_htr_host_tuning.py tests/test_fpg_runner_personas.py tests/test_lte_headless_flags.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/agy_dispatch.py scripts/agy_profile_pool.py scripts/dev_config.py scripts/token_report.py scripts/host_tuning.py tests/test_lte_token_report.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py && ruff format --check tests/test_lte_token_report.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py && mypy scripts/agy_dispatch.py scripts/agy_profile_pool.py scripts/dev_config.py scripts/token_report.py scripts/host_tuning.py tests/test_lte_token_report.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dspf-task-03.xml tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` | exit 0; results build/test-results/dspf-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Entitlement & Pre-Work Unrecognized-Model Rotation (`scripts/dev_config.py:1623-1638`, `scripts/agy_dispatch.py:980-1055,1242-1325`)**:
  - Pass `required_model=binding.model_id` to `_pool.acquire(...)` in `dev_config._check_agy_pool_quota()` and `agy_dispatch.run_on_pool()`, and pass `exclude_profiles=tried_profiles` in `run_on_pool()`.
  - When `_run_single_attempt` returns an outcome where `not work_started` and `_pc.is_unrecognized_model_output(combined_out)` is `True`: do **not** call `_pool.mark_exhausted(...)`; release lease in `finally:`, append `f"{profile}: runtime agy rejected model '{binding.model_id}' (not recognized/entitled)"` to `entitlement_skips`, and continue rotating. If all pool profiles are skipped due to preflight `model_not_offered` or runtime `entitlement_skips` (with zero quota skips), return `DispatchResult(status="model_unavailable", profile_used=None, attempts=attempts, exit_code=1, reason="model_not_offered", report=[...])` (`test_fpg_agy_dispatch.py:628-654` `401 Unauthorized` continues returning single-attempt `model_unavailable` without rotating).
- **Direct-`agy` `O_CLOEXEC` Host Lock & Nested Fast-Fail (Guardrail #1, `scripts/agy_dispatch.py:1205-1227`)**:
  - Resolve `host_label = re.sub(r"[^A-Za-z0-9_.-]+", "_", (resolved_host or "default").strip()) or "default"`.
  - Read `held_marker = (extra_env or {}).get("D3NEXUS_AGY_DIRECT_LOCK_HELD") or os.environ.get("D3NEXUS_AGY_DIRECT_LOCK_HELD", "")` (never `(extra_env or os.environ).get(...)`!). If `held_marker` splits on `":"` into `(held_host, pid_str)` where `held_host == host_label`, `int(pid_str) != os.getpid()`, and `_pid_is_alive(int(pid_str))` is `True`, return immediately (`0s` wait) with `DispatchResult(status="slot_busy", profile_used=resolved_host, attempts=0, exit_code=1, reason="nested_direct_agy_lock_held", report=[...])`.
  - Otherwise open `<resolved_real_home>/.d3nexus/locks/agy-direct-<host_label>.lock` via `os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_CLOEXEC", 0), 0o600)` + `os.set_inheritable(lock_fd, False)`, poll `fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)` up to `eff_wait = wait_seconds if wait_seconds > 0 else DEFAULT_DIRECT_AGY_SERIAL_WAIT_SECONDS` (`1800.0s`), add wait time to `queued_seconds`, pass `D3NEXUS_AGY_DIRECT_LOCK_HELD=f"{host_label}:{os.getpid()}"` in child `extra_env`, and unlock/close `lock_fd` in `finally:` strictly *after* child reaping completes.
- **`setopt NO_MONITOR`, Tree Reaping, Bounded `liveness_probe` (Guardrail #2), Disk Watchdog & `self_kill_suspected` (`LCD-1`, `LCD-2`, `scripts/agy_dispatch.py`)**:
  - Prepend `setopt NO_MONITOR; ` to `zsh -ic` strings (`L363`, `L927`), install `SIGTERM` + `SIGHUP` in `_install_worker_sigterm_handler`, and call `term_res = _process_safety.terminate_process_tree(proc.pid, grace_seconds=1.0, root_command=cmd_preview)` in `_terminate_process_group`: whenever `not term_res.discovery_ok` (or `term_res.surviving_pids`), append an explicit incomplete-descendant-cleanup warning (`f"process_tree_discovery_incomplete: fallback={term_res.used_pgid_fallback} surviving={sorted(term_res.surviving_pids)}"`) to the attempt log and `DispatchResult.report` *before* releasing the pool lease or direct-`agy` host lock.
  - In `_execute_launch()`, throttle secondary liveness checks to `liveness_poll_interval` (default `5.0s`, overridable for fast deterministic unit tests):
    - Track `prev_live_pids: frozenset[int]` and `prev_cpu_seconds: float` from `_process_safety.collect_descendant_tree_snapshot(proc.pid)`: if `snap.live_pids != prev_live_pids` OR `snap.total_cpu_seconds > prev_cpu_seconds`, call `_touch_activity()`; whenever `snap.live_pids != prev_live_pids`, re-baseline `prev_live_pids = snap.live_pids` and `prev_cpu_seconds = snap.total_cpu_seconds` (else update `prev_cpu_seconds = max(prev_cpu_seconds, snap.total_cpu_seconds)`).
    - Bounded `cwd` activity snapshot (`MAX_LIVENESS_STAT_FILES = 4000`), excluding `LIVENESS_EXCLUDED_NAMES = frozenset({".git", ".venv", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", "build", "target", ".worktrees", ".vscode", ".idea", ".DS_Store", "dist", "coverage", ".dart_tool", ".gradle", ".next", ".astro", ".sqlx", "Pods"})`, prioritizing `.devtool/epic/` evidence and `.git/index` mtime before top-level source/test trees, plus attributed post-spawn `agy` `brain/<conv_id>/` (mentioning `str(cwd)`) or `.claude/projects/<encoded_cwd>` mtime growth.
  - `--min-free-disk` (`min_free_disk_gb: float | None = None`, falling back to `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB` when `> 0`): check `shutil.disk_usage(cwd_path).free` before spawn and every `2.0s` in `_execute_launch`; on breach, reap tree, log `agy-low-disk-abort=1`, and return `DispatchResult(status="low_disk", ..., exit_code=1, reason="low_disk", report=[...])`.
  - `self_kill_suspected`: when child exits `rc in (137, 143, -9, -15)` outside supervisor timeout/low-disk/external signal and output/log matches `r"\b(?:pkill|killall)\b|\bps\b[^\n]*\|[^\n]*(?:xargs\s+)?kill\b"`, set `reason = "self_kill_suspected"` and append `$!` / `timeout <s> <cmd>` remediation guidance to `report`.
- **Queue & Per-Attempt Concurrency Telemetry (`scripts/agy_dispatch.py`, `scripts/host_tuning.py`, `scripts/token_report.py`)**:
  - Add trailing defaults `queued_seconds: float = 0.0` and `exec_intervals: tuple[tuple[str, str], ...] = ()` to `DispatchResult`, recording `queued_seconds` (sum of initial and retry acquisition waits), `ts_exec_start` (first child spawn timestamp `exec_intervals[0][0]` when `exec_intervals` is non-empty, else `None`), and per-attempt `exec_intervals` (`[list(iv) for iv in result.exec_intervals]`, explicitly `[]` on zero-spawn `slot_busy`, `quota_exhausted`, preflight `low_disk`, or preflight `model_unavailable` records) into `.devtool/logs/dispatch_<epic>.jsonl`.
  - Check **key presence** (`if "exec_intervals" in row and isinstance(row["exec_intervals"], list):`) in `host_tuning.py` and `token_report.py:build_report()` — **never** checking `if row.get("exec_intervals"):`! An explicitly empty `"exec_intervals": []` contributes **zero** active execution intervals (while still incrementing `dispatches` and accumulating `queued_seconds`), falling back to `[[ts_exec_start or ts_start, ts_end]]` **strictly** on legacy rows where `"exec_intervals" not in row`. Emit `"dispatch_concurrency"` (`dispatches`, `queued_seconds_total`, `queued_seconds_max`, `peak_concurrency`, `time_weighted_concurrency`, `share_with_two_or_more`).

## Definition of Done

- [x] `quota-check` and `run_on_pool` filter by `required_model`, rotate past runtime pre-work unrecognized-model errors without marking 5H quota exhausted, preserve single-attempt `401` handling, and document `--wait` vs `--timeout` in `--help` (V2, V3) — exit 0, V2 8 passed, V3 207 passed
- [x] Empty-pool direct-`agy` launches serialize via `O_CLOEXEC` `agy-direct-<host>.lock` while nested direct-`agy` calls fail fast in `< 0.5s` even when `extra_env` is non-empty (V2, V3) — exit 0, V2 8 passed, V3 207 passed
- [x] `setopt NO_MONITOR`, `SIGTERM`/`SIGHUP` tree reaping, bounded `liveness_probe` (PID-turnover CPU re-baselining + `4000`-file IDE-filtered `cwd` walk), `--min-free-disk` (`status="low_disk"` exit `1`), and `self_kill_suspected` all pass integration tests (V2, V3) — exit 0, V2 8 passed, V3 207 passed
- [x] `queued_seconds` and `ts_exec_start` record in dispatch JSONL logs and drive `host_tuning.py` and `token_report.py` `dispatch_concurrency` accurately (V2, V3) — exit 0, V2 8 passed, V3 207 passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, 0 ruff/format/mypy issues across 7 files
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/dspf-task-03.xml` (V5) — exit 0, 8 passed, fresh JUnit XML verified

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/dispatch_supervision_pool_and_full_auto_safety/task_01_persona_argv_process_tree_and_dead_review_gc.md).

## References & Rollback

- Reference HLD: [dispatch_supervision_pool_and_full_auto_safety.md](../../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)
- Rollback: Revert `scripts/agy_dispatch.py`, `scripts/agy_profile_pool.py`, `scripts/dev_config.py`, `scripts/token_report.py`, `scripts/host_tuning.py`, and `tests/test_lte_token_report.py`; delete `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`.

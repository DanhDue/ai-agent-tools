# Cross-Model Review: dispatch_supervision_pool_and_full_auto_safety

## Round 1

- **Date**: 2026-12-18T09:29:52Z
- **SHA**: 5df55584c7470f1ebe14e16bb6aa7a9db3cace36
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Position**: concerns
- **Strongest-Objection**: Recovery paths can bypass failed-slot protection and discard observation journals before their audit commit.
- **Raw log**: `build/reviews/dispatch_supervision_pool_and_full_auto_safety_code_round1_5df5558.raw.log`

### Red-Team Top-3 Risks

1. Failed worker changes becoming eligible for automatic reset.
2. Observation recovery reporting success without durable audit evidence.
3. Supervision ignoring disk-check errors or missing active transcripts.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:4666-4671 | Heartbeat read exceptions return `None`, allowing callers to proceed to `init_slots` without establishing preservation safety. The exception probe reproduced this. Proposed: halt initialization on unreadable or invalid preservation state. | fixed in 107e471 |
| 2 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:4814-4833 | The batch returns after marking its first failed slot. A two-failure probe left slot 2 `working`; after slot 1 recovery, the preservation guard missed slot 2. Proposed: persist failed status for every failed result before returning. | fixed in 107e471 |
| 3 | Important | skills/dev-implementation/resources/scripts/manage_worker_pool.py:2874-2895 | Resume deduplicates against working-tree audit text, then deletes the journal without verifying a commit. A crash-after-append probe returned success with zero audit-commit calls and one journal deletion. Proposed: commit pending audit content before deleting its journal; test this crash boundary. | fixed in 107e471 |
| 4 | Important | scripts/agy_dispatch.py:489-494 | An enabled disk floor fails open on `disk_usage` errors: the probe returned `(True, 0.0)` for a 10 GiB floor. Proposed: abort with an explicit measurement error and perform supervised cleanup. | fixed in 880c333 |
| 5 | Important | scripts/agy_dispatch.py:762-795 | Transcript discovery truncates arbitrary directory order before identifying current activity. The probe missed an active conversation after 32 older entries; Claude has the equivalent 64-file cutoff. Quiet workers relying on transcript progress can therefore receive false idle kills. Proposed: track invocation-specific transcripts or select current activity before truncation, with regressions beyond both limits. | fixed in 880c333 |

Raw output:

```text
Position: concerns
Strongest-Objection: Recovery paths can bypass failed-slot protection and discard observation journals before their audit commit.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-18T10:39:14Z
- **SHA**: a57ac23b73e693cc32c4f6f9179516ba7ca4701c
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Position**: concerns
- **Strongest-Objection**: Runner failure paths can leave workers alive and allow unfinished slot work to be erased on resume.
- **Raw log**: `build/reviews/dispatch_supervision_pool_and_full_auto_safety_code_round2_a57ac23.raw.log`

### Red-Team Top-3 Risks

1. Threaded dispatches bypass signal cleanup.
2. Worker exceptions leave dirty slots eligible for destructive resets.
3. Non-agy timeouts discard captured diagnostics.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/agy_dispatch.py:1336 | Signal-handler installation returns immediately outside the main thread, including lifecycle ThreadPoolExecutor dispatches. A subprocess probe confirmed that SIGTERM kills the supervisor while its detached worker survives; the host lock can then become available prematurely. Proposed: register active workers with a main-thread SIGTERM/SIGHUP supervisor and reap every registered tree before releasing ownership. | fixed in 251416e |
| 2 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:4873 | Exceptions from future.result() escape before failed-slot marking; the DAG scheduler repeats this at line 5136. An injected worker exception left both slots marked working. manage_worker_pool.py:1255 permits resetting those slots despite dirty or unmerged work, allowing resume to erase it. Proposed: handle exceptions per worker in both schedulers, persist failed status with reset_worktree=False, and guard abandoned working slots before reset. | fixed in 6b7bc28 |
| 3 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1348 | The non-agy communicate timeout path discards TimeoutExpired output and writes empty stdout plus only the timeout message. A real child emitting both streams reproduced the loss, violating task_05’s diagnostic persistence contract. Proposed: retain or drain captured output after teardown, append timeout metadata, and verify both streams survive in the returned result and log. | fixed in 6b7bc28 |

Raw output:

```text
Position: concerns
Strongest-Objection: Runner failure paths can leave workers alive and allow unfinished slot work to be erased on resume.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-18T14:32:50Z
- **SHA**: cd88382e6cd8cfed12c956e104491e77ff8a82ee
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Position**: concerns
- **Strongest-Objection**: Worker setup failures can release ownership while the spawned worker remains alive.
- **Raw log**: `build/reviews/dispatch_supervision_pool_and_full_auto_safety_code_round3_cd88382.raw.log`

### Red-Team Top-3 Risks

1. Orphaned workers executing after lock or lease release.
2. Unrelated transcript activity suppressing idle timeouts.
3. Pass 2 reviewers receiving no usable delta.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/agy_dispatch.py:1265–1279 | Pipe-thread startup occurs outside the cleanup `try`. Injecting a reader-start failure left the worker alive after supervisor release, allowing the caller to release its lock or lease. Proposed: protect all post-spawn setup with teardown on failure; add a regression covering partial thread startup. | fixed in 728f601 |
| 2 | Important | scripts/agy_dispatch.py:994 | Transcript attribution uses substring matching. Probes credited `/work/repo-other` and `/work/repo/.worktrees/sibling` activity to `/work/repo`; continued sibling activity can indefinitely refresh a hung worker’s idle timer. Proposed: match structured, normalized cwd values exactly and test concurrent sessions with overlapping path prefixes. | fixed in 1e0a9d3 |
| 3 | Important | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:3124–3127 | The agy Pass 2 prompt requires `git diff <sha>` while its emitted brief forbids shell execution. Prompt and dispatch inspection confirmed no attached diff or readable patch path, despite scripts/resume_context.py:4082 claiming a “pre-attached” delta. Proposed: generate and attach a SHA-bound patch before dispatch, with a regression verifying its contents reach the reviewer. | fixed in 19f87ef |

Raw output:

```text
Position: concerns
Strongest-Objection: Worker setup failures can release ownership while the spawned worker remains alive.
Verdict: CHANGES REQUIRED
```

## Round 4

- **Date**: 2026-12-18T16:28:16Z
- **SHA**: b409784f455aec2afdb49957a177abf32b289293
- **Base**: main
- **CLI**: agy
- **Profile**: duvthinh403
- **Model**: gemini-4-neon-xhigh
- **Thinking**: xhigh
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: google (same-family)
- **Skipped**: agy/hoangcongtam690: SKIPPED (quota: 5H=100.0%, Argon=0.0%, pool=gemini5h, status=ACTIVE, resets=04:09:54 (4h 59m)); agy/peter: SKIPPED (quota: 5H=100.0%, Argon=0.0%, pool=gemini5h, status=ACTIVE, resets=04:10:06 (4h 59m)); agy/trananh: SKIPPED (quota: 5H=100.0%, Argon=0.0%, pool=gemini5h, status=ACTIVE, resets=04:10:18 (4h 59m)); agy/duedd: SKIPPED (disabled); agy/hau: SKIPPED (disabled); agy/khangatuaon248: SKIPPED (disabled); agy/nguyenhieu000690: SKIPPED (disabled); agy/tess: SKIPPED (disabled); agy/d3molt: SKIPPED (disabled); agy/khe: SKIPPED (disabled); agy/mommy: SKIPPED (disabled); agy/thau03880: SKIPPED (disabled)
- **Position**: concerns
- **Strongest-Objection**: Explicit disk-watchdog disables (`min_free_disk_gb=0`) are silently re-enabled mid-run by `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB` inside `_execute_launch`, and `SIGKILL`-escalated teardowns falsely flag unreaped `Popen` child zombies as surviving PIDs with spurious `process_tree_discovery_incomplete` warnings.
- **Raw log**: `build/reviews/dispatch_supervision_pool_and_full_auto_safety_code_round4_b409784.raw.log`

### Red-Team Top-3 Risks

1. Operators running with `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB` exported who pass `--min-free-disk 0` to bypass the floor pass preflight and then get aborted mid-run with `status="low_disk"`.
2. Every `SIGKILL`-escalated worker teardown (timeout, idle stall, low disk, or supervisor signal) emits a false `process_tree_discovery_incomplete` warning into logs and `DispatchResult.report` due to unreaped zombie PIDs returning alive under `os.kill(pid, 0)`.
3. In `_find_preserved_failed_slot` (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:4784-4851`), live `runner_pid` liveness is not checked ahead of `init_slots`, relying on `manage_worker_pool.init_slots` raising `SLOT_PRESERVED_FAILED` rather than catching it in the runner pre-check.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/agy_dispatch.py:2471,2580,2608,2751 | `run_on_pool()` pre-resolves `eff_min_disk = _resolve_min_free_disk_gb(min_free_disk_gb, preflight_env)`, converting an explicit disable (`0.0` / `--min-free-disk 0`) into `None`, and forwards `min_free_disk_gb=eff_min_disk` (`None`) into `_dispatch_direct_non_pool`, `_dispatch_direct_agy_locked`, and `_run_leased_attempt`, causing `_execute_launch()` (`L1262`) to fall back to `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB` and abort the worker mid-run with `status="low_disk"`. Proposed: Forward the raw `min_free_disk_gb` parameter (or `0.0 if eff_min_disk is None else eff_min_disk`, matching `idle_timeout_seconds`) to all three launch helpers and add a regression test verifying `min_free_disk_gb=0.0` disables both preflight and mid-run disk polling when `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB` is set. | fixed in e4377a9 |
| 2 | Important | scripts/_process_safety.py:372-375,455-462 | Post-`SIGKILL` survivor detection in `terminate_process_tree()` relies solely on `_is_pid_alive()` (`os.kill(p, 0)`), which treats an unreaped POSIX zombie (`Z`) direct `subprocess.Popen` child as alive until the caller invokes `proc.poll()`/`proc.wait()`, returning false `surviving_pids=frozenset({root_pid})` even when `discovery_ok=True`; downstream `scripts/agy_dispatch.py:596-613` (`_terminate_process_group`) and `scripts/agy_dispatch.py:811-824` (`_WorkerSupervisor._teardown_all`) consequently emit spurious `process_tree_discovery_incomplete` warnings into logs and `DispatchResult.report`. Proposed: In `terminate_process_tree()`, when `not any_discovery_failed`, confirm post-`SIGKILL` survivors via a bounded `collect_descendant_tree_snapshot(root_pid, seed_pids=last_good_pids, timeout_seconds=remaining, ps_runner=ps_runner)` (which excludes `Z` zombies, falling back to `_is_pid_alive` only on `ps` failure); in `_terminate_process_group()`, run the bounded `proc.poll()` reap loop before checking `surviving_pids` / emitting `_format_tree_cleanup_warning`; add a regression test asserting empty `surviving_pids` and no false warning when a `SIGTERM`-ignoring `Popen` child is killed by Step 4 `SIGKILL`. | fixed in 1625c32 |

Raw output:

```text
Position: concerns
Strongest-Objection: Explicit disk-watchdog disables (`min_free_disk_gb=0`) are silently re-enabled mid-run by `D3NEXUS_DISPATCH_MIN_FREE_DISK_GB` inside `_execute_launch`, and `SIGKILL`-escalated teardowns falsely flag unreaped `Popen` child zombies as surviving PIDs with spurious `process_tree_discovery_incomplete` warnings.
Verdict: CHANGES REQUIRED
```

# Release Notes: d3nexus v1.39.0

**Release Date:** December 4, 2026  
**Version:** `1.39.0`  
**Git Tag:** `v1.39.0`, `d3nexus--v1.39.0`

---

## Executive Summary

`v1.39.0` adds **Parallel Wave Dispatch** (`parallel_dispatch`) and **Host Tuning** (`host_tuning`). The workers of a wave now start together through `dev_config.py dispatch-wave`, sibling pool slots take turns on shared test state, and the kit records how long heavy work waited. A review of the recorded waits on a 14-core, 64 GB workstation found the time lost to local limits small next to the time workers spend waiting for the model, so this release changes concurrency and telemetry and leaves the limits alone: two host heavy slots, `D3NEXUS_HOST_LOAD_MAX` 1.0 and two pool slots stay as they were.

---

## Parallel wave dispatch

- **`dispatch-wave`**: `dev_config.py [--project-root R] dispatch-wave --persona P [--mode M] --jobs-file F [--epic E] [--wave K] [--role R] [--wait]` starts one `dispatch` child per job and waits for all of them. The jobs file is a JSON array of `{slot, task, prompt_file, cwd, log}`; each child resolves the persona from its own `cwd`. The output is one JSON document with `concurrency` and a `results` entry per slot; exit code `0` means every job finished, `2` means a child stopped on a quota, `1` anything else. A persona that resolves to `agy` with an empty pool runs its jobs one after another.
- **Termination**: a signal sent to `dispatch-wave` is forwarded to its children, and a worker started by `dispatch`, pooled or direct, is stopped with its process group on SIGTERM (exit `128` plus the signal number).
- **Where it is named**: step 1 of `skills/dev-implementation/SKILL.md`, rule 5 of the `scripts/resume_context.py --emit-prompt implement` text and `skills/dev-lifecycle/references/handoff-template.md`.

---

## Shared test state in pool slots

- **Why**: slot worktrees isolate checkout, venv and caches, not a test database, a fixed port or a temp path. Two workers running the same suite at the same time can corrupt each other's state.
- **The lock**: in a pool slot, the `RED`, `GREEN`, `REGRESSION` and `TIER-C` rows of `run_task_checks.py` run one at a time per repository. The lock is `test-state-<key>.lock` in the heavy-slot lock directory, shared by every worktree of the repository, taken before the host heavy slot and never waited for while holding one. `TIER-B` and `MEASURE` rows and the quality runner are not affected.
- **Settings**: `"test_state_isolation": "slot"` in `.agents/quality/check_quality.json` opts a project out; `D3NEXUS_TEST_STATE_LOCK=0` turns the lock off and `=1` forces it. Under `VERIFY_SH_ACTIVE=1` or pytest it is off unless `D3NEXUS_LOCK_DIR` or `D3NEXUS_TEST_STATE_LOCK` is set.
- **Worker rule**: the new section "Shared Test State in Pool Slots" in `skills/dev-implementation/references/worker-execution-rules.md` tells a worker that a test command it types by hand is not locked and that shared state must be keyed on `D3NEXUS_SLOT` or `D3NEXUS_WORKTREE_ID`.

---

## Wait telemetry and host tuning

- **Telemetry**: a capability that took a host heavy slot records `slot_wait_seconds` and `host_load_wait_seconds` on its check in the provider result and on its step in `.devtool/state/quality_active.json`. `run_task_checks.py` records `slot_wait_seconds` and `test_state_wait_seconds` on each row of the task evidence JSON. The provider-result fields are optional, and none of the values enters a verdict, hash or fingerprint.
- **`scripts/host_tuning.py report`**: prints the host's cores and memory pressure, then from the recorded runs the share of each capability's time spent waiting, the waits per task row and how much of an epic's wall time had two workers running. Under 2% is labelled not a bottleneck, 10% or more a candidate for tuning.
- **`scripts/host_tuning.py bench`**: times one command per value, alternating the values run by run and starting each run only when the 1-minute load is at most 0.4 times the core count (`--max-load`). A run that starts on a busy host is flagged noisy. `{value}` in the command, or `--env VAR`, is replaced by the value.
- **Guide**: `skills/quality_check/references/gate4-speed-guide.md` gains "Tuning a new host" and a description of the test-state lock and the new fields.

---

## Other changes

- **Dart test attribution** (`result_reports.py`): the Dart JSON reporter parser prefers `root_url` over `url`, so a `testWidgets` case is attributed to its suite file instead of `widget_tester.dart`.

---

## Key Highlights

### 1. Parallel Wave Dispatch (`parallel_dispatch`, merge `65d907c6`)
- **Result**: a real wave of two `claude` workers in a throwaway repository started both within 2 ms and ran together in 19.0 s. Their test rows ran back to back and the second waited 5.07 s on the lock; with `D3NEXUS_TEST_STATE_LOCK=0` the rows overlapped and the wave took 14.8 s. The tasks were trivial.
- **Entry points**: `scripts/dev_config.py`, `scripts/agy_dispatch.py`, `skills/dev-implementation/resources/scripts/run_task_checks.py`, `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`.

### 2. Host Tuning (`host_tuning`, merge `0f6a8534`)
- **Result**: a repeatable way to choose worker counts on a new machine. On the 14-core workstation, a sweep of the pytest-xdist worker count of one consumer repository gave medians of three runs of 210 s, 153 s, 126 s, 115 s, 104 s and 103 s for 4, 6, 8, 10, 12 and 14 workers; that repository's own manifest, not the kit, carries the chosen value.
- **Entry points**: `scripts/host_tuning.py`, `skills/quality_check/references/gate4-speed-guide.md`.

---

## Known limitations

- **`dispatch-wave` was run for real only with two `claude` workers on trivial tasks.** It has not run a full epic wave with `sync`, `finalize-slot` and review, and not against `agy`. Ctrl-C on a real run is untested, and a `dispatch` child killed with SIGKILL can still orphan its worker.
- **The test-state lock covers rows run by `run_task_checks.py`.** A test command a worker types by hand is not locked.
- **Deferred until after Web V1.0**: rolling refill of a freed slot, `--pool-size 3`, the pool counter and heartbeat fix, and the rest of the wait telemetry (queue time in the dispatch ledger, concurrency in `token_report.py`).
- **`host_tuning.py report` has nothing to say** until a few Gate 4 runs and one epic wave have been recorded on that machine. A worker count found by `bench` holds for that host and that suite only.
- **Two kit acceptance tests start a full `verify.sh`** (`tests/test_token_throttling_acceptance.py`, `tests/test_ohk_docs_and_acceptance.py`): do not run them by hand on a busy host.

---

## Verifications & Quality Gates Passed

- `bash scripts/verify.sh --full`: **173 test suites PASS** in `111.81s` (`PASS — safe to publish`), run on `main` at `0f6a8534` with these notes.
- `parallel_dispatch`: 101 new tests (48 dispatch-wave, 29 test-state lock, 24 wait telemetry); Gate 4 `PASS` on the feature branch before merge.
- `host_tuning`: 20 new tests; Gate 4 `PASS` on the feature branch before merge (126 s).

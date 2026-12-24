---
id: "task_07_wave_start_and_end"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_truthfulness"
dueDate: null
created: "2026-12-24T09:00:00Z"
modified: "2026-12-24T15:37:48Z"
completedAt: "2026-12-24T15:37:48Z"
labels: ["feature", "concurrency"]
order: "a07"
review_tier: "full"
---

# Task 07: Wave Start and End

Epic: [dispatch_truthfulness](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)

## Requirement Analysis

A wave tells the orchestrator nothing before its slowest slot ends, starts on any disk above 5 GiB, and a slot reset ignores a worker that still runs in it (Units 3, 5 and 7 of the spec, decision D3 option 2):

1. **One line per slot** on stderr at the moment its worker ends. Stdout stays one JSON document.
2. **A disk estimate**: the need of a slot is the size of the caches that the pool copies, times 1.25, minus what the slot has already built (`[SE-04]`). The wave is refused when one slot does not fit above the floor, and warned when not all fit.
3. **One function** decides for `dispatch-wave` and for the lifecycle runner.
4. **A slot reset and the start of the pool** end an orphan first and refuse a slot whose lock is held (`[SE-02]`).

This task carries `LCD-2` (the estimate rests on one project) and uses the records of `LCD-3`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/wave_disk.py` (new)
- `scripts/dev_config.py`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py` (amend) — it lies outside `tests/`, so the shared fixture is not loaded; it sets the lock and worker folders itself, because a slot reset now takes the lock
- `tests/test_dtf_wave_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_truthfulness/dispatch_truthfulness.md`
- `.devtool/epic/dispatch_truthfulness/bdd_scenarios.md`
- `.devtool/epic/dispatch_truthfulness/2026-12-24-dispatch-truthfulness-design.md`
- `scripts/_worktree_storage.py`
- `scripts/_worker_records.py` (new)
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The size of a file, not its share of the disk, is counted: an APFS copy takes no space until it is rebuilt, and the estimate is about the rebuilt state.
- A slot that has built once keeps its cache. Without subtracting that part, every later wave would be refused for space it does not need. A real `target` folder of 13.9 GB was measured in 2.1 seconds.
- `git reset --hard` in a slot with a live worker is the collision that the checkout lock exists for, so the reset takes the same lock.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `2bdb4ccb`; an earlier task may have moved them, the symbol names stay):
  - `scripts/dev_config.py`: `_WaveChild` (`L2491-L2500`), `_start_wave_child` (`L2657-L2672`), `_reap_wave_child` (`L2675-L2681`), `cmd_dispatch_wave` (`L2766-L2826`).
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py`: `init_slots` (`L1098-L1217`), `sync_slot` (`L1383-L1468`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: `_check_disk_budget_stop` (`L2154-L2164`), `_sync_slot_idle` (`L4756-L4791`), `_init_pool_slots` (`L4907-L4941`), `_sync_slot_for_task` (`L4971-L5001`), the ready queue call (`L5293-L5295`), the wave call (`L5609-L5612`).
  - `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`: the module level after the imports (`L1-L30`); the new functions go before `WorkerPoolNamingTests` (`L32`).
- **Downstream Callers**: `dispatch-wave` is started by the orchestrator; `sync_slot` and `init_slots` by the runner and the pool CLI. Suites: `tests/test_pwd_dispatch_wave.py`, `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_lifecycle_runner.py`, `tests/test_lfwh_runner_worktree_and_release_integration.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`, `tests/test_ohk_worktree_and_pool.py`, `tests/test_phase1b_pool_and_envelopes.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_v142_pool_and_rust_cache.py`, `tests/test_dspf_pool_slug_and_observations_integration.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: DTF-HP-07, DTF-EC-07, DTF-ST-07, DTF-AR-07, DTF-FR-07

```gherkin
Scenario: [DTF-HP-07] [Tier C - Integration] a wave reports each slot at the moment it ends
Given a wave file with two jobs, where the stub of slot 1 prints "Done." at once and the stub of slot 2 waits until a marker file exists
When "dev_config.py dispatch-wave --epic demo_epic --wave 1" runs, and the test creates the marker file only after it has read a line for slot 1 from stderr
Then that line matches "[dispatch-wave] slot=1 task=task_01_a exit=0 status=ok elapsed=<n>s log=<path>", stderr later holds a line for slot 2, and stdout is one JSON document with two results

Scenario: [DTF-EC-07] [Tier C - Integration] the need of a slot is the cache size times 1.25 minus what the slot has built
Given an epic worktree whose ignored folder "target" holds 4000 bytes, a slot 1 with an unchanged copy of it, a slot 2 whose copy holds one more file of 1000 bytes, and a slot 3 without a copy
When "wave_disk.slot_need_bytes" runs for the three slots and for the checkout, then for slot 1 with "D3NEXUS_DISK_SLOT_GB" set to "2", "0" and "many"
Then the needs are 5000, 4000, 5000 and 0 bytes, then 2 GiB, 0 bytes and 5000 bytes, and the last call prints one warning that contains "D3NEXUS_DISK_SLOT_GB"

Scenario: [DTF-ST-07] [Tier C - Integration] a slot reset ends an orphan first and refuses a slot in use
Given the slot with a record of a live process whose supervisor is dead, in a second case a slot whose checkout lock is held, and in a third a slot whose orphan "terminate_process_tree" reports as surviving
When "manage_worker_pool.py sync --slot 1 --task task_02_x --status working" runs in each case, and "LifecycleRunner._init_pool_slots" runs in the first case with a fresh orphan
Then the first command exits 0, its stderr contains "ended orphan worker" and the process has ended; the second and third exit 1 with "SLOT_BUSY" and leave the files of the slot as they were; and the orphan has ended after "_init_pool_slots"

Scenario: [DTF-AR-07] [Tier C - Integration] the wave command and the runner decide with the same function
Given the epic worktree and slot 1 of DTF-EC-07 and a disk reader that reports a free space of 5 GiB plus 4000 bytes
When "wave_disk.check_wave_disk" runs for slot 1, "dev_config.cmd_dispatch_wave" runs with one job in slot 1, and "LifecycleRunner._check_disk_budget_stop" runs with slot 1
Then the function returns the status "BLOCK", the command returns 1 and prints the message of the function as "reason", and the runner halts with "LOW_DISK_SPACE" and a decision that contains the same message

Scenario: [DTF-FR-07] [Tier C - Integration] a wave that cannot fit starts nothing, one that fits in part warns, and an unknown size falls back to the floor
Given a wave of two jobs whose slots need 5000 bytes each, and three disk states: free space of the floor plus 4000 bytes, of the floor plus 6000 bytes, and of the floor plus 1 byte with a cache folder that cannot be measured
When "dev_config.cmd_dispatch_wave" runs in each state with a spawn function that counts its calls
Then the first returns 1, spawns nothing and prints one JSON document with "status" equal to "low_disk" and "results" equal to []; the second spawns two children and prints one warning that contains "not all slots fit"; the third spawns two children and prints one warning that contains "could not be measured"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_wave_integration.py::test_dtf_hp_07_wave_reports_each_slot_at_the_moment_it_ends` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_wave_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pwd_dispatch_wave.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_lifecycle_runner.py tests/test_lfwh_runner_worktree_and_release_integration.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py tests/test_ohk_worktree_and_pool.py tests/test_phase1b_pool_and_envelopes.py tests/test_plq_worker_pool_polyglot.py tests/test_v142_pool_and_rust_cache.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_pool_slug_and_observations_integration.py tests/test_trc_worker_pool_triage.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/wave_disk.py scripts/dev_config.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_dtf_wave_integration.py && ruff format --check skills/dev-implementation/resources/scripts/wave_disk.py scripts/dev_config.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_dtf_wave_integration.py && mypy skills/dev-implementation/resources/scripts/wave_disk.py scripts/dev_config.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_dtf_wave_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtf-task-07.xml tests/test_dtf_wave_integration.py` | exit 0; results build/test-results/dtf-task-07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`dev_config._announce_wave_child`)**: writes `[dispatch-wave] slot=<n> task=<task> exit=<code> status=<status> elapsed=<seconds>s log=<log>` to stderr in one `write` call and flushes. `status` is the `status` of the child's JSON, `launch_failed` when the child did not start, else `unknown`; `elapsed` is a whole number from `time.monotonic()`. `_start_wave_child` calls it on its `OSError` path and `_reap_wave_child` at its end. `_WaveChild` gains `started_mono: float = 0.0`.
- **New contract (`wave_disk.py`)**: imports `_stack_lifecycle_registry` by name and `_worktree_storage` through it.
  - `slot_need_bytes(slot: Path, *, env: Mapping[str, str] | None = None) -> int`: `0` when the folder name is not `<epic>-slot-<n>` or the epic worktree beside it is missing. `D3NEXUS_DISK_SLOT_GB` replaces the estimate (GiB, `0` turns it off); a value that is not a number of at least 0 gives one warning with its name and is ignored. Else: for each mount of `PoolWorkspaceStrategy.resolve_mounts(epic worktree)` whose mode is not `symlink`, and each folder that `_expand_rule_paths` finds and `_is_untracked_and_gitignored` confirms, `size` adds the length of every regular file, and `own` adds the length of every regular file in the same folder of the slot whose length or `mtime_ns` differs from, or that is missing in, the epic worktree. The result is `max(0, int(size * 1.25) - own)`. Links are not followed. A folder that cannot be read raises `OSError`; a file that vanishes during the walk is skipped.
  - `check_wave_disk(slots: Sequence[Path], *, env=None, disk_usage=None) -> WaveDisk`: `WaveDisk` is a frozen dataclass with `status` (`OK`, `WARN`, `BLOCK`), `message` and `free_bytes`. `disk_usage` is looked up as `shutil.disk_usage` at call time. The result holds exactly one message, chosen in this order: a `BLOCK` of `check_disk_budget(slots[0])`, returned before anything is measured; a `BLOCK` or `WARN` of the estimate, which replaces a `WARN` of the floor (free space below `D3NEXUS_DISK_WARN_GB`, 15 GiB by default); the `WARN` of the floor; else `OK` with an empty message. With `floor = min_gb * 1024**3`: free space below `floor + max(needs)` is `BLOCK` with a message that contains `one slot needs`; below `floor + sum(needs)` it is `WARN` with `not all slots fit`; both name the free, needed and floor sizes in GiB and `D3NEXUS_DISK_SLOT_GB`. An `OSError` while measuring gives a `WARN` whose message contains `could not be measured`, followed in the same line by the message of the floor when that is a `WARN`.
- **Source (`dev_config.py:2766-2795`)**: in write mode, after `_wave_concurrency` and before any child starts, `check_wave_disk([Path(job.cwd) for job in jobs])` runs. `BLOCK` prints one JSON document with `epic`, `wave`, `status` `"low_disk"`, `reason` and `results` `[]` and returns `1`. `WARN` prints its message to stderr.
- **Source (`lifecycle_runner.py:2154-2164`)**: `_check_disk_budget_stop` gains `slots: Sequence[Path] = ()`. Without slots it behaves as today. With slots it uses `check_wave_disk(slots)`; `BLOCK` halts through `_halt_low_disk`, which reads only `.message`. The ready queue passes the slots of `ready_batch`, and the wave loop the slots `1..len(pending_batch)`. The two calls before the pool exists pass none.
- **New contract (`real_home`)**: `sweep_slot_orphans`, `init_slots` and `sync_slot` take a keyword parameter `real_home: Path | None = None` and pass it to `checkout_guard`. The runner passes `self.config.real_home` in all three places that call them, `_init_pool_slots`, `_sync_slot_for_task` and `_sync_slot_idle`, as `ModelDispatcher.dispatch` does, so one checkout never has two lock files. It passes the keyword to `init_slots` and `sync_slot` only when the function accepts it, by the signature test that `_sync_slot_for_task` uses for `runner_pid` (tests pass small stand-ins). The command line passes nothing.
- **New contract (`manage_worker_pool.sweep_slot_orphans(repo_root: Path, epic_dir: str, pool_size: int, *, real_home: Path | None = None) -> None`)**: enters and leaves `_worker_records.checkout_guard(slot_path, real_home=real_home)` for every slot folder that exists. `CheckoutBusy` becomes `PoolError(f"SLOT_BUSY: slot {slot}: {exc}", code="SLOT_BUSY")`. `init_slots` calls it before its lock and block check. `_worker_records` is imported by name beside `_slot_snapshot`.
- **Source (`manage_worker_pool.py:1427-1468`)**: with `reset_worktree` and the status `working` or `idle`, `sync_slot` runs the block check, the save and the reset inside `checkout_guard(slot_path, real_home=real_home)`, with the same `SLOT_BUSY` error. Calls that do not reset take no lock.
- **Source (`lifecycle_runner.py:4907-4941`)**: `_init_pool_slots` calls `sweep_slot_orphans` before `_find_preserved_failed_slot`, when the pool module has it (tests pass small stand-ins). `SLOT_BUSY` is recorded in `last_error` like `SLOT_PRESERVED_FAILED`, and the method returns `False`. The callers of `_sync_slot_for_task` already record any exception.
- **Amended test (`test_manage_worker_pool.py`)**: the file is a `unittest` module, so `setUpModule` sets `D3NEXUS_LOCK_DIR` and `D3NEXUS_WORKER_DIR` to a temporary folder and `tearDownModule` restores both. No test function changes.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_dtf_hp_0N_...`) and in its docstring (`[DTF-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). Sizes in the suite are bytes. `D3NEXUS_DISK_MIN_GB` is removed from the environment, `shutil.disk_usage` is replaced with `monkeypatch`, and no test fills a disk. `DTF-HP-07` reads stderr of the command line by line.

## Definition of Done

- [x] A line for each slot appears when its worker ends, before the other slot ends, and stdout stays one JSON document (V2) — exit 0, 12 passed (`test_dtf_hp_07_...`)
- [x] The need of a slot is the cache size times 1.25 minus what the slot has built; the override and its `0` work (V2) — exit 0, 12 passed (`test_dtf_ec_07_...`)
- [x] A wave is refused when one slot does not fit, warned when not all fit, and falls back to the floor when the size is unknown; each result prints one message (V2) — exit 0, 12 passed (`test_dtf_fr_07_...`)
- [x] `dispatch-wave` and the runner use the same function (V2) — exit 0, 12 passed (`test_dtf_ar_07_...`)
- [x] A slot reset and the start of the pool end an orphan first and refuse a slot in use with `SLOT_BUSY` (V2) — exit 0, 12 passed (`test_dtf_st_07_...`)
- [x] The suites of the callers pass (V3, V4, V5) — V3 exit 0, V4 exit 0, V5 exit 0
- [x] The static checks pass on the files of this task (V6) — exit 0 (ruff check, ruff format --check, mypy)
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/dtf-task-07.xml` (V7) — exit 0, 12 tests, 0 failures

## Dependencies & Blockers

- Blocked by: [Task 05](../../epic/dispatch_truthfulness/task_05_save_work_before_reset.md)
- Blocked by: [Task 06](../../epic/dispatch_truthfulness/task_06_allowed_files_check.md)

## References & Rollback

- Reference HLD: [dispatch_truthfulness.md](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/dispatch_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

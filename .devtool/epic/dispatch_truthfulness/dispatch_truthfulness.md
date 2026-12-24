# Dispatch Truthfulness High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Findings Verified Before Design](#findings-verified-before-design)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Least-Confident Decisions](#least-confident-decisions)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Observations Addressed](#observations-addressed)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `dispatch_truthfulness`
- **Status**: In Progress
- **PIC**: `danhdue`
- **Target release**: `d3nexus` `v1.48.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Dispatch Truthfulness Design](2026-12-24-dispatch-truthfulness-design.md)
- **Change kind**: feature
- **Design model**: `claude-opus-5-6`

## Background

The orchestrator acts on what a worker dispatch reports. The source spec found eight ways in which that report is wrong, late or missing: a worker that did nothing counts as `ok`; a refused reviewer sends the implementer back to work; a finished slot stays hidden until the wave ends; a profile that takes over repeats finished steps; a wave starts on a disk that cannot hold it; the only way out of a halted slot destroys its work; a worker whose supervisor was killed keeps writing; and nothing compares the changed files with `Allowed files`.

Role 1.0 approved Gate 1 on 2026-12-24 with D1 = 3 (save the work before a forced reset), D2 = 1 (the next dispatch ends an orphan) and D3 = 2 (refuse a wave when one slot does not fit, warn when not all fit).

## Goals and Non-Goals

### Goals

1. **An answer or a failure**: a run without an answer ends as `no_output` with the reason, on all three launch paths. `--require-json` adds `no_summary`.
2. **The reviewer is asked again**, not the implementer, and a refused external reviewer is followed by the next candidate.
3. **A slot is reported when it ends**, and a wave starts only on a disk that can hold it.
4. **A takeover keeps what has passed** through a resume note and a receipt check.
5. **Unfinished work survives a forced reset** and reaches the next worker on the task.
6. **An orphan is ended** before a new worker, a slot reset or a new pool uses its checkout.
7. **Changed files are compared with `Allowed files`** after each write dispatch.

### Non-Goals

- No off switch for the agy permission flag (decision of 2026-12-23), no detection of writes outside the checkout, no watchdog process, and no resume inside a preserved slot.
- No change to the `SCOPE` row of `run_task_checks.py`, to `--min-free-disk`, or to the model fallback rules.
- No automatic retry of a write worker, and no automatic deletion of saved refs.
- No project-specific host checks before a wave (observation 2551), and no detection of a worker that waits on a login error (observation 2522).

## Findings Verified Before Design

Line numbers refer to `main` at `2bdb4ccb`. A throwaway prototype of all eight units ran against 187 existing test files; it is not part of the epic.

### Finding 1: There Is a Third Launch Path

The spec names two places that return `ok`, both in `scripts/agy_dispatch.py`. The lifecycle runner starts `claude`, `codex` and `kiro` itself (`ModelDispatcher.dispatch`, `lifecycle_runner.py:1319-1556`) and reaches neither. Without a change there, Units 1, 7 and 8 would not apply to a runner epic whose programmer is not `agy`.

### Finding 2: A Slot Reset Ignores a Live Worker

`sync_slot` runs `git reset --hard` and `git clean -fd` (`manage_worker_pool.py:1444-1468`) without a look at the checkout lock. It is the first step on a slot after a crash, so it can hit an orphan before any dispatch does.

### Finding 3: Tests Use the Lock Folder of the Host

`resolve_persona_lock_dir` falls back to `~/.d3nexus` unless `D3NEXUS_LOCK_DIR` is set, and the shared fixture does not set it. With worker records in the same folder, a test could end a process of the host. Two suites run outside the fixture: `tests/test_lifecycle_runner.py` (`unittest`) and `test_manage_worker_pool.py` (outside `tests/`).

### Finding 4: A Built Slot Must Not Be Counted Twice

The estimate of the spec is the cache size times 1.25. A slot keeps its cache between waves, so a second wave would be refused for space that it already holds. Files that a build wrote differ in length or time from the epic worktree, which an APFS copy preserves. Measuring a real `target` folder of 13.9 GB took 2.1 seconds.

### Finding 5: What the Existing Tests Pin

Of the 187 files, three hold tests that need a change (eight cases). The shared fixture and two suites outside it need isolation. The list is `[SE-05]`. No test pins the halt messages, the plan-mode note, or the reason for a missing verdict.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1["Wave 1 (task_01)"]
        ANSWER["_dispatch_answer.py: answer check, refusal text, read-only rule"]
        PATHS["three launch paths + test isolation"]
    end

    subgraph W2["Wave 2 (task_02, task_03)"]
        EXTERNAL["run_external_review.py: prohibition, permission_denied_plan_mode"]
        REASK["lifecycle_runner.py: reviewer asked again"]
    end

    subgraph W3["Wave 3 (task_04, task_05)"]
        RECORDS["_worker_records.py: records, orphans, checkout_guard"]
        SAVED["_slot_snapshot.py: saved work, note in the brief"]
    end

    subgraph W4["Wave 4 (task_06)"]
        SCOPE["dispatch_scope.py: Allowed files check"]
    end

    subgraph W5["Wave 5 (task_07, task_08)"]
        WAVE["wave_disk.py, dispatch-wave lines, slot reset under the lock"]
        REUSE["resume note, --reuse-receipt-since"]
    end

    subgraph W6["Wave 6 (task_09)"]
        TEXTS["skill texts, verify.sh section 64, CHANGELOG, acceptance"]
    end

    ANSWER --> PATHS
    PATHS --> EXTERNAL
    PATHS --> REASK
    EXTERNAL --> SAVED
    REASK --> RECORDS
    RECORDS --> SCOPE
    SAVED --> SCOPE
    SCOPE --> WAVE
    SCOPE --> REUSE
    EXTERNAL --> TEXTS
    WAVE --> TEXTS
    REUSE --> TEXTS
```

One write dispatch after this epic:

```mermaid
sequenceDiagram
    participant O as orchestrator
    participant D as dev_config dispatch
    participant G as _worker_records
    participant S as dispatch_scope
    participant W as worker
    O->>D: dispatch in write mode, epic, task
    D->>G: checkout_guard(cwd)
    alt lock held, or an orphan survives
        G-->>D: CheckoutBusy
        D-->>O: slot_busy, exit 1
    else lock taken, orphans ended
        G-->>D: guard held until the end
    end
    D->>S: plan_scope: list and tree before
    D->>W: start, then write the worker record
    W-->>D: exit code, stdout, stderr
    D->>D: classify_answer: ok, no_output or no_summary
    D->>S: check_scope: tree after
    S-->>D: paths outside the list
    D-->>O: one JSON with status, reason, scope, report
```

## Feature Maintenance Map

| Subsystem | Canonical Entry Point | Key Functions / Rules |
|---|---|---|
| Answer check | `scripts/_dispatch_answer.py` | `classify_answer`, `refusal_line`, `failure_report`, `AGY_READ_ONLY_RULE`; the only non-test module that knows the refusal text |
| Dispatcher | `scripts/agy_dispatch.py` | `run_on_pool` under `_ledgered` and `_scope_checked`; `_resume_note`; fields `scope` and `scope_note` of `DispatchResult` |
| Dispatch commands | `scripts/dev_config.py` | `dispatch`, `dispatch-wave`; `--require-json`, `--allowed`; `_announce_wave_child` |
| Runner launch path | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `ModelDispatcher.dispatch` around `_dispatch_direct`; the reviewer loop in `_execute_single_task`; `_check_disk_budget_stop(slots=...)` |
| Worker records | `scripts/_worker_records.py` | `checkout_guard`, `end_orphans`, `write_record`, `remove_record`; folder `~/.d3nexus/workers/`, `D3NEXUS_WORKER_DIR` |
| Saved work | `scripts/_slot_snapshot.py` | `save_work`, `saved_refs`, `worktree_tree`; refs `refs/d3nexus/saved/<epic>/<task>/<time>` |
| Pool | `skills/dev-implementation/resources/scripts/manage_worker_pool.py` | `sync_slot`, `init_slots`, `sweep_slot_orphans`; codes `SLOT_BUSY`, `SLOT_SAVE_FAILED`, `SLOT_PRESERVED_FAILED` |
| Allowed files check | `skills/dev-implementation/resources/scripts/dispatch_scope.py` | `plan_scope`, `check_scope`, `find_task_file` |
| Disk estimate | `skills/dev-implementation/resources/scripts/wave_disk.py` | `slot_need_bytes`, `check_wave_disk`; `D3NEXUS_DISK_SLOT_GB`, `D3NEXUS_DISK_MIN_GB` |
| External review | `skills/dev-implementation/resources/scripts/run_external_review.py` | `_execute_candidate`, `classify_review_attempt`; kind `permission_denied_plan_mode` |
| Receipt reuse | `skills/quality_check/resources/scripts/verify_polyglot_registry.py` | `receipt_reuse_failure`; `--reuse-receipt-since` |
| CI registry | `scripts/verify.sh` | Section `"64"` entries in `SUITES` |

Troubleshooting: read `status`, then `reason`, then `scope` and `scope_note` of the dispatch JSON. `slot_busy` with `another write-mode dispatch holds this checkout` means a live writer; `orphan worker <pid> could not be ended` means a process that ignores the signals, and its record in the workers folder names the epic, task and slot. A wave that is refused with `low_disk` names the need of one slot and the variable that replaces the estimate. Work that a reset removed is listed by `git for-each-ref refs/d3nexus/saved/`.

## Module Contracts and Interfaces

The full contracts are in the tasks. This is the surface that more than one task uses:

1. **`_dispatch_answer.classify_answer(out, err, *, require_json=False) -> (status, reason)`** (`task_01`): `ok`; `no_output` with `permission_denied` or `empty_reply`; `no_summary` with `no_json_object`. `refusal_line(*streams)` and `AGY_READ_ONLY_RULE` serve `task_02`.
2. **`run_on_pool(..., require_json=False, allowed=())`** (`task_01`, `task_06`): new statuses `no_output`, `no_summary` and `scope_violation`, all with exit code `1`. A caller that passes neither keyword sees only the blank-answer rule and the check against the task file.
3. **`_worker_records.checkout_guard(cwd, *, real_home)`** (`task_04`): a context manager that takes the lock file of today's `dispatch` for the checkout, ends orphans and yields. It raises `CheckoutBusy`. Users: `cmd_dispatch`, `ModelDispatcher.dispatch`, `sync_slot`, `sweep_slot_orphans`. The lock is never taken twice in one call chain: a slot reset never runs inside a dispatch.
4. **`_slot_snapshot.worktree_tree(root, exclude=()) -> str`** (`task_05`): the tree id of a checkout, built in a temporary index. `task_06` compares two of them.
5. **`ModelDispatcher.dispatch`** (`task_01`, `task_04`, `task_06`): the public method keeps its signature and its `(exit code, stdout, stderr)` result. `_dispatch_direct` holds the body of today. Around it, in this order: lock and orphans, plan of the scope check, launch, answer check, scope check.
6. **`DispatchResult`** (`task_06`): `scope` (`ok`, `violation`, `not_checked`, or `None` for a read-only run) and `scope_note`, both at the end with a default, so every existing constructor call stays valid.
7. **Messages that a caller may match**: `[dispatch-wave] slot=<n> task=<task> exit=<code> status=<status> elapsed=<n>s log=<path>`; `saved: <ref>`; `outside Allowed files: <path>`; `ended orphan worker <pid>`; `warning: dropped worker record <pid>: start time changed`; `receipt not reused: <code>`.

## Least-Confident Decisions

### LCD-1: A Blank Answer Is Always a Failure

- **Assumption**: No CLI ends a successful run with a blank stdout. The 793 successful logs of one host hold no such run apart from the two refusals; `kiro` is hardly in them.
- **If wrong**: A worker that did its job is reported as `no_output`, first seen as a stopped wave whose slot holds finished work. The slot keeps the work. A check of the host's dispatch logs before Gate 5 (`task_09`) looks for such a run. If it finds one, stop at Gate 5 and take the blank-answer rule of `task_01` out before the landing.
- **Tasks**: `task_01_answers_and_empty_replies.md`, `task_09_skill_texts_and_acceptance.md`

### LCD-2: The Cache Size Predicts What a Slot Builds

- **Assumption**: A slot grows to at most 1.25 times the copied caches of the epic worktree, and a file that a build wrote differs in length or time from its original. Both rest on one Rust project.
- **If wrong**: A wave is refused that would have fitted, or starts and fills the disk. The message names `D3NEXUS_DISK_SLOT_GB`, which replaces the estimate.
- **Tasks**: `task_07_wave_start_and_end.md`

### LCD-3: Process Id and Start Time Identify a Worker

- **Assumption**: No other process gets the id of a recorded worker within the same second, and the text of `ps -o lstart=` stays equal for one process under a fixed locale and time zone.
- **If wrong**: In the first case a foreign process of the same user is ended; in the second an orphan is never recognised and its record is dropped, with a warning on stderr that names the process id.
- **Tasks**: `task_04_worker_records_and_orphans.md`, `task_07_wave_start_and_end.md`

## Impact Analysis

- **Upstream Git Conflict Analysis**: `CLEAN` against `main` (`2bdb4ccb`); no other epic is in flight in this repository. Epic C edits some of the same scripts and starts after this one lands.
- **Downstream Callers**:
  - `run_on_pool`: `scripts/dev_config.py`, `lifecycle_runner.py`; `tests/test_fpg_agy_dispatch.py`, `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_lte_headless_flags.py`, `tests/test_phase3_watchdog_se12_and_c7.py`.
  - `dispatch-wave`: `tests/test_pwd_dispatch_wave.py`, `tests/test_urc_dev_config_cli.py`.
  - `ModelDispatcher`: `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_trc_runner_and_acceptance.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
  - `sync_slot`, `init_slots`: the runner; `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_dspf_pool_slug_and_observations_integration.py`, `tests/test_lfwh_runner_worktree_and_release_integration.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`.
  - `classify_review_attempt`: `tests/test_rpe_review_exhaustion.py`, `tests/test_mrtr_cross_family_routing_integration.py`, `tests/test_erif_runner_isolation_and_preflight_integration.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`.
  - `verify_polyglot_registry.main`: `tests/test_vlh_rebind_critic_metadata_integration.py`, `tests/test_vint_gate4_binding_integration.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_g4t_pre_review_gate.py`.
- **Pinned outputs found before BDD authoring**:
  - `tests/test_awso_worktree_gc_and_disk_guard.py` copies a part of the kit and runs the pool script from it. A sibling that is loaded by file path is missing there, so `manage_worker_pool.py` imports `_slot_snapshot` and `_worker_records` by name.
  - The same suite replaces `check_disk_budget` on the storage module and expects a halt before wave 2; `check_wave_disk` calls that function, so the test stays unchanged.
  - `tests/test_phase3_watchdog_se12_and_c7.py:675` replaces `_check_disk_budget_stop` on the runner; the new parameter has a default.
  - `tests/test_v142_task_contract_and_dispatch.py` pins that a process without prompt input gets `stdin=DEVNULL`, and counts processes; `_execute_launch` writes a record only when a worker owner is given.
  - `tests/test_assistant_orchestrator_handoff.py:103-117` pins the start of the dispatch commands in three prompts; `--require-json` goes to their end.
  - `tests/test_erif_e2e_acceptance_integration.py:1260` holds `skills/dev-implementation/SKILL.md` to 4470 words; it has 4285.
- **Static baseline on `main`** (the `TIER-B` rows are scoped to it): `ruff check` passes on every file that a task names. `ruff format --check` fails on `scripts/agy_dispatch.py`, `lifecycle_runner.py` and `run_external_review.py`. These three are left out of the format check only. `mypy` fails on one line of `manage_worker_pool.py` (`:4184`), which `task_05` clears as the first task that edits the file.
- **Cross-Platform Bridges**: none.

## Shared Contract Impact

None — self-contained feature (`shared-contracts/` does not exist in `ai-agent-tools`).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests/
Protected paths: .agents/quality/**, .devtool/epic/dispatch_truthfulness/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtf-epic.xml tests/test_dtf_answers_integration.py tests/test_dtf_external_review_refusal_integration.py tests/test_dtf_reviewer_asked_again_integration.py tests/test_dtf_worker_records_integration.py tests/test_dtf_saved_work_integration.py tests/test_dtf_scope_integration.py tests/test_dtf_wave_integration.py tests/test_dtf_receipt_reuse_integration.py tests/test_dtf_end_to_end_integration.py -> build/test-results/dtf-epic.xml

| Boundary | Task | Tier C1 Suite (`Needs: —`) |
|---|---|---|
| Empty answer, refusal, JSON requirement, on all three launch paths; test isolation (Unit 1) | Task 01 | `tests/test_dtf_answers_integration.py` |
| Tool prohibition on every agy prompt, attempt kind `permission_denied_plan_mode`, next candidate (Unit 2) | Task 02 | `tests/test_dtf_external_review_refusal_integration.py` |
| One more reviewer dispatch when a review holds no JSON, no implementer run (Unit 2) | Task 03 | `tests/test_dtf_reviewer_asked_again_integration.py` |
| Record per running worker, orphan ended before a write dispatch, one lock per checkout on all paths (Unit 7) | Task 04 | `tests/test_dtf_worker_records_integration.py` |
| Commit under `refs/d3nexus/saved/`, halt messages, note in the next brief (Unit 6) | Task 05 | `tests/test_dtf_saved_work_integration.py` |
| Tree snapshot around each write dispatch, `scope_violation`, `--allowed` (Unit 8) | Task 06 | `tests/test_dtf_scope_integration.py` |
| One line per ended slot, disk estimate per slot, slot reset under the checkout lock (Units 3, 5, 7) | Task 07 | `tests/test_dtf_wave_integration.py` |
| Note for the profile that takes over, `--reuse-receipt-since` on the quality runner (Unit 4) | Task 08 | `tests/test_dtf_receipt_reuse_integration.py` |
| Texts for the orchestrator, `scripts/verify.sh` section 64, change log, end-to-end acceptance | Task 09 | `tests/test_dtf_end_to_end_integration.py` |

## Verification Environment

- **Data Isolation**: every Tier C test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. The autouse fixture of `tests/conftest.py` sets `D3NEXUS_LOCK_DIR` and `D3NEXUS_WORKER_DIR` to folders that are unique for the test (`task_01`), so a test of an older suite cannot take a lock or read a record of the host.
- **Suites outside the fixture**: `tests/test_lifecycle_runner.py` runs under `unittest` and sets both variables in `setUpModule` (`task_04`). `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py` lies outside `tests/` and does the same (`task_07`).
- **Processes**: a worker is a stub on `PATH`, or the `launcher` argument. A test that starts a process ends it through its own process id, also when an assertion fails. No test starts a real agent CLI.
- **Forbidden live stores**: `~/.d3nexus/` of the host (locks, workers, leases, pool, password), the profile folders under `antigravity_homes/`, and the refs of the kit repository itself.
- **Live-Store Sentinel**: `DTF-AR-01` asserts that both folders lie under the base temporary folder of the test session before any task writes a record.
- **Disk**: `shutil.disk_usage` is replaced. No test fills a disk.
- **Required `Needs` Variables**: None; all suites are fast host Tier C1 suites.

## Comprehensive BDD Scenario Coverage

The 45 adversarial scenarios live in [bdd_scenarios.md](bdd_scenarios.md) with the unique prefix `DTF-` across the five dimensions (`HP`, `EC`, `ST`, `AR`, `FR`), one scenario per dimension for each of Tasks 01 to 09. The number of a scenario is the number of its task.

## Observations Addressed

| Observation | Outcome | Still open |
| :--- | :--- | :--- |
| 2495 | resolved | |
| 2494 | resolved | |
| 2459 | resolved | |
| 2455 | resolved | |
| 2499 | resolved | |

## Rollout Strategy and Mitigation

1. **Waves**: six waves with at most two tasks each. Task 05 uses nothing of Task 02; the edge only pairs it with Task 04 in one wave. Tasks 01, 03, 04, 06 and 07 edit the runner, and Tasks 01, 04, 06 and 08 the dispatcher, so they run one after another. The pairs 02 and 03, 04 and 05, and 07 and 08 share no file.
2. **The epic runs on the code it changes**: the installed kit dispatches the workers of this epic, so a new rule takes effect only after the plugin is updated. Until then the orchestrator keeps the rules of today.
3. **Before Gate 5, by Role 2.1**: the answer rule of `task_01` runs once over the dispatch logs of the host, by count only, and in one live dispatch for each CLI with quota. The Gate 5 item of `task_09` describes the check and its result.
4. **After landing, by Role 2.1**: `d3nexus obs-close-epic dispatch_truthfulness --base main`; close the backlog cards `task_03_recover_unfinished_work_in_preserved_slot` and `task_04_orphan_workers_after_supervisor_sigkill`; tick section 4 of the open-work checklist, with the items on the key `permission_denied_plan_mode` and on the agy permission flag.
5. **False alarms of the scope check**: a task whose `Allowed files` list has a gap now fails at dispatch. The report names the path and nothing is reverted, so the answer is an amended list and not a second run.
6. **Disk space of saved work**: a saved ref keeps its objects until it is deleted. The output of the save prints the command that deletes it.
7. **Installed copies**: a plugin clone keeps the old behaviour until the next release. An older `dispatch` and a newer one use the same lock file name, so they exclude each other; the older one writes no record.
8. **Rollback of the code**: each task lands as its own commit. Reverting one task needs the revert of the later tasks that use its module: Task 01 is used by all, Task 04 by Tasks 06 and 07, Task 05 by Task 06. Saved refs and worker records are plain data and can stay.

## Kanban Tasks Breakdown

| Task | Wave | Scope | `Covers:` | `review_tier` |
|---|---|---|---|---|
| [Task 01](task_01_answers_and_empty_replies.md) | 1 | Empty answer, refusal, JSON requirement, on all three launch paths; test isolation (Unit 1) | `DTF-HP-01`, `DTF-EC-01`, `DTF-ST-01`, `DTF-AR-01`, `DTF-FR-01` | `full` |
| [Task 02](task_02_external_review_refusal.md) | 2 | Tool prohibition on every agy prompt, attempt kind `permission_denied_plan_mode`, next candidate (Unit 2) | `DTF-HP-02`, `DTF-EC-02`, `DTF-ST-02`, `DTF-AR-02`, `DTF-FR-02` | `standard` |
| [Task 03](task_03_runner_asks_the_reviewer_again.md) | 2 | One more reviewer dispatch when a review holds no JSON, no implementer run (Unit 2) | `DTF-HP-03`, `DTF-EC-03`, `DTF-ST-03`, `DTF-AR-03`, `DTF-FR-03` | `standard` |
| [Task 04](task_04_worker_records_and_orphans.md) | 3 | Record per running worker, orphan ended before a write dispatch, one lock per checkout on all paths (Unit 7) | `DTF-HP-04`, `DTF-EC-04`, `DTF-ST-04`, `DTF-AR-04`, `DTF-FR-04` | `full` |
| [Task 05](task_05_save_work_before_reset.md) | 3 | Commit under `refs/d3nexus/saved/`, halt messages, note in the next brief (Unit 6) | `DTF-HP-05`, `DTF-EC-05`, `DTF-ST-05`, `DTF-AR-05`, `DTF-FR-05` | `full` |
| [Task 06](task_06_allowed_files_check.md) | 4 | Tree snapshot around each write dispatch, `scope_violation`, `--allowed` (Unit 8) | `DTF-HP-06`, `DTF-EC-06`, `DTF-ST-06`, `DTF-AR-06`, `DTF-FR-06` | `full` |
| [Task 07](task_07_wave_start_and_end.md) | 5 | One line per ended slot, disk estimate per slot, slot reset under the checkout lock (Units 3, 5, 7) | `DTF-HP-07`, `DTF-EC-07`, `DTF-ST-07`, `DTF-AR-07`, `DTF-FR-07` | `full` |
| [Task 08](task_08_resume_note_and_receipt_reuse.md) | 5 | Note for the profile that takes over, `--reuse-receipt-since` on the quality runner (Unit 4) | `DTF-HP-08`, `DTF-EC-08`, `DTF-ST-08`, `DTF-AR-08`, `DTF-FR-08` | `full` |
| [Task 09](task_09_skill_texts_and_acceptance.md) | 6 | Texts for the orchestrator, `scripts/verify.sh` section 64, change log, end-to-end acceptance | `DTF-HP-09`, `DTF-EC-09`, `DTF-ST-09`, `DTF-AR-09`, `DTF-FR-09` | `full` |

## Spec Errata

- **[SE-01] The runner's own launch path is covered too**: Spec sections "Unit 1", "Unit 7" and "Unit 8". The spec names the two `ok` branches of the dispatcher. The lifecycle runner starts `claude`, `codex` and `kiro` itself (Finding 1), so `ModelDispatcher.dispatch` gets the answer check (`task_01`), the lock, records and orphan check (`task_04`) and the scope check (`task_06`).
- **[SE-02] A slot reset and the start of the pool look for orphans as well**: Spec section "Unit 7". The spec lists write dispatches and `--resume`. A slot reset can come first after a crash (Finding 2), so `sync_slot`, `init_slots` and the runner's pool start take the checkout lock, end an orphan, and refuse with `SLOT_BUSY` when a live dispatch holds the slot or the orphan survives (`task_07`).
- **[SE-03] Tests get their own lock and worker folders**: Spec section "Testing". Setting `HOME` and `REAL_HOME` in the new tests is not enough, because older suites would use the folders of the host (Finding 3). The new variable `D3NEXUS_WORKER_DIR` and the existing `D3NEXUS_LOCK_DIR` are set by the shared fixture and by the two suites outside it.
- **[SE-04] The disk estimate subtracts what a slot has already built**: Spec section "Unit 5". The need of a slot is the estimate minus the files in its caches that differ from the epic worktree, and never below zero (Finding 4). `D3NEXUS_DISK_SLOT_GB` replaces the whole figure. "One slot" is the slot of the wave with the largest need. A checkout that is not a slot needs nothing beyond the floor.
- **[SE-05] The list of existing tests that change is longer**: Spec section "Existing Tests That Change". Beside the five cases listed there: two lock tests of `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` remove `D3NEXUS_LOCK_DIR` (`task_01`); `test_trc_fr_03_unparseable_reviewer_output_fails_closed` expects one implementer run instead of two, because the reviewer is asked again (`task_03`); `tests/conftest.py` (`task_01`), `tests/test_lifecycle_runner.py` (`task_04`) and `test_manage_worker_pool.py` (`task_07`) gain isolation only. No assertion is weakened.
- **[SE-06] "No usable review" means a reply without a JSON object**: Spec section "Unit 2". A reply that holds JSON but names another commit or an unknown verdict keeps today's handling, and a dispatch that halts the run (quota, missing model, low disk) is not repeated.
- **[SE-07] The resume note follows a quota rotation in write mode only**: Spec section "Unit 4". A profile that does not offer the model did no work, and a read-only reviewer records no result. A run that the runner itself starts again after `quota_midrun` gets no note, because its files may have changed.
- **[SE-08] A record ends with the root process of the worker**: Spec section "Unit 7". The spec removes the record when the whole process tree is gone. The kit cannot see children that left the tree, so the record is removed when the root process has ended and the dispatcher has cleaned up its tree, as it does today.
- **[SE-09] Work is saved before every reset that would drop it**: Spec section "Unit 6". The spec saves for `--force-reset`. A reset without that option also drops work when the recorded status of the slot allows it, so the save has one condition only: the slot holds work.
- **[SE-10] The reason for an unchecked run has its own field**: Spec section "Unit 8". `scope: "not_checked"` comes with `scope_note`, so a caller does not have to search the report.
- **[SE-11] The entry of a refused reviewer is in the candidates log**: Scenario `DTF-ST-02`. The runner prints its list of tried candidates to stderr only when all of them are exhausted (`DTF-FR-02`). When a later candidate answers, the list is in the `*.candidates.log` file under `build/reviews/`. The scenario named stderr; no output of the runner changes.
- **[SE-12] An unreadable start time proves nothing**: Spec section "Unit 7". The kit reads a start time with `ps`, and that command can fail while the process runs. A supervisor or a worker counts as gone only when the system also reports that its process id does not exist. Otherwise the record stays and no process is ended.
- **[SE-13] Work of a slot without a task is saved as `unknown`**: Spec section "Unit 6". Task 05 first filed such work under the task that was about to start, and the brief of that task then named it as an unfinished attempt of its own. The ref now holds the task of the slot's heartbeat entry, else `unknown`; the `saved:` line still names it.
- **[SE-14] Two contract sentences changed by cross-model review round 1**: `task_01` and `task_04`. A fenced `json` block ends only at a fence that starts its own line, so a string value may hold three backticks; a block written on one line is not a summary any more. `write_record` gives its one warning when the start time of a running worker, or of the dispatcher, cannot be read; it stays silent when the worker has already ended.
- **[SE-15] The pool start keeps the slot locks until it has finished**: `task_07`, found by cross-model review round 2. `init_slots` entered and left the lock of each existing slot before its own work, so a worker could start while the caches were linked. It now holds the lock of every slot, also of a slot it is about to create, from the block check to the last heartbeat. `sweep_slot_orphans` stays for the runner's early check.

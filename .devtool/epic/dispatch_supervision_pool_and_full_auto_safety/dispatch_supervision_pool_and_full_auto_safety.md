# Dispatch Process-Tree Supervision, Pool Entitlement, Observation Sweep, and Full Auto Safety High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Least-Confident Decisions](#least-confident-decisions)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `dispatch_supervision_pool_and_full_auto_safety`
- **Status**: Design (Gate 2 Pending)
- **PIC**: `trananh`
- **Target release**: `d3nexus` `v1.47.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Dispatch Process-Tree Supervision, Pool Entitlement, Observation Sweep, and Full Auto Safety](2026-12-18-dispatch-supervision-pool-and-full-auto-safety-design.md)
- **Change kind**: feature
- **Design model**: `gemini-4-carbon-high`

## Background

Sub-Epic C1a (`external_review_isolation_and_failover`, `3c079eeb`) isolated external CLI design and code reviews inside detached worktrees, intentionally leaving the worker dispatch, pool orchestration, and interactive Full Auto safety plane (`C-B3-05`, `C-B3-06`, `#2443`, and the kit-side Pass 1 `observations` retention defect extracted from `#2091`) for Sub-Epic C1b. Sixteen open field observations (`#0025`, `#2039`, `#2056`, `#2112`, `#2123`, `#2124`, `#2221`, `#2228`, `#2234`, `#2349`, `#2360`, `#2361`, `#2363`, `#2414`, `#2428`, `#2443`) plus `#2091` and `#2442` identify five systemic reliability gaps:

1. **Orphaned `start_new_session=True` verification trees, false `900s` idle stalls, and dead-PID review worktrees (`Obs 2428, 2221, 2349, 2443`)**: `scripts/agy_dispatch.py` invokes `zsh -ic` without `setopt NO_MONITOR`, `run_task_checks.py:594` spawns verification rows with `start_new_session=True`, and `_terminate_process_group()` exits as soon as `proc.poll() is not None` without snapshotting or reaping descendant `PPID` trees before reparenting to `PID 1`, stranding `pytest` workers holding `test-state-*.lock`. Conversely, `_execute_launch()` refreshes `last_activity` on pipe bytes only, killing healthy buffered `agy` workers at `900s`; prose disk floors do not abort low-disk runs; worker `pkill` commands self-terminate as mystery `137`/`143` exits; and `SIGKILL` leaves dead-PID `*-review-<pid>` worktrees behind.
2. **Effort-suffixed `agy` argv drift, pool entitlement gaps, empty-pool `agy` collisions, and missing queue telemetry (`Obs 0025, 2039, 2056, 2228, 2234`)**: `persona_config.build_dispatch_argv` (`cli == "agy"`) and `lifecycle_runner.build_agy_command` pass redundant `--effort` flags to effort-suffixed `agy` models; `dev_config._check_agy_pool_quota` and `agy_dispatch.run_on_pool` omit `required_model=binding.model_id` and fail to rotate across remaining profiles on runtime pre-work unrecognized-model errors; concurrent direct `agy` dispatches with an empty pool collide on one host profile; `--wait` has no CLI help text; and `token_report.py` omits `dispatch_concurrency` queue/overlap metrics.
3. **Interactive Full Auto `log-decision` schema friction, bypass loopholes, and missing `FIX_LOOP` pivot cap (`Obs 2360, 2361`)**: `arbiter-and-queue-protocol.md` lacks a worked `log-decision` JSON example, `full_auto_mode.py` silently defaults `stage` to `"cross_model_review"` while accepting free-form stage typos and round-suffixed `pivot_key` overrides, stale `post-Round-3` labels remain, and interactive `log-decision` calls never increment `pivot_counts`.
4. **Worker pool `--epic-slug` mismatches, hidden `git merge` errors, lost Pass 1 observations, and unswept `review_audit_notes.jsonl` (`Obs 2363, 2414, 2091`)**: `manage_worker_pool.py` skips frontmatter validation when `--epic-slug` is passed, discards git `stderr` on `MERGE_FAILED`, lacks idempotent `finalize-slot --resume-merge`, drops Pass 1 `observations` whenever Fix Pass 1 runs, and provides no mechanical pre-Gate-4 sweep or `audit_epic.py` disclosure.
5. **Role-brief & `lifecycle_runner.py` contract drift (`Obs 0025, 2112, 2123, 2124`)**: `agy --sandbox --mode plan` reviewers receive shell commands their sandbox blocks; Hub contract tasks receive briefs forbidding `shared-contracts/`; `fix-planner` briefs omit mandatory same-family enumeration and before/after traces; and `lifecycle_runner.py` drops non-pooled subagent logs and overwrites specific `last_error` failure details.

## Goals and Non-Goals

### Goals

1. **CLI-Scoped `agy_effort_args`, Single-Fork Zombie-Safe Process-Tree Reaping & Dead-PID Review Worktree GC (`Obs 2039, 2428, 2443`)**: Centralize `agy_effort_args(model_id, effort)` in `scripts/persona_config.py` for `cli == "agy"` only, add single-fork `ps -axo pid=,ppid=,pgid=,stat=,time=` tree/CPU snapshotting + BSD/Linux `_parse_ps_cpu_seconds` + zombie-excluding `terminate_process_tree` in `scripts/_process_safety.py`, and auto-prune dead-PID `*-review-<dead_pid>` worktrees on entry to `proof_workspace.review_worktree()` and in `scripts/worktree_gc.py`.
2. **Canonical Full Auto `stage` & Anti-Bypass `pivot_key` Enforcement (`Obs 2360, 2361`)**: Require explicit `stage` (`ALLOWED_DECISION_STAGES` + `--stage`), emit schema hints on validation errors, reject synthetic round suffixes on `pivot_key` overrides without rejecting real `_pass1`/`_pass2` Python symbols, fix `post-Round-2` strings and `arbiter-and-queue-protocol.md` examples, and enforce `PIVOT_EXHAUSTED_FIX_LOOP` (`max 1` pivot per canonical `pivot_key`) atomically under `_full_auto_lock`.
3. **Pooled Entitlement Rotation, `O_CLOEXEC` Direct-`agy` Host Lock, Bounded Liveness Probe, Disk Watchdog & Queue Telemetry (`Obs 0025, 2056, 2221, 2228, 2234, 2349, 2428`)**: Pass `required_model=binding.model_id` + `exclude_profiles=tried_profiles` with pre-work unrecognized-model rotation; serialize empty-pool direct `agy` runs via `O_CLOEXEC` `agy-direct-<host>.lock` with `D3NEXUS_AGY_DIRECT_LOCK_HELD` `0s` nested self-deadlock fast-fail; add `setopt NO_MONITOR`, `SIGTERM`/`SIGHUP` tree reaping, and a `5.0s`-throttled `liveness_probe` (`MAX_LIVENESS_STAT_FILES = 4000`, PID-turnover CPU re-baselining, IDE/cache exclusions); add `--min-free-disk`, `self_kill_suspected`, `--wait` help text, and `queued_seconds`/`ts_exec_start` -> `token_report.py` `dispatch_concurrency`.
4. **Worker Pool Slug Guard, Merge Diagnostics, Idempotent `--resume-merge`, Pass 1 Observation Retention & Sweep (`Obs 2363, 2414, 2091`)**: Validate `--epic-slug` against checkout frontmatter/branch (`EPIC_SLUG_MISMATCH`), include git `stderr`/`stdout` in `MERGE_FAILED`, support pre- and post-merge `finalize-slot --resume-merge`, carry `pass1_observations` across Fix Pass 1 into `review_audit_notes.jsonl`, and add `manage_worker_pool.py sweep-observations` + `audit_epic.py` `### Task review observations`.
5. **Context-Aware Role Briefs, `lifecycle_runner.py` Parity, Skill Docs & Section `"54"` (`Obs 0025, 2112, 2123, 2124, 2349, 2360, 2361, 2428`)**: Emit plan-mode read-only `agy` briefs, Hub `shared-contracts/` permissions, 3-section `fix-planner` contracts, and `NO PATTERN-KILL` + `.vscode/settings.json` hygiene in `resume_context.py`; align `lifecycle_runner.py` on `agy_effort_args`, task-contract prompt parity, universal `ctx["log_path"]` writes, tree reaping, `pass1_observations` retention, `enforce_pivot_cap=False`, and preserved `last_error`/failed-slot state; sync skill docs (`dev-implementation/SKILL.md` `<= 4500` words); and register Section `"54"` in `scripts/verify.sh`.

### Non-Goals

- Closing or modifying downstream `lyrics-sync` lexical/export feature items tracked in Observation `#2091`; Sub-Epic C1b resolves strictly the kit-side Pass 1 `observations` retention defect.
- Automatic cross-model fallback on `dev_config.py dispatch` persona failures (`CRITICAL_RULES.md` §8.3 forbids silent model downgrades).
- Rewriting Sub-Epic C1a's external review candidate walk (`run_external_review.py`), beyond auto-pruning dead-PID orphaned `*-review-<pid>` worktrees (`#2443`).

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1A["Wave 1A: Argv, Process-Tree Reaper & Dead-Review GC (task_01)"]
        PC["persona_config.py: agy_effort_args (cli==agy only) & is_unrecognized_model_output"]
        PS["_process_safety.py: single-fork ps -axo pid=,ppid=,pgid=,stat=,time=<br/>_parse_ps_cpu_seconds + zombie-safe terminate_process_tree"]
        PW["proof_workspace.py + worktree_gc.py:<br/>prune_dead_review_worktrees (*-review-<dead_pid> ESRCH)"]
    end

    subgraph W1B["Wave 1B: Full Auto Stage/Pivot Safety (task_02)"]
        FAM["full_auto_mode.py: ALLOWED_DECISION_STAGES + --stage + schema hints<br/>anti-bypass pivot_key + atomic FIX_LOOP pivot_counts (exit 2)"]
        FAMDOC["arbiter-and-queue-protocol.md + full-auto-on/SKILL.md:<br/>worked log-decision JSON example & post-Round-2 wording"]
        FAM --> FAMDOC
    end

    subgraph W2A["Wave 2A: Pool Entitlement, Supervision, Watchdog & Telemetry (task_03)"]
        POOL["dev_config.py + agy_dispatch.py + agy_profile_pool.py:<br/>required_model, runtime unrecognized-model rotation, --wait help"]
        LOCK["agy_dispatch.py: O_CLOEXEC agy-direct-<host>.lock<br/>+ D3NEXUS_AGY_DIRECT_LOCK_HELD 0s nested fast-fail"]
        SUP["agy_dispatch.py: setopt NO_MONITOR, SIGTERM/SIGHUP tree reap,<br/>5s bounded liveness_probe (PID-turnover CPU reset), --min-free-disk, self_kill_suspected"]
        TEL["agy_dispatch.py + host_tuning.py + token_report.py:<br/>queued_seconds + ts_exec_start -> dispatch_concurrency"]
        POOL --> LOCK --> SUP --> TEL
    end

    subgraph W2B["Wave 2B: Worker Pool Slug Guard & Observation Sweep (task_04)"]
        SLUG["manage_worker_pool.py: EPIC_SLUG_MISMATCH guard,<br/>MERGE_FAILED git stderr & idempotent pre/post-merge --resume-merge"]
        OBS["manage_worker_pool.py + audit_epic.py:<br/>durable pass1_observations, sweep-observations & HUMAN_READ_REQUIRED"]
        SLUG --> OBS
    end

    subgraph W3["Wave 3: Emitted Briefs, Runner Parity, Docs & Section 54 (task_05)"]
        BRIEF["resume_context.py: agy plan-mode no-shell brief, Hub shared-contracts,<br/>3-section fix-planner, NO PATTERN-KILL & .vscode/settings.json hygiene"]
        RUN["lifecycle_runner.py: build_agy_command, task-contract prompt parity,<br/>all-CLI log_path, preserved last_error/failed slot, pass1_observations, enforce_pivot_cap=False"]
        VER["Skill/reference docs (<=4500w) & scripts/verify.sh Section 54"]
        BRIEF --> RUN --> VER
    end

    PC --> POOL
    PS --> SUP
    FAM --> RUN
    TEL --> RUN
    OBS --> RUN
```

## Feature Maintenance Map

| To change this | Edit here | Then run |
|---|---|---|
| Effort-suffixed `agy` `--effort` suppression (`cli == "agy"` only) or unrecognized-model stderr patterns | `scripts/persona_config.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`, `tests/test_fpg_persona_config.py`, `tests/test_fpg_dispatch_and_quota.py` |
| Single-fork `ps` descendant tree/CPU snapshot, BSD/Linux CPU parser, or zombie-excluding `terminate_process_tree` | `scripts/_process_safety.py`, `scripts/agy_dispatch.py` | `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`, `tests/test_phase3_watchdog_se12_and_c7.py` |
| Dead-PID `*-review-<dead_pid>` worktree auto-pruning on review entry and `d3nexus worktree-gc` | `skills/dev-implementation/resources/scripts/proof_workspace.py`, `scripts/worktree_gc.py` | `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`, `tests/test_vint_proof_workspace_integration.py`, `tests/test_awso_worktree_gc_and_disk_guard.py` |
| Full Auto `ALLOWED_DECISION_STAGES`, anti-bypass `pivot_key`, or atomic `FIX_LOOP` `pivot_counts` enforcement | `scripts/full_auto_mode.py`, `skills/full-auto-on/arbiter-and-queue-protocol.md` | `tests/test_dspf_full_auto_safety_integration.py`, `tests/test_fam_state_and_ledger.py`, `tests/test_fam_runner_arbiter.py` |
| Pooled `required_model` rotation, `O_CLOEXEC` direct-`agy` lock, `liveness_probe`, `--min-free-disk`, `self_kill_suspected`, or `dispatch_concurrency` | `scripts/agy_dispatch.py`, `scripts/agy_profile_pool.py`, `scripts/dev_config.py`, `scripts/host_tuning.py`, `scripts/token_report.py` | `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`, `tests/test_fpg_agy_dispatch.py`, `tests/test_lte_token_report.py`, `tests/test_htr_host_tuning.py` |
| `--epic-slug` mismatch guard, `MERGE_FAILED` git `stderr`, `--resume-merge`, `pass1_observations`, or `sweep-observations` | `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `skills/dev-implementation/resources/scripts/audit_epic.py` | `tests/test_dspf_pool_slug_and_observations_integration.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `skills/dev-implementation/resources/scripts/test_audit_epic.py` |
| Role briefs (`agy` plan-mode, Hub `shared-contracts/`, 3-section `fix-planner`), `lifecycle_runner.py` log/error parity, or Section `"54"` | `scripts/resume_context.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `scripts/verify.sh` | `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`, `tests/test_lifecycle_runner.py`, `bash scripts/verify.sh --static-only --quiet` |

## Module Contracts and Interfaces

### 1. CLI-Scoped `agy_effort_args`, Single-Fork Process-Tree Reaper & Dead-PID Review Worktree GC (`task_01`)

- **`scripts/persona_config.py` (`L1535-L1585`)**:
  - `agy_effort_args(model_id: str, effort: str) -> list[str]`: normalizes `"extra-high" | "extra_high" -> "xhigh"`, returns `[]` when `not effort_norm`, `effort_norm == "none"`, or `re.search(r"-(?:light|low|medium|high|xhigh|extra-high)$", model_id.strip(), re.IGNORECASE)` matches, else `["--effort", effort_norm]`. Invoked **only** inside `if cli == "agy":` of `build_dispatch_argv()` (`cli == "claude"` and `cli == "codex"` retain their existing `--effort` handling untouched).
  - `is_unrecognized_model_output(text: str) -> bool`: matches model-catalog/entitlement rejection phrases (`not recognized as a known model`, `unknown model`, `invalid model selection`, `model is not available for this account`, `not entitled to model`, `unsupported model`) while returning `False` whenever auth (`401`, `403`, `unauthorized`, `need_login`) or quota (`429`, `resource_exhausted`, `quota exhausted`, `rate limit`) markers dominate.
- **`scripts/_process_safety.py` (`L68-L92`, `LCD-1`)**:
  - `_parse_ps_cpu_seconds(raw: str) -> float`: parses macOS BSD fractional centiseconds (`MM:SS.xx`, `H:MM:SS.xx`) and Linux `procps` integer `[DD-]HH:MM:SS` / `MM:SS` strings (`0.0` on malformed tokens).
  - `ProcessTreeSnapshot(live_pids: frozenset[int], live_pgids: frozenset[int], total_cpu_seconds: float)` and `collect_descendant_tree_snapshot(root_pid: int) -> ProcessTreeSnapshot` (with `collect_descendant_pids_and_pgids(root_pid) -> tuple[set[int], set[int]]`): runs **one** `ps -axo pid=,ppid=,pgid=,stat=,time=` call (`timeout=2.0`, `try/except`-guarded), walks BFS over `children_by_ppid` across `start_new_session=True` boundaries, sums CPU across `{root_pid} | descendants`, drops `stat.upper().startswith("Z")` zombies from `live_pids`, and filters out `os.getpid()`, `os.getpgrp()`, `is_protected_pid(pid)` processes, and any `pgid <= 1` or containing a protected PID or zero non-zombie members.
  - `terminate_process_tree(root_pid: int, *, grace_seconds: float = 1.0) -> None`: snapshots *before* `SIGTERM`, sends `SIGTERM` to `live_pgids` and outside `live_pids`, polls `0.05s` up to `grace_seconds` unioning non-zombie newly forked descendants while dropping exited/`Z`-zombie PIDs, and escalates `SIGKILL` strictly to surviving non-zombie `pgid`s and `pid`s.
- **`skills/dev-implementation/resources/scripts/proof_workspace.py` (`L142-L174`) & `scripts/worktree_gc.py` (`L238-L385`, `L665-L733`)**:
  - `prune_dead_review_worktrees(primary: Path) -> list[Path]`: acquires non-blocking best-effort `<primary>/.worktrees/.review-gc.lock`, scans non-symlink direct children matching `^.+?-review-(\d+)$` (`pid > 1`, `pid != os.getpid()`), checks `os.kill(pid, 0)` (`ProcessLookupError` -> dead; `PermissionError`/`None` -> alive), force-removes dead orphans, and runs `git worktree prune`. Invoked at the start of `review_worktree()` *before* `check_disk_budget(primary)`.
  - `worktree_gc.py`: classifies detached (`branch is None`) non-symlink `<primary>/.worktrees/*-review-<dead_pid>` (`ESRCH`) directories as `bucket="MERGED_CLEAN", reason="stale_dead_pid_review_worktree"` regardless of untracked files or unmerged HEAD, removing via `git worktree remove --force` under `--apply`.

### 2. Full Auto `log-decision` Canonical `stage`, Anti-Bypass `pivot_key` & Atomic `FIX_LOOP` Pivot Cap (`task_02`)

- **`scripts/full_auto_mode.py` (`L875-L1091`)**:
  - `ALLOWED_DECISION_STAGES: tuple[str, ...] = ("stage_1", "design_critic", "gate_1", "stage_2", "principal_review", "gate_2", "gate_3", "implementation", "task_review", "cross_model_review", "gate4")` (normalizing `"gate_4" -> "gate4"`). `--stage <stage>` on `log-decision` populates `payload["stage"]` when omitted from JSON; missing or unknown `stage` raises `ValueError` with a schema hint listing required/optional keys and all valid `ALLOWED_DECISION_STAGES`.
  - **Anti-bypass `pivot_key` normalization (Guardrail #3)**:
    - Reject synthetic round/attempt suffixes on caller-supplied `payload["pivot_key"]` via `_EXPLICIT_PIVOT_ROUND_SUFFIX_RE = re.compile(r"(?:[:/_-](?:round|r|attempt|pass)[-_]?\d+)$", re.IGNORECASE)` and colon/slash-delimited synthetic suffixes on `FIX_LOOP` `reported_location` / `symbol` / `category` via `_SYNTHETIC_COLON_ROUND_SUFFIX_RE = re.compile(r"(?:[:/](?:round|r|attempt|pass)[-_]?\d+)$", re.IGNORECASE)` (`ValueError`), **without** rejecting authentic file paths or real Python identifier `symbol`s ending in `_pass1`, `_pass2`, or `_r1` (such as `run_fix_pass1` or `src/triage_pass2.py:40`).
    - When `reported_location` names a concrete path (`symbol`/`#symbol`/`category` required on `FIX_LOOP`), derive `pkey = compute_pivot_key(reported_location, symbol=symbol_val, category=category_val)` (`<norm_path>::<discriminator>`) and reject any conflicting caller `pivot_key`; when stage-scoped (empty `reported_location`), derive `pkey = f"{stage}:{norm_slug}"` on epic-scoped stages (permitting `f"{stage}:{target_id}"` only on task-scoped `implementation`/`task_review` where `target_id` matches `^task_[a-z0-9_]+$`).
  - `PivotExhaustedError(ValueError)`: raised inside `_full_auto_lock(primary_root)` in `log_decision(..., enforce_pivot_cap: bool = True)` when `enforce_pivot_cap and record["trigger"].upper() == "FIX_LOOP"` and `pivot_counts.get(pkey, 0) >= 1` (`cmd_log_decision` exits `2` without writing to `full_auto_decisions.<slug>.jsonl`); otherwise increments `pivot_counts[pkey] = 1` in `full_auto_mode.json` atomically alongside the JSONL append. Update `L902` docstring from `post-Round-3` to `post-Round-2`.

### 3. Pooled Entitlement, `O_CLOEXEC` Direct-`agy` Lock, Bounded `liveness_probe`, Disk Watchdog & Queue Telemetry (`task_03`)

- **`scripts/dev_config.py` (`L1623-L1638`, `L3080-L3135`) & `scripts/agy_profile_pool.py` (`L614-L642`, `L1440-L1520`)**:
  - Pass `required_model=binding.model_id` in `_check_agy_pool_quota()` and `agy_dispatch.run_on_pool()` (plus `exclude_profiles=tried_profiles` in `run_on_pool()`); add explicit `--wait` `help=` text on `dispatch` and `dispatch-wave`, and add `--min-free-disk <float>` (`D3NEXUS_DISPATCH_MIN_FREE_DISK_GB` env fallback).
- **`scripts/agy_dispatch.py` (`L164-L175`, `L363`, `L405-L432`, `L540-L628`, `L751-L773`, `L927`, `L980-L1095`, `L1205-L1325`, `LCD-2`)**:
  - **Pre-work unrecognized-model pool rotation**: On pooled attempts where `not work_started` and `persona_config.is_unrecognized_model_output(combined_out)`, release the lease without `mark_exhausted()`, append per-profile skip diagnostic, add `profile` to `tried_profiles`, and rotate; if all pool profiles lack the model, return `DispatchResult(status="model_unavailable", ..., exit_code=1, reason="model_not_offered", report=[...])` (`401 Unauthorized` remains single-attempt `model_unavailable`).
  - **Empty-pool direct-`agy` lock (Guardrail #1)**: Read `held_marker = (extra_env or {}).get("D3NEXUS_AGY_DIRECT_LOCK_HELD") or os.environ.get("D3NEXUS_AGY_DIRECT_LOCK_HELD", "")`; if `<held_host>:<holder_pid>` matches `host_label` and `holder_pid != os.getpid()` is alive, fail fast in `0s` (`status="slot_busy", exit_code=1, reason="nested_direct_agy_lock_held"`). Otherwise open `<persona_lock_dir>/agy-direct-<host_label>.lock` with `O_CLOEXEC` + `os.set_inheritable(lock_fd, False)`, poll `LOCK_EX | LOCK_NB`, add wait to `queued_seconds`, export `D3NEXUS_AGY_DIRECT_LOCK_HELD=<host_label>:<os.getpid()>` in child `env`, and release/close strictly *after* `terminate_process_tree()` in `finally:`.
  - **`setopt NO_MONITOR`, `SIGTERM`/`SIGHUP` tree reaping & bounded `liveness_probe` (Guardrail #2)**: Prepend `setopt NO_MONITOR; ` to `zsh -ic` strings; wire `SIGTERM`+`SIGHUP` and `_process_safety.terminate_process_tree(proc.pid)`. Every `>= 5.0s` of pipe silence, run single-fork `collect_descendant_tree_snapshot(proc.pid)` tracking `(prev_live_pids, prev_cpu_seconds)` — treating `snap.live_pids != prev_live_pids` OR `snap.total_cpu_seconds > prev_cpu_seconds` as activity and re-baselining `prev_cpu_seconds = snap.total_cpu_seconds` whenever `snap.live_pids` changes — plus a `MAX_LIVENESS_STAT_FILES = 4000` `cwd` walk (excluding `.git`, `.venv`, `node_modules`, `__pycache__`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`, `build`, `target`, `.worktrees`, `.vscode`, `.idea`, `.DS_Store`, `dist`, `coverage`, `.dart_tool`, `.gradle`, `.next`, `.astro`, `.sqlx`, `Pods`) and invocation-attributed `agy`/`claude` transcript mtimes.
  - **`--min-free-disk` & `self_kill_suspected`**: Preflight and `2.0s` `shutil.disk_usage(cwd).free` check (`status="low_disk", exit_code=1, reason="low_disk"`, logging `agy-low-disk-abort=1`); classify non-timeout `137`/`143`/`-9`/`-15` exits with `pkill`/`killall`/`ps|xargs kill` evidence as `reason="self_kill_suspected"`.
  - **Queue & concurrency telemetry (`scripts/token_report.py`, `scripts/host_tuning.py`)**: Add trailing `queued_seconds: float = 0.0` to `DispatchResult`, log `queued_seconds` and `ts_exec_start` in `_record_dispatch()`, use `ts_exec_start` in `host_tuning.py`, and add `"dispatch_concurrency"` to `token_report.py:build_report()`.

### 4. Worker Pool Slug Guard, Merge Diagnostics, Idempotent `--resume-merge`, Pass 1 Observation Retention & Sweep (`task_04`)

- **`skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`L551-L580`, `L1200-L1230`, `L1765-L1805`, `L2140-L2325`, `L2600-L2890`, `LCD-3`)**:
  - `_resolve_cli_epic()`: when `<primary>/.worktrees/<epic_dir>` exists and `--epic-slug` disagrees with checkout frontmatter/branch `discovered_slug`, raise `PoolError("EPIC_SLUG_MISMATCH: ...")`.
  - `merge_slot()`: include non-empty `git merge` `stderr`/`stdout` in `PoolError("MERGE_FAILED: ...")`.
  - `finalize-slot --resume-merge`: recover cleanly both pre-merge (`<slot_branch>` ahead of `epic/<epic_slug>`, `task_status == "done"`, clean slot tree -> `merge_slot()` + deduplicated audit note + reset) and post-merge (`git merge-base --is-ancestor <slot_branch> epic/<epic_slug>` and `task_status == "done"` -> skip `merge_slot()` and complete deduplicated audit-note flush + slot reset idempotently).
  - Persist `pass1_observations` in `sync --no-reset --review-file` (`counters["pass1_observations"]` + `.devtool/epic/<epic_dir>/evidence/<task_id>.review_state.json`) and merge deduplicated Pass 1 + Pass 2 observations (`origin_pass`, `note_id`) into `review_audit_notes.jsonl` during `tier2-short-circuit` and `pass2-complete`.
  - `sweep-observations --epic-dir <epic_dir> [--list | --record <note_id> --disposition <FIX_NOW|DEFER|DISMISS> --rationale "<text>" [--ref <ref>]] [--json]`: persists `.devtool/epic/<epic_dir>/review_observation_dispositions.jsonl`, rejecting `DEFER` on fail-open keywords (`fail-open`, `skipped verification`, `unverified fallback`, `silent pass`) with explicit `--disposition FIX_NOW --ref <commit_sha>` / `--disposition DISMISS --rationale "<verified code evidence>"` guidance.
- **`skills/dev-implementation/resources/scripts/audit_epic.py` (`L420-L605`)**:
  - Render `### Task review observations` (`None` when `review_audit_notes.jsonl` is absent/empty) and append `unswept-task-observations` to `HUMAN_READ_REQUIRED: yes reasons=...` strictly when `>= 1` logged observation lacks a valid disposition (preserving `exit 0` and preserving `HUMAN_READ_REQUIRED: no reasons=none` when clean).

### 5. Context-Aware Role Briefs, `lifecycle_runner.py` Parity, Docs & Section `"54"` (`task_05`)

- **`scripts/resume_context.py` (`L3645-L4055`, `L4900-L5050`)**:
  - Add `--task <task_id>` to `--emit-prompt brief`; emit static read-only file-inspection briefs (no shell commands) when `role_key in ("task-reviewer", "fix-planner")` and `binding.cli == "agy"`; permit Hub `shared-contracts/` edits iff `<root>/shared-contracts` is a physical non-symlink directory and listed in `Allowed files`; require `## Same-Family Enumeration`, `## Before/After Trace`, and `## Convergence Options` in `fix-planner`; add `NO PATTERN-KILL RULE` and `.vscode/settings.json` clean-tree hygiene to write briefs; update `L3992` `post-Round-3` -> `post-Round-2`.
- **`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`L571-L581`, `L1202-L1345`, `L2613-L2695`, `L3233-L3298`, `L4505-L4885`, `L5504`, `L5700-L5718`)**:
  - Use `persona_config.agy_effort_args` in `build_agy_command`; pass `--task` to `_render_role_contract_brief` and require `run_task_checks.py red -> verify`, DoD `[x]`, and JSON summary in `_build_task_prompt`; persist `ctx["log_path"]` across all `ModelDispatcher.dispatch` branches; delegate `_terminate_pgid_safely` to `_process_safety.terminate_process_tree`; carry `pass1_observations` across runner review attempts; preserve detailed `self.state.last_error` + dirty failed slot state; pass `enforce_pivot_cap=False` (via `inspect.signature` check) to `fam.log_decision`; update `L5504` `post-Round-3` -> `post-Round-2`.
- **Docs & `scripts/verify.sh` Section `"54"` (`L761-L768`)**:
  - Update `dev-config/SKILL.md`, `dev-implementation/SKILL.md` (`<= 4500` words), `worker-execution-rules.md`, `orchestration-roles.md`, `review-triage.md`, and `external-review-prompt.md`, and register all 5 `tests/test_dspf_*_integration.py` suites under Section `"54"` of `scripts/verify.sh`.

## Least-Confident Decisions

### LCD-1: Single-fork `ps -axo pid=,ppid=,pgid=,stat=,time=` pre-`SIGTERM` tree snapshot and zombie (`Z`) exclusion across `start_new_session=True` children

- **Assumption**: Snapshotting `ps -axo pid=,ppid=,pgid=,stat=,time=` *before* broadcasting `SIGTERM` captures every `start_new_session=True` verification child (`run_task_checks.py`) while its `PPID` chain through `root_pid` is still intact, and dropping `stat.upper().startswith("Z")` rows prevents exited children awaiting parent `waitpid()` from stalling the `1.0s` grace loop or receiving post-exit `SIGKILL`.
- **If wrong**: Either a platform `ps` formats `stat` / `time` columns with unexpected whitespace or a child forks a detached grandchild inside its `SIGTERM` trap. `task_01` re-snapshots during the `1.0s` grace poll to union late-forked descendants and tests both BSD fractional-centisecond and Linux `[DD-]HH:MM:SS` formats plus live `start_new_session=True` `SIG_IGN` `fcntl.flock` lock-holders (`tests/test_dspf_argv_tree_and_worktree_gc_integration.py`).
- **Tasks**: `task_01_persona_argv_process_tree_and_dead_review_gc.md`

### LCD-2: `5.0s`-throttled `liveness_probe` with PID-turnover CPU re-baselining and `MAX_LIVENESS_STAT_FILES = 4000` IDE-noise-filtered `cwd` walk

- **Assumption**: Re-baselining `prev_cpu_seconds = snap.total_cpu_seconds` whenever `snap.live_pids` changes allows `liveness_probe` to detect CPU growth on newly spawned verification children even after an earlier high-CPU child exits, while excluding `.vscode`, `.idea`, `.DS_Store`, and build caches under a `4000`-file `stat()` cap keeps probes `< 25ms` and prevents background IDE writes from masking hung workers.
- **If wrong**: A monorepo with `> 4000` files in `src/` could miss edits in `tests/` if directory ordering is naive. `task_03` scans `.devtool/epic/` evidence and `.git/index` first, then round-robins across top-level modified/source/test roots within the `4000`-file budget, verified against both PID-turnover buffered runs and `.vscode/settings.json` background noise (`tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`).
- **Tasks**: `task_03_pooled_entitlement_supervision_watchdog_and_telemetry.md`

### LCD-3: Durable `<task_id>.review_state.json` Pass 1 observation carry-forward and Gate 5 informational `unswept-task-observations` flag in `audit_epic.py`

- **Assumption**: Persisting `pass1_observations` in both slot heartbeat counters and `<epic_wt>/.devtool/epic/<epic_dir>/evidence/<task_id>.review_state.json` survives `manage_worker_pool.py sync` heartbeat rewrites between sibling slots, and surfacing unswept items via `HUMAN_READ_REQUIRED: yes reasons=...,unswept-task-observations` (keeping `audit_epic.py` exit `0`) enforces Gate 5 human accountability without breaking existing clean-epic Gate 4 receipts.
- **If wrong**: If a sidecar `.review_state.json` file were treated as an unexpected untracked dirty file at `finalize-slot` or `audit_epic.py`, slot commits could fail or pollute git history. `task_04` removes (or consumes) `<task_id>.review_state.json` before `finalize-slot` commits and verifies clean `git status --porcelain` plus `audit_epic.py` transition from `unswept-task-observations` to `reasons=none` (`tests/test_dspf_pool_slug_and_observations_integration.py`).
- **Tasks**: `task_04_worker_pool_slug_guard_and_observation_sweep.md`

## Impact Analysis

### Semantic Touchpoint Matrix

| Capability | Target Module & Anchor | Owner Task | `Blocked by` | Existing Callers / Suites to Keep Green |
|---|---|---|---|---|
| `agy_effort_args` (`cli == "agy"`), `is_unrecognized_model_output`, single-fork `ps` reaper, dead-PID review worktree GC & 7 `build_dispatch_argv` `(amend)` tests (`Obs 2039, 2428, 2443`) | `scripts/persona_config.py` (`L1535-L1585`), `scripts/_process_safety.py` (`L68-L92`), `skills/dev-implementation/resources/scripts/proof_workspace.py` (`L142-L174`), `scripts/worktree_gc.py` (`L238-L385`, `L665-L733`) | `task_01` | None (Wave 1) | `tests/test_fpg_persona_config.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_fpg_agy_dispatch.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_vint_proof_workspace_integration.py`, `tests/test_awso_worktree_gc_and_disk_guard.py` |
| Full Auto `ALLOWED_DECISION_STAGES`, `--stage`, schema hints, anti-bypass `pivot_key`, atomic `FIX_LOOP` `pivot_counts`, & 1-line `test_dtrp` `(amend)` (`Obs 2360, 2361`) | `scripts/full_auto_mode.py` (`L875-L1091`, `L1750-L1920`), `skills/full-auto-on/arbiter-and-queue-protocol.md` (`L20-L65`), `skills/full-auto-on/SKILL.md` (`L1-L45`) | `task_02` | None (Wave 1) | `tests/test_fam_state_and_ledger.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_fam_lifecycle_hooks.py`, `tests/test_fam_end_to_end_acceptance.py`, `tests/test_dtrp_full_auto_design_pass_integration.py` |
| Pooled `required_model` & unrecognized-model rotation, `O_CLOEXEC` direct-`agy` lock (`D3NEXUS_AGY_DIRECT_LOCK_HELD`), `setopt NO_MONITOR`, bounded `liveness_probe`, `--min-free-disk`, `self_kill_suspected`, `--wait` help & `dispatch_concurrency` (`Obs 0025, 2056, 2221, 2228, 2234, 2349, 2428`) | `scripts/agy_dispatch.py` (`L164-L175`, `L363`, `L405-L432`, `L540-L628`, `L751-L773`, `L927`, `L980-L1095`, `L1205-L1325`), `scripts/agy_profile_pool.py` (`L614-L642`, `L1440-L1520`), `scripts/dev_config.py` (`L1623-L1638`, `L2340-L2460`, `L3080-L3135`), `scripts/token_report.py` (`L210-L360`), `scripts/host_tuning.py` (`L125-L210`) | `task_03` | `task_01` (Wave 2) | `tests/test_fpg_agy_dispatch.py`, `tests/test_fpg_agy_profile_pool.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_lte_token_report.py`, `tests/test_htr_host_tuning.py`, `tests/test_fpg_runner_personas.py`, `tests/test_lte_headless_flags.py` |
| `--epic-slug` mismatch guard, `MERGE_FAILED` git `stderr`, idempotent `--resume-merge`, `pass1_observations` carry-forward & `sweep-observations` + `audit_epic.py` disclosure (`Obs 2363, 2414, 2091`) | `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`L551-L580`, `L1200-L1230`, `L1765-L1805`, `L2140-L2325`, `L2600-L2890`), `skills/dev-implementation/resources/scripts/audit_epic.py` (`L420-L605`) | `task_04` | `task_02` (Wave 2) | `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_dtrp_audit_critic_integration.py`, `tests/test_vint_audit_and_flag_integration.py` |
| Role briefs (`agy` plan-mode, Hub `shared-contracts/`, 3-section `fix-planner`), `lifecycle_runner.py` parity, `test_lifecycle_runner.py` `(amend)`, skill docs (`<= 4500w`) & `scripts/verify.sh` Section `"54"` (`Obs 0025, 2039, 2112, 2123, 2124, 2349, 2360, 2361, 2428`) | `scripts/resume_context.py` (`L3645-L4055`, `L4900-L5050`), `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`L571-L581`, `L1202-L1345`, `L2613-L2695`, `L3233-L3298`, `L4505-L4885`, `L5504`, `L5700-L5718`), skill/reference docs, `scripts/verify.sh` (`L761-L768`) | `task_05` | `task_01`, `task_02`, `task_03`, `task_04` (Wave 3) | `tests/test_lifecycle_runner.py`, `scripts/test_resume_context.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_fpg_governance_text.py`, `tests/test_fpg_english_only_text.py`, `bash scripts/verify.sh --static-only --quiet` |

Charter & pinned-literal check (`Check 1`): `scripts/verify.sh` (`task_05`) is in `.agents/config/charter.json` `load_bearing_paths`, and `skills/**/*.md` (`task_02`, `task_05`) is in `behaviour_doc_paths`; all five tasks carry `review_tier: "full"`. All `9` authorized `(amend)` test files are partitioned with **globally zero overlap across all 5 tasks** (`7` direct `build_dispatch_argv` callers in `task_01`, `1` `full_auto_mode.log_decision` caller in `task_02`, and `1` `lifecycle_runner` suite in `task_05`).

## Shared Contract Impact

None — self-contained feature. `ai-agent-tools` has no `shared-contracts/` directory or symlink, and all CLI flags (`--min-free-disk`, `--resume-merge`, `sweep-observations`, `log-decision --stage`), dataclass trailing defaults (`DispatchResult.queued_seconds = 0.0`), and JSON fields (`token_report.py` `dispatch_concurrency`) are backward-compatible internal extensions.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/dispatch_supervision_pool_and_full_auto_safety/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dispatch-supervision-pool-and-full-auto-safety.xml tests/test_dspf_argv_tree_and_worktree_gc_integration.py tests/test_dspf_full_auto_safety_integration.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py -> build/test-results/dispatch-supervision-pool-and-full-auto-safety.xml

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| CLI-scoped `agy_effort_args`, single-fork `ps` tree/CPU snapshot & dead-PID `*-review-<pid>` GC | `scripts/persona_config.py`, `scripts/_process_safety.py`, `proof_workspace.py`, `scripts/worktree_gc.py` | `scripts/agy_dispatch.py`, `scripts/dev_config.py`, `lifecycle_runner.py`, `d3nexus worktree-gc` | Tier C1 live `start_new_session=True` `SIG_IGN` `fcntl.flock` subprocesses + real git worktree `ESRCH` fixtures |
| Canonical `ALLOWED_DECISION_STAGES`, anti-bypass `pivot_key`, & atomic `FIX_LOOP` `pivot_counts` | `scripts/full_auto_mode.py`, `arbiter-and-queue-protocol.md` | `d3nexus full-auto log-decision`, `lifecycle_runner.py` | Tier C1 CLI + lock-serialized `full_auto_mode.json` & `.jsonl` ledger assertions |
| Entitlement rotation, `O_CLOEXEC` direct-`agy` lock, `liveness_probe`, `--min-free-disk`, `self_kill_suspected` & `dispatch_concurrency` | `scripts/agy_dispatch.py`, `scripts/agy_profile_pool.py`, `scripts/dev_config.py` | `scripts/host_tuning.py`, `scripts/token_report.py`, Stage 3 orchestrators | Tier C1 multi-process `flock` serialization, nested fast-fail, PID-turnover buffered stubs & JSONL telemetry |
| `EPIC_SLUG_MISMATCH`, `MERGE_FAILED` stderr, idempotent `--resume-merge`, `pass1_observations` & `sweep-observations` | `manage_worker_pool.py` | `audit_epic.py`, Stage 3 `dev-implementation` & Gate 5 report | Tier C1 2-slot git worktree pool merges, crash-recovery fixtures & `audit_epic.py` human-read transitions |
| Context-aware emitted briefs, `lifecycle_runner.py` log/error parity & Section `"54"` registration | `scripts/resume_context.py`, `lifecycle_runner.py`, `SKILL.md` docs, `scripts/verify.sh` | Headless `agy`/`claude`/`codex`/`kiro` workers & `scripts/verify.sh` | Tier C1 Hub vs Satellite `tmp_path` repos, runner dispatch stubs & `verify.sh --static-only` |

## Verification Environment

- **Data Isolation**: Every test creates temporary git repositories, 2-slot worker pool worktrees, detached review worktrees, fake CLI executables (`agy`, `claude`, `codex`, `kiro-cli`), and isolated `REAL_HOME` / `.d3nexus` / `.devtool/state` directories strictly inside pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1`.
- **Zero External Network or Live LLM Calls**: All five tasks exercise local Python 3 stdlib code and local POSIX/Python subprocess stubs on `PATH` with zero outbound network requests or live model calls; tests inject BaseException guards or local stub launchers so no real `agy` / `claude` / `codex` binary is invoked.
- **Forbidden Live Stores**: This checkout's live `.devtool/state/`, `.devtool/GATE_LEDGER.md`, `.worktrees/`, `.vscode/settings.json`, `<REAL_HOME>/.d3nexus/agy_profile_leases.json`, and `~/antigravity_homes/`. Read-only assertions on tracked kit files (`skills/**/*.md`, `scripts/verify.sh`) are permitted. No task requires any external `Needs` environment variable.
- **Live-Store Sentinel (`#2442` Heartbeat Exclusion)**: `task_01` (`tests/test_dspf_argv_tree_and_worktree_gc_integration.py::test_dspf_hp_01_agy_effort_args_cli_scope_and_live_store_sentinel`) snapshots the checkout's `.devtool/state/` and simulated `REAL_HOME` before and after execution while explicitly excluding `.devtool/state/quality_active.json`, `.devtool/state/.quality_active.lock`, `*.lock`, and `*.tmp` so concurrent 15-second `verify_polyglot_registry.py` heartbeats never race with sentinel assertions.

## Comprehensive BDD Scenario Coverage

All 25 scenarios (`DSPF-HP-01`..`DSPF-HP-05`, `DSPF-EC-01`..`DSPF-EC-05`, `DSPF-ST-01`..`DSPF-ST-05`, `DSPF-AR-01`..`DSPF-AR-05`, `DSPF-FR-01`..`DSPF-FR-05`) across Happy Path, Edge Cases, State Transitions, Architecture and Isolation, and Fault Resilience are defined in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Three-Wave Conflict-Free Execution DAG (`0` Overlapping `Allowed files` Across All 5 Tasks)**:
  - **Wave 1 (Parallel across 2 file-disjoint tasks)**: `task_01` (`persona_config.py`, `_process_safety.py`, `proof_workspace.py`, `worktree_gc.py`, and 7 `build_dispatch_argv` `(amend)` test files) and `task_02` (`full_auto_mode.py`, `arbiter-and-queue-protocol.md`, `full-auto-on/SKILL.md`, and 1-line `test_dtrp_full_auto_design_pass_integration.py` `(amend)`).
  - **Wave 2 (Parallel across 2 file-disjoint tasks)**: `task_03` (`agy_dispatch.py`, `agy_profile_pool.py`, `dev_config.py`, `token_report.py`, `host_tuning.py` — blocked by `task_01`) and `task_04` (`manage_worker_pool.py`, `audit_epic.py` — blocked by `task_02`).
  - **Wave 3 (Final Convergence & Section `"54"` Wiring)**: `task_05` (`resume_context.py`, `lifecycle_runner.py`, `test_lifecycle_runner.py` `(amend)`, skill/reference docs, and `scripts/verify.sh` Section `"54"` — blocked by `task_01`..`task_04`).
- **Rollback Plan**: All changes are stdlib-only and additive/backward-compatible; reverting the epic merge commit restores prior dispatch, pool, and Full Auto behavior cleanly without state migration.
- **Post-Merge Observation Archival (Stage 4 / Gate 5)**: Upon Stage 4 local merge into `main`, close Observations `0025, 2039, 2056, 2112, 2123, 2124, 2221, 2228, 2234, 2349, 2360, 2361, 2363, 2414, 2428, 2443` via `./bin/d3nexus obs-close`, leaving `#2091` open for its `lyrics-sync` repository items.

## Kanban Tasks Breakdown

1. [Task 01](task_01_persona_argv_process_tree_and_dead_review_gc.md) — Add `cli == "agy"`-scoped `agy_effort_args()` and `is_unrecognized_model_output()` in `scripts/persona_config.py` (amending the 7 direct `build_dispatch_argv` pinned test callers), single-fork `ps -axo pid=,ppid=,pgid=,stat=,time=` tree/CPU snapshot + `_parse_ps_cpu_seconds()` + zombie-excluding `terminate_process_tree()` in `scripts/_process_safety.py`, and dead-PID `*-review-<dead_pid>` auto-pruning in `proof_workspace.py` and `scripts/worktree_gc.py` (`Obs 2039, 2056, 2428, 2442, 2443`) (`DSPF-HP-01`, `DSPF-EC-01`, `DSPF-ST-01`, `DSPF-AR-01`, `DSPF-FR-01`; `LCD-1`; `review_tier: "full"`).
2. [Task 02](task_02_full_auto_decision_schema_and_pivot_cap.md) — Enforce canonical `ALLOWED_DECISION_STAGES` + `--stage` + schema hints, colon/slash-safe `_ROUND_SUFFIX_RE` anti-bypass `pivot_key` normalization, `post-Round-2` wording, and atomic `FIX_LOOP` `pivot_counts` enforcement (`PIVOT_EXHAUSTED_FIX_LOOP` exit `2`) in `scripts/full_auto_mode.py` + worked JSON example in `arbiter-and-queue-protocol.md` + 1-line `test_dtrp_full_auto_design_pass_integration.py` `(amend)` (`Obs 2360, 2361`) (`DSPF-HP-02`, `DSPF-EC-02`, `DSPF-ST-02`, `DSPF-AR-02`, `DSPF-FR-02`; `review_tier: "full"`).
3. [Task 03](task_03_pooled_entitlement_supervision_watchdog_and_telemetry.md) — Wire `required_model` + runtime pre-work unrecognized-model rotation, `O_CLOEXEC` `agy-direct-<host>.lock` with safe `extra_env`/`os.environ` `D3NEXUS_AGY_DIRECT_LOCK_HELD` `0s` nested fast-fail, `setopt NO_MONITOR` + `SIGTERM`/`SIGHUP` tree reaping, `5.0s`-throttled `liveness_probe` (PID-turnover CPU re-baselining + `MAX_LIVENESS_STAT_FILES = 4000` IDE-filtered `cwd` walk), `--min-free-disk`, `self_kill_suspected`, `--wait` help text, and `queued_seconds`/`ts_exec_start` -> `token_report.py` `dispatch_concurrency` (`Obs 0025, 2056, 2221, 2228, 2234, 2349, 2428`) (`DSPF-HP-03`, `DSPF-EC-03`, `DSPF-ST-03`, `DSPF-AR-03`, `DSPF-FR-03`; `LCD-2`; `review_tier: "full"`).
4. [Task 04](task_04_worker_pool_slug_guard_and_observation_sweep.md) — Guard `--epic-slug` against checkout frontmatter/branch (`EPIC_SLUG_MISMATCH`), surface git `stderr`/`stdout` in `MERGE_FAILED`, add idempotent pre-/post-merge `finalize-slot --resume-merge`, preserve `pass1_observations` across Fix Pass 1 into `review_audit_notes.jsonl`, and add `manage_worker_pool.py sweep-observations` + `audit_epic.py` `### Task review observations` (`Obs 2363, 2414, 2091`) (`DSPF-HP-04`, `DSPF-EC-04`, `DSPF-ST-04`, `DSPF-AR-04`, `DSPF-FR-04`; `LCD-3`; `review_tier: "full"`).
5. [Task 05](task_05_brief_contracts_runner_parity_docs_and_section54.md) — Emit plan-mode read-only `agy` briefs, Hub `shared-contracts/` rules, 3-section `fix-planner` contracts, and `NO PATTERN-KILL`/`.vscode/settings.json` hygiene in `scripts/resume_context.py`; bring `lifecycle_runner.py` to full parity (`build_agy_command`, task-contract prompt, all-CLI `log_path`, tree reaping, `pass1_observations`, preserved `last_error`/failed slot, `enforce_pivot_cap=False`, `post-Round-2`, and `test_lifecycle_runner.py` `(amend)`); update skill/reference docs (`<= 4500w`); and register Section `"54"` in `scripts/verify.sh` (`Obs 0025, 2039, 2112, 2123, 2124, 2349, 2360, 2361, 2428`) (`DSPF-HP-05`, `DSPF-EC-05`, `DSPF-ST-05`, `DSPF-AR-05`, `DSPF-FR-05`; `R10` load-bearing path; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Component Design §§2.2, 3.2, 3.3 & Pinned Existing-Test Allocation**: Gate 1 coding guardrails and globally disjoint `(amend)` test ownership (non-AC-changing). Per Role 1.0's Gate 1 approval instructions: (1) `agy_dispatch.py` reads `held_marker = (extra_env or {}).get("D3NEXUS_AGY_DIRECT_LOCK_HELD") or os.environ.get("D3NEXUS_AGY_DIRECT_LOCK_HELD", "")` so a non-empty `extra_env` dict without that key never masks `os.environ`; (2) `liveness_probe` tracks `(prev_live_pids, prev_cpu_seconds)` and re-baselines `prev_cpu_seconds = snap.total_cpu_seconds` whenever `snap.live_pids` changes so CPU progress on newly spawned children is detected after short-lived child exits; (3) `full_auto_mode.py` rejects synthetic round suffixes on explicit `pivot_key` overrides and colon/slash-delimited `:round2`/`:r2`/`:pass2` suffixes without rejecting real Python symbols or paths ending in `_pass1`/`_pass2`; and (4) all 7 direct `persona_config.build_dispatch_argv` `(amend)` test files land in `task_01` so Wave 1–3 suites remain green at every intermediate commit with 0 overlapping `Allowed files` across all 5 tasks.

# Multi-Epic Verification Turn and Landing Queue — High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture](#architecture)
- [Shared and Hot Surfaces](#shared-and-hot-surfaces)
- [Shared Contract Impact](#shared-contract-impact)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Impact Analysis and Blast Radius](#impact-analysis-and-blast-radius)
- [Verification Environment](#verification-environment)
- [Least-Confident Decisions](#least-confident-decisions)
- [Observations Addressed](#observations-addressed)
- [Rollout Strategy](#rollout-strategy)
- [Spec Errata](#spec-errata)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)

## Meta Data

- **Epic Name**: `multi_epic_landing_queue`
- **Epic Slug**: `multi-epic-landing-queue`
- **Status**: Packaged (2026-12-29)
- **PIC**: role-2.1-architect (host profile identifier omitted per exposure rules)
- **Change kind**: feature
- **Design model**: gemini-helium-xhigh
- **Platform**: Python (`ai-agent-tools` kit — stdlib scripts, CLI, skills, and Markdown contracts)
- **Depends on epic**: None
- **Source Spec**: [2026-12-29-multi-epic-landing-queue-design.md](2026-12-29-multi-epic-landing-queue-design.md)
- **Gate 1 Approval**: 2026-12-29 (`ce3e506f` -> `c13fcf9a`, Option A, 55-minute `AWAITING_OWNER` hold, `20.0 GiB` disk floor)

## Background

On 2026-12-28, multiple concurrent epic sessions on one workstation collided while verifying and merging into `develop`: the base branch moved mid-gate (tripping `IMPACT-DIVERGENCE`), Rust coverage caches keyed on `base_sha` forced ~1-hour rebuilds, single-snapshot domain watermarks required three owner acknowledgements, two heavy gates exhausted disk under 5 GiB, and peer-chat ordering produced contradictory merge instructions.

This epic implements **Option A** from the approved Gate 1 spec: a zero-daemon, stdlib-only two-layer coordination system combining a per-repository landing queue under `<git-common-dir>/d3nexus/landing-queue/`, a machine-wide heavy-gate turn lock under `<real_home>/.d3nexus/locks/`, unconditional heavy-gate disk/memory preflight (`20.0 GiB` default), pinned Pre-Review bases, two-phase scoped contract acknowledgements, hot-doc divergence classification, and an on-demand deterministic ordering advisor.

## Goals and Non-Goals

### Goals

1. Keep cheap work parallel (coding, task tests, cross-model reviews against `base_pin_sha`) while serializing heavy `epic`/`release` gates (`1` at a time per machine) and `develop` merges (`1` active turn per repo/base).
2. Share state across all git worktrees and Antigravity profiles (`<git-common-dir>` for repo queue/pins; `persona_config.get_real_home()` stripping for machine lock dir).
3. Release turns cleanly on crash (kernel `flock` + PID/start-time verification) and on prolonged owner waits (`55 min` `AWAITING_OWNER` -> `PARKED_READY` without merging, acknowledging, or discarding work).
4. Enforce exclusive `develop` landings in `integrate_branch.py land` plus opt-in chained local `pre-commit` / `pre-merge-commit` hooks (`d3nexus landing-queue install-hook`).
5. Eliminate redundant contract re-acks (Unit 0 workflow, Obs `2533` `pre_acknowledged_live_snapshot`, Obs `2629` stale-snapshot warning, base-branch `ack` guard) and diagnose `base_ref_moved` cache misses plus `BASE_MOVED_DURING_RUN` (Obs `2538`).
6. Provide one read-only view (`d3nexus landing-queue status`) and an on-demand deterministic overlap-only ordering advisor (`d3nexus landing-queue advise`).

### Non-Goals

- Modifying anything inside `D3Nexus` (flaky tests, hard-coded counts, `IMPACT-DIVERGENCE`, or project manifests).
- Introducing a daemon, background thread/service, HTTP server, SQLite database, or speculative merge train.
- Auto-acknowledging contracts (`--all-rfcs`), auto-approving gates, auto-merging, or auto-pushing.
- Weakening any existing quality check, coverage floor, negative-test proof, or contract check.
- Fixing `sync_task_status.py` sibling-worktree writes (Obs `2619`), task amendment propagation (Obs `2636`), or flaky-test reruns / LCOV preservation (Obs `2628`).
- Enforcing server-side remote branch protection.

## Architecture

### Component Topology

```mermaid
flowchart TD
    CLI["bin/d3nexus landing-queue"] --> LQ["scripts/landing_queue.py"]
    LQ --> QLOCK["git-common-dir/d3nexus/landing-queue/queue.lock"]
    QLOCK --> QSTATE["state.json (active_turn, queue, parked, history)"]
    LQ --> PINS["pins/epic.json (base_pin_sha)"]
    LQ --> HOOKS["Opt-in git hooks (pre-commit, pre-merge-commit)"]
    LQ --> ADV["Deterministic Overlap Advisor (read-only)"]

    VPR["verify_polyglot_registry.py"] --> SEM["_host_heavy_semaphore.py"]
    SEM --> GLOCK["real_home/.d3nexus/locks/heavy_gate_turn.lock"]
    SEM --> PRE["preflight_low_swap_disk (20.0 GiB floor)"]
    VPR --> CACHE["_capability_cache.py (base_ref_moved diag)"]
    VPR --> RECEIPT["gate4_receipt.json (base_mode, landing_certified)"]

    INT["integrate_branch.py cmd_land"] --> QLOCK
    INT --> RECEIPT
    SYNC["sync_contracts.py (Obs 2533, 2534, 2629)"] --> MAP[".agents/contract_map.json"]
    IMP["check_code_impact.py (base_mode, hot_shared_doc)"] --> GIT["git diff / merge-base"]
```

### Turn and Verification Sequence

```mermaid
sequenceDiagram
    participant E as "Epic Session"
    participant LQ as "landing_queue.py"
    participant VPR as "verify_polyglot_registry.py"
    participant GL as "heavy_gate_turn.lock"
    participant IB as "integrate_branch.py land"
    participant O as "Owner (Role 1.0)"

    E->>LQ: "pin-base --epic E (at branch creation)"
    E->>VPR: "Pre-Review Gate --base-ref pin_sha"
    VPR-->>E: "Receipt base_mode=pinned, landing_certified=false"
    E->>LQ: "enqueue --epic E --branch epic/E"
    E->>LQ: "claim --epic E -> SYNCING"
    E->>E: "Merge latest develop, inspect contract delta"
    E->>VPR: "Gate 4 --profile epic --base-ref develop"
    VPR->>LQ: "Transition SYNCING -> VERIFYING & heartbeat (pid, started)"
    VPR->>GL: "Acquire flock + 20.0 GiB disk and memory preflight"
    VPR-->>E: "Receipt base_mode=branch, landing_certified=true"
    VPR->>GL: "Release flock"
    VPR->>LQ: "Heartbeat / clear runner PID"
    E->>LQ: "set-state AWAITING_OWNER (55 min TTL)"
    alt "Owner approves within 55 min"
        O->>E: "Explicit yes (scoped ack + merge)"
        E->>IB: "land --verified sha --title ..."
        IB->>LQ: "Check active_turn under queue.lock, export token"
        IB-->>LQ: "Mark LANDED, update pass_over_count, release turn"
    else "Hold expires or manual park"
        LQ-->>E: "Auto-park PARKED_READY (turn released)"
    end
```

### Canonical Entry Points

- `d3nexus landing-queue <status|enqueue|claim|set-state|park|release|remove|reorder|pin-base|advise|install-hook>` -> `scripts/landing_queue.py`
- `d3nexus quality-check` -> `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `d3nexus integrate land` -> `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`
- `sync_contracts.py <check|ack|diff-check>` -> `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`
- `d3nexus check-impact` -> `skills/impact-analysis/resources/scripts/check_code_impact.py`

## Shared and Hot Surfaces

- `bin/d3nexus` — CLI registry shared across all kit subcommands (owned solely by `task_01`).
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` — host lock resolution and disk/memory preflight shared by `verify_polyglot_registry.py`, `validate_web_quality.py`, `run_task_checks.py`, `heavy_run.py`, and `host_tuning.py` (owned solely by `task_02`).
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py` — Gate 4 runner and receipt schema (owned solely by `task_03`).
- `scripts/verify.sh` — **load-bearing** suite registry (`charter.json`) (owned solely by `task_08`).
- `skills/**/*.md` — **behaviour-bearing documents** (`charter.json`) (owned solely by `task_07`).

## Shared Contract Impact

None — `ai-agent-tools` has no `shared-contracts/` directory. This epic updates the kit's `sync_contracts.py` engine for Satellite and Hub consumer repositories without modifying any repository's contracts or `D3Nexus`.

## Feature Maintenance Map

| Surface | Owning Module | Planned Task |
|---|---|---|
| Repo queue, lease TTLs, `PARKED_READY`, `pins/`, `status`, `advise`, opt-in hooks | `scripts/landing_queue.py`, `bin/d3nexus` | `task_01_landing_queue_core_cli_and_hooks.md` |
| Cross-profile `resolve_lock_dir()`, `heavy_gate_turn.lock`, `20.0 GiB` disk preflight, schema keys | `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, `validate_quality_contract.py`, `check-quality.schema.json` | `task_02_heavy_gate_turn_and_disk_preflight.md` |
| Gate runner lock integration, `BASE_MOVED_DURING_RUN`, `pinned` receipts, `base_ref_moved` | `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `_capability_cache.py` | `task_03_verify_runner_pin_mode_and_cache_diag.md` |
| `cmd_land` turn check, pinned refusal, `D3NEXUS_LANDING_TOKEN`, `LANDED` + `pass_over_count` | `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py` | `task_04_integrate_branch_turn_enforcement.md` |
| Obs `2533`, `2534`, `2629`, and base-branch `ack` guard | `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` | `task_05_sync_contracts_two_phase_and_guards.md` |
| `base_mode` and `hot_shared_doc` divergence classification | `skills/impact-analysis/resources/scripts/check_code_impact.py` | `task_06_impact_analysis_base_mode_and_hot_docs.md` |
| Workflow docs across 7 skills (respecting byte caps) | `skills/{dev-lifecycle,dev-designer,dev-implementation,quality_check,impact-analysis,sync-shared-contracts,finishing-a-development-branch}/` | `task_07_skills_and_references_updates.md` |
| Suite registration and end-to-end multi-epic acceptance | `scripts/verify.sh`, `tests/test_mlq_end_to_end_acceptance_integration.py` | `task_08_verify_sh_registration_and_e2e_acceptance.md` |

## Impact Analysis and Blast Radius

Check 1 (`check_code_impact.py --base-ref main`) reported **CLEAN** (zero upstream divergence).

### Downstream Callers

- `_host_heavy_semaphore.py`: `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py`, `tests/test_gfhs_semaphore_and_estimator.py`, `tests/test_heavy_step_budget.py`, `scripts/host_tuning.py`, `scripts/heavy_run.py`, `skills/web-quality-check/resources/scripts/validate_web_quality.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `skills/dev-implementation/resources/scripts/run_task_checks.py`.
- `verify_polyglot_registry.py` / `_capability_cache.py`: `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_vint_e2e_acceptance.py`, `tests/test_vint_gate4_binding_integration.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_g4t_capability_cache.py`, `tests/test_gpr_pre_review_receipt_integration.py`.
- `integrate_branch.py`: `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py`, `tests/test_gpr_readiness_and_landing_integration.py`, `tests/test_rbc_land_drops_target.py`.
- `sync_contracts.py` (Contract Diff-Check Gate Suites — routed to `task_05` and final `task_08` `REGRESSION`): `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py`, `tests/test_asdl_sync_contracts_integration.py`, `tests/test_ohk_cmr_and_contracts.py`, `tests/test_ohk_docs_and_acceptance.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_phase2a_validator_parity.py`, and stack validator suites.
- `check_code_impact.py`: `skills/impact-analysis/resources/scripts/test_check_code_impact.py`, `tests/test_asdl_check_code_impact_integration.py`.
- `tests/test_ob2_docs_hygiene_integration.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_ohk_docs_and_acceptance.py` (pinned caps: `dev-designer/SKILL.md <= 22528` bytes, `dev-implementation/SKILL.md <= 4470` words, `dev-lifecycle/SKILL.md <= 2500` words); `tests/test_lte_skill_mass.py` guards `task-observer` and `subagent-driven-development`.

### Pinned-Literal & Exact-File-Set Check

- `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py:281-323` calls `sem.preflight_low_swap_disk(tmp_path, env=env)` and pins `5.0 GiB` + pressure `host_low_swap_disk`.
- `bin/d3nexus` `SUBCOMMANDS` list is exercised by CLI tests; adding `landing-queue` must preserve sorted keys and existing entries.
- `scripts/verify.sh` tracks test suites; `task_08` registers every new `tests/test_mlq_*.py` file.

## Verification Environment

- **Data isolation**: All unit and integration tests run against `tmp_path` git repositories, temporary `D3NEXUS_LOCK_DIR`, temporary `REAL_HOME`/`HOME`, and temporary `D3NEXUS_SIMULATE_FREE_DISK_GB` overrides. Tests never touch the host's `~/.d3nexus/locks/`, `~/.d3nexus/agy_profiles.json`, live `.devtool/state/`, or `D3Nexus`.
- **Forbidden live stores**: `$REAL_HOME/.d3nexus/locks/*`, `D3Nexus/**`, live user LaunchAgents directory.
- **Runtime environment variables (`Needs`)**: None (all tests are hermetic Python/git stdlib + pytest suites).
- **Ambient telemetry exclusions**: Any `.devtool/state/` check excludes `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*`.

Integration test roots: `tests/`
Protected paths: `.agents/quality/**`, `.devtool/epic/multi_epic_landing_queue/bdd_scenarios.md`
Integration results: pytest tests/test_mlq_landing_queue_integration.py tests/test_mlq_gate_turn_and_preflight_integration.py tests/test_mlq_pinned_base_and_cache_integration.py tests/test_mlq_land_turn_integration.py tests/test_mlq_sync_contracts_integration.py tests/test_mlq_impact_hot_docs_integration.py tests/test_mlq_skills_contract_integration.py tests/test_mlq_end_to_end_acceptance_integration.py --junitxml=build/test-results/mlq_integration.xml -> build/test-results/mlq_integration.xml

## Least-Confident Decisions

### LCD-1: Landing-turn lease expiration without a persistent supervisor PID

- **Assumption**: Interactive chat sessions have no stable process PID across turns, so heartbeat refreshes on every queue/gate/land call plus sub-state TTLs (`SYNCING` 30m, `VERIFYING` 15m past lock release, `AWAITING_OWNER` 55m, `LANDING` 10m) cleanly release stalled turns without prematurely parking an active interactive session.
- **If wrong**: An interactive conflict resolution taking over 30 minutes without running a queue command could have its `SYNCING` turn marked `STALE_RELEASED`, allowing a waiting epic to claim the turn and forcing the first epic to re-claim.
- **Tasks**: `task_01_landing_queue_core_cli_and_hooks.md`, `task_04_integrate_branch_turn_enforcement.md`

### LCD-2: Unconditional 20.0 GiB disk floor and cross-profile lock resolution vs existing suites

- **Assumption**: Gating `D3NEXUS_GATE_MIN_FREE_DISK_GB` off under `VERIFY_SH_ACTIVE=1` / `PYTEST_CURRENT_TEST` (unless explicitly set or simulated) and stripping `/antigravity_homes/` inside `_host_heavy_semaphore.resolve_lock_dir()` keeps every existing semaphore, host-pressure, and gate test green without modifying their assertions.
- **If wrong**: A test setting `HOME=/tmp/x/antigravity_homes/p1` expecting isolated locks or calling `preflight_low_swap_disk` without hermetic env flags will fail on lock path or disk floor mismatches.
- **Tasks**: `task_02_heavy_gate_turn_and_disk_preflight.md`, `task_03_verify_runner_pin_mode_and_cache_diag.md`

### LCD-3: In-place upgrade of pinned receipts when live base has not moved

- **Assumption**: Allowing `finalize_pre_review_receipt()` to upgrade a `base_mode: "pinned"` receipt to `base_mode: "branch"` / `landing_certified: true` when `rev(base_branch) == receipt["base_sha"]` and `merge_base(base_branch, HEAD) == receipt["merge_base_sha"]` preserves full verification equivalence with zero weakened checks and no downstream consumer breaks on the new `base_mode` / `landing_certified` keys.
- **If wrong**: A consumer or receipt validator could misinterpret an upgraded receipt's `base_ref` transition or reject the new keys in `gate4_receipt.json` schema checks.
- **Tasks**: `task_03_verify_runner_pin_mode_and_cache_diag.md`

## Observations Addressed

| Observation | Outcome | Still open |
|---|---|---|
| 2533 | partial | Addressed in `task_05` (`pre_acknowledged_live_snapshot` + `ack` base-branch guard) |
| 2534 | partial | Addressed in `task_05` (`diff-check` trunk fallback aligned with `resolve_default_base_ref`) |
| 2538 | partial | Addressed in `task_03` (`BASE_MOVED_DURING_RUN`), `task_06` (`hot_shared_doc` classification), and `task_07` (hot-doc rules) |
| 2629 | partial | Addressed in `task_05` (`STALE_SNAPSHOT_REFERENCES` warning after `ack`) and `task_07` (read-diff + regenerate-brief rule) |
| 2628 | partial | Heavy-gate serialization reduces contention; flaky test rerun / LCOV preservation stays out of scope |
| 2619 | partial | Boundary noted in `task_07`; scoping `sync_task_status.py` stays out of scope |

## Rollout Strategy

1. **Wave 1 (Independent Foundation):** `task_01` (`landing_queue.py` + `bin/d3nexus`), `task_02` (`_host_heavy_semaphore.py`), `task_05` (`sync_contracts.py`), `task_06` (`check_code_impact.py`) — disjoint files, safe in parallel slots.
2. **Wave 2 (Gate Runner Integration):** `task_03` (`verify_polyglot_registry.py` + `_capability_cache.py` + `VERIFYING` heartbeat & `MLQ-ST-03`) after `task_01` and `task_02`.
3. **Wave 3 (Landing Enforcement):** `task_04` (`integrate_branch.py`) after `task_01` and `task_03`.
4. **Wave 4 (Skills Documentation):** `task_07` (all 7 skills + references) after `task_01`–`task_06`.
5. **Wave 5 (Verification Registration & E2E Acceptance):** `task_08` (`scripts/verify.sh` + `tests/test_mlq_end_to_end_acceptance_integration.py`) after `task_01`–`task_07`.
6. **Consumer Adoption (outside this epic):** After release, consumer repos such as `D3Nexus` may split their manifest's `coverage` (no `{base_ref}`) from `diff_coverage` (`{base_ref}`) and optionally run `d3nexus landing-queue install-hook`.

## Spec Errata

None yet.

## Kanban Tasks Breakdown

1. [Task 01](task_01_landing_queue_core_cli_and_hooks.md) — Repo landing queue (`<git-common-dir>`), TTL/park/resume, base pins, `status`, deterministic overlap-only `advise`, opt-in git hooks, `bin/d3nexus` wiring (`review_tier: "full"`).
2. [Task 02](task_02_heavy_gate_turn_and_disk_preflight.md) — Cross-profile `resolve_lock_dir()`, machine `heavy_gate_turn.lock`, unconditional `20.0 GiB` disk/memory preflight (`review_tier: "full"`).
3. [Task 03](task_03_verify_runner_pin_mode_and_cache_diag.md) — Runner gate-turn lock, disk preflight call, `BASE_MOVED_DURING_RUN`, `pinned` vs `branch` receipt guard, `base_ref_moved` cache diagnostics (`review_tier: "full"`).
4. [Task 04](task_04_integrate_branch_turn_enforcement.md) — `cmd_land` queue-turn ownership guard, `pinned` receipt refusal, `D3NEXUS_LANDING_TOKEN`, `LANDED` + `pass_over_count` accounting (`review_tier: "full"`).
5. [Task 05](task_05_sync_contracts_two_phase_and_guards.md) — Obs `2533` `pre_acknowledged_live_snapshot`, Obs `2534` trunk fallback, Obs `2629` stale-snapshot warning, base-branch `ack` guard (`review_tier: "full"`).
6. [Task 06](task_06_impact_analysis_base_mode_and_hot_docs.md) — `base_mode` reporting and `code` vs `hot_shared_doc` divergence classification without hiding divergence (`review_tier: "standard"`).
7. [Task 07](task_07_skills_and_references_updates.md) — Workflow updates across all 7 skills and references within byte caps (`review_tier: "full"`).
8. [Task 08](task_08_verify_sh_registration_and_e2e_acceptance.md) — Register new suites in `scripts/verify.sh`, run full contract-gate regressions and end-to-end multi-epic acceptance (`review_tier: "full"`).

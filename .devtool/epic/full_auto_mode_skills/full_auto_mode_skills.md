# Full Auto Mode Skill Pair and Role 2.1 Circuit-Breaker Arbiter High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `full_auto_mode_skills`
- **Status**: Planning (Stage 2 Tasks Ready for Gate 2 Confirmation)
- **PIC**: `hoangcongtam690`
- **Target release**: `1.43.0`
- **Platform**: Python 3 stdlib CLI, Lifecycle Runner, and `d3nexus` Markdown Skills (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Full Auto Mode Skill Pair and Role 2.1 Circuit-Breaker Arbiter Design](2026-12-08-full-auto-mode-skills-design.md)

## Background

Standard `d3nexus:dev-lifecycle` requires interactive human approvals at Gate 1, Gate 2 Unified Confirmation, all five external-review halt criteria (`CRITICAL_CONFLICT`, `Debatable` / `Not shown`, `SHARED_CONTRACT_CONFLICT`, `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING`), and Gate 5. When operators run high-autonomy single-epic or multi-epic chains, they need an explicit opt-in skill pair (`d3nexus:full-auto-on` and `d3nexus:full-auto-off`) that preserves 100% of default `/dev-lifecycle` behavior when off, yet drives execution continuously from the point of invocation all the way to Gate 5 when armed — delegating trade-off arbitration strictly to **Role 2.1 (`ai_architect_reviewer`)**, persisting verbatim rulings to a lock-safe Decision Ledger, supporting stacked dependent worktrees, and enforcing a deterministic Hard-Halt Safety Floor.

## Goals and Non-Goals

### Goals

- Keep `d3nexus:dev-lifecycle`, `lifecycle_runner.py`, `resume_context.py`, and `sync_task_status.py` 100% unchanged in runtime behavior whenever Full Auto Mode is disarmed, and leave always-loaded skill word caps (`skills/dev-lifecycle/SKILL.md` `<= 2500` words, `skills/dev-implementation/SKILL.md` `<= 4500` words) untouched.
- Provide `scripts/full_auto_mode.py` (exposed via `bin/d3nexus` as `d3nexus full-auto`) storing lock-safe state in `<primary_repo_root>/.devtool/state/full_auto_mode.json` and append-only rulings in `<primary_repo_root>/.devtool/state/full_auto_decisions.<epic_slug>.jsonl` under a single shared `fcntl.flock` (`.devtool/state/.full_auto.lock`).
- Enforce Stage 1 wildcard containment via `d3nexus full-auto bind-epic --epic <slug>`, line-shift-resilient `(file_path, symbol_or_category)` `pivot_key` tracking (`compute_pivot_key`), and clean `TTL_EXPIRED` Hard-Halts (`enforce_ttl_or_halt`).
- Delegate non-fatal Circuit Breakers (`Debatable`, `Not shown`, compliant `SHARED_CONTRACT_CONFLICT` adapters + `GAP/RFC` notes, first-occurrence `FIX_LOOP` root-cause pivots, and one post-Round-3 Arbiter Convergence Pass) to **Role 2.1 (`ai_architect_reviewer`)**, recording 2–3 evaluated options, the selected option, and verbatim rationale for Gate 5 audit.
- Enable stacked multi-epic queues (`sync_task_status.py check-prereqs --allow-gate4-worktree` against SHA-bound `epic` Gate 4 receipts), partial-queue recovery reports (`## Ready-to-Land Completed Epics`) on mid-queue Hard-Halts, and deterministic auto-disarm upon reaching Gate 5.

### Non-Goals

- Auto-merging branches into `develop` or `main` or running `git push` without human Gate 5 sign-off.
- Bypassing or weakening any mechanical document, task-contract, test, BDD traceability, or `@quality_check --profile epic` validator.
- Mutating read-only `shared-contracts/` symlinks in satellite repositories or adding persona model fallbacks on quota/CLI failures.

## Architecture and Technical Design

```mermaid
flowchart TD
    SkillOn["skills/full-auto-on/SKILL.md"] -->|"d3nexus full-auto on"| Engine["scripts/full_auto_mode.py<br>(.full_auto.lock + --git-common-dir)"]
    SkillOff["skills/full-auto-off/SKILL.md"] -->|"d3nexus full-auto off"| Engine
    Engine --> State[".devtool/state/full_auto_mode.json"]
    Engine --> Ledger[".devtool/state/full_auto_decisions.<slug>.jsonl"]
    Resume["scripts/resume_context.py<br>(--gate 1/2 --by full-auto & --emit-prompt)"] -->|"is_full_auto_armed + enforce_ttl_or_halt"| Engine
    Prereqs["sync_task_status.py<br>(check-prereqs --allow-gate4-worktree)"] -->|"verify armed + Gate 4 epic receipt"| Engine
    Runner["lifecycle_runner.py<br>(Role 2.2 Orchestrator)"] -->|"dispatch Role 2.1 Arbiter on Circuit Breakers"| Arbiter["Role 2.1 ai_architect_reviewer<br>(2-3 options -> PLANNED or HARD_HALT)"]
    Arbiter -->|"log-decision + bind-sha"| Engine
    Engine -->|"complete-epic -> auto-disarm + render-report"| Gate5["Unified Gate 5 Executive Report<br>(Autonomous Decisions + Landing Order)"]
```

```mermaid
sequenceDiagram
    participant R22 as Role 2.2 Orchestrator
    participant FAM as full_auto_mode.py
    participant R21 as Role 2.1 AI Architect Arbiter
    participant R23 as Role 2.3 Programmer

    R22->>FAM: enforce_ttl_or_halt(root, epic_slug)
    FAM-->>R22: ARMED (pivot_counts, arbiter_extra_round_used)
    R22->>R21: dispatch fix-planner (--mode read-only, Arbiter contract)
    R21-->>R22: JSON (PLANNED, autonomous_decisions[2..3 options], plan_markdown)
    R22->>FAM: check/increment compute_pivot_key & log_decision (under .full_auto.lock)
    FAM-->>R22: decision_id FAD-01 (or PIVOT_EXHAUSTED_FIX_LOOP -> HARD_HALT)
    R22->>R23: dispatch review-fixer (--mode apply-plan, fix_plan_roundN.md)
    R23-->>R22: FIXED (fix_shas, tier1 PASS)
    R22->>FAM: bind_decision_sha(epic_slug, FAD-01, fix_sha)
```

## Feature Maintenance Map

| Capability | Canonical Entry Point | Paired Verification Suite |
| :--- | :--- | :--- |
| Lock-safe state engine, `bind-epic` wildcard containment, `compute_pivot_key`, `enforce_ttl_or_halt`, Decision Ledger, and `d3nexus full-auto` CLI | `scripts/full_auto_mode.py`, `bin/d3nexus` | `tests/test_fam_state_and_ledger.py` |
| `d3nexus:full-auto-on` and `d3nexus:full-auto-off` skills, Arbiter & Stacked Queue protocol reference, and narrow armed governance exceptions | `skills/full-auto-on/SKILL.md`, `skills/full-auto-on/arbiter-and-queue-protocol.md`, `skills/full-auto-off/SKILL.md`, `rules/CRITICAL_RULES.md`, `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md` | `tests/test_fam_skill_contracts.py` |
| `--gate 1\|2 --by full-auto` validation, `[FULL-AUTO]` heartbeat badge, Arbiter brief emission, and `check-prereqs --allow-gate4-worktree` | `scripts/resume_context.py`, `skills/dev-implementation/resources/scripts/sync_task_status.py` | `tests/test_fam_lifecycle_hooks.py` |
| `lifecycle_runner.py` Role 2.1 Circuit-Breaker Arbiter dispatch, `+1` pivot/convergence caps, Hard-Halt partial-queue recovery, and Gate 5 report synthesis | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `tests/test_fam_runner_arbiter.py` |
| Multi-epic stacked queue subcutaneous acceptance and `scripts/verify.sh` Section 44 registration | `scripts/verify.sh` | `tests/test_fam_end_to_end_acceptance.py` |

## Module Contracts and Interfaces

1. **`scripts/full_auto_mode.py` (new) & `bin/d3nexus`**:
   - Registers `"full-auto": "scripts/full_auto_mode.py"` in `bin/d3nexus` (`SUBCOMMANDS`).
   - Resolves canonical primary repo root via `resolve_primary_repo_root(start_path: Path) -> Path` using `git rev-parse --path-format=absolute --git-common-dir` (falling back cleanly for non-git `tmp_path` unit fixtures by climbing `.worktrees/` parent layout if present).
   - Uses a single exclusive `fcntl.flock` context manager `_full_auto_lock(primary_root)` on `<primary_root>/.devtool/state/.full_auto.lock` for **all** mutations of `full_auto_mode.json` and `full_auto_decisions.<safe_slug>.jsonl` (`fsync` + atomic `os.replace` on sibling `.tmp` files).
   - Exposes Python API and CLI subcommands:
     - `arm_full_auto(root, *, epics, stage1_bootstrap=False, base_branch="develop", ttl_hours=12.0, armed_by_profile=None, now_utc=None) -> dict[str, Any]` (`CLI: on`). Requires either non-empty `epics` or `stage1_bootstrap=True` (mutually exclusive).
     - `bind_stage1_epic(root, epic_slug) -> dict[str, Any]` (`CLI: bind-epic --epic <slug>`). Atomically transitions `bootstrap_stage1_wildcard: True, target_epics: []` to `bootstrap_stage1_wildcard: False, target_epics: [norm_slug]`; raises `ValueError` if disarmed.
     - `disarm_full_auto(root, *, reason="manual_off", now_utc=None) -> dict[str, Any]` (`CLI: off [--reason TEXT]`). Sets `armed = False`, `disarmed_at`, and `disarmed_reason` while preserving `target_epics`, `completed_epics`, `stacked_bases`, `pivot_counts`, and `.jsonl` ledgers.
     - `is_full_auto_armed(root, epic_slug=None, *, allow_stage1_wildcard=False, now_utc=None) -> bool`: pure read check (never mutates files); returns `True` only when `armed is True`, `now < expires_at`, and either (`allow_stage1_wildcard and bootstrap_stage1_wildcard and not target_epics`) or (`bool(target_epics)` and (`epic_slug is None` or `norm(epic_slug) in norm_targets`)).
     - `is_raw_armed_for_epic(root, epic_slug=None, *, allow_stage1_wildcard=False) -> bool`: pure raw-membership check ignoring `expires_at` — returns `True` only when `raw.get("armed") is True` and either (`allow_stage1_wildcard and bootstrap_stage1_wildcard and not target_epics`) or (`bool(target_epics)` and (`epic_slug is None` or `norm(epic_slug) in norm_targets`)). Prevents an unselected `other-epic` from disarming or halting an active queue (`FAM-ST-03`, `FAM-AR-03`).
     - `enforce_ttl_or_halt(root, epic_slug=None, *, allow_stage1_wildcard=False, now_utc=None) -> tuple[bool, dict[str, Any] | None]`: MUST be called **before** `is_full_auto_armed` at every boundary. Reads raw `full_auto_mode.json` under `.full_auto.lock`; only when `is_raw_armed_for_epic` holds for `epic_slug` AND `now >= expires_at`, atomically disarms with `disarmed_reason="TTL_EXPIRED"`, invokes `_state_envelope.update_epic_checkpoint(primary_root, target_slug, {"event": "full_auto_ttl_expired", "persona": "orchestrator", "next_step": "TTL_EXPIRED"})` (`scripts/_state_envelope.py:1092`) and `_state_envelope.record_pending_decision` (`kind="blocker"`, renewal hint `/full-auto-on --for <hours>` + partial-recovery summary), and returns `(True, halt_payload)` (`(False, None)` when not expired or when `epic_slug` is not in `target_epics`).
     - `compute_pivot_key(reported_location, *, symbol=None, category=None) -> str`: **purely structural string normalizer with zero source-file reads** (preserving Role 2.2's strict zero-`src/`/`tests/`-read boundary in `CRITICAL_RULES.md` Rule 8.2). Strips `:line` / `#L...` spans, resolves `<discriminator>` strictly from Role 2.1's returned `symbol` or `#symbol` anchor -> normalized `category` -> `"<file-scope>"`, returning `"<rel_path>::<discriminator>"`. `log_decision` rejects `FIX_LOOP` entries where both `symbol` and `category` are empty.
     - `resolve_stacked_base_for_epic(primary_root, child_slug, prereq_branches) -> tuple[str | None, str | None]`: given unlanded Gate-4-certified prerequisite branches `[epic/<p1>, ...]`, checks pairwise ancestry (`git merge-base --is-ancestor`). If one branch tip contains all other prerequisite tips in its ancestry, returns `(tip_ref, None)`. If two or more tips are incomparable (diamond prerequisites), deterministically creates/updates integration branch `epic/<child_slug>-base` from the first tip and merges each remaining tip (`git merge --no-edit --no-ff`), returning `("epic/<child_slug>-base", None)` on clean merge + ancestry verification or `(None, "INCOMPARABLE_PREREQ_CONFLICT: ...")` on conflict (after `git merge --abort`).
     - `record_pivot_attempt(root, pivot_key) -> tuple[bool, int]`: under `.full_auto.lock`, returns `(False, current_count)` when `pivot_counts.get(pivot_key, 0) >= 1` (triggering `PIVOT_EXHAUSTED_FIX_LOOP`), else sets `pivot_counts[pivot_key] = 1` and returns `(True, 1)`.
     - `consume_arbiter_extra_round(root, epic_slug) -> bool`: under `.full_auto.lock`, allows at most `1` post-Round-3 Arbiter Convergence Pass per epic.
     - `log_decision(root, epic_slug, payload, *, commit_sha=None, now_utc=None) -> dict[str, Any]` (`CLI: log-decision`) and `bind_decision_sha(root, epic_slug, decision_id, commit_sha) -> dict[str, Any]` (`CLI: bind-sha`): under `.full_auto.lock`, enforces `decided_by_persona == "ai_architect_reviewer"`, `2 <= len(options) <= 3`, non-empty `rationale`, allocates monotonic `FAD-<NN>`, and persists atomically.
     - `complete_epic(root, epic_slug, *, stacked_child=None, stacked_base=None, now_utc=None) -> dict[str, Any]` (`CLI: complete-epic`): rejects empty `target_epics`, records `norm_slug` in `completed_epics`, optionally records `stacked_bases[norm_child] = stacked_base`, and auto-disarms with `disarmed_reason="gate5_reached"` once `set(completed_epics) >= set(target_epics)`.
     - `render_decisions_report(root, *, epics=None, include_partial_recovery=False) -> str` (`CLI: render-report`): renders `## Autonomous Circuit-Breaker Decisions` (and `## Ready-to-Land Completed Epics (Partial Queue Recovery)` when `include_partial_recovery=True` and `completed_epics` is non-empty).

2. **`skills/full-auto-on/` & `skills/full-auto-off/` & Narrow Armed Governance Clauses**:
   - `skills/full-auto-on/SKILL.md` (`< 450` words) and sibling `skills/full-auto-on/arbiter-and-queue-protocol.md` (loaded via explicit mandatory trigger before resolving any Stage 1/2/3 trade-off or multi-epic queue transition, and carrying the `dev-lifecycle-core` family reconciliation summary).
   - `skills/full-auto-off/SKILL.md` (`< 250` words).
   - Narrow armed exceptions (`when d3nexus:full-auto-on is armed`) added to `rules/CRITICAL_RULES.md` (`L38-L53`, keeping `<= 8192` bytes and `<= 1000` words), `skills/principal-review/SKILL.md` (`L77-L82`), and `skills/cross-model-review/SKILL.md` (`L88-L95`) while leaving `skills/dev-lifecycle/SKILL.md` and `skills/dev-implementation/SKILL.md` completely untouched.

3. **`scripts/resume_context.py` & `skills/dev-implementation/resources/scripts/sync_task_status.py`**:
   - `resume_context.py`:
     - In `record_gate_approval` / CLI `--gate` (`L1553-L1746`, `L3705-L3755`): when `--by full-auto` is passed on Gate `1` or `2`, calls `halted, _ = full_auto_mode.enforce_ttl_or_halt(root, epic_slug)` **first** (exiting `2` immediately on `TTL_EXPIRED`), then checks `is_full_auto_armed(root, epic_slug, allow_stage1_wildcard=False)` (exiting `2` if disarmed or unbound wildcard); requires `[FULL-AUTO]` in `--approved`; and on Gate `1` verifies at least one matching spec file exists under `.devtool/epic/` or `docs/superpowers/specs/`.
     - In `record_state` (`L1088-L1185`): prefixes heartbeat `status` with `"[FULL-AUTO] "` when `is_full_auto_armed(root, epic_slug, allow_stage1_wildcard=True)` is `True` and not already prefixed.
     - In `--emit-prompt brief --brief-role fix-planner`: appends the Role 2.1 Circuit-Breaker Arbiter JSON schema instruction (requiring `symbol` + `category` for structural `pivot_key` computation) when `is_full_auto_armed(root, epic_slug)` is `True`.
   - `sync_task_status.py`:
     - Adds `--allow-gate4-worktree` to `check-prereqs` (`L1522-L1559`, `L1802-L1808`, `L1926-L1941`): when `allow_gate4_worktree=True`, only HLD `Status: Done` (`hld_is_done == True`) bypasses certification; every unlanded prerequisite `<p_dir>` (even when inherited `task_*.md` files already carry `status == "done"`) MUST satisfy: (1) `enforce_ttl_or_halt` not expired and `is_full_auto_armed(root, target_slug)` is `True`, (2) `.worktrees/<p_dir>` exists on branch `epic/<p_slug>` with all tasks `status: "done"` and clean non-bookkeeping working tree, and (3) `.worktrees/<p_dir>/build/quality/gate4_receipt.json` has `gate4_complete is True`, `status == "PASS"` (`verify_polyglot_registry.py:2711`), `profile == "epic"`, and `repository_sha == git rev-parse HEAD` of `.worktrees/<p_dir>`.

4. **`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`**:
   - Keeps disarmed code paths 100% identical to `v1.42.0`.
   - Checks `halted, _ = full_auto_mode.enforce_ttl_or_halt(self.root, self.epic_slug)` **before** branching on `is_full_auto_armed` at stage, wave, and review boundaries (`TTL_EXPIRED` Hard-Halt).
   - Hooks `_halt_with_decision` (`L1030-L1060`), startup `dispatcher.probe_model` failure at `INITIALIZED` (`L1477-L1481`), and a top-level `run()` post-exit armed cleanup safety net (`L1465-L1570`), all gated strictly on `is_raw_armed_for_epic(self.root, self.epic_slug)` (never bare global `armed`), so every non-zero runner exit of an **authorized target epic** — including startup model-probe failures, provider exhaustion (`REVIEW_PROVIDERS_EXHAUSTED`, `:4843`), `MODEL_UNAVAILABLE`, `quota_low`, `low_quota_stop`, `3x host_busy`, and mechanical wave/gate stops — atomically disarms Full Auto Mode (`disarm_full_auto(reason=halt_reason)`), writes a checkpoint and `pending_decision.json`, transitions `active_stage` to `"halted"`, and appends `render_decisions_report(include_partial_recovery=True)`, while an unselected `other-epic` leaves `full_auto_mode.json` armed and retains 100% baseline disarmed behavior.
   - When `is_full_auto_armed(self.root, self.epic_slug)` is `True`:
     - Extends `_draft_fix_plan` (`L3973-L4056`) and `step_principal_review` (`L2723-L3020`) to pass the Role 2.1 Arbiter contract, parse `autonomous_decisions`, validate/increment `record_pivot_attempt` on `FIX_LOOP` findings via structural `compute_pivot_key` (zero source reads inside Role 2.2; halting with `PIVOT_EXHAUSTED_FIX_LOOP` on a second repeat even after line shifts), persist decisions via `log_decision`, and call `bind_decision_sha` after `_apply_code_fixes` commits.
     - Extends `step_cross_model_review` (`L4859-L5034`) to allow one `consume_arbiter_extra_round` convergence pass (`--force` on Round 4 delta verification) when Round 3 leaves `Critical` findings, halting if any `Critical` survives Round 4.
     - Adds multi-epic queue coordinator `run_full_auto_queue` and `--epics <slug1,slug2,...>` CLI flag (`L1530-L1570`, `L5159-L5260`): topologically orders `target_epics`, resolves single- or multi-parent stacked base branches via `resolve_stacked_base_for_epic` (verifying `git merge-base --is-ancestor` for every prerequisite tip), advances each epic through Gate 4 while suppressing intermediate per-epic Finish stops, calls `complete_epic`, and prints one Unified Gate 5 Executive Report at queue completion.

## Impact Analysis

`check_code_impact.py --base-ref main` reported **🟢 CLEAN** (`0` unmerged commits on `main`) and identified 10 active test callers:

- **Target Files > 200 Lines (Surgical Bounded-Read Anchors)**:
  - `scripts/resume_context.py` (`4270` lines): `record_state` (`L1088-L1185`), `record_gate_approval` (`L1553-L1708`), `validate_gate1_confirmation` (`L1730-L1746`), brief prompt emitter & `--gate` CLI handling (`L3705-L3760`, `L3900-L4120`).
  - `skills/dev-implementation/resources/scripts/sync_task_status.py` (`1972` lines): `check_epic_prerequisites` (`L1522-L1559`), `check-prereqs` parser and handler (`L1802-L1808`, `L1926-L1941`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`5300` lines): `_halt_with_decision` (`L1030-L1060`), `run` startup `probe_model` & post-exit armed guard (`L1465-L1570`), `step_principal_review` (`L2723-L3020`), `_draft_fix_plan` & `_escalate_fix_plan` (`L3973-L4076`), `_apply_code_fixes` (`L4190-L4324`), `_handle_review_run_failure` (`L4785-L4858`), `step_cross_model_review` (`L4859-L5034`), `render_final_executive_report` & `main` (`L5091-L5260`).
  - `rules/CRITICAL_RULES.md` (`86` lines, `8192` bytes exact cap): Rules 5 & 6 (`L36-L53`).
  - `skills/principal-review/SKILL.md` (`107` lines): step 3 reviser escalation clause (`L76-L82`).
  - `skills/cross-model-review/SKILL.md` (`128` lines): step 2–3 fix-planner & halt trigger clauses (`L89-L95`).
  - `scripts/verify.sh` (`712` lines): `SUITES` registry (`L625-L635`).
- **Downstream Regression Suites**:
  - `scripts/test_resume_context.py`, `tests/test_gate_approval_ledger.py`, `skills/dev-implementation/resources/scripts/test_sync_task_status.py`, `skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py`, `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_lte_docs_and_rules.py`, `tests/test_phase3_watchdog_se12_and_c7.py`.

## Shared Contract Impact

None — self-contained feature inside `ai-agent-tools` (`shared-contracts/` does not exist in this repository). Satellite read-only `shared-contracts/` governance is enforced inside the Role 2.1 Arbiter rules (`TIER1_CRITICAL_CONFLICT` Hard-Halt when no internal adapter workaround exists).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/full_auto_mode_skills/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/full-auto-mode-skills.xml tests/test_fam_state_and_ledger.py tests/test_fam_skill_contracts.py tests/test_fam_lifecycle_hooks.py tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py -> build/test-results/full-auto-mode-skills.xml

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Shared `.full_auto.lock` state, `bind-epic`, `compute_pivot_key`, `enforce_ttl_or_halt`, and `.jsonl` Decision Ledger | `scripts/full_auto_mode.py` (`d3nexus full-auto`) | `resume_context.py`, `sync_task_status.py`, `lifecycle_runner.py`, `full-auto-on`/`off` skills | Tier A Unit, Tier C1 Subcutaneous |
| Automated `--gate 1\|2 --by full-auto` ledger records, `[FULL-AUTO]` heartbeats, and `--allow-gate4-worktree` stacked prereqs | `resume_context.py`, `sync_task_status.py` | `.devtool/GATE_LEDGER.md`, `check-tasks` UI, stacked child worktrees | Tier A Unit, Tier C1 Integration |
| Role 2.1 Arbiter dispatches, `+1` pivot/convergence caps, Hard-Halt partial recovery, and Gate 5 Decision Ledger report | `lifecycle_runner.py` + `full_auto_mode.py` | Role 2.3 `review-fixer`, Gate 5 Executive Report, `scripts/verify.sh` | Tier C1 End-to-End Acceptance |

## Verification Environment

- **Data Isolation**: All unit and subcutaneous integration suites construct hermetic temporary Git repositories and linked `.worktrees/` checkouts inside `pytest` `tmp_path` fixtures with deterministic `now_utc` timestamps and fake persona CLI shims.
- **Forbidden Live Stores**: Tests never write to the live `ai-agent-tools` `.devtool/state/`, `~/.d3nexus/`, or `~/.gemini/config/`.
- **Needs Variables**: None (`Needs: none`).

## Comprehensive BDD Scenario Coverage

All 16 adversarial scenarios (`FAM-HP-01`..`FAM-HP-04`, `FAM-EC-01`..`FAM-EC-03`, `FAM-ST-01`..`FAM-ST-03`, `FAM-AR-01`..`FAM-AR-03`, `FAM-FR-01`..`FAM-FR-03`) across Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), and Fault Resilience (`FR`) are defined in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **3-Wave Execution Plan (Parallel Wave 1 and Parallel Wave 2)**:
  - **Wave 1 (Parallel)**: [Task 01](task_01_full_auto_state_and_decision_ledger.md) (`scripts/full_auto_mode.py`, `bin/d3nexus`, `tests/test_fam_state_and_ledger.py`) || [Task 02](task_02_full_auto_skill_pair_and_family_docs.md) (`skills/full-auto-on/*`, `skills/full-auto-off/SKILL.md`, `rules/CRITICAL_RULES.md`, `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, `tests/test_fam_skill_contracts.py`).
  - **Wave 2 (Parallel, depends on Task 01)**: [Task 03](task_03_lifecycle_gate_and_stacked_prereq_hooks.md) (`scripts/resume_context.py`, `sync_task_status.py`, `tests/test_fam_lifecycle_hooks.py`) || [Task 04](task_04_runner_role21_arbiter_and_pivot_caps.md) (`lifecycle_runner.py`, `tests/test_fam_runner_arbiter.py`).
  - **Wave 3 (depends on Tasks 01–04)**: [Task 05](task_05_end_to_end_acceptance_and_verify_registry.md) (`scripts/verify.sh`, `tests/test_fam_end_to_end_acceptance.py`).
- **Rollback Plan**: Disarming via `/full-auto-off` (or deleting `.devtool/state/full_auto_mode.json`) immediately disables all Full Auto hooks; reverting the epic merge commit removes the new skill directories and conditional guards cleanly.

## Kanban Tasks Breakdown

1. [Task 01](task_01_full_auto_state_and_decision_ledger.md) — Implement `scripts/full_auto_mode.py` and `bin/d3nexus full-auto` with shared `.full_auto.lock` `fcntl.flock`, `--git-common-dir` worktree resolution, `bind-epic` wildcard containment, line-shift-resilient `compute_pivot_key`, `enforce_ttl_or_halt`, Decision Ledger `.jsonl`, and partial-recovery report rendering (`Covers: FAM-HP-01, FAM-EC-01, FAM-EC-02, FAM-ST-01, FAM-AR-01, FAM-FR-01`; `review_tier: "full"`).
2. [Task 02](task_02_full_auto_skill_pair_and_family_docs.md) — Author `skills/full-auto-on/SKILL.md`, `skills/full-auto-on/arbiter-and-queue-protocol.md`, `skills/full-auto-off/SKILL.md`, and narrow armed exceptions in `rules/CRITICAL_RULES.md`, `skills/principal-review/SKILL.md`, and `skills/cross-model-review/SKILL.md` while keeping all byte and word caps intact (`Covers: FAM-AR-02`; `review_tier: "full"`).
3. [Task 03](task_03_lifecycle_gate_and_stacked_prereq_hooks.md) — Wire `resume_context.py --gate 1|2 --by full-auto` (calling `enforce_ttl_or_halt` before armed branching), `[FULL-AUTO]` heartbeat prefixes, Arbiter brief prompts, and `sync_task_status.py check-prereqs --allow-gate4-worktree` against unlanded SHA-bound `epic` Gate 4 receipts (`status == "PASS"`) (`Covers: FAM-HP-02, FAM-ST-02, FAM-FR-02`; `review_tier: "full"`).
4. [Task 04](task_04_runner_role21_arbiter_and_pivot_caps.md) — Wire Role 2.1 Circuit-Breaker Arbiter dispatches, structural `pivot_key` `+1` loop caps, post-Round-3 `+1` convergence pass, pre-branch `TTL_EXPIRED` & `_halt_with_decision` shared armed cleanup, `--epics` multi-epic queue coordinator, and Gate 5 Decision Ledger synthesis in `lifecycle_runner.py` (`Covers: FAM-HP-03, FAM-EC-03, FAM-ST-03, FAM-AR-03, FAM-FR-03`; `review_tier: "full"`).
5. [Task 05](task_05_end_to_end_acceptance_and_verify_registry.md) — Register Section 44 suites in `scripts/verify.sh` and certify single-invocation `lifecycle_runner.py --epics` multi-epic stacked & multi-parent queue execution, Role 2.1 arbitration, auto-disarm at Gate 5, and Unified Gate 5 report output (`Covers: FAM-HP-04`; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Preserving Word Caps on Always-Loaded Lifecycle Skills**: `skills/dev-lifecycle/SKILL.md` (`2487/2500` words) and `skills/dev-implementation/SKILL.md` (`4472/4500` words) are enforced by `tests/test_lte_docs_and_rules.py` (`LTE-AR-06`). To preserve those caps with zero bloat while keeping `/dev-lifecycle` unchanged by default, all user-facing Full Auto directives live in `skills/full-auto-on/` and `skills/full-auto-off/`, while runtime subagent brief injection lives in `resume_context.py` and `lifecycle_runner.py`.
- **[SE-02] Deterministic `now_utc` Parameter Across `full_auto_mode.py`**: All TTL-sensitive functions (`arm_full_auto`, `is_full_auto_armed`, `enforce_ttl_or_halt`, `disarm_full_auto`, `log_decision`, `complete_epic`) accept optional keyword-only `now_utc: datetime | None = None` so unit and subcutaneous tests verify `TTL_EXPIRED` Hard-Halts deterministically without wall-clock sleeps.
- **[SE-03] Git-Tracked Skill Reference Layout and Git-Ignored `skill-observations/`**: `skill-observations/` is excluded by `.gitignore` and absent in linked `.worktrees/`, while `check_task_contract.py --design` requires `(new)` files to sit at most two levels below an existing directory (`skills/`). Task 02 therefore places the on-demand reference at `skills/full-auto-on/arbiter-and-queue-protocol.md` (matching `skills/dev-brainstorming/visual-companion.md`) and omits git-ignored `skill-observations/skill-families.md` from git-tracked `Allowed files`.

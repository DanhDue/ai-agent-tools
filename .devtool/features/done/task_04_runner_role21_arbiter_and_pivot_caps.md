---
id: "task_04_runner_role21_arbiter_and_pivot_caps"
status: "done"
priority: "high"
assignee: null
epic: "full-auto-mode-skills"
dueDate: null
created: "2026-12-08T00:55:00+07:00"
modified: "2026-12-07T20:14:05Z"
completedAt: "2026-12-07T20:14:05Z"
review_tier: "full"
labels: ["runner", "architecture", "arbiter"]
order: "b02"
---

# Task 04: Wire Conditional Role 2.1 Circuit-Breaker Arbiter, Pivot Caps, and Gate 5 Decision Synthesis in lifecycle_runner.py

Epic: [full_auto_mode_skills](../../epic/full_auto_mode_skills/full_auto_mode_skills.md)

## Requirement Analysis

Extend `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` with strictly guarded `is_full_auto_armed(self.root, self.epic_slug)` hooks so disarmed runs retain 100% of `v1.42.0` behavior, while armed runs:
1. Check `enforce_ttl_or_halt` **before** branching on `is_full_auto_armed` at stage, wave, and review boundaries (`TTL_EXPIRED` Hard-Halt), route startup `dispatcher.probe_model` failures at `INITIALIZED` (`L1477-L1481`), `_halt_with_decision` (`L1030`), and a top-level `run()` post-exit non-zero guard (`L1465-L1570`) through shared armed cleanup so **every** non-zero runner stop disarms Full Auto Mode, records a checkpoint + `pending_decision.json`, sets `active_stage = "halted"`, and appends partial-queue recovery details.
2. Route high-risk findings and soft Circuit Breakers (`Debatable`, `Not shown`, compliant `SHARED_CONTRACT_CONFLICT` adapters, first-occurrence `FIX_LOOP`, and one post-Round-3 `MAX_ROUNDS_CRITICAL_REMAINING` convergence pass) through **Role 2.1 (`ai_architect_reviewer`, `--mode read-only`)** acting as the Circuit-Breaker Arbiter (`2..3` evaluated options + `selected_option` + verbatim `rationale` + `symbol`/`category` + `plan_markdown`, or `HARD_HALT`).
3. Validate and increment purely structural `compute_pivot_key` counts (`record_pivot_attempt`, zero Role 2.2 source reads), persist verbatim decisions via `log_decision`, bind Role 2.3 fix commit SHAs via `bind_decision_sha`, allow at most one post-Round-3 Arbiter Convergence Pass (`consume_arbiter_extra_round`), coordinate multi-epic queues via `--epics <slug1,slug2,...>` (`run_full_auto_queue` using `resolve_stacked_base_for_epic` and suppressing intermediate Finish stops until the final epic), call `complete_epic` on `AWAITING_FINISH`, and embed `## Autonomous Circuit-Breaker Decisions` in `render_final_executive_report()`.

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_fam_runner_arbiter.py` (new)

Read-only context:
- `.devtool/epic/full_auto_mode_skills/full_auto_mode_skills.md`
- `.devtool/epic/full_auto_mode_skills/bdd_scenarios.md`
- `scripts/full_auto_mode.py`
- `tests/test_lifecycle_runner.py`
- `tests/test_fpg_runner_personas.py`
- `tests/test_gfhs_fast_path_and_runner.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Keeping Role 2.2 (`lifecycle_runner.py`) free of direct `src/` / `tests/` reads while passing the Arbiter contract to Role 2.1 (`ai_architect_reviewer`) preserves the Four-Persona boundary and guarantees every trade-off ruling is authored by the design authority and audited at Gate 5.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`L1030-L1060`, `L1465-L1570`, `L2723-L3020`, `L3973-L4076`, `L4190-L4324`, `L4785-L5260`): add `_load_full_auto_module()`, pre-branch TTL guard `_check_full_auto_ttl_or_halt()`, shared armed cleanup inside `_halt_with_decision` plus armed startup `probe_model` routing (`L1477-L1481`) and a top-level `run()` post-exit armed cleanup guard (`_ensure_armed_failure_disarmed`), armed Role 2.1 Arbiter prompt and `autonomous_decisions` parsing in `_draft_fix_plan` / `step_principal_review`, structural `record_pivot_attempt` check on `FIX_LOOP` rows (zero Role 2.2 source reads), `bind_decision_sha` after `_apply_code_fixes`, single post-Round-3 convergence pass via `consume_arbiter_extra_round` (`--force` on Round 4 delta check), Hard-Halt disarm + partial-queue recovery output (`_hard_halt_full_auto`), `run_full_auto_queue` + `--epics` CLI coordinator (`resolve_stacked_base_for_epic` single/multi-parent ancestry check + suppressed intermediate Finish output), `complete_epic` on `AWAITING_FINISH`, `render_decisions_report` synthesis in `render_final_executive_report`, and format `lifecycle_runner.py` with `ruff format`.
  - `tests/test_fam_runner_arbiter.py` (new): integration suite covering `FAM-HP-03`, `FAM-EC-03`, `FAM-ST-03`, `FAM-AR-03`, and `FAM-FR-03`.
- **Downstream Callers**: `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_urc_lifecycle_runner_review_config.py`.
- **Cross-Platform Bridges**: `.devtool/state/full_auto_mode.json`, `.devtool/state/full_auto_decisions.<slug>.jsonl`, `.devtool/epic/<slug>/fix_plan_round<N>.md`, and `.devtool/state/<slug>.pipeline.json`.
- **Target Coverage Threshold**: >= 90% across all new Full Auto runner methods, 100% on disarmed regression parity (`FAM-AR-03`), `HARD_HALT` fail-closed disarm (`FAM-FR-03`), and Round 4 cap (`FAM-EC-03`).

### BDD SCENARIOS

Covers: FAM-HP-03, FAM-EC-03, FAM-ST-03, FAM-AR-03, FAM-FR-03

```gherkin
Scenario: [FAM-HP-03] [Tier C - Integration] Armed lifecycle_runner dispatches Role 2.1 Arbiter on soft Circuit Breakers, applies the selected plan, and embeds decisions in Gate 5 report
Given an armed "lifecycle_runner.py" execution on epic "playlist-core" where Cross-Model Review Round 1 reports a high-risk "Debatable" trade-off finding on "src/queue.py:44"
When Role 2.1 fix-planner runs with the Arbiter contract and returns status "PLANNED" with 2 evaluated options, selected_option "B", rationale "Preserves Tier-1 queue ordering invariant", and plan_markdown, followed by Role 2.3 review-fixer committing fix SHA "deadbeef" and Round 2 returning AUTO_PASS_CLEAN with Gate 4 PASS
Then the runner does not halt at Round 1, persists "FAD-01" with applied_commit_sha "deadbeef" in "full_auto_decisions.playlist-core.jsonl", writes ".devtool/epic/playlist-core/fix_plan_round1.md", transitions to "awaiting_finish", auto-disarms Full Auto Mode with disarmed_reason "gate5_reached", and includes "FAD-01" and "Preserves Tier-1 queue ordering invariant" in render_final_executive_report()

Scenario: [FAM-EC-03] [Tier C - Integration] Post-Round-3 Critical finding allows exactly one Arbiter Convergence Pass and halts if Critical findings persist after Round 4
Given an armed "lifecycle_runner.py" execution on epic "playlist-core" where Cross-Model Review Round 3 completes with 1 unresolved Critical finding ("MAX_ROUNDS_CRITICAL_REMAINING") and arbiter_extra_round_used is empty
When the runner consumes the single post-Round-3 Arbiter Convergence Pass (Role 2.1 PLANNED + Role 2.3 fix + Round 4 convergence review) and Round 4 still reports 1 unresolved Critical finding
Then arbiter_extra_round_used["playlist-core"] equals True, no Round 5 is attempted, Full Auto Mode disarms with disarmed_reason "PIVOT_EXHAUSTED_FIX_LOOP", pending_decision.json records a blocker, and active_stage equals "halted"

Scenario: [FAM-ST-03] [Tier C - Integration] Hard-Halt, TTL expiry, startup model-probe failure, and provider/quota stops on a targeted child epic disarm via shared cleanup without affecting unselected epics
Given target_epics ["playlist-core", "album-playback"] where "playlist-core" passed Gate 4 and is recorded in completed_epics
When unselected epic "unrelated-epic" fails startup model probe (verifying Full Auto Mode remains armed for ["playlist-core", "album-playback"] and "unrelated-epic" keeps baseline stage "initialized" with zero disarm/checkpoint), and then targeted stacked child "album-playback" encounters (a) Role 2.1 HARD_HALT ("TIER1_CRITICAL_CONFLICT"), (b) pre-branch runner TTL expiry ("TTL_EXPIRED"), (c) startup programmer model-probe failure at INITIALIZED ("MODEL_UNAVAILABLE" at lifecycle_runner.py:1477), or (d) review provider exhaustion / quota stop routed through _halt_with_decision ("REVIEW_PROVIDERS_EXHAUSTED")
Then the unselected epic failure leaves full_auto_mode.json armed, whereas all four targeted "album-playback" stops disarm Full Auto Mode atomically, transition active_stage to "halted", write checkpoint and pending_decision.json, preserve completed_epics ["playlist-core"], and include "## Ready-to-Land Completed Epics (Partial Queue Recovery)" naming "playlist-core" as ready for independent Gate 5 landing onto the base branch

Scenario: [FAM-AR-03] [Tier C - Integration] Disarmed lifecycle_runner preserves 100% baseline escalation behavior on high-risk fix plans
Given Full Auto Mode is NOT armed (no "full_auto_mode.json" present) in a repository running "lifecycle_runner.py" on epic "baseline-epic"
When Cross-Model Review Round 1 dispatches Role 2.1 fix-planner on a "Debatable" or "FIX_LOOP" finding and fix-planner returns status "ESCALATE"
Then the runner invokes _escalate_fix_plan, sets active_stage to "halted" and halt_reason to "FIX_PLAN_ESCALATE", records pending_decision.json, and creates zero "full_auto_decisions.*.jsonl" files

Scenario: [FAM-FR-03] [Tier C - Integration] Role 2.1 HARD_HALT on TIER1_CRITICAL_CONFLICT immediately disarms Full Auto Mode and refuses to apply any code edits
Given an armed "lifecycle_runner.py" execution on "playlist-core" where Round 1 reports a finding requiring a breaking edit to read-only "shared-contracts/"
When Role 2.1 Arbiter evaluates options and returns status "HARD_HALT" with halt_criteria ["TIER1_CRITICAL_CONFLICT"]
Then the runner dispatches zero Role 2.3 review-fixer runs, disarms Full Auto Mode with disarmed_reason "TIER1_CRITICAL_CONFLICT", sets active_stage to "halted", and records pending_decision.json with Role 2.1's conflict proof
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_runner_arbiter.py::test_fam_hp_03_armed_runner_dispatches_role21_arbiter_and_embeds_gate5_decisions` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_runner_arbiter.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_fpg_runner_personas.py tests/test_gfhs_fast_path_and_runner.py tests/test_urc_lifecycle_runner_review_config.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check --ignore SIM114 skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_fam_runner_arbiter.py && ruff check tests/test_fam_runner_arbiter.py && ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_fam_runner_arbiter.py && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_fam_runner_arbiter.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/fam_task_04.xml tests/test_fam_runner_arbiter.py` | exit 0; results build/test-results/fam_task_04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L2723-L3020`, `L3973-L4076`, `L4190-L4324`, `L4859-L5034`, `L5091-L5158`)**:
  - Currently `_draft_fix_plan` (`L3973`) accepts only `status in {"PLANNED", "ESCALATE"}` with empty `halt_criteria` for `PLANNED`, and `step_cross_model_review` (`L4859`) halts immediately on `CIRCUIT_BREAKER_HALT` in `triage_stdout` before dispatching `_draft_fix_plan` or after Round 3 `MAX_ROUNDS_CRITICAL_REMAINING`. Pre-existing `SIM114` at `L3255-L3263` in untouched wave-gate code is excluded via `--ignore SIM114` on `lifecycle_runner.py` while `tests/test_fam_runner_arbiter.py` passes default `ruff check` cleanly; run `ruff format` on `lifecycle_runner.py` so `ruff format --check` passes in `V4`.
- **New contract**:
  - **Pre-branch TTL check (`enforce_ttl_or_halt` BEFORE `is_full_auto_armed`)**: At every stage, wave, and review round entry, call `expired_halted, halt_info = full_auto_mode.enforce_ttl_or_halt(self.root, self.epic_slug)` **before** checking `is_full_auto_armed`. If `expired_halted` is `True`, set `self.state.active_stage = StageName.HALTED.value`, `self.state.halt_reason = "TTL_EXPIRED"`, `self.state.last_error = str(halt_info.get("message", "TTL_EXPIRED"))`, save state, and return `False` immediately (tested directly at runner level in `FAM-ST-03`).
  - **Shared armed cleanup in `_halt_with_decision` (`L1030`), startup `probe_model` (`L1477-L1481`), and top-level `run()` post-exit guard (`L1465-L1570`) — strictly scoped via `is_raw_armed_for_epic(self.root, self.epic_slug)`**:
    1. Whenever `_halt_with_decision` runs (including `REVIEW_PROVIDERS_EXHAUSTED` at `:4843`, `MODEL_UNAVAILABLE`, `quota_low`, `low_quota_stop`), check `full_auto_mode.is_raw_armed_for_epic(self.root, self.epic_slug)` (requiring BOTH `raw.get("armed") is True` AND normalized `self.epic_slug` membership in `raw["target_epics"]` so an unselected epic never disarms another queue!); when `True`, atomically call `full_auto_mode.disarm_full_auto(self.root, reason=halt_reason)` and append `full_auto_mode.render_decisions_report(self.root, include_partial_recovery=True)` to `decision_reason` before `record_pending_decision`, preserving the original `checkpoint_event` and `decision_kind`.
    2. At `INITIALIZED` (`L1477-L1481`), when `self.dispatcher.probe_model(...)` returns `ok == False`: first run `expired_halted, _ = full_auto_mode.enforce_ttl_or_halt(self.root, self.epic_slug)`; if not expired and `full_auto_mode.is_raw_armed_for_epic(self.root, self.epic_slug)` is `True`, route the failure directly through `self._halt_with_decision(halt_reason="MODEL_UNAVAILABLE", checkpoint_event="model_unavailable", decision_kind="blocker", decision_reason=f"Programmer probe failed: {err}")` before returning `1` (leaving unselected/disarmed epics on their exact baseline `stage="initialized"` return path!).
    3. Wrap `run()` (`L1465-L1570`) in a top-level post-exit safety net `_ensure_armed_failure_disarmed(rc)`: if `rc != 0` and `full_auto_mode.is_raw_armed_for_epic(self.root, self.epic_slug)` is still `True` (covering any direct `return 1` from `step_implementation`, `run_gate4`, or `reject_fixes` on an authorized target epic), automatically invoke `self._halt_with_decision(halt_reason=self.state.halt_reason or "RUNNER_STEP_FAILED", checkpoint_event="runner_halted", decision_kind="blocker", decision_reason=self.state.last_error or "Lifecycle runner step exited non-zero")` (`FAM-ST-03`).
  - When `full_auto_mode.is_full_auto_armed(self.root, self.epic_slug)` is `False`: zero changes to existing branches, prompts, or halt behavior (`FAM-AR-03`).
  - When `full_auto_mode.is_full_auto_armed(self.root, self.epic_slug)` is `True`:
    - When `triage` reports `CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)`, `CIRCUIT_BREAKER_HALT (FIX_LOOP)`, `Debatable`/`Not shown`, or Round 3 `MAX_ROUNDS_CRITICAL_REMAINING` (if `consume_arbiter_extra_round` returns `True`), route to `_draft_fix_plan(..., full_auto_arbiter=True)` instead of immediate halt.
    - In `_draft_fix_plan(..., full_auto_arbiter=True)`: accept `status in {"PLANNED", "HARD_HALT", "ESCALATE"}` (`"ESCALATE"` with unresolvable criteria is treated as `"HARD_HALT"`). When `status == "PLANNED"`, require non-empty `autonomous_decisions` (each validated & persisted via `full_auto_mode.log_decision` with `decided_by_persona="ai_architect_reviewer"` and resolved `ai_architect_reviewer` model ID); for any decision with `trigger == "FIX_LOOP"`, compute `pkey = full_auto_mode.compute_pivot_key(reported_location, symbol=symbol, category=category)` (purely structural, zero Role 2.2 source reads) and check `allowed, _ = full_auto_mode.record_pivot_attempt(self.root, pkey)` — if `not allowed`, override to `_hard_halt_full_auto("PIVOT_EXHAUSTED_FIX_LOOP", ...)`.
    - Store returned `decision_ids` for the round and bind the resulting fix commit SHA (`head_of(self.root)`) via `full_auto_mode.bind_decision_sha` once `_apply_code_fixes` succeeds.
    - When Round 3 ends with unresolved `Critical` findings and `consume_arbiter_extra_round(self.root, self.epic_slug)` returns `True`, apply Role 2.1's plan + Role 2.3 fix and invoke Round 4 external review with `--force` (`max_rounds` override for that single convergence verification round). If Round 4 still reports any `Critical` finding, call `_hard_halt_full_auto("PIVOT_EXHAUSTED_FIX_LOOP", ...)`.
    - `_hard_halt_full_auto(halt_code, detail)` calls `full_auto_mode.disarm_full_auto(self.root, reason=halt_code)`, appends `full_auto_mode.render_decisions_report(self.root, include_partial_recovery=True)` to the halt output/error report, records `pending_decision.json` (`kind="blocker"`), sets `active_stage = "halted"`, `halt_reason = halt_code`, saves state, and stops.
    - Multi-epic queue coordinator `run_full_auto_queue(root, epics, ...)` (`CLI: --epics SLUG1,SLUG2,...`): orders `epics` topologically by `Depends on epic`, runs `check_epic_prerequisites(..., allow_gate4_worktree=True)`, resolves single- or multi-parent base via `resolve_stacked_base_for_epic` (creating `.worktrees/<epic_dir>` stacked off that base and recording `stacked_bases[norm_slug]`), runs each epic with `suppress_intermediate_finish=True` while `idx < len(ordered) - 1`, calls `complete_epic` after each Gate 4 PASS, and prints one Unified Gate 5 Executive Report (topological landing order + per-epic findings + `render_decisions_report(epics=ordered)`) after the final epic completes.

## Definition of Done

- [x] `lifecycle_runner.py` integrates conditional Role 2.1 Circuit-Breaker Arbiter dispatch, `pivot_key` `+1` loop caps, `+1` post-Round-3 convergence pass, `TTL_EXPIRED` / partial-queue Hard-Halt reporting, `complete_epic`, and Gate 5 Decision Ledger synthesis while leaving disarmed runs untouched (V2, V3, V5) — Verified via V2/V5 (15 passed) and V3 (108 passed)
- [x] All 5 assigned scenarios (`FAM-HP-03`, `FAM-EC-03`, `FAM-ST-03`, `FAM-AR-03`, `FAM-FR-03`) pass in `tests/test_fam_runner_arbiter.py` with JUnit XML written to `build/test-results/fam_task_04.xml` (V2, V5) — 15 passed; 5/5 BDD scenarios covered and JUnit XML written
- [x] Existing `lifecycle_runner`, persona routing, Gate 4 fast-path, and unified review config regression suites pass without regressions (V3) — 108 passed, exit 0
- [x] `ruff check`, `ruff format --check`, `mypy`, and `scripts/verify.sh --static-only --quiet` pass with exit 0 (V4) — All TIER-B static checks passed, exit 0

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/full_auto_mode_skills/task_01_full_auto_state_and_decision_ledger.md).

## References & Rollback

- Reference HLD: [full_auto_mode_skills.md](../../epic/full_auto_mode_skills/full_auto_mode_skills.md)
- Rollback: Revert changes to `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` and delete `tests/test_fam_runner_arbiter.py`.

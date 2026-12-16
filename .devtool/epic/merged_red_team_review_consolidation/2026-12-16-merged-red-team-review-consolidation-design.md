# Merged Red-Team Review Consolidation Design Specification

- **Date**: 2026-12-16
- **Epic**: `merged_red_team_review_consolidation`
- **Repository**: `ai-agent-tools` (`d3nexus`)
- **PIC**: trananh
- **Status**: Approved (Gate 1)
- **Depends on epic**: `verification_and_ledger_hardening` (Done, merged at `255dedd4`)
- **Decision Record**: [ADR 0002](../../../docs/adr/0002-fold-critic-into-cross-family-reviews.md)
- **Empirical Evidence**: [Critic Consolidation and Merged Red-Team Review Spike and A/B Report](../../../docs/reports/2026-12-16-critic-consolidation-and-merged-review-ab-report.md)

## Table of Contents

- [1. Problem Statement and Goals](#1-problem-statement-and-goals)
- [2. Architecture and Component Contracts](#2-architecture-and-component-contracts)
  - [2.1 Cross-Family Candidate Routing and Load-Bearing Fail-Closed Guard](#21-cross-family-candidate-routing-and-load-bearing-fail-closed-guard)
  - [2.2 Two-Phase Merged Red-Team Prompt and Reply Schema](#22-two-phase-merged-red-team-prompt-and-reply-schema)
  - [2.3 Hard Two-Round Convergence Cap and Round 2 Shared-State Symmetry](#23-hard-two-round-convergence-cap-and-round-2-shared-state-symmetry)
  - [2.4 Full Auto Anti-False-Oppose Guard and Gate 2 Stamp Simplification](#24-full-auto-anti-false-oppose-guard-and-gate-2-stamp-simplification)
  - [2.5 Single SHA-Bound Review Records, Audit Flag Derivation, and Legacy Fallback](#25-single-sha-bound-review-records-audit-flag-derivation-and-legacy-fallback)
  - [2.6 Configuration Deprecation Hygiene, Skill Sync, and Stage 1 Opt-In Pointer](#26-configuration-deprecation-hygiene-skill-sync-and-stage-1-opt-in-pointer)
- [3. Data Flow and Error-Handling Invariants](#3-data-flow-and-error-handling-invariants)
- [4. Testing, Existing-Test Amendments, and Acceptance Criteria](#4-testing-existing-test-amendments-and-acceptance-criteria)
- [5. Risks and Dependencies](#5-risks-and-dependencies)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## 1. Problem Statement and Goals

Across three consecutive shipped epics (`design_time_risk_prompts`, `lesson_player_decouple`, and `project_charter_backpressure`) and the hermetic three-case A/B benchmark in [`2026-12-16-critic-consolidation-and-merged-review-ab-report.md`](../../../docs/reports/2026-12-16-critic-consolidation-and-merged-review-ab-report.md), running `--kind critic` as a standalone external review pass exposed four structural defects:

1. **Redundant cost with zero exclusive `Critical` recall**: Six standalone Critic passes found `0` exclusive `Critical` defects while multiplying external review calls and latency (`1833 s` across three Stage 2 `oppose` passes on `project_charter_backpressure` vs. `414 s` for one blind cross-family Principal Review round).
2. **Post-convergence Gate 4 SHA contention**: Writing and committing `critic_review.json` after Cross-Model Review convergence moved `HEAD` outside `review_results.md`, invalidating `gate4_receipt.json` on `lesson_player_decouple` and triggering redundant Gate 4 execution.
3. **Missing cross-family enforcement on primary reviews (`Obs 2415`)**: `_resolve_candidate_providers` in `run_external_review.py` walked `review.provider_priority` without partitioning by `design_families`, allowing same-family reviewers to confirm their own family's design or code silently when earlier providers ran low on quota.
4. **Unguided `oppose` loops and post-fix delta blindness**: Standalone Critic lacked `Shared Context Ledger` / `Verify-Then-Close` memory across passes, while Round 2/3 `Diff-Hunk Isolation` in Cross-Model Review hid sibling readers of shared state (`C-1` in `scripts/back_pressure.py`).

**Goal**: Implement [ADR 0002](../../../docs/adr/0002-fold-critic-into-cross-family-reviews.md) across the `d3nexus` kit — retiring standalone `--kind critic`, embedding cross-family routing (with fail-closed protection on `load_bearing_paths`), Phase A Red-Team critique (`Position`, `Strongest-Objection`, `Top-3-Risks`), the Round 2 Shared-State Symmetry Rule, the hard 2-round convergence cap, and the Full Auto Anti-False-Oppose Guard directly into Principal Review and Cross-Model Review.

## 2. Architecture and Component Contracts

```mermaid
flowchart TD
    subgraph Routing["2.1 Cross-Family Candidate Walk"]
        P1["run_external_review.py: _resolve_candidate_providers"]
        P1 -->|"Cross-family eligible"| RUN["Execute Merged Red-Team Prompt (Phase A + Phase B)"]
        P1 -->|"Cross-family exhausted + load_bearing_paths"| EX3["Fail Closed: EXIT_CANDIDATES_EXHAUSTED (exit 3)"]
        P1 -->|"Cross-family exhausted + non-load-bearing"| FB["Same-Family Fallback + stderr notice + Skipped ledger"]
        FB --> RUN
    end

    subgraph Prompts["2.2 & 2.3 Two-Phase Prompt + 2-Round Cap"]
        RUN --> R1["Round 1 (Full Scope): Position + Strongest-Objection + Top-3-Risks + Verdict"]
        R1 -->|"0 Critical/Important"| CONV["Record in principal_review.md / review_results.md"]
        R1 -->|"Valid Blockers"| FIX["Single Fix Pass (Role 2.1 Reviser or Role 2.3 Fixer)"]
        FIX --> R2["Round 2 (Cap = 2): Verify-Then-Close + Shared-State Symmetry Check"]
        R2 -->|"0 Critical/Important"| CONV
        R2 -->|"Blockers remain or (Full Auto oppose + Critical)"| HALT["CIRCUIT_BREAKER_HALT"]
    end

    subgraph GateAudit["2.4 & 2.5 Audit & Gate Summaries"]
        CONV --> AUD["audit_epic.py & review-report: review-concerns / review-missing / same-family-review"]
        AUD --> G25["Gate 2 / Gate 5 Human Summary (zero post-convergence JSON commits)"]
    end
```

### 2.1 Cross-Family Candidate Routing and Load-Bearing Fail-Closed Guard

- **Targets**: [`skills/dev-implementation/resources/scripts/run_external_review.py`](../../../skills/dev-implementation/resources/scripts/run_external_review.py), [`scripts/persona_config.py`](../../../scripts/persona_config.py), and [`skills/dev-implementation/resources/scripts/critic_review.py`](../../../skills/dev-implementation/resources/scripts/critic_review.py) (reused for `design_families()` and load-bearing detection helpers).
- **Contract**:
  - When `--auto-quota` is active for `--kind principal`, `--kind code`, or `--kind epic`, `_resolve_candidate_providers` resolves the excluded author families:
    - Stage 2 (`--kind principal`): `design_families(root, hld_text)` from the epic HLD's `Design model` line (falling back to the resolved `ai_architect_reviewer` binding family).
    - Stage 3/4 (`--kind code` / `--kind epic`): `design_families(root, hld_text)` unioned with the `programmer` binding family when at least one configured provider in `provider_priority` sits outside both families; otherwise `design_families(root, hld_text)` remains the mandatory exclusion set.
  - Partition candidate `(provider, profile)` pairs in `provider_priority` order into `cross_family_candidates` (known model family not in excluded families) followed by `same_family_candidates`.
  - **Mandatory Load-Bearing Fail-Closed Rule**: Determine `is_load_bearing_epic(root, epic_dir, base)` using `charter.json` (`R10` task `Allowed files` + Stage 2/3 git diff against `base` via `audit_load_bearing`). If `is_load_bearing_epic` is `True` and every `(provider, profile)` pair in `cross_family_candidates` fails pre-launch quota/entitlement checks or runtime quota/auth probes, **never** try `same_family_candidates` — print the per-candidate skip ledger and exit `3` (`EXIT_CANDIDATES_EXHAUSTED`).
  - **Non-Load-Bearing Fallback Disclosure (`Obs 2415`)**: When `is_load_bearing_epic` is `False` and `cross_family_candidates` are exhausted, trying `same_family_candidates` is permitted only with an explicit `stderr` warning (`warning: all cross-family review candidates exhausted; falling back to same-family <cli>/<profile> (<family>)`), a persisted `- **Family**: <family> (same-family fallback)` line, and a persisted `- **Skipped**: <compact skip ledger>` metadata line in every recorded round of `principal_review.md` and `review_results.md`.
  - Explicit single-provider overrides (`--cli <provider>` without `--auto-quota`) continue honoring the caller's explicit provider selection while still recording `- **Family**:` metadata (and tagging `same-family` when it matches `design_families`).

### 2.2 Two-Phase Merged Red-Team Prompt and Reply Schema

- **Targets**: [`skills/principal-review/references/principal-review-prompt.md`](../../../skills/principal-review/references/principal-review-prompt.md), [`skills/dev-implementation/references/external-review-prompt.md`](../../../skills/dev-implementation/references/external-review-prompt.md), and reply parsing/rendering in [`skills/dev-implementation/resources/scripts/run_external_review.py`](../../../skills/dev-implementation/resources/scripts/run_external_review.py).
- **Contract**:
  - Prepend **Phase A — Red-Team / Adversarial Critique** ahead of the existing contract checklist (**Phase B — Contract, Dynamic Probing & Traceability Audit**) in both prompts:
    - Challenge core architectural assumptions, failure/recovery paths, concurrency/lock invariants, and cross-module state symmetry before checking contract rows.
    - Attack `LCD-1..LCD-3` (`DESIGN_RISKS`) first in Stage 2 and changed production/load-bearing modules first in Stage 3/4.
  - Extend the mandatory closing verdict block (preserving backward compatibility in parser helpers for historical rounds that contain only `Verdict:`):
    ```text
    Position: approve | concerns | oppose
    Strongest-Objection: <one concise sentence, or "none" when Position is approve>
    Top-3-Risks:
    1. <highest-risk assumption, edge case, or defect — or "none">
    2. <second risk — optional when none>
    3. <third risk — optional when none>
    Verdict: PASS | CHANGES REQUIRED
    [Critical|Important|Minor] <artefact>:<location> — <problem>. Proposed: <edit>
    ```
  - Stance calibration rules in prompt and validator:
    - `Position: approve` is valid when `Verdict: PASS` and no material unverified assumption remains (`Strongest-Objection: none`).
    - `Position: concerns` is used when residual design trade-offs, non-blocking assumptions, or `Important`/`Minor` findings warrant human awareness or bounded revision.
    - `Position: oppose` is reserved strictly for fundamental architectural flaws or `[Critical]` defects that break the epic's goal or corrupt data/security boundaries.
  - Persist `- **Position**:`, `- **Strongest-Objection**:`, and a `### Red-Team Top-3 Risks` block in each completed round of `principal_review.md` and `review_results.md`.

### 2.3 Hard Two-Round Convergence Cap and Round 2 Shared-State Symmetry

- **Targets**: [`scripts/personas.default.json`](../../../scripts/personas.default.json), [`scripts/persona_config.py`](../../../scripts/persona_config.py), [`skills/dev-implementation/resources/scripts/run_external_review.py`](../../../skills/dev-implementation/resources/scripts/run_external_review.py), [`skills/principal-review/references/document-triage.md`](../../../skills/principal-review/references/document-triage.md), and [`skills/cross-model-review/references/review-triage.md`](../../../skills/cross-model-review/references/review-triage.md).
- **Contract**:
  - Change default `max_principal_review_passes` and `max_cross_model_review_passes` in `scripts/personas.default.json` (and fallback constants in `persona_config.py` / `run_external_review.py` / `lifecycle_runner.py`) from `3` to `2`. Explicit `--max-rounds N` or `/d3nexus:dev-config limits` overrides remain respected.
  - In `delta_round_context()` (Round 2 confirmation), add Rule 4 (**Shared-State & Sibling-Reader/Writer Symmetry Rule**):
    - Whenever a Round 1 fix modifies a shared file format, ledger, lock protocol, environment variable, schema, or interface port, the Round 2 reviewer MUST inspect sibling readers, writers, and callers of that shared resource across the repository (lifting `Diff-Hunk Isolation` strictly for symmetry verification of the Round 1 fix) to verify no cross-module drift or read-only/concurrency regression was introduced.
  - Convergence semantics at Round 2 (`round >= max_rounds`):
    - If `>= 1` `[Critical]` or `[Important]` finding remains open in Round 2 triage, emit `CIRCUIT_BREAKER_HALT` (`MAX_ROUNDS_BLOCKERS_REMAINING` / `MAX_ROUNDS_CRITICAL_REMAINING`) for Role 1.0 (or Role 2.1 `+1` post-cap arbiter pass ONLY when armed under `full-auto-on` and within its existing `+1` cap).
    - If `0` `[Critical]` and `0` `[Important]` findings remain (`Verdict: PASS`), Round 2 converges (`AUTO_PASS_CLEAN` or `AUTO_PASS_FINAL_MINOR_SWEEP`), carrying any `Position: concerns` (or unbacked `Position: oppose`) forward to Gate 2 / Gate 5 human summaries without opening a Round 3.

### 2.4 Full Auto Anti-False-Oppose Guard and Gate 2 Stamp Simplification

- **Targets**: [`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`](../../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py), [`scripts/full_auto_mode.py`](../../../scripts/full_auto_mode.py), [`scripts/resume_context.py`](../../../scripts/resume_context.py), [`skills/dev-implementation/resources/scripts/run_external_review.py`](../../../skills/dev-implementation/resources/scripts/run_external_review.py) (`triage`), and [`skills/full-auto-on/arbiter-and-queue-protocol.md`](../../../skills/full-auto-on/arbiter-and-queue-protocol.md).
- **Contract**:
  - **Anti-False-Oppose Guard**:
    - In `triage` and `lifecycle_runner.py`, evaluate `oppose_is_hard_halt = (position == "oppose" and critical_count >= 1)`.
    - When `d3nexus:full-auto-on` is armed:
      - If `position == "oppose"` AND `critical_count >= 1`: trigger `CIRCUIT_BREAKER_HALT` (`REVIEW_OPPOSE_CRITICAL`) / Full Auto Hard-Halt Safety Floor (`TIER1_CRITICAL_CONFLICT` / `REVIEW_OPPOSE_CRITICAL`), disarm Full Auto, record `--pending-decision`, and stop for Role 1.0.
      - If `position == "oppose"` AND `critical_count == 0`: do **not** hard-halt Full Auto mid-run. Log a deterministic `rule` ledger entry (`REVIEW_OPPOSE_NON_CRITICAL` / `REVIEW_CONCERNS_RECORDED`) via `full_auto_mode.log_rule_entry`, proceed through normal `Important`/`Minor` remediation or convergence, and surface the `oppose`/`concerns` objection prominently at Gate 2 / Gate 5.
  - **Gate 2 Pre-Stamp Simplification**:
    - Remove the pre-Gate-2 `critic_design.json` / `DESIGN_CRITIC_*` enforcement gate from `resume_context.py --gate 2 --by full-auto` and `full_auto_mode.py`, because Red-Team design critique now executes inside Principal Review Round 1 immediately after Gate 2 readiness passes. Keep historical `DESIGN_CRITIC_*` ledger entries renderable in `d3nexus full-auto render-report`.

### 2.5 Single SHA-Bound Review Records, Audit Flag Derivation, and Legacy Fallback

- **Targets**: [`skills/dev-implementation/resources/scripts/audit_epic.py`](../../../skills/dev-implementation/resources/scripts/audit_epic.py), [`skills/dev-implementation/resources/scripts/critic_review.py`](../../../skills/dev-implementation/resources/scripts/critic_review.py), and [`skills/dev-implementation/resources/scripts/run_external_review.py`](../../../skills/dev-implementation/resources/scripts/run_external_review.py).
- **Contract**:
  - Retire active provider execution for `--kind critic`, `critic-eligibility`, and `critic-decision` in `run_external_review.py`: invoking them exits `2` with a clear migration message referencing `ADR 0002` (`standalone --kind critic is retired; Red-Team critique and cross-family routing now run inside --kind principal and --kind code`).
  - Remove post-convergence `_run_code_critic` execution from `lifecycle_runner.py` so zero commits occur between Cross-Model Review convergence and `gate4-verifier`.
  - Update `audit_epic.py` (`### Red-Team Review` / `### Critic` compatibility section and `HUMAN_READ_REQUIRED` reason codes):
    - When `.devtool/epic/<epic_dir>/review_results.md` has at least one completed round with `- **Position**:`:
      - If no production path changed (`production_paths_changed == []`): no review-stance reason code is added.
      - If the latest completed round's `Position` is `concerns` or `oppose`: emit reason code `review-concerns` (and list `Strongest-Objection`).
      - If the latest completed round used a same-family reviewer (`same-family fallback` or family in `design_families`): emit reason code `same-family-review`.
    - When `review_results.md` is absent on a branch with changed production paths (and no legacy current `critic_review.json` exists): emit `review-missing`.
    - **Historical Fallback**: When `review_results.md` has completed rounds that predate `- **Position**:` (legacy epics), fall back to `critic_review.evaluate_code_record()` so historical `critic_review.json` files continue reporting accurately without breaking archived tests or rebinds.
  - Keep `run_external_review.py review-report` (with `critic-report` retained as a backward-compatible CLI alias) to render the Gate 5 `**Red-Team Review**` + `**Least-Confident Decisions**` summary block directly from `review_results.md` and `principal_review.md` (with legacy `critic_*.json` fallback).

### 2.6 Configuration Deprecation Hygiene, Skill Sync, and Stage 1 Opt-In Pointer

- **Targets**: [`scripts/dev_config.py`](../../../scripts/dev_config.py), [`scripts/persona_config.py`](../../../scripts/persona_config.py), [`rules/CRITICAL_RULES.md`](../../../rules/CRITICAL_RULES.md), [`skills/dev-brainstorming/SKILL.md`](../../../skills/dev-brainstorming/SKILL.md), [`skills/dev-designer/SKILL.md`](../../../skills/dev-designer/SKILL.md), [`skills/dev-designer/references/design-risk-sections.md`](../../../skills/dev-designer/references/design-risk-sections.md), [`skills/dev-lifecycle/SKILL.md`](../../../skills/dev-lifecycle/SKILL.md), [`skills/dev-lifecycle/references/autonomous-mode.md`](../../../skills/dev-lifecycle/references/autonomous-mode.md), [`skills/dev-lifecycle/references/principal-review.md`](../../../skills/dev-lifecycle/references/principal-review.md), [`skills/principal-review/SKILL.md`](../../../skills/principal-review/SKILL.md), [`skills/cross-model-review/SKILL.md`](../../../skills/cross-model-review/SKILL.md), [`skills/dev-implementation/SKILL.md`](../../../skills/dev-implementation/SKILL.md), [`skills/dev-implementation/references/gate4-semantic-integrity.md`](../../../skills/dev-implementation/references/gate4-semantic-integrity.md), [`skills/dev-config/SKILL.md`](../../../skills/dev-config/SKILL.md), [`skills/dev-config/references/critic-settings.md`](../../../skills/dev-config/references/critic-settings.md), and [`skills/full-auto-on/SKILL.md`](../../../skills/full-auto-on/SKILL.md).
- **Contract**:
  - **Graceful `review.critic_priority` Deprecation**:
    - Existing `.agents/config/personas.json` and `$REAL_HOME/.d3nexus/personas.json` files containing `review.critic_priority` MUST load without error, emitting a non-fatal deprecation warning in `dev_config.py status` and `dev_config.py review` (`Legacy 'review.critic_priority' is deprecated under ADR 0002 and ignored; cross-family routing uses 'review.provider_priority'. Run 'dev-config review critic-priority --reset' to remove it.`).
    - `dev_config.py status` and `dev_config.py review` replace the `Critic eligible:` line with `Cross-family review eligible: <entries> (design family: <family>; priority: <order>)`.
    - `dev_config.py review critic-priority --reset` remains functional to delete stale keys from `global` or `project` configs; setting a new `critic-priority` list exits `2` with a migration message pointing to `dev-config review priority`.
  - **Stage 1 Pre-Gate-1 Cross-Family Pointer (`Obs 2417`)**:
    - Update `skills/dev-brainstorming/SKILL.md` (`User Review Gate`) to state explicitly that Role 1.0 is the default second viewpoint at Gate 1, and document the opt-in cross-family pre-Gate-1 review command (`python3 skills/dev-implementation/resources/scripts/run_external_review.py run --kind principal --doc <spec_path> --base <base_branch> --auto-quota`) when an external adversarial read is requested before Gate 1.
  - Retire superseded backlog card `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md` when Stage 2 writes Epic B's canonical task contracts.

## 3. Data Flow and Error-Handling Invariants

1. **Deterministic Family Exclusion**: A provider whose resolved review model maps to `unknown` family is never classified as `cross_family_candidates`; it is treated as ineligible for cross-family priority and logged in the skip ledger.
2. **Load-Bearing Detection Parity**: Stage 2 (`--kind principal`) detects load-bearing impact from both `git diff <merge_base>..HEAD` and task `Allowed files` patterns matching `charter.json` `load_bearing_paths` (matching `check_epic_readiness.py` `R10`), while Stage 3/4 (`--kind code` / `--kind epic`) detects load-bearing impact from committed branch changes via `audit_load_bearing`. Both stages fail closed with `exit 3` (`EXIT_CANDIDATES_EXHAUSTED`) if zero cross-family candidates can run.
3. **Backward-Compatible Reply Parsing**: If an LLM response omits `Position:` on a non-epic `--doc` review or historical replay, `parse_merged_verdict()` defaults `Position` conservatively (`concerns` when findings exist, `approve` when `Verdict: PASS` and `0` findings) or rejects malformed epic replies during live runs if the `Position:` header is missing, advancing/reporting cleanly without writing corrupt markdown.
4. **Zero Post-Convergence Tree Drift**: Because `Position`, `Strongest-Objection`, `Top-3-Risks`, `- **Family**:`, and `- **Skipped**:` live inside `review_results.md` (committed before `gate4-verifier` executes), `gate4-verifier` certifies the exact final commit SHA at Gate 4 with zero subsequent critic commits.

## 4. Testing, Existing-Test Amendments, and Acceptance Criteria

1. **New Integration & BDD Suites**:
   - Cross-family candidate partitioning, skip-ledger recording (`Obs 2415`), non-load-bearing same-family fallback disclosure, and load-bearing fail-closed `EXIT_CANDIDATES_EXHAUSTED` (`exit 3`).
   - Two-phase Merged Red-Team prompt rendering (`Phase A` + `Phase B`), `Position` / `Strongest-Objection` / `Top-3-Risks` extraction, Round 2 Shared-State Symmetry prompt injection, and 2-round default convergence cap.
   - Full Auto Anti-False-Oppose Guard (`Position: oppose` + `>= 1` `[Critical]` -> hard-halt; `Position: oppose` + `0` `[Critical]` -> rule log + continue to Gate 2 / Gate 5 summary) and pre-Gate-2 `--gate 2 --by full-auto` stamp without `critic_design.json`.
   - `audit_epic.py` `HUMAN_READ_REQUIRED` derivation (`review-concerns`, `same-family-review`, `review-missing`) with read-only fallback to historical `critic_review.json`, plus `personas.json` `review.critic_priority` deprecation handling.
2. **Authorized Existing-Test Amendments (`(amend)`)**:
   - Existing tests introduced in `design_time_risk_prompts` and `project_charter_backpressure` (`tests/test_dtrp_*`, `tests/test_pcb_*`, `scripts/test_resume_context.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`, and `scripts/test_lifecycle_document_contract.py`) that pin `max_*_review_passes == 3`, active `--kind critic` CLI execution, or pre-Gate-2 `critic_design.json` stamps will be enumerated with exact `(amend) — <reason>` markers in Stage 2 task contracts after source line verification.
3. **Suite Registration**:
   - Register all new Epic B integration test suites in `scripts/verify.sh` (Section 50) and pass full `scripts/verify.sh` + `@quality_check --profile epic` + `d3nexus prove-tests`.

## 5. Risks and Dependencies

- **Risk 1 — Existing test surface pinning `--kind critic` (`tests/test_dtrp_*` and `tests/test_pcb_*`)**: Several recent acceptance suites test `--kind critic` end-to-end. *Mitigation*: Stage 2 `dev-designer` will run a read-only grep across `tests/` and `scripts/test_*.py` to inventory every test pinning `--kind critic`, `3`-round defaults, or `DESIGN_CRITIC_*` Gate 2 stamps, granting explicit `(amend)` authorizations only where the contract intentionally changed under `ADR 0002` while preserving historical `critic_review.json` reader unit tests.
- **Risk 2 — Single-provider global `personas.json` configurations**: If a developer sets `review.provider_priority = ["agy"]` pinned to a model in the same family as `ai_architect_reviewer`, load-bearing epics will return `exit 3` (`EXIT_CANDIDATES_EXHAUSTED`). *Mitigation*: `dev_config.py status` and `dev_config.py review` will display `Cross-family review eligible:` upfront and warn clearly when zero cross-family providers are configured. (In the current global setup, `ai_architect_reviewer` is `google` `gemini-4-carbon-high` while `review.providers.agy` is `anthropic` `claude-opus-5-5-high`, which is natively cross-family.)
- **Dependencies**: Depends on `verification_and_ledger_hardening` (landed on `main` at `255dedd4`). No external package dependencies.

## Shared Contract Warnings

- No `shared-contracts/` directory or satellite symlink topology exists in `ai-agent-tools` (verified clean at `main` `255dedd4`).
- Internal cross-project configuration compatibility is preserved: existing `.agents/config/personas.json` and `$REAL_HOME/.d3nexus/personas.json` files containing legacy `review.critic_priority` keys load without error and emit a non-fatal deprecation warning; archived epics containing `critic_design.json`, `critic_review.json`, and `critic_measurement.md` remain valid under `audit_epic.py` fallback and Gate 4 fast-path rebinding.

## Non-Goals

- No automatic external review round is added before Gate 1: Role 1.0 remains the default reviewer of Stage 1 specs, with ad-hoc document review documented as an opt-in command only.
- No mid-tier or local model downgrade is introduced for Merged Red-Team Reviews: frontier high-effort provider bindings remain required.
- Unrelated autonomous runner hygiene items logged during Epic A (`Obs 2422` parent idle-timeout clamping and `Obs 2423` worktree-local binary path prepending) are left to their own focused maintenance cards rather than bundled into this review-architecture epic.

## Shipped Announcement

Architectural and code reviews now challenge core assumptions and verify contract compliance in one unified cross-family pass instead of running a separate post-review critic stage. Reviews converge in at most two rounds while checking sibling readers of any shared state touched during fixes, cutting external model calls and review wait times by more than half without sacrificing defect detection. Full Auto runs no longer halt mid-pipeline on non-critical trade-off objections, load-bearing changes refuse silent same-family fallback when cross-family quota runs dry, and final quality certification never goes stale from post-review metadata commits.

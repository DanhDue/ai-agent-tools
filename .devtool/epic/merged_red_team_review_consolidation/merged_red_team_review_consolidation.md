# Merged Red-Team Review Consolidation High-Level Design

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

- **Epic name**: `merged_red_team_review_consolidation`
- **Status**: In Progress
- **PIC**: `trananh`
- **Target release**: Next `d3nexus` plugin release
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: `verification_and_ledger_hardening`
- **Source Spec**: [Merged Red-Team Review Consolidation Design Specification](2026-12-16-merged-red-team-review-consolidation-design.md)
- **Decision Record**: [ADR 0002](../../../docs/adr/0002-fold-critic-into-cross-family-reviews.md)
- **Change kind**: feature
- **Design model**: `gemini-4-carbon-high`

## Background

Across three consecutive shipped epics (`design_time_risk_prompts`, `lesson_player_decouple`, and `project_charter_backpressure`) and the three-case hermetic A/B benchmark in [`2026-12-16-critic-consolidation-and-merged-review-ab-report.md`](../../../docs/reports/2026-12-16-critic-consolidation-and-merged-review-ab-report.md), running `--kind critic` as a standalone external review pass exposed four structural defects:

1. **Redundant cost with zero exclusive `Critical` recall**: Six standalone Critic passes found `0` exclusive `Critical` defects while multiplying external review calls and latency (`1833 s` across three Stage 2 `oppose` passes on `project_charter_backpressure` vs. `414 s` for one blind cross-family Principal Review round).
2. **Post-convergence Gate 4 SHA contention**: Writing and committing `critic_review.json` after Cross-Model Review convergence moved `HEAD` outside `review_results.md`, invalidating `build/quality/gate4_receipt.json` on `lesson_player_decouple` and forcing a redundant 28-minute Gate 4 re-run.
3. **Missing cross-family enforcement on primary reviews (`Observation 2415`)**: `_resolve_candidate_providers` in `run_external_review.py` walked `review.provider_priority` without partitioning by `design_families`, allowing same-family reviewers to confirm their own family's design or code silently when earlier providers ran low on quota.
4. **Unguided `oppose` loops and post-fix delta blindness**: Standalone Critic had no `Shared Context Ledger` or `Verify-Then-Close` round memory, while Round 2/3 `Diff-Hunk Isolation` in Cross-Model Review hid sibling readers of shared state (`C-1` in `scripts/back_pressure.py`).

Prerequisite Epic A ([`verification_and_ledger_hardening`](../verification_and_ledger_hardening/verification_and_ledger_hardening.md)) is complete and merged on `main` (`255dedd4`), and [ADR 0002](../../../docs/adr/0002-fold-critic-into-cross-family-reviews.md) (`bf07a2f6`) adopted full consolidation into two-round cross-family Merged Red-Team Reviews.

## Goals and Non-Goals

### Goals

1. **Cross-Family Candidate Routing + Load-Bearing Fail-Closed Guard (`Observation 2415`)**: Partition `--auto-quota` candidates in `run_external_review.py` so known cross-family providers run first; fail closed with `EXIT_CANDIDATES_EXHAUSTED` (`exit 3`) when an epic touches `.agents/config/charter.json` `load_bearing_paths` (via Stage 2 `R10` task `Allowed files` or Stage 3/4 `git diff` / `.agents/config/charter.json`) and all cross-family candidates are exhausted; allow non-load-bearing fallback only with an explicit `stderr` warning, `- **Family**: <family> (same-family fallback)`, and `- **Skipped**: <ledger>` metadata.
2. **Two-Phase Merged Red-Team Prompts and Reply Schema**: Prepend **Phase A — Red-Team / Adversarial Critique** ahead of **Phase B — Contract, Dynamic Probing & Traceability Audit** in `principal-review-prompt.md` and `external-review-prompt.md`, parsing and persisting `Position: approve | concerns | oppose`, `Strongest-Objection`, and `### Red-Team Top-3 Risks` in `principal_review.md` and `review_results.md` while keeping legacy `Verdict:`-only replies backward-compatible.
3. **Hard Two-Round Convergence Cap + Round 2 Shared-State Symmetry**: Lower default `max_principal_review_passes` and `max_cross_model_review_passes` from `3` to `2`, inject Rule 4 (**Shared-State & Sibling-Reader/Writer Symmetry Rule**) into `delta_round_context()`, and emit `CIRCUIT_BREAKER_HALT` (`MAX_ROUNDS_CRITICAL_REMAINING` or `MAX_ROUNDS_BLOCKERS_REMAINING`) whenever `Critical` or `Important` findings survive Round 2 (`round >= max_rounds`).
4. **Full Auto Anti-False-Oppose Guard & Gate 2 Stamp Simplification**: Under armed `d3nexus:full-auto-on`, trigger Hard-Halt Safety Floor `REVIEW_OPPOSE_CRITICAL` **if and only if** `Position: oppose` is accompanied by `>= 1` `[Critical]` finding; otherwise log deterministic `rule` ledger entries (`REVIEW_OPPOSE_NON_CRITICAL` or `REVIEW_CONCERNS_RECORDED`) and continue without halting mid-run. Remove the pre-Gate-2 `critic_design.json` requirement from `resume_context.py --gate 2 --by full-auto` while keeping `client-production` load-bearing refusal and historical `DESIGN_CRITIC_*` report rendering intact.
5. **Single SHA-Bound Review Record, Audit Flag Derivation & Historical Fallback**: Retire active `--kind critic`, `critic-eligibility`, and `critic-decision` execution (`exit 2` with `ADR 0002` migration notice), remove post-convergence `_run_critic_step` commits from `lifecycle_runner.py`, derive `review-concerns`, `same-family-review`, and `review-missing` from `review_results.md` in `audit_epic.py` (with read-only fallback to historical `critic_review.json`), and expose `review-report` (`critic-report` alias) rendering `**Red-Team Review**` + `**Least-Confident Decisions**`.
6. **Configuration Deprecation Hygiene, Skill/Rule Sync, `Observation 2417` Pointer & Section 50 Registration**: Tolerate legacy `review.critic_priority` in `personas.json` with a non-fatal deprecation warning and `--reset` cleanup (refusing new `critic-priority` lists with `exit 2`), replace `Critic eligible:` with `Cross-family review eligible:`, document opt-in Stage 1 `--kind principal --doc <spec_path>` in `dev-brainstorming` (`Observation 2417`), synchronize rules/skills/references within byte/word budgets, retire `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md`, and register all seven Epic B suites in Section `"50"` of `scripts/verify.sh`.

### Non-Goals

- Adding an automatic external review round before Gate 1 (Role 1.0 remains the default Stage 1 reviewer, with `--kind principal --doc` documented as opt-in).
- Downgrading external review bindings to mid-tier or local models.
- Modifying archived `critic_design.json`, `critic_review.json`, or `critic_measurement.md` files on previously completed epics, or removing their fast-path Gate 4 rebind allowance in `verify_polyglot_registry.py`.
- Bundling unrelated runner/worktree observations (`Observation 2422` parent idle-timeout clamping and `Observation 2423` worktree-local `PATH` prepending).

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph ConfigAndRouting["1. Config Defaults & Cross-Family Routing"]
        PC["personas.default.json + persona_config.py + dev_config.py (cap=2, Cross-family eligible, critic_priority deprecation)"] --> RCP["run_external_review.py: _resolve_candidate_providers + _partition_review_candidates"]
        RCP -->|"Cross-family available"| EXEC["Two-Phase Merged Red-Team Prompt (Phase A + Phase B)"]
        RCP -->|"Cross-family exhausted + is_load_bearing_epic"| EX3["Fail Closed: EXIT_CANDIDATES_EXHAUSTED (exit 3)"]
        RCP -->|"Cross-family exhausted + non-load-bearing"| FB["Same-Family Fallback + stderr notice + Family/Skipped metadata"]
        FB --> EXEC
    end

    subgraph Funnel["2. Two-Round Funnel & Anti-False-Oppose"]
        EXEC --> R1["Round 1: Position + Strongest-Objection + Top-3-Risks + Verdict"]
        R1 -->|"0 Critical/Important"| REC["Single SHA-Bound Record (principal_review.md / review_results.md)"]
        R1 -->|"Full Auto oppose + >=1 Critical"| HH["Hard-Halt: REVIEW_OPPOSE_CRITICAL (disarm + pending-decision)"]
        R1 -->|"Valid Blockers"| FIX["1 Fix Pass (Role 2.1 Reviser or Role 2.3 Fixer)"]
        FIX --> R2["Round 2 (Cap=2): Verify-Then-Close + Rule 4 Shared-State Symmetry"]
        R2 -->|"0 Critical/Important (oppose/concerns logged if 0 Critical)"| REC
        R2 -->|">=1 Critical or Important remain"| CB["CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL/BLOCKERS_REMAINING)"]
    end

    subgraph AuditAndGate5["3. Gate 4 Audit & Gate 5 Summary (Zero Post-Convergence Commits)"]
        REC --> AUD["audit_epic.py + critic_review.py: review-concerns / same-family-review / review-missing (legacy critic_review.json fallback)"]
        AUD --> G45["Gate 4 Certification (intact SHA) -> review-report (critic-report alias) at Gate 5"]
    end
```

```mermaid
sequenceDiagram
    participant R22 as "LifecycleRunner / Role 2.2"
    participant RER as "run_external_review.py"
    participant FAM as "full_auto_mode.py"
    participant AUD as "audit_epic.py"

    R22->>RER: run --kind code --epic-dir <slug> --base <ref> --auto-quota
    RER->>RER: Partition cross_family_candidates vs same_family_candidates
    alt Cross-family exhausted on load_bearing_paths epic
        RER-->>R22: exit 3 (EXIT_CANDIDATES_EXHAUSTED, zero same-family call)
    else Candidate produces verdict
        RER->>RER: Persist Family, Skipped, Position, Strongest-Objection, Top-3-Risks in review_results.md
        RER-->>R22: exit 0 or 1
    end
    R22->>RER: triage --kind code --epic-dir <slug>
    alt Armed Full Auto + Position == oppose + Critical >= 1
        RER-->>R22: CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)
        R22->>FAM: disarm_full_auto(reason="REVIEW_OPPOSE_CRITICAL")
    else Armed Full Auto + Position in (oppose, concerns) + Critical == 0
        R22->>FAM: apply_review_position_outcome (log REVIEW_OPPOSE_NON_CRITICAL / REVIEW_CONCERNS_RECORDED)
        R22->>AUD: Gate 4 audit_epic.py --require-proof (zero post-convergence critic commit)
        AUD-->>R22: HUMAN_READ_REQUIRED reasons=review-concerns[,same-family-review]
    end
```

## Feature Maintenance Map

| To change this | Edit here | Then run |
|---|---|---|
| Default external review pass caps (`2`) or `review.critic_priority` deprecation / `Cross-family review eligible:` display | `scripts/personas.default.json`, `scripts/persona_config.py`, `scripts/dev_config.py` | `tests/test_mrtr_config_and_limits_integration.py`, `tests/test_urc_persona_review_config.py`, `tests/test_dtrp_model_family_and_critic_priority_integration.py` |
| `audit_epic.py` `### Red-Team Review` section, `review-concerns` / `same-family-review` / `review-missing` derivation, legacy `critic_review.json` fallback, or Gate 5 `render_gate5_block` | `skills/dev-implementation/resources/scripts/audit_epic.py`, `skills/dev-implementation/resources/scripts/critic_review.py` | `tests/test_mrtr_audit_and_fallback_integration.py`, `tests/test_dtrp_audit_critic_integration.py`, `tests/test_dtrp_critic_record_integration.py` |
| Cross-family `--auto-quota` partitioning, load-bearing `exit 3` guard, non-load-bearing fallback disclosure, or retired `--kind critic` / `critic-eligibility` / `critic-decision` CLI exits | `skills/dev-implementation/resources/scripts/run_external_review.py` | `tests/test_mrtr_cross_family_routing_integration.py`, `tests/test_dtrp_critic_run_integration.py`, `tests/test_dtrp_critic_design_pass_integration.py` |
| Phase A + Phase B review prompt templates, `Position`/`Strongest-Objection`/`Top-3-Risks` parsing, Round 2 Shared-State Symmetry Rule, or 2-round blocker-halt triage | `skills/principal-review/references/principal-review-prompt.md`, `skills/dev-implementation/references/external-review-prompt.md`, `skills/dev-implementation/resources/scripts/run_external_review.py` | `tests/test_mrtr_prompts_and_symmetry_integration.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py` |
| Full Auto Anti-False-Oppose Guard, `REVIEW_OPPOSE_CRITICAL` hard-halt, post-convergence critic removal in `lifecycle_runner.py`, or `--gate 2 --by full-auto` stamp simplification | `scripts/full_auto_mode.py`, `scripts/resume_context.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `tests/test_mrtr_full_auto_oppose_and_stamp_integration.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_dtrp_full_auto_design_pass_integration.py`, `tests/test_dtrp_runner_critic_and_reports_integration.py` |
| Stage 1 pre-Gate-1 opt-in cross-family pointer (`Obs 2417`) and lifecycle/review/config/Full Auto documentation contracts | `rules/CRITICAL_RULES.md`, `skills/dev-brainstorming/SKILL.md`, `skills/dev-designer/**`, `skills/dev-lifecycle/**`, `skills/principal-review/**`, `skills/cross-model-review/**`, `skills/dev-implementation/**`, `skills/dev-config/**`, `skills/full-auto-on/**`, `CHANGELOG.md` | `tests/test_mrtr_docs_and_stage1_pointer_integration.py`, `tests/test_dtrp_docs_contract_integration.py`, `tests/test_fam_skill_contracts.py` |

## Module Contracts and Interfaces

### 1. Two-Round Defaults, Cross-Family Eligibility State, and `review.critic_priority` Deprecation (`personas.default.json`, `persona_config.py`, `dev_config.py`)

- **`scripts/personas.default.json` (`L187-L188`) and `scripts/persona_config.py` (`L30-L31`)**:
  - Update `max_principal_review_passes` and `max_cross_model_review_passes` (`DEFAULT_MAX_PRINCIPAL_REVIEW_PASSES`, `DEFAULT_MAX_CROSS_MODEL_REVIEW_PASSES`) from `3` to `2`.
- **`scripts/persona_config.py`**:
  - Keep `"critic_priority"` in `_ALLOWED_REVIEW_KEYS` (`L105-L107`) so existing `.agents/config/personas.json` and `$REAL_HOME/.d3nexus/personas.json` files containing `review.critic_priority` load without raising `PersonaConfigError` (relaxing `_validate_review_section` so any stored `critic_priority` value in a layer does not crash startup; `resolve_review_config` records its presence only for deprecation diagnostics and ignores it for routing).
  - Add helper `cross_family_review_candidates(review_cfg: ResolvedReviewConfig, models: Mapping[str, Any], excluded_families: Collection[str]) -> tuple[list[CriticCandidate], list[CriticCandidate], list[str]]`:
    - Iterates `review_cfg.provider_priority` in forward priority order (skipping `"ollama"`).
    - Resolves `model_id = review_cfg.providers[provider].model_id` and `family = model_family_for(model_id, models)`.
    - If `family is None`: appends `f"{provider} skipped: model '{model_id}' has unknown model family"` to `notices` (never classified as cross-family).
    - Else if `not excluded_families`: appends `CriticCandidate(provider, review_cfg.providers[provider].profile, model_id, family)` to `same_family` and `f"{provider} deferred: author design family is unknown"` to `notices`.
    - Else if `family in excluded_families`: appends `CriticCandidate(provider, review_cfg.providers[provider].profile, model_id, family)` to `same_family` and `f"{provider} deferred: model '{model_id}' shares excluded family '{family}'"` to `notices`.
    - Else: appends `CriticCandidate(provider, review_cfg.providers[provider].profile, model_id, family)` to `cross_family`.
  - In `detect_legacy_warnings` (`L1663-L1735`), check each loaded `global` and `project` `personas.json` layer for `"critic_priority"` inside `layer_doc.get("review")`; when present in either layer, emit:
    `"Legacy 'review.critic_priority' is deprecated under ADR 0002 and ignored; cross-family routing uses 'review.provider_priority'. Run 'dev-config review critic-priority --reset' to remove it."` (once, deduplicated).
- **`scripts/dev_config.py`**:
  - Replace `_critic_state`, `_critic_warnings`, and `_print_critic_line` (`L230-L283`, `L507-L567`, `L1269-L1278`) with `_cross_family_review_state(review_cfg, models, design_alias)` returning:
    ```python
    {
        "design_family": family or "unknown",
        "eligible": [c.provider if c.profile is None else f"{c.provider}:{c.profile}" for c in cross_candidates],
        "provider_priority": list(review_cfg.provider_priority),
        "source": review_cfg.sources["provider_priority"],
    }
    ```
    Expose `"cross_family_review"` in `status --json` and `review --json` (retaining `"critic"` as a read-only compatibility alias pointing to the same dict with `"order_source": "provider_priority"`).
  - Print summary line:
    - When `eligible` is non-empty: `Cross-family review eligible: <comma-joined eligible> (design family: <family>; priority: <comma-joined provider_priority>)`
    - When `eligible` is empty: `Cross-family review eligible: none (design family: <family>; priority: <comma-joined provider_priority>) — no provider outside the design family` and append warning `"Cross-family review: no provider in review.provider_priority is outside the '<family>' design model family; load-bearing epics will fail closed with exit 3 until a cross-family provider is configured."`.
  - Update `cmd_review_critic_priority` (`L1351-L1397`):
    - `--reset` (with zero positional entries): deletes `"critic_priority"` from target `scope` (`global` or `project`), prunes empty `"review"`, prints `f"Reset review.critic_priority in {scope} scope."`, returns `0`.
    - `--reset` combined with entries: prints error to `stderr` and returns `2` (`[SE-05]`).
    - Any invocation without `--reset`: prints `"error: 'review.critic_priority' is retired under ADR 0002; cross-family routing partitions 'review.provider_priority' automatically. Configure priority with 'dev-config review priority <providers>' or remove stale keys with 'dev-config review critic-priority --reset'."` to `stderr` and returns `2` without modifying any file.

### 2. Single SHA-Bound Audit Flags, Gate 5 `Red-Team Review` Block, and Historical Fallback (`audit_epic.py`, `critic_review.py`)

- **`skills/dev-implementation/resources/scripts/critic_review.py`**:
  - Retain all pure historical schema/fingerprint helpers (`POSITIONS`, `CODE_RECORD`, `DESIGN_RECORD`, `design_families`, `production_paths_changed`, `critic_tree_fingerprint`, `design_fingerprint`, `validate_reply`, `validate_record`, `parse_reply`, `build_record`, `render_prompt`, `evaluate_code_record`, `read_design_record`) so historical `critic_*.json` files and unit tests continue working unchanged.
  - Add `MERGED_POSITIONS = ("approve", "concerns", "oppose")` and `REVIEW_REASON_SENTENCES`:
    ```python
    REVIEW_REASON_SENTENCES = {
        "review-concerns": (
            "The cross-family Red-Team reviewer recorded concerns or opposition on this change; "
            "read its objection and Top-3 risks before the diff."
        ),
        "same-family-review": (
            "The latest completed review round ran on a same-family model; "
            "verify architectural assumptions independently before landing."
        ),
        "review-missing": (
            "No current Red-Team review record covers this code tree; read the diff as an adversarial reviewer would."
        ),
        **REASON_SENTENCES,
    }
    ```
  - Add `evaluate_review_record(root: Path, epic_dir: str, merge_base: str) -> tuple[str, list[str], list[str]]`:
    1. Call `changed = production_paths_changed(root, merge_base)`. If `not changed`, return `f"not required — no production change in {merge_base[:12]}..HEAD"`, `[]`, `[]`.
    2. Inspect `.devtool/epic/<epic_dir>/review_results.md` (working tree file if present, else `git show HEAD:.devtool/epic/<epic_dir>/review_results.md`). Parse completed rounds (`- **Status**: completed`).
    3. **Consolidated path** (when `review_results.md` has `>= 1` completed round and the latest completed round's metadata contains `"Position"`):
       - Extract `position = meta["Position"].strip().lower()`, `objection = meta.get("Strongest-Objection", "none").strip()`, `provider = meta.get("CLI", "unknown").strip()`, `family_raw = meta.get("Family", "unknown").strip()`, `round_sha = meta.get("SHA", "").strip()`, and `post_sweep_sha = meta.get("Post-Sweep-SHA", "").strip()`.
       - Validate `position in ("approve", "concerns", "oppose", "no-objection", "no objection")` (normalizing `"no-objection"` / `"no objection"` to `"approve"`). If invalid, return `f"invalid — position '{position}' is not valid"`, `["review-missing"]`, `[]`.
       - Verify code-tree currency: resolve `round_sha` via `git rev-parse --verify`; if `round_sha` cannot be resolved in git at all, return `f"invalid — round SHA '{round_sha}' not found"`, `["review-missing"]`, `[]`. Compare `head_fp = critic_tree_fingerprint(root, "HEAD")`: the round is current when `critic_tree_fingerprint(root, resolved_round_sha) == head_fp`, OR when the round's findings table contains zero blocking (`Critical`/`Important`) rows (`AUTO_PASS_FINAL_MINOR_SWEEP`), `post_sweep_sha` resolves in git, and `critic_tree_fingerprint(root, resolved_post_sweep_sha) == head_fp`. Otherwise return `f"stale — recorded for SHA {round_sha[:12]}"`, `["review-missing"]`, `[]`.
       - Compute `excluded_fams = excluded_review_families(root, _hld_text(root, epic_dir), include_programmer=True)` symmetrically with `run_external_review._excluded_author_families`: start from `design_fams = design_families(root, hld_text)[1]`, load `models = persona_config.load_persona_config(root)["models"]`, `prog_binding = persona_config.resolve_persona("programmer", root)`, and `review_cfg = persona_config.resolve_review_config(root)` (returning `ResolvedReviewConfig` directly, never subscripted; falling back cleanly to `list(design_fams)` on config errors), compute `prog_fam = persona_config.model_family_for(prog_binding.model_id, models)`, and union `design_fams` with `{prog_fam}` whenever `prog_fam` is known and at least one non-`ollama` provider `prov` in `review_cfg.provider_priority` maps via `persona_config.model_family_for(review_cfg.providers[prov].model_id, models)` to a known family outside `set(design_fams) | {prog_fam}`, else `list(design_fams)`. Extract base family token `base_family = family_raw.split(" ", 1)[0].strip().lower()`. `is_same_family = ("same-family" in family_raw.lower()) or (base_family in ("", "unknown")) or (not excluded_fams) or (base_family in excluded_fams)`.
       - Build `codes: list[str] = []` and `details: list[str] = []`:
         - If `position in ("concerns", "oppose")`: append `"review-concerns"` and `f"strongest objection: {objection}"`.
         - If `is_same_family`: append `"same-family-review"`.
       - Return `f"position={position} provider={provider} family={family_raw} (current)"`, `codes`, `details`.
    4. **Historical fallback path**: When `review_results.md` has completed rounds that predate `- **Position**:`, OR when `review_results.md` has zero completed rounds / is absent and `(_epic_path(root, epic_dir) / CODE_RECORD).is_file()` exists on disk:
       - Call `line, legacy_code, details = evaluate_code_record(root, epic_dir, merge_base)`.
       - Return `line`, `([legacy_code] if legacy_code else [])`, `details`.
    5. **Missing record path** (no completed `review_results.md` round and no `critic_review.json` on disk):
       - Return `f"missing — required: {len(changed)} production paths changed"`, `["review-missing"]`, `[]`.
  - Update `render_gate5_block(root: Path, epic_dir: str, base: str) -> list[str]`:
    - Render header `**Red-Team Review**`.
    - Use `evaluate_review_record(root, epic_dir, merge_base)` for `- Code review: <line>` (and list `Strongest objection:` + `Top-3 risks:` from `review_results.md` when `position != "approve"`, or legacy `critic_review.json` fields when falling back).
    - Include `- Principal review: position=<pos> provider=<cli> family=<fam> at <sha12>` (with `Strongest objection:` when `pos != "approve"`) from the latest completed round of `principal_review.md` if it carries `- **Position**:`, else fall back to `read_design_record(root, epic_dir)` if `critic_design.json` exists.
    - Append `- <REVIEW_REASON_SENTENCES[code]>` for each emitted reason code, followed by `**Least-Confident Decisions**` (`- LCD-<n>: <title>`).
- **`skills/dev-implementation/resources/scripts/audit_epic.py`**:
  - Accept `--review-not-due` as an alias alongside `--critic-not-due` (`dest="critic_not_due"`).
  - Add `audit_red_team_review(root: Path, epic_dir: str, base: str, *, due: bool = True) -> tuple[list[str], list[str]]`:
    - When `not due`: return `["not due (pre-review)"]`, `[]`.
    - Otherwise call `critic.evaluate_review_record(root, epic_dir, merge_base)`; on `RuntimeError`, return `[f"missing — the review state could not be read: {error}"]`, `["review-missing"]`.
  - Keep `audit_critic(root: Path, epic_dir: str, base: str, *, due: bool = True) -> tuple[list[str], str | None]` delegating to `audit_red_team_review` and returning `(items, codes[0] if codes else None)` for backward-compatible 2-tuple unpacking.
  - Render section heading `### Red-Team Review` after `### Load-bearing paths`, and append all `review_codes` in canonical order (`review-concerns`, `same-family-review`, `review-missing`, or historical `critic-concerns` / `critic-missing`) after `load-bearing-path` in `HUMAN_READ_REQUIRED` and `epic_audit.json`.

### 3. Cross-Family Candidate Routing, Fail-Closed Load-Bearing Guard, and Critic CLI Retirement (`run_external_review.py`)

- **`MAX_REVIEW_ROUNDS = 2`** (`L112`, updating `DEFAULT_REVIEW_CONFIG` fallback constants at `L125-L127`).
- **Retired Standalone Critic CLI Modes (`L6593-L6768`)**:
  - Keep `--kind critic`, `critic-eligibility`, and `critic-decision` parseable in `argparse` so callers receive a deterministic migration message rather than an opaque `invalid choice` usage dump: invoking `run --kind critic` (either `--target code` or `--target design`), `critic-eligibility`, or `critic-decision` prints `"error: standalone --kind critic (and critic-eligibility / critic-decision) is retired under ADR 0002; Red-Team critique and cross-family routing now run inside --kind principal and --kind code (use 'review-report' for the Gate 5 summary)."` to `stderr` and exits `2` without touching the working tree or calling any provider.
  - Add `review-report` subparser (`--epic-dir`, `--base`) alongside `critic-report` (kept as a backward-compatible CLI alias) invoking `review_report(args)` -> `critic_review.render_gate5_block(root, args.epic_dir, args.base)` (`exit 0`, or `exit 2` on missing epic dir / invalid base).
- **Author Family Exclusion & Load-Bearing Detection Helpers**:
  - `_excluded_author_families(root: Path, epic_dir: str | None, kind: str, order: Sequence[str], config: Mapping[str, Any], real_home: Path) -> tuple[list[str], list[str]]`:
    - Returns `(design_fams, effective_excluded_fams)`.
    - Resolves `design_fams` via `critic_review.design_families(root, hld_text)[1]` when `epic_dir` has an HLD, else from `persona_config.resolve_persona("ai_architect_reviewer", root, real_home=real_home)`.
    - For `kind in ("code", "epic")`, resolves `programmer` binding family `prog_fam`. If `prog_fam` is known and at least one non-`ollama` provider in `order` resolves to a known model family not in `set(design_fams) | {prog_fam}`, sets `effective_excluded_fams = sorted(set(design_fams) | {prog_fam})`; otherwise `effective_excluded_fams = list(design_fams)`.
  - `is_load_bearing_epic(root: Path, epic_dir: str | None, base: str, doc_path: str | None = None) -> bool`:
    - Loads `head_charter = project_charter.load_charter(root, "HEAD")`; raises `ContractError(f"charter: {err}")` if `CharterError` is raised at `HEAD`. Initialises `merge_base: str | None = None`, `base_charter = None`, and `base_exists = False`; when `base` resolves to a valid git commit, computes `merge_base`, checks `<merge_base>..HEAD` via `audit_epic.audit_load_bearing` (returning `True` immediately if any changed path is load-bearing, including `.agents/config/charter.json`), and loads `base_charter` at `merge_base` (treating a corrupt base charter with an existing `.agents/config/charter.json` blob as `base_exists = True`, matching `audit_epic.audit_load_bearing`). When `merge_base is None`, skips both the diff check and `base_charter` loading. If `head_charter is None` and `not base_exists`, returns `False`.
    - When `doc_path` is provided (`--kind principal --doc`), returns `True` if `doc_path` matches `is_load_bearing` (against `head_charter` or `base_charter`) or `CHARTER_PATH`.
    - When `epic_dir` is provided, scans `.devtool/epic/<epic_dir>/task_*.md` (excluding `*.vi.md`) using `task_contract.parse_allowed_files` and `git ls-files` (`project_charter.first_load_bearing(entries, tracked, charter)` against `head_charter` and `base_charter`, plus exact `.agents/config/charter.json` pattern): if any task may edit a load-bearing path, returns `True`.
- **Two-Tier Candidate Walk in `_resolve_candidate_providers` & `_run_with_candidate_exhaustion`**:
  - Each candidate carries `(provider, resolved_model_id, thinking_level, family, tier)` where `tier` is `"cross"` or `"same"`.
  - Under `--auto-quota`:
    - Providers whose resolved model has `family is None` (`"unknown"`) are excluded from `cross` and logged in `ledger` as `f"{prov}/default: SKIPPED (model '{resolved_model_id}' has unknown model family)"`.
    - Walk all `"cross"` candidates first. If a `"cross"` candidate produces a verdict, record `- **Family**: <family>` (and `- **Skipped**: <"; ".join(ledger)>` when `ledger` is non-empty).
    - If `"cross"` candidates produce `0` verdicts:
      - Evaluate `load_bearing = is_load_bearing_epic(root, active_epic, args.base, getattr(args, "doc", None))`.
      - If `load_bearing` is `True`: record `f"{prov}/default: SKIPPED (same-family '{fam}' fallback forbidden on load-bearing epic)"` for each `"same"` candidate, print `"error: all cross-family review provider/profile candidates exhausted on load-bearing epic (same-family fallback forbidden):"` + `ledger` to `stderr`, and return `EXIT_CANDIDATES_EXHAUSTED` (`3`).
      - If `load_bearing` is `False` and `"same"` candidates exist: before trying each `"same"` candidate, print `f"warning: all cross-family review candidates exhausted; falling back to same-family {prov}/{profile_label} ({fam})"` to `stderr`; on verdict, record `- **Family**: {fam} (same-family fallback)` and `- **Skipped**: <"; ".join(ledger)>` in the round metadata.
  - Under explicit `--cli <provider>` (without `--auto-quota`):
    - Honor the explicit provider, recording `- **Family**: <fam> (same-family)` when `fam in effective_excluded_fams` or `fam == "unknown"`, else `- **Family**: <fam>` (plus `- **Skipped**:` if earlier `agy` pool profiles were skipped).

### 4. Two-Phase Merged Red-Team Prompts, Reply Schema, Round 2 Symmetry, and 2-Round Triage (`principal-review-prompt.md`, `external-review-prompt.md`, `run_external_review.py`)

- **Prompt Templates**:
  - In `skills/principal-review/references/principal-review-prompt.md` and `skills/dev-implementation/references/external-review-prompt.md`, structure the body into:
    1. `## Phase A — Red-Team / Adversarial Critique`: challenge core architectural assumptions, concurrency/lock protocols, failure/recovery paths, and cross-module shared-state symmetry first (`LCD-1..LCD-3` / `DESIGN_RISKS` first in Stage 2; changed production and `load_bearing_paths` modules first in Stage 3/4). Calibrate `Position`: `approve` (`Verdict: PASS`, zero material unverified assumptions, `Strongest-Objection: none`), `concerns` (non-blocking trade-offs, assumptions, or `Important`/`Minor` findings), `oppose` (reserved strictly for fundamental architectural flaws or `[Critical]` defects).
    2. `## Phase B — Contract, Dynamic Probing & Traceability Audit`: preserve the Mandatory Dynamic Probing Rule, `$rules`, and all existing Checklist items (`P1`–`P9` + `DESIGN_RISKS` paragraph in Principal Review; task evidence, BDD fidelity, audit disclosures, HLD/Decisions compliance, `shared-contracts/`, and `(Gate 5)` items in Cross-Model Review).
    3. `## Required output`: require `Position: approve | concerns | oppose`, `Strongest-Objection: <one concise sentence, or "none">`, `Top-3-Risks:` (`1..3`), `Verdict: PASS | CHANGES REQUIRED`, and `[Critical|Important|Minor] <artefact>:<location> — <problem>. Proposed: <edit>`.
- **Reply Parser & Round Persistence (`run_external_review.py`)**:
  - `parse_merged_verdict(out: str, verdict: str | None, findings: Sequence[tuple[str, str, str]]) -> tuple[dict[str, Any] | None, str]`:
    - Scans lines outside fenced code blocks for `Position:`, `Strongest-Objection:`, and `Top-3-Risks:` (tolerating optional markdown headings, bullets, bold markers, and backticks).
    - Skips echoed prompt-template lines whose `Position:` value contains `"|"` (e.g., `Position: approve | concerns | oppose`), inspects the **last** explicit non-template `Position:` line (matching `VERDICT`'s anchored last-match discipline), strips optional surrounding bold/backticks/quotes, and repeatedly strips trailing punctuation (`[.,;!]+$`) and trailing parenthetical qualifiers (`\s*\([^()]*\)\s*$`) until unchanged (handling e.g. `Position: approve (minor caveats).`), then validates the normalized token against `(approve|concerns|oppose|no[- ]objection)` (case-insensitive). Only when that last explicit non-template `Position:` line fails validation does `parse_merged_verdict` return `(None, f"invalid Position '{raw_pos}'; expected approve, concerns, or oppose")`, causing `classify_review_attempt` to return `AttemptClassification("unparseable_verdict", ...)` so corrupt markdown is never written.
    - Normalizes `"no-objection"` / `"no objection"` -> `"approve"`. If `Position:` was omitted (legacy/stub/`--doc`/epic reply, `[SE-06]`), defaults `position` to `"concerns"` when `findings` is non-empty and `"approve"` when `verdict == "PASS"` and `not findings`. If `position == "approve"` while blocking findings (`Critical` or `Important`) exist, upgrades `position` to `"concerns"`.
    - Extracts `strongest_objection` (defaulting to `"none"` when `position == "approve"`, or the first highest-severity finding's `<location> — <problem>` when omitted on a non-`approve` reply) and `top_risks: list[str]` (1–3 items, defaulting to `["none"]` when `position == "approve"` and none listed, or top 3 findings when omitted).
  - `render_round`, `_condense_round_output`, & `record_decision_cmd`:
    - Persist `- **Position**: <position>` and `- **Strongest-Objection**: <strongest_objection>` in round metadata, render `### Red-Team Top-3 Risks\n\n1. <risk>...` directly above the findings table, and preserve `Position:`, `Strongest-Objection:`, and `Verdict:` lines inside `_condense_round_output`.
    - In `record_decision_cmd`: when recording a `"fixed in <sha>"` decision on a `code` or `epic` round whose findings table has zero blocking (`Critical`/`Important`) rows (`AUTO_PASS_FINAL_MINOR_SWEEP`), upsert `- **Post-Sweep-SHA**: <resolved_fix_sha>` in that round's metadata block so `evaluate_review_record` recognizes the post-sweep tree fingerprint as current.
- **Round 2 Shared-State Symmetry Rule (`delta_round_context`, `L4121-L4148`)**:
  - Insert Rule 4:
    `4. **Shared-State & Sibling-Reader/Writer Symmetry Rule**: Whenever a Round 1 fix modifies a shared file format, ledger, lock protocol, environment variable, schema, or interface port, inspect sibling readers, writers, and callers of that shared resource across the repository (lifting Diff-Hunk Isolation strictly for symmetry verification of the Round 1 fix) to verify no cross-module drift, read-only sandbox failure, or concurrency regression was introduced.`
  - Renumber prior rules `4..6` to `5..7` (`[SE-01]`).
- **2-Round Convergence & Blocker Halt in `auto_triage_section` (`L6109-L6256`)**:
  - Include `- **Position**: <pos>`, `- **Strongest-Objection**: <obj>`, and `- **Oppose-Hard-Halt**: <yes|no>` (`yes` iff `pos == "oppose"` and `len(critical_rows) >= 1`) in `## Auto-Triage Gate` whenever `- **Position**:` is present in round metadata.
  - When `full-auto` is armed for `(root, epic_dir)` and `oppose_is_hard_halt` is `True` (and no `SHARED_CONTRACT_CONFLICT` / `FIX_LOOP` preceded it): emit `CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)`.
  - At `number >= max_rounds`:
    - If `critical_rows` is non-empty: emit `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)`.
    - Else if `important_rows` is non-empty: emit `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)` (replacing legacy `AUTO_PASS_FINAL_SWEEP` so unresolved `Important` blockers after Round 2 never auto-pass silently; `[SE-03]`).
    - Else (`0` `Critical` and `0` `Important`): already matched `not blocking_rows` above -> `AUTO_PASS_CLEAN` or `AUTO_PASS_FINAL_MINOR_SWEEP`, carrying any `Position: concerns` or unbacked `Position: oppose` to Gate 2 / Gate 5 without opening Round 3.

### 5. Full Auto Anti-False-Oppose Guard, Post-Convergence Critic Removal, and Gate 2 Stamp Simplification (`full_auto_mode.py`, `resume_context.py`, `lifecycle_runner.py`)

- **`scripts/full_auto_mode.py`**:
  - Add `apply_review_position_outcome(root: Path, epic_slug: str, *, kind: str, round_num: int, sha: str, position: str | None, critical_count: int, provider: str | None, strongest_objection: str = "", now_utc: datetime | None = None) -> dict[str, Any]`:
    - `location = f"{kind}-round{round_num}@{sha[:12]}"`.
    - If `position in (None, "", "approve", "no-objection", "no objection")`: return `{"action": "continue", "decision_id": None}`.
    - If `position == "oppose" and critical_count >= 1`: disarm Full Auto with `reason="REVIEW_OPPOSE_CRITICAL"`, checkpoint `full_auto_review_oppose_critical`, record `blocker` pending decision with `Strongest objection`, and return `{"action": "halt", "halt_code": "REVIEW_OPPOSE_CRITICAL", "decision_id": None}`.
    - If `position == "oppose" and critical_count == 0`: log deterministic `rule` entry (`trigger="REVIEW_OPPOSE_NON_CRITICAL"`, `reported_location=location`, deduplicated via `has_rule_entry`) and return `{"action": "continue", "decision_id": entry["decision_id"]}`.
    - If `position == "concerns"` (with `critical_count == 0` or during non-hard-halt progression): log deterministic `rule` entry (`trigger="REVIEW_CONCERNS_RECORDED"`, `reported_location=location`, deduplicated via `has_rule_entry`) and return `{"action": "continue", "decision_id": entry["decision_id"]}`.
  - Keep `apply_design_critic_outcome` and historical `DESIGN_CRITIC_*` decision-ledger report rendering intact.
- **`scripts/resume_context.py`**:
  - In `validate_full_auto_gate_approval` (`L2280-L2292`), remove the pre-Gate-2 `_design_pass_refusal` check (`critic_design.json` / `DESIGN_CRITIC_*` enforcement) because Red-Team design critique now executes in Principal Review Round 1 right after Gate 2 readiness passes. Retain `_load_bearing_stamp_refusal` (`tier == "client-production"` + load-bearing task check) and invalid-charter fail-closed checks intact.
- **`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`**:
  - Add `"MAX_ROUNDS_BLOCKERS_REMAINING"` and `"REVIEW_OPPOSE_CRITICAL"` to `HALT_CRITERIA` (`L43-L49`), and add `"REVIEW_OPPOSE_CRITICAL"` to `HARD_HALT_SAFETY_FLOOR_CODES` (`L50-L59`, keeping `"DESIGN_CRITIC_OPPOSE"` recognized for historical halt checks).
  - Remove `self._run_critic_step()` invocations from `run_gate4` (`L4726`) and `_complete_post_review_gate4` (`L6094`), eliminating all post-convergence `critic_review.json` commits between Cross-Model Review convergence and Gate 4 certification.
  - In `_record_review_decisions` (`L5594-L5659`), when writing `"fixed in <sha>"` decision cells into `review_results.md` on a sweep round (`0` `Critical` and `0` `Important` findings in that round), upsert `- **Post-Sweep-SHA**: <full_head_sha>` in the target round's metadata block so post-`AUTO_PASS_FINAL_MINOR_SWEEP` Gate 4 `audit_epic.py` evaluates the code tree as current.
  - Update `evaluate_circuit_breakers` and `_evaluate_armed_circuit_breaker` (`L3302-L3401`) to recognize `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)` and `CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)` (and check `important` / `critical` counts at `round_num >= max_rounds`).
  - In `step_principal_review` (`L3499-L3574`) and `step_cross_model_review` (`L6292-L6380`):
    - When `is_armed`: parse `Position`, `Strongest-Objection`, and `Critical` count from the recorded round / triage output.
    - If `cb == "CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)"` (or `position == "oppose" and critical_count >= 1`): immediately invoke `self._hard_halt_full_auto("REVIEW_OPPOSE_CRITICAL", ...)` without dispatching Role 2.1 Arbiter to self-overrule the external cross-family `oppose + Critical`!
    - If `position in ("oppose", "concerns") and critical_count == 0`: call `fam.apply_review_position_outcome(...)` to record `REVIEW_OPPOSE_NON_CRITICAL` / `REVIEW_CONCERNS_RECORDED` in the Full Auto decision ledger and continue normal remediation or convergence.
    - When `cb == "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"` under armed Full Auto at `round_num >= max_rounds`, allow the existing single `+1` post-cap Arbiter Convergence Pass (`consume_arbiter_extra_round`) just like `MAX_ROUNDS_CRITICAL_REMAINING`, hard-halting with `PIVOT_EXHAUSTED_FIX_LOOP` if any `Critical` or `Important` blocker survives the `+1` pass.
  - Update `_human_read_line` (`L6722-L6745`) and `_critic_gate5_block` (`L195-L206`, `L7199`) to evaluate `critic_review.evaluate_review_record` at `HEAD` (emitting `review-concerns`, `same-family-review`, `review-missing`, or historical `critic-concerns` / `critic-missing`) and render `## Red-Team Review Positions and Least-Confident Decisions`.

### 6. Rules, Skills, Reference Docs, `Observation 2417` Stage 1 Pointer, and Section 50 Registration

- Update `skills/dev-brainstorming/SKILL.md` (`User Review Gate`, `L236-L243`) to state that Role 1.0 is the default second viewpoint at Gate 1 and document the opt-in pre-Gate-1 cross-family review command (`python3 skills/dev-implementation/resources/scripts/run_external_review.py run --kind principal --doc <spec_path> --base <base_branch> --auto-quota`, closing `Observation 2417`).
- Synchronize `rules/CRITICAL_RULES.md` (`<= 8192` bytes, `<= 1000` words), `skills/dev-designer/SKILL.md` (`<= 22528` bytes), `skills/dev-lifecycle/SKILL.md` (`<= 2500` words), `skills/dev-implementation/SKILL.md` (`<= 4500` words), `skills/full-auto-on/SKILL.md` (`<= 450` words), their reference pages (`design-risk-sections.md`, `autonomous-mode.md`, `principal-review.md`, `orchestration-roles.md`, `document-triage.md`, `review-triage.md`, `gate4-semantic-integrity.md`, `critic-review.md`, `critic-settings.md`, `arbiter-and-queue-protocol.md`), `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, `skills/dev-config/SKILL.md`, and `CHANGELOG.md`.
- Retire `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md` and register all seven `tests/test_mrtr_*.py` suites under `# 50. Merged Red-Team Review Consolidation suites` in `scripts/verify.sh`.

## Least-Confident Decisions

### LCD-1: Conservative default `Position` fallback on legacy or stubbed `Verdict:`-only replies

- **Assumption**: Defaulting `Position` to `"approve"` on `Verdict: PASS` with `0` findings and `"concerns"` when findings exist whenever an LLM or test stub omits the `Position:` line (`[SE-06]`), while skipping echoed `Position: approve | concerns | oppose` template lines, taking the last explicit non-template `Position:` line (tolerating trailing punctuation/parentheticals and `"no objection"`), and rejecting only an invalid last explicit `Position:` token as `unparseable_verdict`, preserves 100% of historical/stubbed review tests and `--doc` runs without letting malformed live stances slip into `review_results.md` or causing false `exit 2` aborts on echoed prompt templates.
- **If wrong**: Either a pre-existing fake-CLI test fails with `bad_review` / `unparseable_verdict` or a live model reply with an echoed template or garbled `Position:` line gets misclassified. It shows first in `task_04`'s `GREEN` and `REGRESSION` suites (`test_mrtr_prompts_and_symmetry_integration.py`, `test_run_external_review.py`, `test_tto_external_review.py`, `test_phase1a_review_and_streaming.py`).
- **Tasks**: `task_04_two_phase_prompts_and_round2_symmetry.md`

### LCD-2: Dual Stage 2 `R10` + Stage 3 `git diff` load-bearing detection in `is_load_bearing_epic`

- **Assumption**: Checking both `audit_epic.audit_load_bearing` (`<merge_base>..HEAD` commits and net diff when `merge_base` resolves) and Stage 2 task `Allowed files` (`project_charter.first_load_bearing` against `git ls-files` across `HEAD` and `merge_base` charters and all `task_*.md` contracts regardless of task status) inside `run_external_review.is_load_bearing_epic` acts as a conservative superset of `R10` (`check_epic_readiness.py:942-960`, which reads the working-tree charter and skips `done` tasks), catching load-bearing impact at both Stage 2 Principal Review (before code commits exist) and Stage 3/4 Cross-Model Review without false-positive `exit 3` halts on non-load-bearing epics.
- **If wrong**: Stage 2 Principal Review on an unpackaged epic whose tasks edit `rules/**` or `scripts/verify.sh` would miss load-bearing status (allowing silent same-family fallback) or falsely classify a read-only reference as load-bearing. It shows first in `task_03`'s `GREEN` and `REGRESSION` suites (`test_mrtr_cross_family_routing_integration.py`, `test_pcb_readiness_r10_integration.py`, `test_pcb_audit_load_bearing_integration.py`).
- **Tasks**: `task_03_cross_family_routing_and_load_bearing_guard.md`

### LCD-3: Tight UTF-8 byte and word caps across `rules/CRITICAL_RULES.md` and `skills/full-auto-on/SKILL.md`

- **Assumption**: `rules/CRITICAL_RULES.md` (`8189 / 8192` bytes on `main`) and `skills/full-auto-on/SKILL.md` (`449 / 450` words on `main`) can add `MAX_ROUNDS_BLOCKERS_REMAINING` and `REVIEW_OPPOSE_CRITICAL` alongside the `2`-round default (`8189 -> 8172` bytes / `972` words in `CRITICAL_RULES.md` while keeping `--epic-dir <epic_dir>` on `run_external_review.py triage --kind principal --epic-dir <epic_dir>`; `449 -> 444` words in `full-auto-on/SKILL.md` via verified non-pinned prose trims) while remaining strictly under `8192` bytes / `1000` words and `450` words respectively and retaining every required governance phrase pinned by `test_fam_skill_contracts.py`, `test_tto_docs_and_slimming.py`, `test_fpg_governance_text.py`, and `test_lifecycle_document_contract.py`.
- **If wrong**: One of the existing governance cap or phrase-presence tests fails during `task_06` `REGRESSION` or Gate 4 `scripts/verify.sh`. It shows first in `task_06`'s `GREEN` and `REGRESSION` rows (`test_mrtr_docs_and_stage1_pointer_integration.py`, `test_fam_skill_contracts.py`, `test_tto_docs_and_slimming.py`, `test_fpg_governance_text.py`, `test_lifecycle_document_contract.py`).
- **Tasks**: `task_06_rules_skills_sync_and_stage1_pointer.md`

## Impact Analysis

| File | Change | Existing callers and tests to keep green |
|---|---|---|
| `scripts/personas.default.json` (`222` lines) | Lower `max_principal_review_passes` & `max_cross_model_review_passes` (`L187-L188`) from `3` to `2` | `tests/test_urc_persona_review_config.py` (`(amend)`), `tests/test_urc_external_review_integration.py` (`(amend)`) |
| `scripts/persona_config.py` (`1821` lines) | Defaults `= 2` (`L30-L31`), non-fatal `critic_priority` deprecation warning (`L506-L507`, `L1663-L1735`), `cross_family_review_candidates` (`L1486-L1538`) | `tests/test_fpg_persona_config.py`, `tests/test_urc_persona_review_config.py` (`(amend)`), `tests/test_dtrp_model_family_and_critic_priority_integration.py` (`(amend)`) |
| `scripts/dev_config.py` (`3273` lines) | `Cross-family review eligible:` (`L230-L283`, `L507-L567`, `L1269-L1278`), `review critic-priority` exit `2` on set / `--reset` support (`L1351-L1397`) | `tests/test_urc_dev_config_cli.py`, `tests/test_dtrp_model_family_and_critic_priority_integration.py` (`(amend)`), `tests/test_urc_end_to_end_acceptance.py` |
| `skills/dev-implementation/resources/scripts/critic_review.py` (`478` lines) | `evaluate_review_record` (`review_results.md` + legacy `critic_review.json` fallback) and `render_gate5_block` (`**Red-Team Review**` + `**Least-Confident Decisions**`, `L377-L478`) | `tests/test_dtrp_critic_core_unit.py`, `tests/test_dtrp_critic_record_integration.py` (`(amend)`) |
| `skills/dev-implementation/resources/scripts/audit_epic.py` (`595` lines) | `audit_red_team_review` (`### Red-Team Review`, `review-concerns`, `same-family-review`, `review-missing`), `--review-not-due` alias (`L510-L576`) | `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `tests/test_vint_audit_and_flag_integration.py`, `tests/test_dtrp_audit_critic_integration.py` (`(amend)`), `tests/test_pcb_audit_load_bearing_integration.py` (`(amend)`), `tests/test_pcb_classifier_integration.py` (`(amend)`) |
| `skills/dev-implementation/resources/scripts/run_external_review.py` (`6774` lines) | `MAX_REVIEW_ROUNDS = 2` (`L112`), cross-family partitioning & load-bearing `exit 3` (`L3028-L3858`), `parse_merged_verdict` & `render_round` (`L2370-L2662`, `L5372-L5512`), Rule 4 symmetry (`L4002-L4150`), 2-round blocker-halt & armed `REVIEW_OPPOSE_CRITICAL` triage (`L6109-L6300`), retire `--kind critic` / `critic-eligibility` / `critic-decision` (`exit 2`) & add `review-report` (`L6593-L6770`) | `skills/dev-implementation/resources/scripts/test_run_external_review.py` (`(amend)`), `tests/test_tto_external_review.py` (`(amend)`), `tests/test_ohk_cmr_and_contracts.py` (`(amend)`), `tests/test_dtrp_critic_run_integration.py` (`(amend)`), `tests/test_dtrp_critic_design_pass_integration.py` (`(amend)`), `tests/test_phase1a_review_and_streaming.py` (`(amend)`) |
| `skills/principal-review/references/principal-review-prompt.md` (`68` lines) & `skills/dev-implementation/references/external-review-prompt.md` (`77` lines) | Prepend Phase A Red-Team Critique ahead of Phase B Contract Audit and extend required closing block | `tests/test_dtrp_design_risk_consumers_integration.py` (`(amend)`), `tests/test_trc_reviewer_briefs_and_governance.py` |
| `scripts/full_auto_mode.py` (`1849` lines) | `REVIEW_OPPOSE_CRITICAL` safety floor & `apply_review_position_outcome` (`L1174-L1252`), keep historical `DESIGN_CRITIC_*` report rendering | `tests/test_fam_state_and_ledger.py`, `tests/test_dtrp_full_auto_design_pass_integration.py` (`(amend)`) |
| `scripts/resume_context.py` (`4880` lines) | Remove pre-Gate-2 `_design_pass_refusal` from `validate_full_auto_gate_approval` (`L2280-L2292`), retain `_load_bearing_stamp_refusal` | `scripts/test_resume_context.py`, `tests/test_fam_lifecycle_hooks.py`, `tests/test_pcb_full_auto_stamp_integration.py`, `tests/test_dtrp_full_auto_design_pass_integration.py` (`(amend)`) |
| `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`7901` lines) | Remove `_run_critic_step` calls (`L4726`, `L6094`), add Anti-False-Oppose Guard & `MAX_ROUNDS_BLOCKERS_REMAINING` (`L3302-L3630`, `L6292-L6380`), update `_human_read_line` & Gate 5 block (`L195-L206`, `L6722-L6780`, `L7199`) | `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_pcb_runner_integration.py` (`(amend)`), `tests/test_urc_lifecycle_runner_review_config.py` (`(amend)`), `tests/test_fam_runner_arbiter.py` (`(amend)`), `tests/test_dtrp_runner_critic_and_reports_integration.py` (`(amend)`) |
| `rules/CRITICAL_RULES.md`, `skills/**` (18 Markdown files), `CHANGELOG.md` | Synchronize 2-round cap, Merged Red-Team contracts, `Obs 2417` Stage 1 pointer, `review-report`, and `review.critic_priority` deprecation within byte/word caps | `tests/test_fam_skill_contracts.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_fpg_governance_text.py`, `scripts/test_lifecycle_document_contract.py`, `tests/test_dtrp_docs_contract_integration.py` (`(amend)`), `tests/test_dtrp_design_risk_consumers_integration.py` (`(amend)`), `tests/test_pcb_docs_contract_integration.py` (`(amend)`) |
| `scripts/verify.sh` (`780` lines) & `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md` | Register 7 Section `"50"` `tests/test_mrtr_*.py` suites; retire `task_04` backlog card | `tests/test_dtrp_e2e_acceptance.py` (`(amend)`), `tests/test_vlh_e2e_acceptance.py` (`(amend)`), `bash scripts/verify.sh --static-only --quiet` |

Charter note: `rules/CRITICAL_RULES.md` (Task `06`) and `scripts/verify.sh` (Task `07`) match `.agents/config/charter.json` `load_bearing_paths`, and `skills/**/*.md` + `rules/**/*.md` (Tasks `04` and `06`) match `behaviour_doc_paths`. Every task (`Task 01`..`Task 07`) declares `review_tier: "full"`, satisfying `R9` and `R10`, and Gate 4/5 will surface `load-bearing-path` and `existing-tests-amended` for Role 1.0 inspection.

## Shared Contract Impact

None — self-contained feature. The repository has no `shared-contracts/` directory. Internal cross-project configuration compatibility is preserved: existing `personas.json` files containing `review.critic_priority` load without error and emit a non-fatal deprecation warning, and archived epics containing `critic_design.json`, `critic_review.json`, and `critic_measurement.md` remain valid under `audit_epic.py` fallback and `verify_polyglot_registry.py` fast-path Gate 4 rebinding.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/merged_red_team_review_consolidation/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/merged-red-team-review-consolidation.xml tests/test_mrtr_config_and_limits_integration.py tests/test_mrtr_audit_and_fallback_integration.py tests/test_mrtr_cross_family_routing_integration.py tests/test_mrtr_prompts_and_symmetry_integration.py tests/test_mrtr_full_auto_oppose_and_stamp_integration.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_mrtr_e2e_acceptance.py -> build/test-results/merged-red-team-review-consolidation.xml

Every new test suite in this epic resides under `tests/`, carries `integration` or `e2e` in its filename, and includes both top-level scenario test functions and `Test*Integration` class bindings.

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Layered `personas.json` limits & `critic_priority` deprecation | `persona_config.resolve_review_config`, `cross_family_review_candidates` | `dev_config.py status|review|critic-priority`, `run_external_review.load_review_config` | Tier A Unit + Tier C1 isolated `REAL_HOME` / project git fixtures |
| `review_results.md` / `principal_review.md` & legacy `critic_*.json` | `critic_review.evaluate_review_record`, `render_gate5_block` | `audit_epic.py` (`HUMAN_READ_REQUIRED`, `epic_audit.json`), `run_external_review.py review-report` | Tier C1 git fixtures across consolidated, stale, same-family, doc-only, and legacy JSON trees |
| `--auto-quota` candidate partition & charter `load_bearing_paths` | `run_external_review._resolve_candidate_providers`, `is_load_bearing_epic` | `_run_with_candidate_exhaustion` (`exit 3` vs fallback disclosure) | Tier C1 git fixtures with stubbed quota/launcher adapters across Stage 2 `R10` and Stage 3 diffs |
| Two-phase prompt rendering, reply parser & Round 2 delta block | `principal-review-prompt.md`, `external-review-prompt.md`, `parse_merged_verdict`, `delta_round_context` | `record_round`, `auto_triage_section`, `triage` | Tier A Unit + Tier C1 two-round review & triage subprocesses |
| Full Auto decision ledger, Gate 2 stamp & runner circuit breakers | `full_auto_mode.apply_review_position_outcome`, `resume_context.validate_full_auto_gate_approval` | `lifecycle_runner.step_principal_review`, `step_cross_model_review`, `run_gate4` | Tier C1 armed/disarmed runner & worktree fixtures |
| Governance rules, skill references & `scripts/verify.sh` Section 50 | `rules/CRITICAL_RULES.md`, `skills/**/*.md`, `CHANGELOG.md`, `scripts/verify.sh` | `check_document.py`, byte/word budget gates, `bash scripts/verify.sh --static-only --quiet` | Tier C1 document linter, CLI parser validation & E2E pipeline |

## Verification Environment

- **Data Isolation**: Every runtime test builds its own git repository, `.devtool/` tree, `.agents/config/` directory, and simulated `HOME` / `REAL_HOME` inside a pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null` and ambient `GIT_DIR` / `GIT_WORK_TREE` / `GIT_INDEX_FILE` stripped.
- **No external model is called**: All provider CLIs (`claude`, `codex`, `kiro`, `agy`, `ollama`) are replaced by deterministic in-process launcher/quota overrides or `tmp_path` executable stubs.
- **Forbidden Live Stores**: The live `.devtool/state/` directory of this checkout, `~/.d3nexus`, `~/.claude`, `~/.codex`, `~/.gemini`, global `agy` pool locks outside `tmp_path`, and any network socket. Read-only inspection of tracked kit files (`rules/CRITICAL_RULES.md`, `skills/**/*.md`, `CHANGELOG.md`, `scripts/verify.sh`, `docs/adr/0002-fold-critic-into-cross-family-reviews.md`) is permitted in read-only assertions only. No task declares any `Needs` variable.
- **Live-store sentinel**: Task `01` (`tests/test_mrtr_config_and_limits_integration.py`) includes `test_mrtr_ar_01_isolated_tmp_path_sentinel_and_single_family_warning`, asserting that `HOME`, `REAL_HOME`, global `personas.json`, and persona lock paths resolve strictly inside `tmp_path`.

## Comprehensive BDD Scenario Coverage

All 28 scenarios (`MRTR-HP-01`..`MRTR-HP-07`, `MRTR-EC-01`..`MRTR-EC-07`, `MRTR-ST-01`..`MRTR-ST-05`, `MRTR-AR-01`..`MRTR-AR-05`, `MRTR-FR-01`..`MRTR-FR-04`) across Happy Path, Edge Cases, State Transitions, Architecture and Isolation, and Fault Resilience are specified in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Five-Wave Disjoint Execution DAG**:
  - **Wave 1 (Parallel)**: `task_01` (`personas.default.json`, `persona_config.py`, `dev_config.py`) and `task_02` (`audit_epic.py`, `critic_review.py`) touch completely disjoint production and test files.
  - **Wave 2**: `task_03` (`run_external_review.py` cross-family routing, load-bearing `exit 3` guard, `review-report`, and `--kind critic` retirement), blocked by `task_01` and `task_02`.
  - **Wave 3**: `task_04` (`principal-review-prompt.md`, `external-review-prompt.md`, and `run_external_review.py` two-phase reply schema, Round 2 Shared-State Symmetry Rule, and 2-round blocker-halt triage), blocked by `task_03` so `run_external_review.py` is never edited concurrently across worker slots.
  - **Wave 4 (Parallel)**: `task_05` (`full_auto_mode.py`, `resume_context.py`, `lifecycle_runner.py`) and `task_06` (`rules/CRITICAL_RULES.md`, `skills/**/*.md`, `CHANGELOG.md`) run concurrently with 100% disjoint `Allowed files`.
  - **Wave 5**: `task_07` (`scripts/verify.sh` Section 50 registration, atomic retirement of `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md`, and `tests/test_mrtr_e2e_acceptance.py`), blocked by `task_01`..`task_06`.
  - **Expected Interim Cross-Wave Default Pins**: Lowering the kit default review cap to `2` in Wave 1 (`task_01`) keeps all Wave 1 `V1`–`V5` config suites green while pre-existing `3`-round default assertions in `test_run_external_review.py` / `test_tto_external_review.py` and `test_urc_lifecycle_runner_review_config.py` / `test_fam_runner_arbiter.py` remain intentionally red outside Wave 1's Verification scope until Wave 3 (`task_04`) and Wave 4 (`task_05`) amend them alongside `run_external_review.py` and `lifecycle_runner.py` (preserving strict cross-slot `Allowed files` isolation). Full-repository suite greenness holds from Wave 4 completion through Gate 4.
- **Observation Closure at Stage 4**: Observations `2415` (same-family fallback disclosure and cross-family enforcement) and `2417` (Stage 1 pre-Gate-1 cross-family review pointer in `dev-brainstorming`) are resolved by Tasks `03` and `06` and archived at Stage 4 finish.
- **Safe Rollback**: Reverting the epic merge commit restores `personas.default.json` `3`-round limits and standalone `--kind critic` plumbing cleanly; archived epics remain compatible in both directions because `critic_review.json` / `critic_design.json` readers and `verify_polyglot_registry.py` rebind rules are preserved.

## Kanban Tasks Breakdown

1. [Task 01](task_01_review_limits_and_critic_priority_deprecation.md) — Lower default `max_principal_review_passes` and `max_cross_model_review_passes` to `2`, add `cross_family_review_candidates` and `Cross-family review eligible:` status output, and deprecate `review.critic_priority` non-fatally (`--reset` supported; setting exits `2`) (`MRTR-HP-01`, `MRTR-EC-01`, `MRTR-AR-01`, `MRTR-FR-01`; `review_tier: "full"`).
2. [Task 02](task_02_single_record_audit_flags_and_legacy_fallback.md) — Derive `review-concerns`, `same-family-review`, and `review-missing` (`### Red-Team Review`) from `review_results.md` in `audit_epic.py` and `critic_review.py` with read-only historical `critic_review.json` fallback and `**Red-Team Review**` Gate 5 block (`MRTR-HP-05`, `MRTR-EC-05`, `MRTR-ST-03`, `MRTR-FR-02`; `review_tier: "full"`).
3. [Task 03](task_03_cross_family_routing_and_load_bearing_guard.md) — Partition `--auto-quota` candidates cross-family first in `run_external_review.py`, enforce fail-closed `exit 3` on `load_bearing_paths` exhaustion, disclose non-load-bearing fallback (`Obs 2415`), add `review-report` (`critic-report` alias), and retire active `--kind critic` / `critic-eligibility` / `critic-decision` (`exit 2`) (`MRTR-HP-02`, `MRTR-EC-02`, `MRTR-AR-02`, `MRTR-FR-03`; `LCD-2`; `review_tier: "full"`).
4. [Task 04](task_04_two_phase_prompts_and_round2_symmetry.md) — Prepend Phase A Red-Team Critique to `principal-review-prompt.md` and `external-review-prompt.md`, parse/persist `Position`, `Strongest-Objection`, and `### Red-Team Top-3 Risks`, inject Rule 4 Shared-State Symmetry into `delta_round_context()`, and halt Round 2 open blockers (`MAX_ROUNDS_BLOCKERS_REMAINING`) (`MRTR-HP-03`, `MRTR-EC-03`, `MRTR-ST-01`, `MRTR-ST-02`; `LCD-1`; `review_tier: "full"`).
5. [Task 05](task_05_full_auto_anti_false_oppose_and_gate2_stamp.md) — Enforce Full Auto Anti-False-Oppose Guard (`REVIEW_OPPOSE_CRITICAL` hard-halt iff `Position: oppose` + `>= 1` `Critical`, else `REVIEW_OPPOSE_NON_CRITICAL` / `REVIEW_CONCERNS_RECORDED` rule log), remove post-convergence `_run_critic_step` from `lifecycle_runner.py`, and drop `critic_design.json` requirement from `resume_context.py --gate 2 --by full-auto` (`MRTR-HP-04`, `MRTR-EC-04`, `MRTR-ST-04`, `MRTR-AR-03`; `review_tier: "full"`).
6. [Task 06](task_06_rules_skills_sync_and_stage1_pointer.md) — Document opt-in Stage 1 `--kind principal --doc` review in `dev-brainstorming` (`Obs 2417`), synchronize `rules/CRITICAL_RULES.md`, 18 skill/reference files, and `CHANGELOG.md` within strict byte/word caps (`MRTR-HP-06`, `MRTR-EC-06`, `MRTR-AR-04`, `MRTR-ST-05`; `LCD-3`; `R10` load-bearing path; `review_tier: "full"`).
7. [Task 07](task_07_end_to_end_acceptance_and_section50_registration.md) — Retire `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md`, validate end-to-end consolidated review + Gate 4 SHA preservation + fault guards in `tests/test_mrtr_e2e_acceptance.py`, and register all seven `tests/test_mrtr_*.py` suites in Section `"50"` of `scripts/verify.sh` (`MRTR-HP-07`, `MRTR-EC-07`, `MRTR-AR-05`, `MRTR-FR-04`; `R10` load-bearing path; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Renumbering `delta_round_context` rules `4..6` to `5..7` and amending `tests/test_ohk_cmr_and_contracts.py` (Ref: Source Spec, Section 2.3 and Section 4.2)**: Inserting Rule 4 (`Shared-State & Sibling-Reader/Writer Symmetry Rule`) into `run_external_review.delta_round_context()` (`L4125-L4140`) shifts `"4. Do not re-raise a finding marked \`dismissed:\` or \`deferred:\`"` to `"5. Do not re-raise..."`. `tests/test_ohk_cmr_and_contracts.py:342` pins the `"4. Do not re-raise..."` prefix and is therefore added to `task_04`'s authorized `(amend)` list alongside `tests/test_tto_external_review.py` (`L343-L354`, which ran an unforced Round 3 without `--max-rounds 3`).
- **[SE-02] Exact existing-test `(amend)` inventory verified against `scripts/verify.sh` (Ref: Source Spec, Section 4.2 and Section 5 Risk 1)**: Read-only inspection of all test suites in `tests/`, `scripts/`, and `skills/` confirmed that `scripts/test_resume_context.py`, `scripts/test_lifecycle_document_contract.py`, `tests/test_dtrp_critic_core_unit.py`, `tests/test_fam_lifecycle_hooks.py`, `tests/test_fam_end_to_end_acceptance.py`, `tests/test_pcb_full_auto_stamp_integration.py`, `tests/test_pcb_e2e_acceptance.py`, `tests/test_gfhs_fast_path_and_runner.py`, and `tests/test_vint_reports_and_briefs_integration.py` require **zero** amendments once `critic_review.py` retains its pure record helpers, `audit_epic.py` keeps `--critic-not-due` + historical `critic_review.json` fallback, and `lifecycle_runner.py` removes post-convergence `_run_critic_step` execution, whereas `tests/test_phase1a_review_and_streaming.py` (`(amend)` in `task_03`, `L170-L222` and `L577-L625`) sets an `anthropic` author family (`- **Design model**: claude-opus-5-5` and `programmer` -> `claude-opus`) in its two `--auto-quota --provider-priority agy,codex` rotation fixtures so both `agy` (`google`) and `codex` (`openai`) remain cross-family under `ADR 0002`, `tests/test_pcb_runner_integration.py` (`(amend)` in `task_05`, `L36`) updates `UNIFIED_HEADING` from `"## Critic Positions and Least-Confident Decisions"` to `"## Red-Team Review Positions and Least-Confident Decisions"`, and `tests/test_vlh_e2e_acceptance.py` (`L513-L519`, `VLH-AR-05`) pins the presence of `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md` and is therefore retired atomically with an explicit `(amend)` in `task_07`.
- **[SE-03] Replacing `AUTO_PASS_FINAL_SWEEP` on unresolved `Important` findings at `round >= max_rounds` with `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)` (Ref: Source Spec, Section 2.3 and ADR 0002 Decision 3)**: Previously `run_external_review.auto_triage_section` (`L6230-L6235`) emitted `AUTO_PASS_FINAL_SWEEP` when `number >= max_rounds` had `0` `Critical` findings and `>= 1` open `Important` findings. Per ADR 0002 Decision 3 and Spec §2.3, open `Important` findings at `number >= max_rounds` now emit `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)` (`MAX_ROUNDS_CRITICAL_REMAINING` when `Critical` findings remain), while `0` `Critical` and `0` `Important` findings converge via `AUTO_PASS_CLEAN` or `AUTO_PASS_FINAL_MINOR_SWEEP`. `test_run_external_review.py` (`L1634-L1661`) and `tests/test_fam_runner_arbiter.py` (`L3188-L3365`) are amended accordingly in `task_04` and `task_05`.
- **[SE-04] Multi-reason emission order in `audit_epic.py` when a round has both `review-concerns` and `same-family-review` (Ref: Source Spec, Section 2.5)**: Because a single non-load-bearing fallback round in `review_results.md` can record both `Position: concerns` (or `oppose`) and `- **Family**: <family> (same-family fallback)`, `audit_epic.audit_red_team_review` returns a `list[str]` of reason codes ordered deterministically as `review-concerns`, `same-family-review`, `review-missing` (after `load-bearing-path`), while `audit_epic.audit_critic` remains a backward-compatible 2-tuple wrapper `(items, codes[0] if codes else None)` for existing direct Python callers.
- **[SE-05] Exit code `2` on `dev_config.py review critic-priority` set attempts (Ref: Source Spec, Section 2.6)**: Normally `dev_config.main()` catches `PersonaConfigError` and returns exit code `1`. Because Spec §2.6 explicitly requires `dev_config.py review critic-priority <entries>` to exit `2` with a migration message pointing to `dev-config review priority`, `cmd_review_critic_priority` writes the migration error directly to `sys.stderr` and returns `2` (`0` on `--reset` without entries, `2` on `--reset` combined with entries).
- **[SE-06] Conservative default `Position` on omitted-header replies across stubbed/live epic, `--doc`, and historical runs (Ref: Source Spec, Section 2.2 and Section 3 Invariant 3)**: While Spec §3 Invariant 3 noted either conservatively defaulting omitted `Position:` headers or rejecting missing `Position:` lines on live epic runs, more than 40 pre-existing integration tests across `test_run_external_review.py`, `test_tto_external_review.py`, `test_phase1a_review_and_streaming.py`, `test_urc_external_review_integration.py`, and `test_fam_runner_arbiter.py` invoke `run_external_review.py run --epic-dir <slug>` with deterministic fake CLI stubs emitting bare `"Verdict: PASS\n"` or `"Verdict: CHANGES REQUIRED\n[Important] ..."`. To avoid unrequested churn across unrelated test suites while still catching malformed model outputs, `parse_merged_verdict` (`LCD-1`) defaults omitted `Position:` lines conservatively (`"approve"` on `Verdict: PASS` with `0` findings; `"concerns"` when findings exist) across `--doc`, historical replay, and epic runs, skips echoed prompt-template lines containing `"|"`, evaluates the last explicit non-template `Position:` line, and rejects any invalid explicit `Position:` token as `unparseable_verdict`.

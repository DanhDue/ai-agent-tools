---
id: "task_04_two_phase_prompts_and_round2_symmetry"
status: "done"
priority: "high"
assignee: null
epic: "merged_red_team_review_consolidation"
dueDate: null
created: "2026-12-16T10:35:00+07:00"
modified: "2026-12-16T05:54:26Z"
completedAt: "2026-12-16T05:54:26Z"
labels: ["architecture", "review", "prompt"]
order: "a04"
review_tier: "full"
---

# Task 04: Add Two-Phase Merged Red-Team Prompts, Position/Risks Parser, Round 2 Symmetry, and 2-Round Blocker Halt

Epic: [merged_red_team_review_consolidation](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)

## Requirement Analysis

Case D1, C1, and C2 of the hermetic A/B benchmark (`ADR 0002` (`docs/adr/0002-fold-critic-into-cross-family-reviews.md`)) demonstrated that combining **Phase A — Red-Team / Adversarial Critique** (`Position`, `Strongest-Objection`, `Top-3-Risks`) ahead of **Phase B — Contract, Dynamic Probing & Traceability Audit** (`Verdict` + `[Critical|Important|Minor]`) and adding **Rule 4: Shared-State & Sibling-Reader/Writer Symmetry Rule** to Round 2 confirmation (`delta_round_context`) recovers 100% of standalone Critic's valid architectural and cross-module signal in at most two rounds. This task updates `principal-review-prompt.md` and `external-review-prompt.md`, adds `parse_merged_verdict` (`LCD-1`) and round persistence (`- **Position**:`, `- **Strongest-Objection**:`, `### Red-Team Top-3 Risks`) in `run_external_review.py`, injects Rule 4 into `delta_round_context` (`SE-01`), updates `auto_triage_section` for 2-round blocker halts (`MAX_ROUNDS_BLOCKERS_REMAINING`, `SE-03`) and armed `REVIEW_OPPOSE_CRITICAL` classification, and amends the three pre-existing external-review test files.

## Files

Allowed files:
- `skills/principal-review/references/principal-review-prompt.md`
- `skills/dev-implementation/references/external-review-prompt.md`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/test_run_external_review.py` (amend) — ADR 0002 lowers default max_rounds/max_*_review_passes to 2 and replaces Round-max open-Important AUTO_PASS_FINAL_SWEEP with CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)
- `tests/test_tto_external_review.py` (amend) — ADR 0002 lowers default max_cross_model_review_passes to 2 so opt-in Round 3 --full diff test passes explicit --max-rounds 3
- `tests/test_ohk_cmr_and_contracts.py` (amend) — ADR 0002 inserts Rule 4 Shared-State & Sibling-Reader/Writer Symmetry Rule in delta_round_context and renumbers dismissed/deferred rule to 5
- `tests/test_mrtr_prompts_and_symmetry_integration.py` (new)

Read-only context:
- `.devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md`
- `.devtool/epic/merged_red_team_review_consolidation/bdd_scenarios.md`
- `docs/adr/0002-fold-critic-into-cross-family-reviews.md`
- `scripts/full_auto_mode.py`
- `tests/test_g4t_fix_loop_granularity.py`
- `tests/test_trc_reviewer_briefs_and_governance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `LCD-1`: Hundreds of existing test fixtures across the repository stub external review CLIs with `"Verdict: PASS\n"`. `parse_merged_verdict` therefore rejects explicit invalid `Position: <token>` headers as `unparseable_verdict` while defaulting omitted `Position:` lines conservatively (`"approve"` when `Verdict: PASS` and `0` findings; `"concerns"` when findings exist), keeping every historical and `--doc` fixture working cleanly without writing malformed stances.
- Sequential ordering (`Blocked by Task 03`) ensures `run_external_review.py` is never edited concurrently across parallel worker slots.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/principal-review/references/principal-review-prompt.md` (68 lines): prepend `## Phase A — Red-Team / Adversarial Critique`, wrap existing probing/rules/checklist under `## Phase B — Contract, Dynamic Probing & Traceability Audit` (keeping `$readiness_output`, `DESIGN_RISKS`, and `P1`–`P9` intact), and extend `## Required output`.
  - `skills/dev-implementation/references/external-review-prompt.md` (77 lines): prepend `## Phase A — Red-Team / Adversarial Critique`, wrap existing probing/rules/checklist under `## Phase B — Contract, Dynamic Probing & Traceability Audit`, and extend `## Required output`.
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (6774 lines): `POSITION_RE` / `STRONGEST_OBJECTION_RE` / `parse_merged_verdict` (`L800-L845`), `_condense_round_output` & `render_round` (`L2370-L2450`), `classify_review_attempt` (`L2592-L2662`), `delta_round_context` (`L4002-L4150`), `record_round` (`L5372-L5512`), `auto_triage_section` & `triage` (`L6109-L6380`).
  - `skills/dev-implementation/resources/scripts/test_run_external_review.py` (2001 lines): `test_rts_hp_02_canonical_defaults_auto_seeded` (`L1250-L1270`), `test_convergence_funnel_round2_and_round3_for_code_review` (`L1461-L1526`), `test_auto_triage_gate_classifications` (`L1634-L1661`), `test_top3_executive_report_and_cross_provider_handoff` (`L1832-L1875`).
  - `tests/test_tto_external_review.py` (734 lines): pass `"--max-rounds", "3"` in Round 3 `--full` test (`L343-L355`).
  - `tests/test_ohk_cmr_and_contracts.py` (430 lines): update rule prefix `"4. Do not re-raise..."` to `"5. Do not re-raise..."` (`L342`).
- **Downstream Callers**: `tests/test_g4t_fix_loop_granularity.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_urc_external_review_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage on `parse_merged_verdict`, `render_round` Top-3-Risks formatting, `delta_round_context` Rule 4 injection, and `auto_triage_section` `MAX_ROUNDS_BLOCKERS_REMAINING` / `REVIEW_OPPOSE_CRITICAL` branches.

### BDD SCENARIOS

Covers: MRTR-HP-03, MRTR-EC-03, MRTR-ST-01, MRTR-ST-02

```gherkin
Scenario: [MRTR-HP-03] [Tier C - Integration] Two-phase Merged Red-Team prompts render Phase A before Phase B and persist Position, Strongest-Objection, and Top-3-Risks
Given an epic repository ready for "--kind principal" and "--kind code" review
And the stubbed cross-family reviewer emits "Position: concerns", "Strongest-Objection: Retry lock has no bounded backoff under contention.", "Top-3-Risks:" with two numbered items, and "Verdict: PASS"
When "run_external_review.py run --kind principal --epic-dir demo --base main --cli codex" and "run_external_review.py run --kind code --epic-dir demo --base main --cli codex --no-receipt-check" execute
Then both rendered prompts place "## Phase A — Red-Team / Adversarial Critique" ahead of "## Phase B — Contract, Dynamic Probing & Traceability Audit"
And both "principal_review.md" and "review_results.md" record "- **Position**: concerns", "- **Strongest-Objection**: Retry lock has no bounded backoff under contention.", and a "### Red-Team Top-3 Risks" section containing the two numbered risks above the findings table

Scenario: [MRTR-EC-03] [Tier A - Unit] parse_merged_verdict defaults omitted Position conservatively, tolerates echoed templates and punctuation, and rejects invalid Position tokens
Given four candidate reviewer outputs: (1) legacy "Verdict: PASS" with 0 findings, (2) legacy "Verdict: CHANGES REQUIRED" with 1 Important finding and no "Position:" line, (3) echoed template "Position: approve | concerns | oppose" followed by "Position: Concerns." (plus "Position: no objection" and "Position: approve (minor caveats)." variants) with "Verdict: PASS", and (4) malformed "Position: maybe\nVerdict: PASS"
When "run_external_review.parse_merged_verdict" and "run_external_review.classify_review_attempt" evaluate all four outputs
Then output (1) resolves to position "approve", strongest_objection "none", and top_risks ["none"]
And output (2) resolves to position "concerns" with non-empty strongest_objection derived from the Important finding, while output (3) skips the echoed pipe template and resolves "Concerns." to "concerns" and both "no objection" and "approve (minor caveats)." to "approve"
And output (4) is rejected by "classify_review_attempt" with kind "unparseable_verdict" and reason containing "invalid Position"

Scenario: [MRTR-ST-01] [Tier C - Integration] Round 2 injects Rule 4 Shared-State Symmetry, halts open Important blockers with MAX_ROUNDS_BLOCKERS_REMAINING, and blocks unforced Round 3
Given an epic repository where Round 1 recorded 1 Important finding fixed in commit SHA_2
When Round 2 runs via "run_external_review.py run --epic-dir demo --base main --cli codex" and reports 1 unresolved Important finding (0 Critical), followed by "run_external_review.py triage --epic-dir demo" and an unforced Round 3 "run_external_review.py run" attempt
Then the Round 2 prompt contains "4. **Shared-State & Sibling-Reader/Writer Symmetry Rule**:" and "5. Do not re-raise a finding marked `dismissed:` or `deferred:`"
And Round 2 "triage" emits "- **Action**: CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)" and "- **Round**: 2 / 2"
And the unforced Round 3 "run" attempt exits with code 2 and stderr containing "Max review rounds (2) reached"

Scenario: [MRTR-ST-02] [Tier C - Integration] Round 2 with zero Critical and zero Important findings converges without Round 3 and record-decision upserts Post-Sweep-SHA
Given an epic repository where Round 1 had 1 Important finding marked "fixed in 2222222"
And Round 2 completes with "- **Position**: oppose", "- **Strongest-Objection**: Architecture uses polling instead of kqueue.", 0 Critical findings, 0 Important findings, 1 actionable Minor finding, and "- **Verdict**: PASS"
When "run_external_review.py triage --epic-dir demo" runs, a minor fix commit is created, and "run_external_review.py record-decision --epic-dir demo --round 2 --finding 1 --decision 'fixed in HEAD' --require-epic-head" runs
Then triage stdout contains "- **Action**: AUTO_PASS_FINAL_MINOR_SWEEP", "- **Round**: 2 / 2", "- **Position**: oppose", and "- **Oppose-Hard-Halt**: no"
And "record-decision" exits with code 0 and upserts "- **Post-Sweep-SHA**:" matching the minor-fix commit SHA in Round 2 of "review_results.md"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_prompts_and_symmetry_integration.py::test_mrtr_hp_03_two_phase_prompts_persist_position_objection_and_top3_risks` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_prompts_and_symmetry_integration.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_tto_external_review.py tests/test_ohk_cmr_and_contracts.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_fix_loop_granularity.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_phase1a_review_and_streaming.py tests/test_urc_external_review_integration.py tests/test_mrtr_cross_family_routing_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_tto_external_review.py tests/test_ohk_cmr_and_contracts.py tests/test_mrtr_prompts_and_symmetry_integration.py && ruff format --check skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_tto_external_review.py tests/test_ohk_cmr_and_contracts.py tests/test_mrtr_prompts_and_symmetry_integration.py && mypy skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_tto_external_review.py tests/test_ohk_cmr_and_contracts.py tests/test_mrtr_prompts_and_symmetry_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/principal-review/references/principal-review-prompt.md skills/dev-implementation/references/external-review-prompt.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/mrtr-task-04.xml tests/test_mrtr_prompts_and_symmetry_integration.py` | exit 0; results build/test-results/mrtr-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Prompt templates (`principal-review-prompt.md` and `external-review-prompt.md`)**:
  - Place `## Phase A — Red-Team / Adversarial Critique` above `## Phase B — Contract, Dynamic Probing & Traceability Audit`. Keep all existing `$readiness_output`, `DESIGN_RISKS` / `Attack the least-confident decisions first.` paragraph, `P1`–`P9`, `$audit_output`, `$results_output`, `$diff_section`, Mandatory Dynamic Probing Rule, and `$rules` blocks intact inside the template so `test_dtrp_design_risk_consumers_integration.py` (`DTRP-HP-04`) and `test_trc_reviewer_briefs_and_governance.py` pass unchanged.
  - Update `## Required output` in both templates to specify:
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
- **New contract — `parse_merged_verdict` (`LCD-1`, `SE-06`) & `record_decision_cmd` (`Post-Sweep-SHA`)**:
  - Scan lines outside fenced code blocks for `Position:`, `Strongest-Objection:`, and `Top-3-Risks:`.
  - Match explicit `Position:` lines via `^\s*(?:#+\s*|[-*+]\s*)?\*{0,2}`?Position(?:(?:\*{0,2}:)|(?::\*{0,2}))\s*(.+?)\s*$` (case-insensitive), **skipping** echoed prompt-template lines whose captured RHS contains `"|"` (e.g., `approve | concerns | oppose`). Inspect the **last** explicit non-template `Position:` line (matching `VERDICT`'s anchored last-match discipline): strip surrounding bold/backticks/quotes, and repeatedly strip trailing punctuation (`[.,;!]+$`) and trailing parenthetical qualifiers (`\s*\([^()]*\)\s*$`) in a loop until unchanged (so `Position: approve (minor caveats).` strips `.` -> `(minor caveats)` -> `"approve"`), collapse whitespace, and validate against `{"approve", "concerns", "oppose", "no-objection", "no objection"}` (normalizing `"no-objection"` and `"no objection"` -> `"approve"`). Only when that last explicit non-template `Position:` line fails validation return `(None, f"invalid Position '{raw_token}'; expected approve, concerns, or oppose")`, which `classify_review_attempt` classifies as `AttemptClassification("unparseable_verdict", None, verdict, [], reason)`.
  - When no non-template `Position:` line is present (`verdict is not None`, `SE-06`), default `position = "concerns"` if `findings` is non-empty else `"approve"`. If `position == "approve"` while any finding has severity in `BLOCKING`, upgrade `position = "concerns"`.
  - Default `strongest_objection` to `"none"` when `position == "approve"`, else `<loc> — <prob>` of the highest-severity finding when omitted. Default `top_risks` (up to 3 strings) to `["none"]` when `position == "approve"` and omitted, else up to 3 `<sev>: <loc> — <prob>` summaries.
  - In `record_round` & `render_round`: store `meta["Position"] = parsed["position"]` and `meta["Strongest-Objection"] = single_line_objection`, and render `### Red-Team Top-3 Risks\n\n` + numbered `1..k` lines directly above the Markdown findings table. Keep `Position:` and `Strongest-Objection:` lines in `_condense_round_output`.
  - In `record_decision_cmd`: when recording a `"fixed in <sha>"` decision on a `kind in ("code", "epic")` round whose findings table contains zero blocking (`Critical`/`Important`) rows (`AUTO_PASS_FINAL_MINOR_SWEEP`), upsert `- **Post-Sweep-SHA**: <resolved_fix_sha>` in that round's metadata block so `critic_review.evaluate_review_record` accepts the post-sweep code tree as current.
- **New contract — `delta_round_context` Rule 4 (`SE-01`) & `auto_triage_section` (`SE-03`)**:
  - In `delta_round_context`, insert `4. **Shared-State & Sibling-Reader/Writer Symmetry Rule**: ...` and renumber rules `4..6` to `5..7`.
  - In `auto_triage_section`:
    - Read `eff_pos = inferred_meta.get("Position", "").strip().lower()` and `eff_obj = inferred_meta.get("Strongest-Objection", "").strip()`. Compute `oppose_hard_halt = (eff_pos == "oppose" and len(critical_rows) >= 1)`.
    - Check armed Full Auto Mode via `_load_full_auto_module()` when `root is not None and epic_dir`: if `is_full_auto_armed` is `True` and `oppose_hard_halt` is `True` (and neither `contract_conflict_rows` nor `fix_loop_paths` fired), emit `action = "CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)"`.
    - When `number >= max_rounds` and `important_rows` is non-empty (with `0` `Critical`), emit `action = "CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"` instead of `AUTO_PASS_FINAL_SWEEP`.
    - Append `- **Position**: {eff_pos}`, `- **Strongest-Objection**: {eff_obj or 'none'}`, and `- **Oppose-Hard-Halt**: {'yes' if oppose_hard_halt else 'no'}` to `## Auto-Triage Gate` whenever `eff_pos` is non-empty; pass `root=root` from `triage()`.
- **Amended tests**: in `test_run_external_review.py`, update `L1259-L1261` defaults to `2`, pass `--max-rounds 3` in the 3-round convergence/cumulative-ledger tests (`L1461-L1526`, `L1832-L1875`) while also asserting the 2-round default blocks Round 3 when `--max-rounds` is omitted, and update subcase `#6` (`L1634-L1661`) to assert `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)` when open `Important` findings remain at `max_rounds`; pass `"--max-rounds", "3"` in `tests/test_tto_external_review.py` (`L343-L354`); update rule number `4.` -> `5.` in `tests/test_ohk_cmr_and_contracts.py` (`L342`).

## Definition of Done

- [x] `principal-review-prompt.md` and `external-review-prompt.md` render Phase A Red-Team Critique ahead of Phase B Contract Audit and persist `Position`, `Strongest-Objection`, and `### Red-Team Top-3 Risks` in recorded rounds (V2, V4) — verified PASS (`MRTR-HP-03`, `check_document.py` 0 findings)
- [x] `parse_merged_verdict` conservatively defaults omitted `Position:` on legacy/`--doc` `Verdict:` replies and rejects invalid explicit `Position:` tokens as `unparseable_verdict` (V2) — verified PASS (`MRTR-EC-03`)
- [x] Round 2 `delta_round_context` injects Rule 4 Shared-State Symmetry, unforced Round 3 is blocked at default cap `2`, open Round 2 `Important` findings trigger `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)`, `0`-blocker Round 2 rounds converge cleanly even with `concerns` / unbacked `oppose`, and `record-decision` upserts `- **Post-Sweep-SHA**:` on minor-sweep rounds (V2) — verified PASS (`MRTR-ST-01`, `MRTR-ST-02`)
- [x] Amended and downstream review suites pass cleanly (V2, V3) — verified PASS (V2 GREEN exit 0, V3 REGRESSION exit 0)
- [x] Lint, format, type checks, and `check_document.py` pass across all Allowed files (V4) — verified PASS (`ruff check`, `ruff format --check`, `mypy`, `check_document.py` exit 0)
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/mrtr-task-04.xml` (V5) — verified PASS (V5 TIER-C exit 0, 4/4 BDD scenarios covered)

## Dependencies & Blockers

- Blocked by [Task 03](../../epic/merged_red_team_review_consolidation/task_03_cross_family_routing_and_load_bearing_guard.md).

## References & Rollback

- Reference HLD: [merged_red_team_review_consolidation.md](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)
- Rollback: Revert `principal-review-prompt.md`, `external-review-prompt.md`, `run_external_review.py`, and the three amended test files; delete `tests/test_mrtr_prompts_and_symmetry_integration.py`.

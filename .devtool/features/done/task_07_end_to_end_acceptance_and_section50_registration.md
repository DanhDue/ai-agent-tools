---
id: "task_07_end_to_end_acceptance_and_section50_registration"
status: "done"
priority: "high"
assignee: null
epic: "merged_red_team_review_consolidation"
dueDate: null
created: "2026-12-16T10:35:00+07:00"
modified: "2026-12-16T07:33:48Z"
completedAt: "2026-12-16T07:33:48Z"
labels: ["acceptance", "quality_gate"]
order: "a07"
review_tier: "full"
---

# Task 07: End-to-End Acceptance Suite, Retire task_04 Backlog Card, and Register Section 50 in scripts/verify.sh

Epic: [merged_red_team_review_consolidation](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)

## Requirement Analysis

Tasks `01` through `06` implement and verify each consolidated subsystem. This final Wave 5 task proves cross-component end-to-end interoperability across the two-round cross-family Merged Red-Team pipeline (Round 1 `Position: concerns` -> fix commit -> Round 2 `Verify-Then-Close` + Rule 4 Shared-State Symmetry -> `audit_epic.py` `review-concerns` -> intact `gate4_receipt.json` SHA with zero post-convergence critic commits -> `review-report` / `critic-report` Gate 5 block), verifies combined fault resilience on load-bearing epics (`exit 3` cross-family exhaustion, `exit 2` retired `--kind critic`, and armed Full Auto `REVIEW_OPPOSE_CRITICAL` hard-halt), atomically retires `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md` alongside amending `tests/test_vlh_e2e_acceptance.py` (`SE-02`) and `tests/test_dtrp_e2e_acceptance.py`, and registers all seven `tests/test_mrtr_*.py` suites under Section `"50"` of `scripts/verify.sh` (a `load_bearing_path` of `.agents/config/charter.json`, requiring `review_tier: "full"` per `R10`).

## Files

Allowed files:
- `scripts/verify.sh`
- `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md`
- `tests/test_dtrp_e2e_acceptance.py` (amend) — ADR 0002 replaces standalone 'run --kind critic' E2E step with cross-family Merged Red-Team review round, review-concerns audit verification, and review-report / critic-report alias
- `tests/test_vlh_e2e_acceptance.py` (amend) — ADR 0002 retires superseded .devtool/features/task_04_drop_design_critic_fold_into_principal_review.md into merged_red_team_review_consolidation
- `tests/test_mrtr_e2e_acceptance.py` (new)

Read-only context:
- `.devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md`
- `.devtool/epic/merged_red_team_review_consolidation/bdd_scenarios.md`
- `docs/adr/0002-fold-critic-into-cross-family-reviews.md`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `scripts/full_auto_mode.py`
- `scripts/resume_context.py`
- `scripts/persona_config.py`
- `scripts/dev_config.py`
- `tests/test_pcb_e2e_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `scripts/verify.sh` is reverted to `main` during `d3nexus prove-tests`, so `V1` (`test_mrtr_hp_07_all_seven_mrtr_suites_registered_in_verify_sh_section_50`) fails on revert (`PROVEN`) and passes at `HEAD`.
- `test_mrtr_e2e_acceptance.py` invokes `bash scripts/verify.sh --static-only --quiet` (never recursive full `verify.sh`), completing in ~2 seconds and triggering zero `R1 WARN` contract warnings.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (780 lines): `SUITES` list directly below `# 49. Verification and Gate Ledger Hardening suites` (`L693-L701`); add `# 50. Merged Red-Team Review Consolidation suites`.
  - `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md` (55 lines): remove (`git rm` / delete) superseded Option A backlog card (`SE-02`).
  - `tests/test_dtrp_e2e_acceptance.py` (195 lines): `test_dtrp_hp_11_end_to_end_from_a_failing_hld_to_the_gate_5_block` (`L110-L195`).
  - `tests/test_vlh_e2e_acceptance.py` (623 lines): `TASK_04_BACKLOG` & `test_vlh_ar_05_epic_b_backlog_card_task_04_preserved` (`L64-L69`, `L513-L519`).
  - `tests/test_mrtr_e2e_acceptance.py` (new): end-to-end acceptance tests for `MRTR-HP-07`, `MRTR-EC-07`, `MRTR-AR-05`, and `MRTR-FR-04`.
- **Downstream Callers**: `bash scripts/verify.sh` (`--static-only`, `--suites-only`, `--full`, `--quiet`) and `.agents/quality/python-quality.json` Gate 4 `test` / `architecture` capabilities.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: all 7 `tests/test_mrtr_*.py` suites registered once under Section `"50"` and all 28 epic BDD scenarios passing in `build/test-results/merged-red-team-review-consolidation.xml`.

### BDD SCENARIOS

Covers: MRTR-HP-07, MRTR-EC-07, MRTR-AR-05, MRTR-FR-04

```gherkin
Scenario: [MRTR-HP-07] [Tier C - Integration] All seven MRTR test suites are registered in Section 50 of scripts/verify.sh and static verification passes
Given the kit repository's "scripts/verify.sh" and the seven test files "tests/test_mrtr_config_and_limits_integration.py", "tests/test_mrtr_audit_and_fallback_integration.py", "tests/test_mrtr_cross_family_routing_integration.py", "tests/test_mrtr_prompts_and_symmetry_integration.py", "tests/test_mrtr_full_auto_oppose_and_stamp_integration.py", "tests/test_mrtr_docs_and_stage1_pointer_integration.py" and "tests/test_mrtr_e2e_acceptance.py"
When "scripts/verify.sh" is parsed and "bash scripts/verify.sh --static-only --quiet" runs
Then every one of the seven suite paths appears exactly once in "SUITES" under section "50" with runner "pytest"
And "bash scripts/verify.sh --static-only --quiet" exits with code 0 and stdout contains "PASS — safe to publish"

Scenario: [MRTR-EC-07] [Tier C - Integration] End-to-end two-round Merged Red-Team pipeline preserves Gate 4 SHA and renders Gate 5 Red-Team Review + LCD summary
Given a scratch epic repository with HLD "LCD-1".."LCD-3" (design family "google") and a modified production file "src/engine.py"
When Cross-Model Review Round 1 ("claude", family "anthropic") emits "Position: concerns" with 1 Important finding, a fix commit resolves it, Round 2 ("codex", family "openai") confirms "Position: concerns", 0 blockers, and "Verdict: PASS" with Rule 4 Shared-State Symmetry present in its prompt, "audit_epic.py" runs, a Gate 4 receipt is certified at HEAD, and "run_external_review.py review-report --epic-dir demo --base main" (and "critic-report") runs
Then "audit_epic.py" exits 0 with "HUMAN_READ_REQUIRED: yes reasons=review-concerns" and zero "same-family-review" or "review-missing" codes
And "gate4_receipt.json" remains bound to the exact post-Round-2 HEAD SHA with zero subsequent critic commits
And both "review-report" and "critic-report" exit 0 and print identical "**Red-Team Review**" + "**Least-Confident Decisions**" summaries containing the Round 2 strongest objection and "LCD-1".."LCD-3"

Scenario: [MRTR-AR-05] [Tier C - Integration] Superseded task_04 backlog card is retired from .devtool/features/ and superseded by merged_red_team_review_consolidation and ADR 0002
Given the repository's ".devtool/features/" directory, "docs/adr/0002-fold-critic-into-cross-family-reviews.md", and ".devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md"
When ".devtool/features/task_04_drop_design_critic_fold_into_principal_review.md" and the Epic B artefacts are checked
Then ".devtool/features/task_04_drop_design_critic_fold_into_principal_review.md" does not exist
And both "docs/adr/0002-fold-critic-into-cross-family-reviews.md" and ".devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md" exist and document full consolidation superseding Option A ("task_04")

Scenario: [MRTR-FR-04] [Tier C - Integration] Combined fault guard enforces load-bearing cross-family exit 3, retired critic exit 2, and armed Full Auto oppose+Critical hard-halt simultaneously
Given a scratch git repository with ".agents/config/charter.json" declaring "rules/**" as load-bearing, a modified "rules/CRITICAL_RULES.md" (design family "google"), armed Full Auto Mode for epic "demo", and "review.provider_priority" where all non-google providers fail quota while "agy" (google) has quota
When (1) "run_external_review.py run --kind code --epic-dir demo --base main --auto-quota --no-receipt-check" runs, (2) "run_external_review.py run --kind critic --epic-dir demo --base main" runs, and (3) a cross-family Round 1 recording "Position: oppose" + 1 Critical finding is evaluated by "LifecycleRunner.step_cross_model_review"
Then step (1) exits with code 3 without calling "agy", step (2) exits with code 2 with the ADR 0002 migration error, and step (3) returns False and disarms Full Auto with "disarmed_reason" equal to "REVIEW_OPPOSE_CRITICAL"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_e2e_acceptance.py::test_mrtr_hp_07_all_seven_mrtr_suites_registered_in_verify_sh_section_50` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_e2e_acceptance.py tests/test_dtrp_e2e_acceptance.py tests/test_vlh_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_e2e_acceptance.py tests/test_vint_e2e_acceptance.py tests/test_vlh_rebind_critic_metadata_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_dtrp_e2e_acceptance.py tests/test_vlh_e2e_acceptance.py tests/test_mrtr_e2e_acceptance.py && ruff format --check tests/test_dtrp_e2e_acceptance.py tests/test_vlh_e2e_acceptance.py tests/test_mrtr_e2e_acceptance.py && mypy tests/test_dtrp_e2e_acceptance.py tests/test_vlh_e2e_acceptance.py tests/test_mrtr_e2e_acceptance.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan --scenarios .devtool/epic/merged_red_team_review_consolidation/bdd_scenarios.md --tasks .devtool/epic/merged_red_team_review_consolidation/task_*.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/merged-red-team-review-consolidation.xml tests/test_mrtr_config_and_limits_integration.py tests/test_mrtr_audit_and_fallback_integration.py tests/test_mrtr_cross_family_routing_integration.py tests/test_mrtr_prompts_and_symmetry_integration.py tests/test_mrtr_full_auto_oppose_and_stamp_integration.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_mrtr_e2e_acceptance.py` | exit 0; results build/test-results/merged-red-team-review-consolidation.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh`, `SUITES`, `L693-L701`)**: directly below `# 49. Verification and Gate Ledger Hardening suites`, add `# 50. Merged Red-Team Review Consolidation suites` and seven tuples `("50", "pytest", "<suite_path>", 20, False),` in this exact order:
  1. `tests/test_mrtr_config_and_limits_integration.py`
  2. `tests/test_mrtr_audit_and_fallback_integration.py`
  3. `tests/test_mrtr_cross_family_routing_integration.py`
  4. `tests/test_mrtr_prompts_and_symmetry_integration.py`
  5. `tests/test_mrtr_full_auto_oppose_and_stamp_integration.py`
  6. `tests/test_mrtr_docs_and_stage1_pointer_integration.py`
  7. `tests/test_mrtr_e2e_acceptance.py`
- **Atomic retirement of `task_04` (`SE-02`)**: delete `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md` and update `tests/test_vlh_e2e_acceptance.py:test_vlh_ar_05_epic_b_backlog_card_task_04_preserved` (`L513-L519`) so it accepts either the pre-Epic-B backlog card OR its completed retirement once `docs/adr/0002-fold-critic-into-cross-family-reviews.md` and `.devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md` exist.
- **Amended `tests/test_dtrp_e2e_acceptance.py` (`L143-L195`)**: replace the standalone `run --kind critic` call with a cross-family `run --kind code --no-receipt-check` round emitting `Position: concerns` and `Strongest-Objection`, commit `review_results.md`, verify `audit_epic.py` raises `review-concerns` (and omits it under `--critic-not-due`), and verify `review-report` and `critic-report` render `**Red-Team Review**` + `**Least-Confident Decisions**`.

## Definition of Done

- [x] All seven `tests/test_mrtr_*.py` suites are registered once under Section `"50"` in `scripts/verify.sh` and `bash scripts/verify.sh --static-only --quiet` passes (V2, V4) — PASS (Section 50 verified; `verify.sh --static-only --quiet` exit 0)
- [x] End-to-end consolidated two-round Merged Red-Team pipeline, Gate 4 SHA preservation, Gate 5 `review-report` / `critic-report` summaries, `task_04` retirement, and combined load-bearing / Full Auto fault guards pass (V2) — PASS (all 6 tests in `test_mrtr_e2e_acceptance.py` green)
- [x] Amended `test_dtrp_e2e_acceptance.py` and `test_vlh_e2e_acceptance.py` and untouched `test_pcb_e2e_acceptance.py`, `test_vint_e2e_acceptance.py`, and `test_vlh_rebind_critic_metadata_integration.py` pass cleanly (V2, V3) — PASS (V2 and V3 exit 0)
- [x] Lint, format, type checks, BDD traceability plan (`28/28`), and static `verify.sh` checks pass (V4) — PASS (`ruff`, `mypy`, `check_bdd_traceability.py plan`, `verify.sh --static-only --quiet` exit 0)
- [x] All 28 epic scenarios across the seven `tests/test_mrtr_*.py` suites pass and emit `build/test-results/merged-red-team-review-consolidation.xml` (V5) — PASS (`60 passed`, 0 failures, JUnit XML written)

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/merged_red_team_review_consolidation/task_01_review_limits_and_critic_priority_deprecation.md), [Task 02](../../epic/merged_red_team_review_consolidation/task_02_single_record_audit_flags_and_legacy_fallback.md), [Task 03](../../epic/merged_red_team_review_consolidation/task_03_cross_family_routing_and_load_bearing_guard.md), [Task 04](../../epic/merged_red_team_review_consolidation/task_04_two_phase_prompts_and_round2_symmetry.md), [Task 05](../../epic/merged_red_team_review_consolidation/task_05_full_auto_anti_false_oppose_and_gate2_stamp.md), and [Task 06](../../epic/merged_red_team_review_consolidation/task_06_rules_skills_sync_and_stage1_pointer.md).

## References & Rollback

- Reference HLD: [merged_red_team_review_consolidation.md](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)
- Rollback: Revert `scripts/verify.sh`, restore `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md`, revert `tests/test_dtrp_e2e_acceptance.py` and `tests/test_vlh_e2e_acceptance.py`; delete `tests/test_mrtr_e2e_acceptance.py`.

---
id: "task_09_new_text_runs_and_report"
status: "todo"
priority: "high"
assignee: null
epic: "claim_evidence_rules"
dueDate: null
created: "2026-12-27T00:00:00Z"
modified: "2026-12-27T00:00:00Z"
completedAt: null
labels: ["measurement", "docs"]
order: "a09"
review_tier: "full"
---

# Task 09: Eighteen Runs with the New Texts, Six Judges and the Report

Epic: [claim_evidence_rules](../epic/claim_evidence_rules/claim_evidence_rules.md)

## Requirement Analysis

The new texts are measured in the same way as the old ones, one judge for each case grades the six replies without knowing the versions, and the report says what the rules changed (Testing, rules 5 and 6 of the spec, and decision D3).

1. **Runs and judges**: 18 runs with the texts of the epic branch, then six judges.
2. **Report**: it starts with the rules that made the result worse or did not change it. A rule without a difference stays and is named as a candidate for deletion.
3. **One correction**: a rule that is worse is written anew once and measured again, or taken out.

This task carries doubt LCD-1. The report says how often three equal runs disagree, and names the rules that no case measures.

## Files

Allowed files:
- `evals/results/2026-12-27-claim-evidence-rules/new*-runs.json` (new)
- `evals/results/2026-12-27-claim-evidence-rules/*/new*-*.md` (new)
- `evals/results/2026-12-27-claim-evidence-rules/*/judge-*.json` (new)
- `evals/results/2026-12-27-claim-evidence-rules/reading.md` (new)
- `evals/results/2026-12-27-claim-evidence-rules/report.md` (new)
- `skills/dev-brainstorming/references/grounding-and-self-review.md`
- `skills/dev-brainstorming/SKILL.md`
- `skills/writing-plans/SKILL.md`
- `skills/test-driven-development/writing-good-tests.md`
- `skills/test-driven-development/SKILL.md`
- `skills/verification-before-completion/SKILL.md`
- `skills/dispatching-parallel-agents/SKILL.md`
- `skills/systematic-debugging/SKILL.md`
- `skills/cross-model-review/references/review-triage.md`
- `tests/test_cer_design_texts_integration.py`
- `tests/test_cer_work_texts_integration.py`

Evidence files:
- `.devtool/epic/claim_evidence_rules/evidence/cer_new_runs.json` (new)
- `.devtool/epic/claim_evidence_rules/evidence/cer_judges.json` (new)
- `.devtool/epic/claim_evidence_rules/evidence/cer_report.json` (new)

Read-only context:
- `.devtool/epic/claim_evidence_rules/claim_evidence_rules.md`
- `.devtool/epic/claim_evidence_rules/bdd_scenarios.md`
- `.devtool/epic/claim_evidence_rules/2026-12-27-claim-evidence-rules-design.md`
- `evals/claim-evidence-rules/README.md` (new)
- `evals/claim-evidence-rules/run_scenarios.py` (new)
- `evals/results/2026-12-27-claim-evidence-rules/old-runs.json` (new)

## Design Rationale & Applicable Skills

- The runs use the Claude quota of the profile that starts them. Role 1.0 approved 42 runs at Gate 1; this task uses the remaining 24.
- The skill files and their tests are in Allowed files only for the correction of a rule that is worse. Without such a rule they do not change.
- The report comes from the stored data. Nobody types a number into it.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run` and no `<profile>-cli` alias.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `acf7203a`; an earlier task may have moved them, the symbol names stay):
  - only for a correction, and only the sentences of the rule that is worse:
  - `skills/dev-brainstorming/references/grounding-and-self-review.md`: section 2 (`L24-L39`), section 4 (`L46-L53`)
  - `skills/dev-brainstorming/SKILL.md`: `Ambiguity check` (`L232`) and the contract check (`L141-L151`)
  - `skills/writing-plans/SKILL.md`: `File Structure` (`L74-L83`), the task template (`L138-L189`)
  - `skills/test-driven-development/writing-good-tests.md`: `Principle 2: Exercise the Real Thing` (`L81-L138`), `The Mutation Check` (`L176-L206`)
  - `skills/test-driven-development/SKILL.md`: `Tier 1` (`L222-L223`)
  - `skills/verification-before-completion/SKILL.md`: `Common Failures` (`L38-L53`)
  - `skills/dispatching-parallel-agents/SKILL.md`: `Agent Prompt Structure` (`L87-L92`)
  - `skills/systematic-debugging/SKILL.md`: `Phase 1` (`L48-L118`), `Phase 4` (`L168-L189`)
  - `skills/cross-model-review/references/review-triage.md`: `Remediation Loop Protocol` (`L35-L40`)
- **Downstream Callers**: agents read the skill files. Suites: `tests/test_cer_design_texts_integration.py`, `tests/test_cer_work_texts_integration.py` and the files of the rows V7 to V10.
- **Cross-Platform Bridges**: none.

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | MEASURE | `python3 evals/claim-evidence-rules/run_scenarios.py run --arm new --rev HEAD --label 2026-12-27-claim-evidence-rules --evidence .devtool/epic/claim_evidence_rules/evidence/cer_new_runs.json` | exit 0 | CER_LIVE_CLAUDE |
| V2 | MEASURE | `python3 evals/claim-evidence-rules/run_scenarios.py judge --label 2026-12-27-claim-evidence-rules --evidence .devtool/epic/claim_evidence_rules/evidence/cer_judges.json` | exit 0 | CER_LIVE_CLAUDE |
| V3 | MEASURE | `python3 evals/claim-evidence-rules/run_scenarios.py report --label 2026-12-27-claim-evidence-rules --evidence .devtool/epic/claim_evidence_rules/evidence/cer_report.json` | exit 0 | CER_LIVE_CLAUDE |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_design_texts_integration.py tests/test_cer_work_texts_integration.py tests/test_aeh_check_exposure_integration.py tests/test_aeh_host_email_and_fixtures_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc evals/results/2026-12-27-claim-evidence-rules/report.md` | exit 0 | — |
| V6 | REGRESSION | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-brainstorming/references/grounding-and-self-review.md skills/dev-brainstorming/SKILL.md skills/writing-plans/SKILL.md skills/test-driven-development/writing-good-tests.md skills/test-driven-development/SKILL.md skills/verification-before-completion/SKILL.md skills/dispatching-parallel-agents/SKILL.md skills/systematic-debugging/SKILL.md skills/cross-model-review/references/review-triage.md` | exit 0 | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_rpe_lifecycle_and_docs.py tests/test_gpr_docs_contract_integration.py tests/test_rvi_texts_integration.py tests/test_gmt_texts_integration.py tests/test_pcb_docs_contract_integration.py tests/test_fpg_governance_text.py tests/test_fpg_english_only_text.py tests/test_ghc_docs_and_rules.py` | exit 0; contains "passed" | — |
| V8 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py tests/test_lte_skill_mass.py tests/test_tto_docs_and_slimming.py tests/test_token_throttling_acceptance.py tests/test_lfwh_e2e_acceptance.py tests/test_plq_end_to_end_acceptance.py tests/test_slqr_end_to_end_acceptance.py tests/test_ohk2_skill_docs.py tests/test_ohk_docs_and_acceptance.py` | exit 0; contains "passed" | — |
| V9 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_design_gates_and_rust_grammar_integration.py tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py tests/test_tpdr_replay_engine_integration.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_workflow_anti_rationalization.py tests/test_v142_task_contract_and_dispatch.py tests/test_v142_review_contracts_and_title.py tests/test_g4t_end_to_end_acceptance.py tests/test_erif_e2e_acceptance_integration.py tests/test_dwpc_clean_tree_and_headless_env.py` | exit 0; contains "passed" | — |
| V10 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_runtime_sync_and_dashboard_hardening.py tests/test_phase1a_review_and_streaming.py tests/test_phase2b_cli_and_stage4.py tests/test_fam_skill_contracts.py tests/test_urc_end_to_end_acceptance.py tests/test_kfhm_e2e_acceptance_integration.py tests/test_ocl_e2e_acceptance_integration.py tests/test_observation_log_hygiene.py scripts/test_lifecycle_document_contract.py scripts/test_verifiable_handoff_text.py scripts/test_lifecycle_signals.py` | exit 0; contains "passed" | — |
| V11 | TIER-B | `python3 -m json.tool evals/results/2026-12-27-claim-evidence-rules/new-runs.json && ruff check tests/test_cer_design_texts_integration.py tests/test_cer_work_texts_integration.py && ruff format --check tests/test_cer_design_texts_integration.py tests/test_cer_work_texts_integration.py && mypy --ignore-missing-imports --follow-imports=silent tests/test_cer_design_texts_integration.py tests/test_cer_work_texts_integration.py` | exit 0 | — |

RED: n/a — measurement only, no change to runtime behaviour

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.
- A rule is worse than before: Role 2.1 decides about its wording.
- A case fails twice for the same reason.

## Decisions Already Made

- **Source (order)**: `measure` stores the state of the tree after its rows. So the worker runs `measure`, writes `reading.md`, runs `measure` again, and then `verify`. The second `measure` starts no run, because every reply and every judgement exists.
- **Source (exit codes)**: as in Task 02. Exit `3` is `BLOCKED` and goes on later with the same command; a run that does not count is started once more.
- **New contract (a rule that is worse)**: the worker returns `NEEDS_CONTEXT` with the rule, the criterion, the counts, the mark `runs disagree` when it is there, and the quotes of the judge. Role 2.1 reads the replies and decides between a new wording and taking the rule out. The worker changes the skill file and the table of the text test. For a new wording it measures the case again with `run --arm new2 --rev worktree --case <case>` with the same label and `judge --new-arm new2 --case <case>`. That happens once for each rule. When the second result is worse too, the rule is taken out.
- **New contract (`reading.md`)**: plain sentences, without a table. For each worse rule: what the replies did, and what was decided. For each rule without a difference: whether the old texts passed the criterion already, or whether neither version did. At the end one paragraph on the baseline criteria and on the noise. It uses the words of the report and draws no conclusion about real sessions or other models.
- **New contract (check of the judge)**: the worker compares each entry of `Quotes That Were Not Found` with its reply and writes into `reading.md` whether the verdict holds. It changes no grade.
- **New contract (a rule that is taken out)**: its observation goes back to `partial` or out of the table `Observations Addressed` of the HLD. The Orchestrator makes this change, because the HLD is not in Allowed files.

## Definition of Done

- [ ] `new-runs.json` has 18 entries with the model and the prompts of the old runs (V1, V11)
- [ ] Each case has the grades of one judge for every pair of criterion and reply (V2)
- [ ] The report starts with the worse rules and those without a difference, and names the rules without a case (V3, V5)
- [ ] Each worse rule was written anew and measured again once, or taken out (V3, V4)
- [ ] The changed texts pass their suites (V4, V6, V7, V8, V9, V10)
- [ ] The stored replies and grades pass the exposure check of the repository (V4)
- [ ] Role 1.0 has read the report and agrees with the rules that ship (Gate 5)

## Dependencies & Blockers

- Blocked by: [Task 07](../epic/claim_evidence_rules/task_07_design_texts.md)
- Blocked by: [Task 08](../epic/claim_evidence_rules/task_08_work_texts.md)

## References & Rollback

- Reference HLD: [claim_evidence_rules.md](../epic/claim_evidence_rules/claim_evidence_rules.md)
- Reference BDD: [bdd_scenarios.md](../epic/claim_evidence_rules/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; the replies are lost and would have to be measured again.

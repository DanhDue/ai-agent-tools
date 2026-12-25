---
id: "task_07_skill_texts"
status: "done"
priority: "high"
assignee: null
epic: "gate_parity_round2"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T06:56:24Z"
completedAt: "2026-12-25T06:56:24Z"
labels: ["docs", "contract"]
order: "a07"
review_tier: "full"
---

# Task 07: Skill Texts

Epic: [gate_parity_round2](../../epic/gate_parity_round2/gate_parity_round2.md)

## Requirement Analysis

The agents follow the texts, so each new rule and command has to stand where the agent acts on it (Units 1 to 8 of the spec). The edits exist as one patch; this task applies it and adds the tests that hold the texts to the design:

1. **New order**: base gate before Wave 1, full gate before the review, `--finalize-pre-review` or Gate 4 after it.
2. **New commands and lines**: `--mark-pre-review-complete`, `--finalize-pre-review`, `(delete)`, the repeat rule, `Base gate owner:`, `base_behind`.
3. **Four questions for the author and the reviewer** of a design: exact file sets, old values of a changed rule, the scope of a check, comparison experiments.
4. **Three routes of Stage 3**: a blocker against a frozen fact, a fixer that needs an `(amend)` bullet, a contract acknowledgement between `RED` and `verify`.

## Files

Allowed files:
- `README.md`
- `docs/lifecycles.en.md`
- `rules/CRITICAL_RULES.md`
- `skills/cross-model-review/SKILL.md`
- `skills/cross-model-review/references/review-triage.md`
- `skills/dev-designer/references/design-grounding-checklists.md`
- `skills/dev-designer/references/design-risk-sections.md`
- `skills/dev-designer/references/verification-row-grammar.md`
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/entry-point-and-resume.md`
- `skills/dev-implementation/references/worker-execution-rules.md`
- `skills/dev-lifecycle/SKILL.md`
- `skills/dev-lifecycle/references/autonomous-mode.md`
- `skills/dev-lifecycle/references/governance-checklists.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `skills/finishing-a-development-branch/SKILL.md`
- `skills/principal-review/SKILL.md`
- `skills/principal-review/references/principal-review-rules.md`
- `skills/quality_check/SKILL.md`
- `skills/sync-shared-contracts/SKILL.md`
- `tests/test_g4t_pre_review_gate.py` (amend) — `test_g4t_ar_07_skills_and_rules_state_the_new_order_within_their_size_caps` expects `--profile pr` in three skills, which decision D2 ends
- `tests/test_gpr_docs_contract_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_parity_round2/gate_parity_round2.md`
- `.devtool/epic/gate_parity_round2/bdd_scenarios.md`
- `.devtool/epic/gate_parity_round2/2026-12-25-gate-parity-round2-design.md`
- `.devtool/epic/gate_parity_round2/assets/skill_texts.patch`
- `skills/doc_quality_check/resources/scripts/check_document.py`
- `tests/test_phase3_watchdog_se12_and_c7.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The patch was written against `cb2a778b`, checked against the prototype of the code and measured against the size limits, and it applies to `70106680`. Apply it as it is. When it does not apply, stop and report; do not rebuild the edits by hand.
- The bulk goes to `references/`. Four `SKILL.md` files grow by a few words (`[SE-09]`), and no size limit is raised.
- `skills/pr_review/SKILL.md` keeps `profile pr`: a pull request review is not a lifecycle gate.
- The texts send an agent to `--finalize-pre-review` and keep `--rebind-if-code-unchanged` for receipts that are already final, because the command and not the text makes the checks (`LCD-3`).
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `0689f829`; an earlier task may have moved them, the symbol names stay):
  - `rules/CRITICAL_RULES.md` (section 5), `docs/lifecycles.en.md` (diagram and the paragraph on the gates), `README.md` (`L255-L270`, table of commands).
  - `skills/dev-implementation/SKILL.md` (`L129-L300`): Phase 1 step 8, Phase 4 introduction and step 5, transition to the review, rebind and Gate 4. `skills/dev-implementation/references/entry-point-and-resume.md`: new section `Base Gate`. `skills/dev-implementation/references/worker-execution-rules.md` (`L20-L96`): order of an `(amend)` bullet, contract acknowledgement.
  - `skills/dev-lifecycle/SKILL.md` (`L24-L119`) and its references `autonomous-mode.md`, `governance-checklists.md` and `orchestration-roles.md`.
  - `skills/dev-designer/references/design-grounding-checklists.md`, `design-risk-sections.md` and `verification-row-grammar.md`; `skills/principal-review/SKILL.md` and its `principal-review-rules.md`.
  - `skills/cross-model-review/SKILL.md` and its `review-triage.md`; `skills/quality_check/SKILL.md` (Step 6); `skills/finishing-a-development-branch/SKILL.md` (`L205-L210`); `skills/sync-shared-contracts/SKILL.md`.
  - `tests/test_g4t_pre_review_gate.py`: `test_g4t_ar_07_skills_and_rules_state_the_new_order_within_their_size_caps` (`L558-L573`).
- **Downstream Callers**: every agent that loads these skills, and the suites that pin phrases or sizes of them. Suites: the ones in the rows V3 and V4.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GPR-HP-07, GPR-EC-07, GPR-ST-07, GPR-AR-07, GPR-FR-07

```gherkin
Scenario: [GPR-HP-07] [Tier C - Integration] the texts tell the orchestrator to test the base, to mark the receipt and to complete it after the review
Given the files "skills/dev-implementation/SKILL.md", "skills/dev-implementation/references/entry-point-and-resume.md", "skills/quality_check/SKILL.md", "skills/dev-lifecycle/references/orchestration-roles.md", "skills/cross-model-review/SKILL.md" and "README.md"
When the test reads them
Then the first names "d3nexus base-gate run --base develop --epic-dir <epic_dir>", "--mark-pre-review-complete", "--finalize-pre-review --epic-dir <epic_dir>" and "--mark-gate4-complete"; the second has the heading "## Base Gate" and names "Base gate owner: <provider>:<capability> -> task_NN", "--force" and the four words "PASS", "RED", "UNKNOWN" and "NOT_CONFIGURED" after "BASE_GATE: "; the third, the fourth and the fifth name "--finalize-pre-review"; the third also names "--mark-pre-review-complete"; the fourth and the sixth name "d3nexus base-gate run"

Scenario: [GPR-EC-07] [Tier C - Integration] the edited texts keep their size limits and their links
Given the 20 text files of the epic
When the test measures them and runs "check_document.py" over all of them
Then "rules/CRITICAL_RULES.md" holds at most 8192 bytes and 1000 words, "skills/dev-lifecycle/SKILL.md" at most 2495 words, "skills/dev-implementation/SKILL.md" at most 4470 words, and "check_document.py" exits 0

Scenario: [GPR-ST-07] [Tier C - Integration] the texts hold the three missing routes of Stage 3
Given the files "skills/dev-lifecycle/references/orchestration-roles.md", "skills/dev-implementation/references/worker-execution-rules.md" and "skills/finishing-a-development-branch/SKILL.md"
When the test reads them
Then the first names "A fixer that needs a new `(amend)` bullet" and "A blocker that contradicts a frozen fact"; the second names "The order is fixed: the fixer stops" and "A commit of `.agents/contract_sync.json`"; the third names "`base_behind` is the number of commits on the base that the branch lacks"

Scenario: [GPR-AR-07] [Tier C - Integration] no lifecycle text sends the gate before the review to the smaller profile
Given the Markdown files of "skills/dev-lifecycle", "skills/dev-implementation", "skills/cross-model-review", "skills/sync-shared-contracts" and "skills/principal-review", with "rules/CRITICAL_RULES.md", "docs/lifecycles.en.md" and "skills/pr_review/SKILL.md"
When the test reads them, Vietnamese mirrors left out
Then none of the files before the last contains "--profile pr", "(`pr`)" or "quality_check profile pr", the three files "skills/dev-lifecycle/SKILL.md", "skills/dev-implementation/SKILL.md" and "skills/cross-model-review/SKILL.md" contain "--profile epic", and the last still contains "profile pr"

Scenario: [GPR-FR-07] [Tier C - Integration] the author and the reviewer are asked the same four questions
Given the files "skills/dev-designer/references/design-grounding-checklists.md" and "skills/principal-review/references/principal-review-rules.md"
When the test reads them
Then the first names "Exact File Sets", "Old Values of a Changed Rule", "Scope of a Check" and "Comparison Experiments", and the second names "Exact File Sets & Old Rule Values", "Scope of a Check" and "Comparison Experiments"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_docs_contract_integration.py::test_gpr_hp_07_the_texts_tell_the_orchestrator_to_test_the_base_and_to_complete_the_receipt` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_docs_contract_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_pre_review_gate.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_pcb_docs_contract_integration.py tests/test_fpg_governance_text.py tests/test_fpg_english_only_text.py tests/test_tto_docs_and_slimming.py tests/test_lte_docs_and_rules.py tests/test_g4t_end_to_end_acceptance.py tests/test_ghc_docs_and_rules.py tests/test_gfhs_end_to_end_acceptance.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_rpe_lifecycle_and_docs.py tests/test_workflow_anti_rationalization.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_fam_skill_contracts.py tests/test_assistant_orchestrator_handoff.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_e2e_acceptance.py tests/test_qpbs_e2e_acceptance_integration.py tests/test_plq_end_to_end_acceptance.py tests/test_phase1a_review_and_streaming.py tests/test_phase2a_validator_parity.py tests/test_urc_end_to_end_acceptance.py tests/test_dtf_end_to_end_integration.py tests/test_erif_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check tests/test_g4t_pre_review_gate.py tests/test_gpr_docs_contract_integration.py && ruff format --check tests/test_g4t_pre_review_gate.py tests/test_gpr_docs_contract_integration.py && mypy tests/test_g4t_pre_review_gate.py tests/test_gpr_docs_contract_integration.py --ignore-missing-imports --follow-imports=silent && python3 skills/doc_quality_check/resources/scripts/check_document.py README.md docs/lifecycles.en.md rules/CRITICAL_RULES.md skills/cross-model-review/SKILL.md skills/cross-model-review/references/review-triage.md skills/dev-designer/references/design-grounding-checklists.md skills/dev-designer/references/design-risk-sections.md skills/dev-designer/references/verification-row-grammar.md skills/dev-implementation/SKILL.md skills/dev-implementation/references/entry-point-and-resume.md skills/dev-implementation/references/worker-execution-rules.md skills/dev-lifecycle/SKILL.md skills/dev-lifecycle/references/autonomous-mode.md skills/dev-lifecycle/references/governance-checklists.md skills/dev-lifecycle/references/orchestration-roles.md skills/finishing-a-development-branch/SKILL.md skills/principal-review/SKILL.md skills/principal-review/references/principal-review-rules.md skills/quality_check/SKILL.md skills/sync-shared-contracts/SKILL.md` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gpr-task-07.xml tests/test_gpr_docs_contract_integration.py` | exit 0; results build/test-results/gpr-task-07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.
- The patch does not apply, or it changes a file that is not under Allowed files.

## Decisions Already Made

- **New contract (the edits)**: `git apply --check .devtool/epic/gate_parity_round2/assets/skill_texts.patch` and then `git apply .devtool/epic/gate_parity_round2/assets/skill_texts.patch`, run in the root of the checkout. The patch touches the 20 text files under Allowed files and nothing else.
- **Source (size limits)**: `rules/CRITICAL_RULES.md` 8192 bytes and 1000 words, `skills/dev-lifecycle/SKILL.md` 2495 words, `skills/dev-implementation/SKILL.md` 4470 words. After the patch they hold 8192 bytes and 972 words, 2493 words and 4394 words.
- **Source (pinned phrase)**: `tests/test_dtrp_design_risk_consumers_integration.py` pins the words on `R1`–`R9` in `principal-review-rules.md`. The patch keeps them and names `R10` and `R11` behind them.
- **New contract (`GPR-AR-07`)**: the test walks the folders with `Path.rglob("*.md")` and skips every name that ends with `.vi.md` before it opens a file.
- **New contract (`GPR-EC-07`)**: the test holds the list of the 20 files, runs `check_document.py` once with all of them, and counts words with `len(text.split())` and bytes with `len(text.encode("utf-8"))`.
- **Amended test (`tests/test_g4t_pre_review_gate.py`)**: in `test_g4t_ar_07_...` the assertion on the three skills changes from `--profile pr` to `--profile epic`, and the docstring says so. The function keeps its name.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gpr_hp_07_...`) and in its docstring (`[GPR-HP-07] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). These tests read files of the repository and start only `check_document.py`; they need no test repository.

## Definition of Done

- [x] The patch applies without a change and touches the 20 listed files only (V2) — `git apply --check` exit 0, 20 files changed, scope PASS; V2 exit 0, 6 passed
- [x] The texts name the base gate, both marks, the command that completes the first one, and the owner line (V2) — `test_gpr_hp_07_...` passed in V2 (exit 0, 6 passed)
- [x] The size limits hold and `check_document.py` finds nothing in the 20 files (V2, V5) — rules 8192 bytes/972 words, dev-lifecycle 2495 words, dev-implementation 4394 words; `checked 20 documents, 0 findings`; V5 exit 0
- [x] The three routes of Stage 3 and `base_behind` are described (V2) — `test_gpr_st_07_...` passed in V2 (exit 0, 6 passed)
- [x] No lifecycle text sends the gate before the review to the profile `pr` (V2) — `test_gpr_ar_07_...` passed in V2 (exit 0, 6 passed)
- [x] The author and the reviewer are asked the same four questions (V2) — `test_gpr_fr_07_...` passed in V2 (exit 0, 6 passed)
- [x] The suites that pin these texts pass (V3, V4) — V3 exit 0, V4 exit 0; 26 files, none failed
- [x] The static checks pass on the two test files (V5) — ruff check, ruff format --check and mypy exit 0
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/gpr-task-07.xml` (V6) — exit 0, 6 passed; JUnit: tests=6 failures=0 errors=0 skipped=0

## Dependencies & Blockers

- Blocked by: [Task 05](../../epic/gate_parity_round2/task_05_runner_order.md)
- Blocked by: [Task 06](../../epic/gate_parity_round2/task_06_readiness_and_landing.md)

## References & Rollback

- Reference HLD: [gate_parity_round2.md](../../epic/gate_parity_round2/gate_parity_round2.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_parity_round2/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

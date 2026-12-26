---
id: "task_09_texts"
status: "done"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T14:41:50Z"
completedAt: "2026-12-26T14:41:50Z"
labels: ["documentation"]
order: "a09"
review_tier: "full"
---

# Task 09: Texts That Match the Tools

Epic: [gate_message_truthfulness](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

The skills tell an agent what to run and what an exit code means. Fourteen sentences still say that a load-bearing epic stops with exit code 3 when only a same-family reviewer is left, which is the behaviour before 1.47.0, and no text names the commands and rules of this epic (Units 4 to 8 of the spec).

1. **Exit code 3**: each of these sentences says that the review falls back with a warning, and that `--strict-cross-family` stops it.
2. **New commands**: `review --epic`, `quota-check --review`, `check-conflicts --files`, and `check-conflicts` where the text describes the check by hand.
3. **New rules**: which section the audit adds, where a review after the merge is written down, how a browser test is recognised, what to do when the check refuses a task that was not amended, and why a new symbol of a compiled language gets a stub first.

## Files

Allowed files:
- `skills/cross-model-review/SKILL.md`
- `skills/principal-review/SKILL.md`
- `skills/dev-config/SKILL.md`
- `skills/dev-config/references/critic-settings.md`
- `skills/dev-brainstorming/SKILL.md`
- `skills/dev-designer/SKILL.md`
- `skills/dev-designer/references/design-risk-sections.md`
- `skills/dev-designer/references/verification-row-grammar.md`
- `skills/dev-designer/references/verification-rows.md`
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/critic-review.md`
- `skills/dev-implementation/references/entry-point-and-resume.md`
- `skills/dev-implementation/references/gate4-semantic-integrity.md`
- `skills/dev-implementation/references/worker-execution-rules.md`
- `skills/dev-lifecycle/references/autonomous-mode.md`
- `skills/dev-lifecycle/references/governance-checklists.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `skills/dev-lifecycle/references/principal-review.md`
- `tests/test_mrtr_docs_and_stage1_pointer_integration.py` (amend) — it asks for the exit code 3 in the cross-model review skill and now also asks for `--strict-cross-family` beside it
- `tests/test_dtrp_docs_contract_integration.py` (amend) — it holds the command of the Gate 2 line, which gets the option `--epic`
- `tests/test_gmt_texts_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `skills/dev-lifecycle/SKILL.md`
- `rules/CRITICAL_RULES.md`
- `docs/adr/0002-fold-critic-into-cross-family-reviews.md`
- `tests/test_rvi_texts_integration.py`
- `tests/test_lte_docs_and_rules.py`
- `tests/test_tto_docs_and_slimming.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The texts follow the tools, so this task comes after all of them.
- A skill file is loaded on every use. New text replaces old text or goes to a reference file, and no size limit is raised.
- `ADR 0002` describes a decision of its time and stays as it is. `docs/dev-config-quick-guide.en.md` stays as well, because it has a mirror in another language.
- Two existing tests pin the texts that change here. Each gets one expected text of the new contract, and nothing is removed from them.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - Sentences about exit code 3 (line numbers at `78880c6f`): `skills/cross-model-review/SKILL.md` `L68`; `skills/principal-review/SKILL.md` `L67`; `skills/dev-config/SKILL.md` `L123`; `skills/dev-config/references/critic-settings.md` `L43`, `L78` and the examples at `L57-L58`; `skills/dev-designer/references/design-risk-sections.md` `L120`; `skills/dev-implementation/SKILL.md` `L294`; `skills/dev-implementation/references/critic-review.md` `L29`, `L30`, `L45`; `skills/dev-lifecycle/references/autonomous-mode.md` `L54`, `L57`; `governance-checklists.md` `L10`, `L14`; `orchestration-roles.md` `L103`; `principal-review.md` `L17`, `L33`, `L35`.
  - Places for the new texts: `skills/dev-designer/SKILL.md` `L83` (Gate 2 prompt) and the `Concurrent-Epic Backlog Rule` (`L43`); `skills/dev-config/SKILL.md` `L40`, `L109`; `verification-row-grammar.md` about `L113`; `worker-execution-rules.md` `L88-L95` (`Mid-Stage-3 Amendment Resume`); `entry-point-and-resume.md` `L33`; the round section of `skills/cross-model-review/SKILL.md`; the grounding step of `skills/dev-brainstorming/SKILL.md`; the RED section of `verification-rows.md`; the list of audit sections in `gate4-semantic-integrity.md` (`## Audit and the Human-Read Flag`, about `L100-L108`).
  - `tests/test_mrtr_docs_and_stage1_pointer_integration.py`: the table in `test_mrtr_hp_06_stage1_opt_in_pointer_and_updated_docs_pass_lint` (`L195-L245`). `tests/test_dtrp_docs_contract_integration.py`: `ELIGIBILITY_COMMAND` (`L18-L18`), which `test_dtrp_ar_07_i_design_risk_sections_holds_both_commands_in_sequence` (`L248-L264`) reads.
- **Downstream Callers**: The texts are read by agents. The suites that read them are named in the REGRESSION rows; the size limits stand in `tests/test_tto_docs_and_slimming.py`, `tests/test_lte_docs_and_rules.py`, `tests/test_lte_skill_mass.py` and `tests/test_token_throttling_acceptance.py`. Suites that run or read the changed code: `tests/test_mrtr_docs_and_stage1_pointer_integration.py`, `tests/test_dtrp_docs_contract_integration.py`, `tests/test_dtrp_design_risk_consumers_integration.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_gpr_docs_contract_integration.py`, `tests/test_rvi_texts_integration.py`, `tests/test_dtf_end_to_end_integration.py`, `tests/test_lte_docs_and_rules.py`, `tests/test_lte_skill_mass.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_token_throttling_acceptance.py`, `tests/test_lfwh_e2e_acceptance.py`, `tests/test_plq_end_to_end_acceptance.py`, `tests/test_slqr_end_to_end_acceptance.py`, `tests/test_ohk2_skill_docs.py`, `tests/test_pcb_docs_contract_integration.py`, `tests/test_fpg_governance_text.py`, `tests/test_fpg_english_only_text.py`, `tests/test_ghc_docs_and_rules.py`, `tests/test_rpcph_design_gates_and_rust_grammar_integration.py`, `tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py`, `tests/test_tpdr_replay_engine_integration.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_workflow_anti_rationalization.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_v142_review_contracts_and_title.py`, `tests/test_assistant_orchestrator_handoff.py`, `tests/test_g4t_end_to_end_acceptance.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_erif_e2e_acceptance_integration.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`, `tests/test_rsdh_orchestration.py`, `tests/test_runtime_sync_and_dashboard_hardening.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_fam_skill_contracts.py`, `tests/test_urc_end_to_end_acceptance.py`, `tests/test_dspf_full_auto_safety_integration.py`, `tests/test_kfhm_e2e_acceptance_integration.py`, `tests/test_ocl_e2e_acceptance_integration.py`, `tests/test_observation_log_hygiene.py`, `scripts/test_lifecycle_document_contract.py`, `scripts/test_verifiable_handoff_text.py`, `scripts/test_lifecycle_signals.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-11, GMT-AR-07

```gherkin
Scenario: [GMT-HP-11] [Tier C - Integration] the texts name the new commands and rules
Given the English skill texts of the kit
When each text that a table in the test names is read
Then "dev-designer" names "review --epic" and "check-conflicts", "dev-brainstorming" names "check-conflicts --files", the cross-model review skill names "## Post-Merge Review", the configuration skill names "quota-check --review", the row grammar names the order in which a browser test is recognised, the amendment rule says what to do when the check fails for a task that was not amended, one text recommends a stub for a new symbol of a compiled language, and every skill file stays within its size limit

Scenario: [GMT-AR-07] [Tier C - Integration] no text says that a load-bearing epic stops by default
Given the English texts under "skills/" and "rules/" and the texts that "dev_config.py" prints
When each sentence that speaks about a load-bearing epic together with exit code 3 or "fail closed" is read
Then each of them names "--strict-cross-family"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_texts_integration.py::test_gmt_hp_11_the_texts_name_the_new_commands_and_rules` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_texts_integration.py::test_gmt_ar_07_no_text_says_that_a_load_bearing_epic_stops_by_default` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_texts_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_rpe_lifecycle_and_docs.py tests/test_gpr_docs_contract_integration.py tests/test_rvi_texts_integration.py tests/test_dtf_end_to_end_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py tests/test_lte_skill_mass.py tests/test_tto_docs_and_slimming.py tests/test_token_throttling_acceptance.py tests/test_lfwh_e2e_acceptance.py tests/test_plq_end_to_end_acceptance.py tests/test_slqr_end_to_end_acceptance.py tests/test_ohk2_skill_docs.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_docs_contract_integration.py tests/test_fpg_governance_text.py tests/test_fpg_english_only_text.py tests/test_ghc_docs_and_rules.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py tests/test_tpdr_replay_engine_integration.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_workflow_anti_rationalization.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_v142_task_contract_and_dispatch.py tests/test_v142_review_contracts_and_title.py tests/test_assistant_orchestrator_handoff.py tests/test_g4t_end_to_end_acceptance.py tests/test_gfhs_end_to_end_acceptance.py tests/test_erif_e2e_acceptance_integration.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py tests/test_rsdh_orchestration.py` | exit 0; contains "passed" | — |
| V8 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_runtime_sync_and_dashboard_hardening.py tests/test_phase1a_review_and_streaming.py tests/test_phase2b_cli_and_stage4.py tests/test_fam_skill_contracts.py tests/test_urc_end_to_end_acceptance.py tests/test_dspf_full_auto_safety_integration.py tests/test_kfhm_e2e_acceptance_integration.py tests/test_ocl_e2e_acceptance_integration.py tests/test_observation_log_hygiene.py` | exit 0; contains "passed" | — |
| V9 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_lifecycle_document_contract.py scripts/test_verifiable_handoff_text.py scripts/test_lifecycle_signals.py` | exit 0; contains "passed" | — |
| V10 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_ohk_docs_and_acceptance.py` | exit 0; contains "passed" | — |
| V11 | REGRESSION | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/cross-model-review/SKILL.md skills/principal-review/SKILL.md skills/dev-config/SKILL.md skills/dev-config/references/critic-settings.md skills/dev-brainstorming/SKILL.md skills/dev-designer/SKILL.md skills/dev-designer/references/design-risk-sections.md skills/dev-designer/references/verification-row-grammar.md skills/dev-designer/references/verification-rows.md skills/dev-implementation/SKILL.md skills/dev-implementation/references/critic-review.md skills/dev-implementation/references/entry-point-and-resume.md skills/dev-implementation/references/gate4-semantic-integrity.md skills/dev-implementation/references/worker-execution-rules.md skills/dev-lifecycle/references/autonomous-mode.md skills/dev-lifecycle/references/governance-checklists.md skills/dev-lifecycle/references/orchestration-roles.md skills/dev-lifecycle/references/principal-review.md` | exit 0 | — |
| V12 | TIER-B | `ruff check tests/test_gmt_texts_integration.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_dtrp_docs_contract_integration.py && ruff format --check tests/test_gmt_texts_integration.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_dtrp_docs_contract_integration.py && mypy --ignore-missing-imports --follow-imports=silent tests/test_gmt_texts_integration.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_dtrp_docs_contract_integration.py` | exit 0 | — |
| V13 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-09.xml tests/test_gmt_texts_integration.py` | exit 0; results build/test-results/gmt-task-09.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (exit code 3)**: every sentence that speaks about a load-bearing epic together with exit code 3 or "fail closed" says two things: with `--auto-quota` the review falls back to a same-family reviewer with a warning, also on a load-bearing epic; with `--strict-cross-family` it stops with exit code `3` instead. A sentence names `--strict-cross-family` itself, because `GMT-AR-07` reads sentences one by one. Exit code `3` without this option means that no reviewer at all can run.
- **New contract (`skills/dev-designer/SKILL.md`)**: the Gate 2 prompt quotes the lines of `scripts/dev_config.py` for the command `review --epic <epic_name>`, and the backlog rule names `sync_task_status.py check-conflicts <epic_name>`. The file stays at or below 22,528 bytes and has 34 bytes left, so each new text replaces an old one of the same length or longer.
- **New contract (`design-risk-sections.md`, `principal-review.md`)**: the Gate 2 rules name `review --epic <epic_dir>`, and the line `Excluded families:` is quoted as well.
- **New contract (`skills/dev-brainstorming/SKILL.md`)**: before the approaches are proposed, `check-conflicts --files <paths>` of `sync_task_status.py` shows branches, worktrees and tasks that change the same files.
- **New contract (`skills/cross-model-review/SKILL.md`)**: a review of a merged epic is written behind the last round as `## Post-Merge Review <date>`; any level-two heading ends a round, so its findings do not count for the round, and findings that are added to a round by hand stand below a heading of level three.
- **New contract (`skills/dev-config/SKILL.md`)**: `quota-check --review` with its exit codes `0` and `2`, and `review --epic <epic_dir>`.
- **New contract (`verification-row-grammar.md`)**: the order in which a browser test is recognised, as Task 06 builds it: a `playwright test` command, then a command of another test runner, then the imports of an existing file, then more than half of its neighbours.
- **New contract (`verification-rows.md`)**: for a new symbol of a compiled language, write a stub that compiles and returns a wrong value before the RED run, so that each test fails by its own assertion; otherwise the row gets `red_kind: "load-failure"`, which is weak evidence.
- **New contract (`worker-execution-rules.md`)**: when `package_epic.py --revise` refuses because of a task that was not amended, for example while its worker still changes files, commit the amendment now and run `--revise` when that task is done.
- **New contract (`entry-point-and-resume.md`)**: the start of Stage 3 names `check-conflicts` and says that its notes about branches and worktrees do not stop the work.
- **New contract (`gate4-semantic-integrity.md`)**: the list of sections in order names `RED by load failure` behind `Negative proof`, with the note that it stands there only when the evidence of a done task marks a row. One bullet explains it: the rows with `red_kind: "load-failure"` for each task, which are weak evidence and not equal to a failed assertion; the section changes no result and gives no reason code.
- **Source (V5 and V10)**: both rows set `VERIFY_SH_ACTIVE=1`, because one suite of each starts the whole `scripts/verify.sh` without it. Whoever runs these suites by hand sets the variable too.
- **New contract (`skills/dev-implementation/SKILL.md`)**: besides the sentence about exit code 3, the list of audit disclosures of Phase 4.1 names `RED by load failure`. The file stays at or below 4,470 words.
- **Source (files that stay)**: `skills/dev-lifecycle/SKILL.md`, `rules/CRITICAL_RULES.md`, `ADR 0002` and all files whose name ends in `.vi.md`. The frontmatter of a skill has only `name` and `description` and does not change.
- **New contract (tests)**: `GMT-HP-11` reads a table of file and expected texts, and checks the size of each changed skill file against its limit. `GMT-AR-07` joins the lines of a paragraph, splits it into sentences outside of code fences, and reads the English files below `skills/` and `rules/`; it leaves out every file whose name ends in `.vi.md` before it opens it. It also runs the function of `dev_config.py` that builds the warning.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_11_...`) and in its docstring (`[GMT-HP-11] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] No sentence says that a load-bearing epic stops by default (V3) — exit 0, 2 passed
- [x] Each new command and rule stands in the text that an agent reads at that step (V3) — exit 0, 2 passed
- [x] Every skill file stays within its limit, and no limit was raised (V3, V4, V5, V6, V7, V8, V9, V10, V11) — exit 0; V4-V10 559 passed; dev-designer 22512 of 22528 bytes, dev-implementation 4460 of 4470 words
- [x] The changed documents pass the document check, and all links resolve (V4, V5, V6, V7, V8, V9, V10, V11) — exit 0; 18 documents, 0 findings
- [x] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1, V2) — exit 1, 1 failed each: missing texts in V1, sentences without --strict-cross-family in V2
- [x] The static checks pass on the files of this task (V12) — exit 0
- [x] The 2 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-09.xml` (V13) — exit 0, 2 passed

## Dependencies & Blockers

- Blocked by: [Task 05](../../epic/gate_message_truthfulness/task_05_review_record.md)
- Blocked by: [Task 08](../../epic/gate_message_truthfulness/task_08_concurrent_work.md)

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

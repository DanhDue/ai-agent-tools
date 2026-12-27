---
id: "task_08_work_texts"
status: "done"
priority: "high"
assignee: null
epic: "claim_evidence_rules"
dueDate: null
created: "2026-12-27T00:00:00Z"
modified: "2026-12-27T17:51:09Z"
completedAt: "2026-12-27T17:51:09Z"
labels: ["feature", "docs", "security"]
order: "a08"
review_tier: "full"
---

# Task 08: Rules for Tests, Reports, Briefs and Phones

Epic: [claim_evidence_rules](../../epic/claim_evidence_rules/claim_evidence_rules.md)

## Requirement Analysis

The rules R15 to R22 and R25 to R27 of the spec, and the two lines of R13 that belong to tests and to Flutter, go into seven texts (Units 2 to 6). An agent reads them while it writes tests, reports finished work, writes a brief or works with the phone of a person.

## Files

Allowed files:
- `skills/test-driven-development/writing-good-tests.md`
- `skills/test-driven-development/SKILL.md`
- `skills/security-audit/SKILL.md`
- `skills/flutter-ui-audit/SKILL.md`
- `skills/verification-before-completion/SKILL.md`
- `skills/dispatching-parallel-agents/SKILL.md`
- `skills/systematic-debugging/SKILL.md`
- `tests/test_cer_work_texts_integration.py` (new)

Read-only context:
- `.devtool/epic/claim_evidence_rules/claim_evidence_rules.md`
- `.devtool/epic/claim_evidence_rules/bdd_scenarios.md`
- `.devtool/epic/claim_evidence_rules/2026-12-27-claim-evidence-rules-design.md`
- `tests/test_gmt_texts_integration.py`
- `scripts/safe_command_runner.py`
- `skills/writing-skills/SKILL.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`. The test proves that the text ships, and nothing more; Task 09 measures whether an agent follows it.
- The wording below was approved at Gate 1 or follows from it. A better idea is a reason to stop and report, because the measurement compares exactly this wording.
- The runs with the old texts are finished (Task 02), so these files may change now. The worker does not read the stored replies.
- No size cap covers these files, but every session loads some of them. So nothing is added beyond the sentences below.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run` and no `<profile>-cli` alias.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `acf7203a`; an earlier task may have moved them, the symbol names stay):
  - `skills/test-driven-development/writing-good-tests.md`: `Principle 2: Exercise the Real Thing` (`L81-L138`), `The Mutation Check` (`L200-L206`)
  - `skills/test-driven-development/SKILL.md`: the list after `Confirm:` (`L178-L181`), `Tier 1` (`L222-L223`)
  - `skills/security-audit/SKILL.md`: `SEC-04` (`L156-L157`)
  - `skills/flutter-ui-audit/SKILL.md`: the row `UI-FLUTTER-04` (`L35`)
  - `skills/verification-before-completion/SKILL.md`: the table `Common Failures` (`L40-L53`)
  - `skills/dispatching-parallel-agents/SKILL.md`: `Agent Prompt Structure` (`L87-L92`)
  - `skills/systematic-debugging/SKILL.md`: `Phase 1` after item 5 (`L108-L118`), `Phase 4` item 3 (`L185-L189`)
- **Downstream Callers**: agents read these files. Suites that read them: the files of the rows V3 to V6. None of them pins a sentence that this task replaces; the design searched for each one.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: CER-HP-12

```gherkin
Scenario: [CER-HP-12] [Tier C - Integration] the texts for tests, reports, briefs and phones hold the new rules
Given the English skill texts of the kit
When a test looks for the sentences of the rules R13, R15 to R22 and R25 to R27
Then each sentence stands in the section that the design names, and the table "Common Failures" has the new row "Effect on users (outage, loss, delay)"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_work_texts_integration.py::test_cer_hp_12_the_texts_for_tests_reports_briefs_and_phones_hold_the_new_rules` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_work_texts_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_rpe_lifecycle_and_docs.py tests/test_gpr_docs_contract_integration.py tests/test_rvi_texts_integration.py tests/test_gmt_texts_integration.py tests/test_pcb_docs_contract_integration.py tests/test_fpg_governance_text.py tests/test_fpg_english_only_text.py tests/test_ghc_docs_and_rules.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py tests/test_lte_skill_mass.py tests/test_tto_docs_and_slimming.py tests/test_token_throttling_acceptance.py tests/test_lfwh_e2e_acceptance.py tests/test_plq_end_to_end_acceptance.py tests/test_slqr_end_to_end_acceptance.py tests/test_ohk2_skill_docs.py tests/test_ohk_docs_and_acceptance.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_design_gates_and_rust_grammar_integration.py tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py tests/test_tpdr_replay_engine_integration.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_workflow_anti_rationalization.py tests/test_v142_task_contract_and_dispatch.py tests/test_v142_review_contracts_and_title.py tests/test_g4t_end_to_end_acceptance.py tests/test_erif_e2e_acceptance_integration.py tests/test_dwpc_clean_tree_and_headless_env.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_runtime_sync_and_dashboard_hardening.py tests/test_phase1a_review_and_streaming.py tests/test_phase2b_cli_and_stage4.py tests/test_fam_skill_contracts.py tests/test_urc_end_to_end_acceptance.py tests/test_kfhm_e2e_acceptance_integration.py tests/test_ocl_e2e_acceptance_integration.py tests/test_observation_log_hygiene.py scripts/test_lifecycle_document_contract.py scripts/test_verifiable_handoff_text.py scripts/test_lifecycle_signals.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/test-driven-development/writing-good-tests.md skills/test-driven-development/SKILL.md skills/security-audit/SKILL.md skills/flutter-ui-audit/SKILL.md skills/verification-before-completion/SKILL.md skills/dispatching-parallel-agents/SKILL.md skills/systematic-debugging/SKILL.md` | exit 0 | — |
| V8 | TIER-B | `ruff check tests/test_cer_work_texts_integration.py && ruff format --check tests/test_cer_work_texts_integration.py && mypy --ignore-missing-imports --follow-imports=silent tests/test_cer_work_texts_integration.py` | exit 0 | — |
| V9 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/cer-task-08.xml tests/test_cer_work_texts_integration.py` | exit 0; results build/test-results/cer-task-08.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (R27)**, `skills/test-driven-development/writing-good-tests.md`, Principle 2, a new paragraph directly behind `Mirror real data completely`:

  ```text
  **Seed what the writer leaves behind.** When a test puts a row into a queue or a store itself, name the code that writes such a row in the product and the first state that it gives the row. At least one test for each acceptance criterion lets the real writer make the row.
  ```

- **New contract (R15 and R16)**, `skills/test-driven-development/writing-good-tests.md`, Principle 2, two new paragraphs before `### Gate Function`:

  ```text
  **Show that the witness can see.** A check that something is absent from a log, a list or a screen needs a positive control: start the logging with the app's own start-up code, and assert that an ordinary line of the same journey is present from each path that writes. A negative assertion on an empty log proves nothing.

  **Follow the advice.** When a refusal or an error message tells the user what to do next, a test performs exactly those steps in every state that can raise the message, and asserts that the system works afterwards.
  ```

- **New contract (R15)**, `skills/security-audit/SKILL.md`, `SEC-04` gets these sentences at its end:

  ```text
  List every call that passes a whole object to a log, in the app's own base classes as well as in library integrations: the generated text of a data class prints all its fields. Check at each output the switch that is believed to turn logging off.
  ```

- **New contract (R17)**, `skills/test-driven-development/writing-good-tests.md`, `The Mutation Check`, the last paragraph gets these sentences at its end:

  ```text
  Give a loop whose end depends on the code under test an upper limit, and assert that the end was reached. Run mutants under a time limit, so that one that never finishes fails instead of hanging.
  ```

- **New contract (R13)**, `skills/test-driven-development/SKILL.md`, the entry `Other tests still pass` becomes:

  ```text
  - Other tests still pass, including every test file that reads the changed source
  ```

- **New contract (R13)**, `skills/flutter-ui-audit/SKILL.md`, the middle column of the row `UI-FLUTTER-04` gets this sentence at its end:

  ```text
  Flags an explicit `wght` variation in a style that callers change with `copyWith(fontWeight: ...)`, because the variation wins.
  ```

- **New contract (R19)**, `skills/test-driven-development/SKILL.md`, the paragraph of `Tier 1` gets this sentence at its end:

  ```text
  The safe runner stops a pytest run after 300 s (600 s with `--cov`); split a longer run by file or set `--wall-timeout-secs`.
  ```

- **New contract (R18 to R21)**, `skills/verification-before-completion/SKILL.md`, five rows of the table `Common Failures`: four are replaced, the last one is new and stands behind `Diagnostic metrics / counts`:

  ```text
  | Tests pass | The run's own summary line (`N passed`) with 0 failures, on an immutable or clean tree; inspect full log file (not `\| tail`); assertion-level baseline parity | Previous run, "should pass", matching total count only, or exit 0 of a pipeline, which is the status of its last command |
  | Bug fixed | Test original symptom (and real model/canary output for ML/LLM): passes; when the fix aims at some of many cases, three counts: cases with the problem, cases changed, cases changed without the problem | Code changed, assumed fixed, synthetic toy score, the target count alone |
  | Requirements met | Line-by-line checklist; for each approved rule its exact wording and the name of the test that fails when it is broken | Tests passing, or a test of a narrower or wider rule |
  | Diagnostic metrics / counts | Recomputed totals and verified file/data provenance from the current run; label active runs `unconfirmed (in-flight)`; the same holds for every number in an approval question, with the names behind it | Stale artifacts, unverified arithmetic, in-flight totals |
  | Effect on users (outage, loss, delay) | The path that reaches the code: screen or trigger, callers, switches, and the client guidance of the contract entry; otherwise write "found in the code, reach not checked" | The defective line alone |
  ```

- **New contract (R22)**, `skills/dispatching-parallel-agents/SKILL.md`, `Agent Prompt Structure`, two new items of the list:

  ```text
  4. **Checked against the tool** - Confirm every command with a side effect with `--help` or its source, and take every count from a command.
  5. **Aware of work in flight** - A brief for an audit or a survey of the current state asks for the worktrees and branches that are not merged into the main branch, and for design documents and recorded decisions on the topic.
  ```

- **New contract (R25)**, `skills/systematic-debugging/SKILL.md`, `Phase 1`, a new item 6 behind `Trace Data Flow`, in the form of the other items:

  ```text
  6. **A Device or Account That a Person Also Uses**

     - Take no screenshot while a sign-in, payment or other secret form can be on the screen. Ask the person what it says, or read the interface text without the input fields. If a secret was captured, delete the image, do not repeat the value, and tell the person.
     - Before a tool runs there, read what it removes at its end and by which name. `flutter drive` uninstalls the package that it resolved before the build; `--keep-app-running` prevents that. Compare the list of installed packages before and after the run.
  ```

- **New contract (R26)**, `skills/systematic-debugging/SKILL.md`, `Phase 4`, item 3, a new line before the last one:

  ```text
     - Does the fix rest on a claim about the platform (a clock, an order of callbacks, a limit)? Name it, and measure it on the target with the probe that found the cause, often enough to see a fault that shows in one case of three. Use the measured numbers in the test.
  ```

- **New contract (form)**: the blocks above show the words, with the indentation that a nested entry needs. `writing-good-tests.md` wraps its lines, so the new paragraphs are wrapped in the same way.
- **New contract (the test)**: as in Task 07, a table in the test file gives for each rule the file, the heading of its section and a sentence of the text above. For the table `Common Failures` it compares whole rows, and it checks that each claim stands there once.
- **Source (`flutter drive`)**: `drive_service.dart:283-286` of Flutter 3.47.0 stops and uninstalls the package; `--keep-app-running` skips that.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_cer_hp_12_...`) and in its docstring (`[CER-HP-12] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it. Each `assert` that proves the scenario has a message, so that a failure prints `AssertionError`. The module under test is imported inside the test function or a fixture, never at the top of the test file. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. Mail addresses in tests use the reserved domains only.

## Definition of Done

- [x] The rules stand word for word at the places above (V2) — V2 exit 0, 1 passed; `test_cer_hp_12` holds the words of 11 places (R13 twice, R15 twice, R16, R17, R19, R22, R25, R26, R27) under their headings, and each nested line with its indentation
- [x] The table `Common Failures` has the new row, and no claim twice (V2) — V2 exit 0, 1 passed; the test compares the five rows whole, finds each claim once, and finds `Effect on users (outage, loss, delay)` directly behind `Diagnostic metrics / counts`
- [x] No other sentence of the seven files changed (V3, V4, V5, V6) — V3 exit 0, 154 passed; V4 exit 0, 46 passed; V5 exit 0, 133 passed; V6 exit 0, 143 passed, 4 subtests passed; `git diff --stat` on `skills/`: 7 files, 36 insertions, 9 deletions
- [x] The changed documents pass the document check (V7) — V7 exit 0, 7 documents checked, 0 findings
- [x] Each new test of a RED row failed on the code before the change, for the reason that the task describes (V1) — V1 exit 1, `AssertionError: a rule is missing from its section`, with every one of the 11 places reported as not standing there (recorded RED run, then the output read by hand)
- [x] The static checks pass on the files of this task (V8) — V8 exit 0: ruff check, ruff format --check and mypy on 1 file
- [x] The assigned scenario passes with a fresh JUnit report at `build/test-results/cer-task-08.xml` (V9) — V9 exit 0, 1 passed, 0 failed in `build/test-results/cer-task-08.xml` (fresh)

## Dependencies & Blockers

- Blocked by: [Task 06](../../epic/claim_evidence_rules/task_06_briefs.md)

## References & Rollback

- Reference HLD: [claim_evidence_rules.md](../../epic/claim_evidence_rules/claim_evidence_rules.md)
- Reference BDD: [bdd_scenarios.md](../../epic/claim_evidence_rules/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch. No code reads these texts.

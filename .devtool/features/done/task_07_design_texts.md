---
id: "task_07_design_texts"
status: "done"
priority: "high"
assignee: null
epic: "claim_evidence_rules"
dueDate: null
created: "2026-12-27T00:00:00Z"
modified: "2026-12-27T17:51:03Z"
completedAt: "2026-12-27T17:51:03Z"
labels: ["feature", "docs"]
order: "a07"
review_tier: "full"
---

# Task 07: Rules for Premises, Causes and Plans

Epic: [claim_evidence_rules](../../epic/claim_evidence_rules/claim_evidence_rules.md)

## Requirement Analysis

The rules R1 to R14 of the spec go into six texts that an agent reads while it writes a spec or a plan (Units 1 and 2). Each one extends the sentence that already covers this moment. The two lines of R13 for tests and for Flutter belong to Task 08.

## Files

Allowed files:
- `skills/dev-brainstorming/references/grounding-and-self-review.md`
- `skills/dev-brainstorming/SKILL.md`
- `skills/writing-plans/SKILL.md`
- `skills/writing-plans/plan-document-reviewer-prompt.md`
- `skills/dev-designer/references/task-template-examples.md`
- `skills/dev-designer/references/design-grounding-checklists.md`
- `tests/test_cer_design_texts_integration.py` (new)

Read-only context:
- `.devtool/epic/claim_evidence_rules/claim_evidence_rules.md`
- `.devtool/epic/claim_evidence_rules/bdd_scenarios.md`
- `.devtool/epic/claim_evidence_rules/2026-12-27-claim-evidence-rules-design.md`
- `tests/test_gmt_texts_integration.py`
- `skills/writing-skills/SKILL.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`. The test proves that the text ships, and nothing more; Task 09 measures whether an agent follows it.
- The wording below was approved at Gate 1 or follows from it. A better idea is a reason to stop and report, because the measurement compares exactly this wording.
- The runs with the old texts are finished (Task 02), so these files may change now. The worker does not read the stored replies.
- No size cap covers these files, but every session loads some of them. So nothing is added beyond the sentences below.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run` and no `<profile>-cli` alias.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `acf7203a`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-brainstorming/references/grounding-and-self-review.md`: section 2 items 2 to 6 (`L29-L35`) and a new item 9 after `L39`, section 3 item 1 (`L43`), section 4 (`L48-L53`)
  - `skills/dev-brainstorming/SKILL.md`: the contract check (`L143`), `Ambiguity check` (`L232`), `Hardened grounding & safety checks` (`L235`)
  - `skills/writing-plans/SKILL.md`: section `File Structure` (`L78-L81`), the `Test:` line (`L143`), item 5 (`L189`)
  - `skills/writing-plans/plan-document-reviewer-prompt.md`: the table of checks (`L21-L28`)
  - `skills/dev-designer/references/task-template-examples.md`: item 9 (`L202`)
  - `skills/dev-designer/references/design-grounding-checklists.md`: section 1, a new item 10 after `L31`
- **Downstream Callers**: agents read these files. Suites that read them: the files of the rows V3 to V6. None of them pins a sentence that this task replaces; the design searched for each one.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: CER-HP-11

```gherkin
Scenario: [CER-HP-11] [Tier C - Integration] the texts for specs and plans hold the new rules
Given the English skill texts of the kit
When a test looks for the sentences of the rules R1 to R14
Then each sentence stands in the section that the design names, "grounding-and-self-review.md" has the item "Provider Settings & Manual Checks" and the checks "Markers on Mutable Records" and "Commands in the Document", and no text speaks of "four" checks any more
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_design_texts_integration.py::test_cer_hp_11_the_texts_for_specs_and_plans_hold_the_new_rules` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_design_texts_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_rpe_lifecycle_and_docs.py tests/test_gpr_docs_contract_integration.py tests/test_rvi_texts_integration.py tests/test_gmt_texts_integration.py tests/test_pcb_docs_contract_integration.py tests/test_fpg_governance_text.py tests/test_fpg_english_only_text.py tests/test_ghc_docs_and_rules.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py tests/test_lte_skill_mass.py tests/test_tto_docs_and_slimming.py tests/test_token_throttling_acceptance.py tests/test_lfwh_e2e_acceptance.py tests/test_plq_end_to_end_acceptance.py tests/test_slqr_end_to_end_acceptance.py tests/test_ohk2_skill_docs.py tests/test_ohk_docs_and_acceptance.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_design_gates_and_rust_grammar_integration.py tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py tests/test_tpdr_replay_engine_integration.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_workflow_anti_rationalization.py tests/test_v142_task_contract_and_dispatch.py tests/test_v142_review_contracts_and_title.py tests/test_g4t_end_to_end_acceptance.py tests/test_erif_e2e_acceptance_integration.py tests/test_dwpc_clean_tree_and_headless_env.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_runtime_sync_and_dashboard_hardening.py tests/test_phase1a_review_and_streaming.py tests/test_phase2b_cli_and_stage4.py tests/test_fam_skill_contracts.py tests/test_urc_end_to_end_acceptance.py tests/test_kfhm_e2e_acceptance_integration.py tests/test_ocl_e2e_acceptance_integration.py tests/test_observation_log_hygiene.py scripts/test_lifecycle_document_contract.py scripts/test_verifiable_handoff_text.py scripts/test_lifecycle_signals.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-brainstorming/references/grounding-and-self-review.md skills/dev-brainstorming/SKILL.md skills/writing-plans/SKILL.md skills/writing-plans/plan-document-reviewer-prompt.md skills/dev-designer/references/task-template-examples.md skills/dev-designer/references/design-grounding-checklists.md` | exit 0 | — |
| V8 | TIER-B | `ruff check tests/test_cer_design_texts_integration.py && ruff format --check tests/test_cer_design_texts_integration.py && mypy --ignore-missing-imports --follow-imports=silent tests/test_cer_design_texts_integration.py` | exit 0 | — |
| V9 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/cer-task-07.xml tests/test_cer_design_texts_integration.py` | exit 0; results build/test-results/cer-task-07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (R1)**, `skills/dev-brainstorming/references/grounding-and-self-review.md` section 2, item 3 is replaced:

  ```text
  3. **Composition-Root & Queued-Task Grounding**: Before you present options, open the DI / composition-root registration that constructs the object in the running application, for every premise about how it is built or run, and cite the line. A `MUST` in a rule file is a requirement, not evidence of what the code does. In a checkout that other sessions share, read code at the committed revision (`git show HEAD:<path>` or a clean worktree), and ask the same of every subagent. For a defect or an earlier erratum, also grep queued `.devtool/features/*.md` and `.devtool/epic/*/task_*.md` (English SSOT only — never Vietnamese mirrors per `CRITICAL_RULES.md` §11) for that class/symbol name.
  ```

- **New contract (R2 and R3)**, `skills/dev-brainstorming/references/grounding-and-self-review.md` section 2, item 2 keeps its sentence and gets these behind it, as three nested entries:

  ```text
     - **Cause**: Give the cause one of three labels: `reproduced by replay`, `not reproduced` or `not replayable`. "Likely" is not one of them. List every deterministic stage after the suspected one that can change the same field, and replay those stages on the stored input. Do not place a fix before the cause has a label.
     - **Claims about a test**: "Test X cannot fail when Y breaks" is also a claim about a run: break Y and run X, or mark it `[unrun]`.
     - **Extent**: Count the places from the sink, not only from the pattern: every function that reaches the transport, including helpers that take the varying part as an argument, and the screen that calls each one. When the goal is one shared implementation, list every place that exists before you present options, including the correct copies, the senders and the scripts that configure them. Search by symbol, configuration key, wire name and default value.
  ```

- **New contract (R4)**, `skills/dev-brainstorming/references/grounding-and-self-review.md` section 3, item 1 gets these sentences at its end:

  ```text
  When a design reads a field of a stored document in a new place, find the accessor that other code already uses for that fact, and copy its order of names and its default. Count every name of the field in the stored data, not only the one that the design uses.
  ```

- **New contract (R5)**, `skills/dev-brainstorming/references/grounding-and-self-review.md` section 2, item 4 gets these sentences at its end:

  ```text
  A path that production has never called is unverified until one run with the real dependencies; a dry run with stand-ins does not count. A risk of the form "not used in production today" names the step that retires it.
  ```

- **New contract (R5)**, `skills/writing-plans/plan-document-reviewer-prompt.md`, a new last row of the table, with the indentation of the other rows:

  ```text
  | First use | A step runs each path that production has never called with its real dependencies; the plan names what its tests replace with stand-ins |
  ```

- **New contract (R6)**, `skills/dev-brainstorming/references/grounding-and-self-review.md` section 2, item 5 gets this sentence at its end:

  ```text
  For a batch or queue mode of a provider, read the price page for the exact model id, list every billing mode, and compare each with that chain and with any price table in the repository.
  ```

- **New contract (R7)**, `skills/dev-brainstorming/references/grounding-and-self-review.md` section 2, a new item 9:

  ```text
  9. **Provider Settings & Manual Checks**: A decision or a manual check that depends on a provider setting quotes the provider's documentation. A setting that you cannot find there is an open risk, not a checkbox. For a check in an app, name the feature flags of that build. For each case that a person will try, cite the server code that gives the expected answer for that role, and show with one read-only call that the route is mounted. A case without both is marked `not reachable yet`.
  ```

- **New contract (R7)**, `skills/dev-designer/references/task-template-examples.md`, item 9: the word `preconditions` in the brackets becomes:

  ```text
  preconditions with the [source of each one](../../dev-brainstorming/references/grounding-and-self-review.md#2-empirical-parser--runtime-grounding-probes)
  ```

- **New contract (R8)**, `skills/dev-brainstorming/references/grounding-and-self-review.md` section 2, item 6, first nested entry: `record both (a)` becomes `record (a)`, ` and (b)` becomes `, (b)`, and at the end, before the full stop:

  ```text
  , and (c) for each dialog, toast or other shared part that the feature relies on, the line where the target page mounts the component that renders it
  ```

- **New contract (R9)**, `skills/dev-brainstorming/SKILL.md`, `Ambiguity check` is replaced:

  ```text
  4. **Ambiguity check:** Could any requirement be interpreted two different ways? If the choice changes what the user gets, pays for or has counted, ask. Otherwise pick one and make it explicit. Mark every default and every `## Non-Goals` line that you chose yourself, so that Gate 1 shows them.
  ```

- **New contract (R10)**, `skills/dev-brainstorming/SKILL.md`, a new nested entry of the contract check, behind the one that starts with `Always verify Layer 1`:

  ```text
    - When `.agents/contract_map.json` exists, compare the files that the design will change with its `paths` globs as soon as you know them. Each hit is a contract warning, even when `check` reports no drift.
  ```

- **New contract (R10)**, `skills/writing-plans/SKILL.md`, a new last entry of the list in the section `File Structure`:

  ```text
  - When `.agents/contract_map.json` exists, mark each planned file that one of its `paths` globs matches.
  ```

- **New contract (R11 and R12)**, `skills/dev-brainstorming/references/grounding-and-self-review.md` section 4, two new items:

  ```text
  5. **Markers on Mutable Records**: For each rule of the form "a marker, key or flag travels with record X through stage Y", list every statement in Y that creates, splits, merges, removes or replaces X (`file:line`), and say what happens to the marker at each one.
  6. **Commands in the Document**: Run every shell block that a person will run, copied from the file, in the shell of that person and in bash, and compare the output with what the document says. In zsh, write `${var}` before a colon, because `"$b:src"` is a substitution, and loop with `while read`, because an unquoted list is not split. When a check passes by printing nothing, run it once on an input where it must print.
  ```

- **New contract (R11 and R12)**, `skills/dev-brainstorming/references/grounding-and-self-review.md` section 4: `Run these four checks` becomes `Run these checks`. `skills/dev-brainstorming/SKILL.md`, `Hardened grounding & safety checks`: `Run the four mandatory checks` becomes `Run the mandatory checks`, and the list in the brackets ends with:

  ```text
  `file:line` function-body verification for every `"already"`/`"existing"` code claim, markers on mutable records, and the commands in the document
  ```

- **New contract (R12)**, `skills/dev-designer/references/design-grounding-checklists.md` section 1, a new item 10:

  ```text
  10. **Commands in HLD and Task Files**: Run each command that a person or a worker will copy from these files, as [Commands in the Document](../../dev-brainstorming/references/grounding-and-self-review.md#4-hardened-spec-self-review-checklist) says.
  ```

- **New contract (R13)**, `skills/dev-brainstorming/references/grounding-and-self-review.md` section 4, item 2 gets these sentences at its end:

  ```text
  Search by effect as well as by name. `grep -rl <file name> <test roots>` finds the tests that read a changed file. For a changed size, spacing, colour or default, run the owning suite once with the new value in a scratch copy, and list every failing assertion with its new expected value. For a changed shared default, also list the call sites that override only a part of it.
  ```

- **New contract (R13)**, `skills/writing-plans/SKILL.md`, the `Test:` line of the task template is replaced:

  ```text
  - Test: `tests/exact/path/to/test.py`, plus every test file that reads a changed file (`grep -rl <file name> <test roots>`)
  ```

- **New contract (R14 and R19)**, `skills/writing-plans/SKILL.md`, item 5 of the UI step gets these sentences at its end:

  ```text
  A step that runs the whole regression suite names the limits it needs (`--wall-timeout-secs`, `--max-pgid-rss-mb`), measured once. A task that hardens a test names three outcomes: the changed test fails when Y is broken (the gap is closed); it cannot be made to fail (stop and report); the old test already fails (close the gap as not reproducible).
  ```

- **New contract (form)**: the blocks above show the words, with the indentation that a nested entry needs. A file that wraps its lines gets the new words wrapped in the same way.
- **New contract (the test)**: a table in the test file gives for each rule the file, the heading of its section and a sentence of the text above. The test reads the section from its heading to the next heading of the same or a higher level, and compares after runs of white space became one space. It also checks that `four mandatory checks` and `these four checks` stand in none of the six files. Files with the ending `.vi.md` are never opened.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_cer_hp_11_...`) and in its docstring (`[CER-HP-11] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it. Each `assert` that proves the scenario has a message, so that a failure prints `AssertionError`. The module under test is imported inside the test function or a fixture, never at the top of the test file. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. Mail addresses in tests use the reserved domains only.

## Definition of Done

- [x] The rules R1 to R14 stand word for word at the places above (V2) — exit 0, 1 passed; 23 rule sentences found in their sections
- [x] No text speaks of a number of checks in section 4 any more (V2) — exit 0, 1 passed; `four mandatory checks` and `these four checks` stand in none of the six files
- [x] No other sentence of the six files changed (V3, V4, V5, V6) — exit 0; 154, 46, 133 and 143 passed
- [x] The changed documents pass the document check, and their links lead somewhere (V7) — exit 0, 6 documents, 0 findings
- [x] Each new test of a RED row failed on the code before the change, for the reason that the task describes (V1) — exit 1, AssertionError: 23 rule sentences missing from existing sections
- [x] The static checks pass on the files of this task (V8) — exit 0, ruff, ruff format and mypy clean
- [x] The assigned scenario passes with a fresh JUnit report at `build/test-results/cer-task-07.xml` (V9) — exit 0, 1 passed, report written

## Dependencies & Blockers

- Blocked by: [Task 06](../../epic/claim_evidence_rules/task_06_briefs.md)

## References & Rollback

- Reference HLD: [claim_evidence_rules.md](../../epic/claim_evidence_rules/claim_evidence_rules.md)
- Reference BDD: [bdd_scenarios.md](../../epic/claim_evidence_rules/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch. No code reads these texts.

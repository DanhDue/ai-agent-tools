---
id: "task_06_briefs"
status: "done"
priority: "high"
assignee: null
epic: "claim_evidence_rules"
dueDate: null
created: "2026-12-27T00:00:00Z"
modified: "2026-12-27T17:01:36Z"
completedAt: "2026-12-27T17:01:36Z"
labels: ["feature", "bugfix", "contract"]
order: "a06"
review_tier: "full"
---

# Task 06: The Brief Names the File That the Gate Reads

Epic: [claim_evidence_rules](../../epic/claim_evidence_rules/claim_evidence_rules.md)

## Requirement Analysis

Four things are missing in the briefs that the kit prints for its workers (Unit 10, R23 and R24 of the spec).

1. **The task file** (2541, 2542, 2531): the brief for a programmer names no task file and no check command. The gate reads the file in the epic folder, while the text of the skill and the prompt of the runner name the copy under `.devtool/features/`.
2. **The tag of a finding** (R23, 2124): a finding with the tag `[NEW_REGRESSION]` stops the review loop, but nobody has to say whether the tag is true. The reviewer and the author of the fix plan now say what the same input did before the fix.
3. **The size of a fix** (R24, 2595): a fix that also closes a case that nobody reported brought its own error into the last review round.
4. **No shared memory** (2546): a worker does not write memory files.

No circuit breaker, verdict or severity changes: a tagged finding still stops the loop.

## Files

Allowed files:
- `scripts/resume_context.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/SKILL.md`
- `skills/cross-model-review/references/review-triage.md`
- `tests/test_cer_briefs_integration.py` (new)

Read-only context:
- `.devtool/epic/claim_evidence_rules/claim_evidence_rules.md`
- `.devtool/epic/claim_evidence_rules/bdd_scenarios.md`
- `.devtool/epic/claim_evidence_rules/2026-12-27-claim-evidence-rules-design.md`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`
- `tests/test_fam_runner_arbiter.py`
- `tests/test_erif_e2e_acceptance_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The four parts change the same scripts, so they are one task.
- The duty about the tag stands in five places (`[SE-05]`). Four of them read one text in `scripts/resume_context.py`; the fifth is a document.
- `skills/dev-implementation/SKILL.md` has 4,460 words and a tested cap of 4,470. Words are replaced, none is added.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run` and no `<profile>-cli` alias.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `acf7203a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/resume_context.py`: `_BRIEF_ROLE_CONTRACTS` with `fix-planner` (`L3769-L3779`) and `review-fixer` (`L3780-L3788`), `emit_handoff_prompt` (`L4042-L4371`) with the second text for the fix planner (`L4267-L4285`), the block for `task-implementer` (`L4310-L4311`) and `WORKER HYGIENE RULES` (`L4316-L4326`); new `FIX_PLANNER_SECTIONS`, new `_task_checks_block`
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: `_build_task_prompt` (`L3085-L3148`), the two lines `Mandatory Plan Sections` (`L6361`, `L6376`)
  - `skills/dev-implementation/resources/scripts/run_external_review.py`: rule 3 of the delta prompt (`L7406-L7409`)
  - `skills/dev-implementation/SKILL.md`: `L55`, `L158-L162`
  - `skills/cross-model-review/references/review-triage.md`: `L30`, `L35-L40`
- **Downstream Callers**: the dispatcher, the lifecycle runner and the Orchestrator print these briefs. Suites: `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_fpg_runner_personas.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_fpg_governance_text.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `scripts/test_resume_context.py`, `tests/test_gate_step_events.py`, `tests/test_rvi_texts_integration.py`, `tests/test_tto_bilingual_and_surgical.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_lfwh_runner_worktree_and_release_integration.py`, and the other files of the rows V3 to V8.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: CER-HP-08, CER-HP-09, CER-HP-10, CER-EC-06, CER-AR-01, CER-AR-02, CER-FR-04

```gherkin
Scenario: [CER-HP-08] [Tier C - Integration] the brief for a programmer names the file that the gate reads
Given the demo epic in the kit repository layout
When "resume_context.py --emit-prompt brief --brief-role task-implementer --epic demo --task task_01_first" runs
Then the brief holds "TASK FILE AND CHECKS:" with ".devtool/epic/demo/task_01_first.md", and the three commands "run_task_checks.py red", "run_task_checks.py verify" and "run_task_checks.py status" each with this file

Scenario: [CER-HP-09] [Tier C - Integration] a fix plan has to say whether the tag of a finding holds
Given an epic in the third stage, once with the normal and once with the automatic decision mode
When the brief for the "fix-planner" is printed for a model that may run commands and for one that may not, and the lifecycle runner builds its two prompts for a fix plan
Then all four texts name "## Same-Family Enumeration", "## Before/After Trace" and "## Convergence Options" and ask for a finding tagged "[INCOMPLETE_FIX]" or "[NEW_REGRESSION]" also for "the behaviour at the previous round's SHA, and a verdict on whether the tag holds"

Scenario: [CER-HP-10] [Tier C - Integration] a fixer is told to stay with the finding, and no worker writes shared memory
Given the demo epic
When the briefs for "review-fixer", "task-implementer" and "task-reviewer" are printed
Then the first holds "Change only what a finding names.", the first two hold "NO SHARED MEMORY:" with "MEMORY.md", and the third holds neither

Scenario: [CER-EC-06] [Tier C - Integration] the brief fits a satellite repository, a task without a red test, a short task id and a brief without a task
Given the demo epic in a repository without the kit, a task file with "RED: n/a" and a "MEASURE" row, a second epic in the folder "other_demo" whose tasks have the label "other-demo", and a call without a task id
When the briefs for "task-implementer" are printed, for the second epic with "--epic other-demo --task task_01"
Then the commands in the satellite start with "python3 $D3NEXUS_KIT/skills/dev-implementation/resources/scripts/run_task_checks.py", the brief of the measuring task has a "measure" command and no "red" command, the brief of the second epic names ".devtool/epic/other_demo/task_01_first.md" and never "does not exist", and the brief without a task id has "<task_id>" in the path and all three commands

Scenario: [CER-AR-01] [Tier C - Integration] two sources for one sentence do not exist
Given "scripts/resume_context.py" and "lifecycle_runner.py"
When a test reads their source texts
Then the words "a verdict on whether the tag holds" stand once in the first and never in the second, and "review-triage.md" names the same duty in its list entry about the fix plan

Scenario: [CER-AR-02] [Tier C - Integration] the runner's prompt names one task file
Given the demo epic with the file under ".devtool/epic/" and its copy under ".devtool/features/", and a second epic whose task exists only as a copy
When the lifecycle runner builds the prompt for the first task of each
Then the first prompt holds ".devtool/epic/demo/task_01_first.md" and ".devtool/features/task_01_first.md" nowhere, and the second holds the path of the copy

Scenario: [CER-FR-04] [Tier C - Integration] a brief for a task that does not exist says so
Given the demo epic
When the brief for "task-implementer" is printed with the task id "task_77_missing"
Then it exits 0 and holds ".devtool/epic/demo/task_77_missing.md does not exist"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_briefs_integration.py::test_cer_hp_08_the_brief_for_a_programmer_names_the_file_that_the_gate_reads` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_briefs_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_runner_arbiter.py tests/test_fam_lifecycle_hooks.py` | exit 0; contains "passed" | — |
| V12 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_runner_personas.py tests/test_fpg_checkpoint_and_briefs.py tests/test_fpg_governance_text.py tests/test_fpg_acceptance.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_gmt_red_kind_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_erif_runner_isolation_and_preflight_integration.py tests/test_erif_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_resume_context.py scripts/test_verifiable_handoff_text.py tests/test_rsdh_orchestration.py tests/test_assistant_orchestrator_handoff.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_dtf_end_to_end_integration.py tests/test_dtf_receipt_reuse_integration.py tests/test_dtf_saved_work_integration.py tests/test_vint_reports_and_briefs_integration.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gate_step_events.py tests/test_tto_external_review.py tests/test_phase2a_validator_parity.py tests/test_phase2b_cli_and_stage4.py tests/test_lte_headless_flags.py tests/test_ocl_e2e_acceptance_integration.py tests/test_ohk_cmr_and_contracts.py tests/test_rvi_dispatch_integration.py tests/test_rvi_texts_integration.py tests/test_tto_bilingual_and_surgical.py` | exit 0; contains "passed" | — |
| V8 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_tto_docs_and_slimming.py tests/test_lte_skill_mass.py tests/test_lte_docs_and_rules.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_lfwh_runner_worktree_and_release_integration.py tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py tests/test_gmt_texts_integration.py` | exit 0; contains "passed" | — |
| V9 | REGRESSION | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-implementation/SKILL.md skills/cross-model-review/references/review-triage.md` | exit 0 | — |
| V10 | TIER-B | `ruff check scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_cer_briefs_integration.py && ruff format --check scripts/resume_context.py tests/test_cer_briefs_integration.py && mypy --ignore-missing-imports --follow-imports=silent scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_cer_briefs_integration.py` | exit 0 | — |
| V11 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/cer-task-06.xml tests/test_cer_briefs_integration.py` | exit 0; results build/test-results/cer-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`_task_checks_block(project_root, epic_dir, task_id, skills_prefix) -> str`)**: the block of the spec, printed only for `task-implementer`, directly after the text about saved work:

  ```text
  TASK FILE AND CHECKS:
  - Task file: .devtool/epic/<epic_dir>/<task_id>.md. `finalize-slot` reads this file, so tick the Definition of Done here. The copy under .devtool/features/ follows it.
  - Before you implement: python3 <scripts>/run_task_checks.py red <task file>
  - After the last change: python3 <scripts>/run_task_checks.py verify <task file>
  - Before you return: python3 <scripts>/run_task_checks.py status <task file> (must print "done gate: PASS")
  ```

- **New contract (`<scripts>`)**: `<skills_prefix>/dev-implementation/resources/scripts`, with the `skills_prefix` that `emit_handoff_prompt` uses already: `skills` in the kit, `$D3NEXUS_KIT/skills` in a satellite.
- **New contract (cases of the block, `[SE-03]`)**: the folder is `epic_dir` when it is given, else the one that `_find_epic_dir` (`L2332-L2345`) finds for the slug, because `dispatch` passes only the slug and nine epics here have hyphens in the slug and underscores in the folder. The file is `<task_id>.md`, else the only `<task_id>_*.md` without `.vi.md`, as `_resolve_slot_task_mirror` of `manage_worker_pool.py` does; the block prints its full name. Without a task id the path keeps `<task_id>` and all three commands are printed. When the task id is given and the file does not exist, the first entry is `- Task file: .devtool/epic/<epic_dir>/<task_id>.md does not exist. Ask the Orchestrator before you start.` and no command follows. When the file has a line that starts with `RED: n/a`, the `red` command is left out. When its Verification table has a `MEASURE` row, `- To measure: python3 <scripts>/run_task_checks.py measure <task file>` stands before the `verify` line.
- **New contract (`_build_task_prompt`, `[SE-04]`)**: `task_rel` is `.devtool/epic/<epic folder>/<task>.md` when this file exists under the folder of the run or, else, under the root; otherwise it is found as today. `_find_task_file` does not change, because two other callers use it. The commands `run_task_checks.py red` and `run_task_checks.py verify` stay in the prompt.
- **New contract (`FIX_PLANNER_SECTIONS`)**: the sentence that both briefs hold today, from `Every `plan_markdown` MUST include` to `(ranked options with trade-offs and selected path).`, with this addition in the brackets of `## Before/After Trace`: `; for a finding tagged `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` also the behaviour at the previous round's SHA, and a verdict on whether the tag holds`. The two briefs use the constant, and the two prompts of the runner read it through `_resume_context()` behind `- Mandatory Plan Sections: `.
- **New contract (delta prompt)**: part (b) of rule 3 is `(b) `[NEW_REGRESSION]` the modified lines in `prev_sha..sha` directly introduce a new Critical/Important bug; say what the same input did at `prev_sha`.` The headline of the rule stays, because a test pins it.
- **New contract (`review-triage.md`)**: the entry `FIX_LOOP` ends with: `The tag is a claim. The stop stays, and the note for Role 1.0 says whether the tag holds at the previous round's SHA.` The entry `Mandatory 3-Section `fix-planner` Contract` gets the addition of `FIX_PLANNER_SECTIONS` in its brackets. The section `Remediation Loop Protocol` gets one new entry: `**Stay with the Finding**: Change only what a finding names. A related case goes into the decision text or a new observation, unless the finding cannot be closed without it. When a fix adds a list of names to match, one test uses each name where it means something else.`
- **New contract (`review-fixer`)**: its text ends with the three sentences of the entry `Stay with the Finding`. The words `in `fast-track` or `apply-plan` (from Orchestrator-written `fix_plan_round<N>.md`) mode` stay exactly as they are, because the runner replaces them.
- **New contract (`WORKER HYGIENE RULES`)**: a third entry: `- NO SHARED MEMORY: Do not write memory files or edit `MEMORY.md`. Put a finding that should outlive this task into the text above your JSON block; the Orchestrator decides after the review.`
- **New contract (`skills/dev-implementation/SKILL.md`)**: `L55` names `.devtool/epic/<epic_dir>/<task>.md` in place of `.devtool/features/task_*.md`; in `L158-L162` the four `<task mirror>` become `<task file>`. The number of words does not grow.
- **Source (format)**: `skills/dev-implementation/resources/scripts/run_external_review.py` and `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` fail `ruff format --check` on `main` already. The format check leaves them out, and they are not reformatted.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_cer_hp_08_...`) and in its docstring (`[CER-HP-08] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it. Each `assert` that proves the scenario has a message, so that a failure prints `AssertionError`. The module under test is imported inside the test function or a fixture, never at the top of the test file. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. Mail addresses in tests use the reserved domains only.

## Definition of Done

- [x] The brief names the file in the epic folder and the three commands, also in a satellite (V2) — V2 exit 0, 7 passed; `test_cer_hp_08` and `test_cer_ec_06` (satellite case) hold the path `.devtool/epic/<epic_dir>/<task_id>.md` and the commands `red`, `verify`, `status`
- [x] A measuring task, a missing file and a brief without a task get the right lines (V2) — V2 exit 0, 7 passed; `test_cer_ec_06` (`RED: n/a` + `MEASURE` row, `<task_id>` without a task id) and `test_cer_fr_04` (`does not exist`)
- [x] The prompt of the runner names one task file only (V2) — V2 exit 0, 7 passed; `test_cer_ar_02` holds the epic path for the first task, the copy path for the second
- [x] Two briefs and two prompts ask for the verdict on the tag, from one source (V2) — V2 exit 0, 7 passed; `test_cer_hp_09` (four texts) and `test_cer_ar_01` (the words once in `resume_context.py`, never in `lifecycle_runner.py`, named in `review-triage.md`)
- [x] The fixer is told to stay with the finding, and every writing worker that shared memory is not theirs (V2) — V2 exit 0, 7 passed; `test_cer_hp_10` (`Change only what a finding names.` and `NO SHARED MEMORY:` with `MEMORY.md` in the two briefs, none of the three in the `task-reviewer` brief)
- [x] `skills/dev-implementation/SKILL.md` has at most 4,470 words (V5) — `wc -w` 4460 words; V5 exit 0, 111 passed, 3 subtests passed (it holds `test_erif_e2e_acceptance_integration.py`, which pins the cap)
- [x] The suites that read briefs, prompts and the changed documents pass without a change (V3, V4, V5, V6, V7, V8, V9, V12) — V3 exit 0, 35 passed; V12 exit 0, 39 passed; V4 exit 0, 143 passed, 4 subtests passed; V5 exit 0, 111 passed, 3 subtests passed; V6 exit 0, 163 passed; V7 exit 0, 143 passed; V8 exit 0, 56 passed; V9 exit 0, 2 documents, 0 findings
- [x] Each new test of a RED row failed on the code before the change, for the reason that the task describes (V1) — V1 exit 1, `AssertionError`: `the brief holds no 'TASK FILE AND CHECKS:' block` (recorded RED run, not rerun)
- [x] The static checks pass on the files of this task (V10) — V10 exit 0: ruff check, ruff format --check on 2 files, mypy on 4 files
- [x] The 7 assigned scenarios pass with a fresh JUnit report at `build/test-results/cer-task-06.xml` (V11) — V11 exit 0, 7 passed, 0 failed in `build/test-results/cer-task-06.xml` (fresh)

## Dependencies & Blockers

- Blocked by: [Task 03](../../epic/claim_evidence_rules/task_03_render_keeps_cards.md)
- Blocked by: [Task 04](../../epic/claim_evidence_rules/task_04_downstream_tests.md)
- Blocked by: [Task 05](../../epic/claim_evidence_rules/task_05_limit_messages.md)

## References & Rollback

- Reference HLD: [claim_evidence_rules.md](../../epic/claim_evidence_rules/claim_evidence_rules.md)
- Reference BDD: [bdd_scenarios.md](../../epic/claim_evidence_rules/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

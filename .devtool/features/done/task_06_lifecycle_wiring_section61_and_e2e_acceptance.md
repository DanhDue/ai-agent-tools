---
id: "task_06_lifecycle_wiring_section61_and_e2e_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "observation_closure_loop"
dueDate: null
created: "2026-12-23T17:40:00+07:00"
modified: "2026-12-23T12:46:28Z"
completedAt: "2026-12-23T12:46:28Z"
labels: ["feature", "lifecycle", "architecture"]
order: "a06"
review_tier: "full"
---

# Task 06: Lifecycle Wiring, Section 61 and End-to-End Acceptance

Epic: [observation_closure_loop](../../epic/observation_closure_loop/observation_closure_loop.md)

## Requirement Analysis

Wire the table and the command into the lifecycle, register the suites, and prove the flow end to end:

1. **Finish sequence**: the finishing skill and the finish prompt of `resume_context.py` run `d3nexus obs-close-epic <epic_dir> --base <base>` after a successful `land`, and print the command for the pull-request path. The Orchestrator runs it; the `stage4-integrator` brief says so (`[SE-04]`).
2. **Design skills**: `dev-brainstorming` requires the section `## Observations Addressed` in a spec; `dev-designer` requires it in an HLD and describes its format in `references/task-template-examples.md`.
3. **CI registry**: Section `"61"` of `scripts/verify.sh` registers the six `tests/test_ocl_*_integration.py` suites.
4. **Acceptance**: one end-to-end suite covers design to close, including the net of `obs-check` for a skipped close and the unchanged `--close-obs` option.
5. **Changelog**: `CHANGELOG.md` gains the entries of this epic under `## Unreleased`.

## Files

Allowed files:
- `skills/finishing-a-development-branch/SKILL.md`
- `scripts/resume_context.py`
- `skills/dev-brainstorming/SKILL.md`
- `skills/dev-designer/SKILL.md`
- `skills/dev-designer/references/task-template-examples.md`
- `scripts/verify.sh`
- `CHANGELOG.md`
- `tests/test_observation_log_hygiene.py` (amend) — `test_finishing_skill_documents_close_obs_in_pre_finish_hook` asserts `--close-obs` in the finishing skill; it changes to assert `obs-close-epic`
- `tests/test_ocl_e2e_acceptance_integration.py` (new)

Read-only context:
- `.devtool/epic/observation_closure_loop/observation_closure_loop.md`
- `.devtool/epic/observation_closure_loop/bdd_scenarios.md`
- `.devtool/epic/observation_closure_loop/2026-12-23-observation-closure-loop-design.md`
- `scripts/observation_log_tools.py`
- `bin/d3nexus`
- `tests/test_g4t_verify_flags.py`
- `scripts/test_resume_context.py`
- `.devtool/epic/observation_closure_loop/batch_2026_11_18_reconciliation.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:writing-skills` and `d3nexus:python-quality-check`.
- The close runs after `land`, never inside `--complete`: before the merge the fix is not on the base branch, and the observation log is git-ignored, so a wrong close cannot be restored by git.
- The format of the table lives in the reference file; `skills/dev-designer/SKILL.md` has `100` bytes left under its `22528`-byte cap and gains one short mention.
- `tests/test_g4t_verify_flags.py` compares the suite list of `scripts/verify.sh` with the test files on disk, so the six suites are registered together in this last task. Nineteen acceptance suites read that list for their own sections; a new section does not change what they read, and they run with the full suite at the Pre-Review Gate.
- `LCD-1`: the end-to-end test merges an epic branch whose HLD is `Done` into a base whose HLD is not, which is the assumption that `obs-close-epic` rests on; when the finish sequence of the kit marks `Done` by another route, this test is where it shows.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/finishing-a-development-branch/SKILL.md`: Pre-Finish Hook (`L123-L150`, comment at `L138`), Option 1 (`L219-L248`), Option 2 (`L250-L266`).
  - `scripts/resume_context.py`: `_BRIEF_ROLE_CONTRACTS` (`L3743-L3751`, the integrator entry), `emit_handoff_prompt` (`L4074-L4085`, the finish branch).
  - `skills/dev-brainstorming/SKILL.md`: the list of required spec sections (`L199-L200`).
  - `skills/dev-designer/SKILL.md`: Step 1, item 1, the list of HLD sections (`L23`).
  - `skills/dev-designer/references/task-template-examples.md`: section 5 "HLD Document Structure & Diagram Lint Standards" (`L185-L204`).
  - `scripts/verify.sh`: the suite list (`L893-L898` hold Section 60; Section 61 follows).
  - `tests/test_observation_log_hygiene.py`: `test_finishing_skill_documents_close_obs_in_pre_finish_hook` (`L541-L543`).
  - `CHANGELOG.md`: section `## Unreleased` (`L11-L30`).
- **Downstream Callers**: `tests/test_g4t_verify_flags.py`, `scripts/test_resume_context.py`, `tests/test_phase2b_cli_and_stage4.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_dtrp_docs_contract_integration.py`, `tests/test_pcb_docs_contract_integration.py`, `tests/test_lfwh_runner_worktree_and_release_integration.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_fpg_governance_text.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_tto_bilingual_and_surgical.py`, `tests/test_asdl_e2e_acceptance_integration.py` (pins the entries of Section 56).
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: OCL-HP-06, OCL-EC-06, OCL-ST-06, OCL-AR-06, OCL-FR-06

```gherkin
Scenario: [OCL-HP-06] [Tier C - Integration] Section 61 registers the six suites and an epic is closed end to end after its merge
Given the file "scripts/verify.sh" of the repository, and a temporary git repository in which branch "epic/demo" holds an HLD with "- **Status**: Done" and the table row "2600 | resolved |", branch "main" holds the same HLD with "- **Status**: In Progress", and a temporary log holds the open entry 2600
When the Section "61" entries of "scripts/verify.sh" are read, "epic/demo" is merged into "main" with "git merge --no-ff", and "observation_log_tools.py close-epic demo --base main" runs
Then Section "61" lists exactly the six files "tests/test_ocl_*_integration.py" that exist on disk, the close command exits 0, "archive/2600-*.md" contains "status: actioned", and a following "observation_log_tools.py obs-check" prints no line that contains "landed epic"

Scenario: [OCL-EC-06] [Tier C - Integration] the finish instructions name obs-close-epic with its base and drop the close-obs comment
Given the file "skills/finishing-a-development-branch/SKILL.md" and a temporary workspace with a recorded epic "demo"
When the skill file is read and "resume_context.py --emit-prompt finish --epic demo" and "resume_context.py --emit-prompt brief --brief-role stage4-integrator --epic demo" run
Then the skill file contains "obs-close-epic <epic_dir> --base <base>" and does not contain "Append --close-obs", and the output of each of the two commands contains "obs-close-epic"

Scenario: [OCL-ST-06] [Tier C - Integration] a skipped close is reported by obs-check until the printed command is run
Given a temporary git repository in which "epic/demo" with a Done HLD and the row "2600 | resolved |" has been merged into "main", and a temporary log in which entry 2600 is still open
When "observation_log_tools.py obs-check" runs, then the command named in its warning runs as "observation_log_tools.py close-epic demo --base main", then "obs-check" runs again
Then the first check prints one line that contains "landed epic demo lists #2600", the close command exits 0, and the second check prints no line that contains "landed epic"

Scenario: [OCL-AR-06] [Tier C - Integration] the design skills require the table and this epic's own HLD parses with the shared parser
Given the files "skills/dev-brainstorming/SKILL.md", "skills/dev-designer/SKILL.md", "skills/dev-designer/references/task-template-examples.md" and ".devtool/epic/observation_closure_loop/observation_closure_loop.md"
When the three skill files are read and "parse_observations_addressed" is called on the text of the HLD
Then each of the three skill files contains "## Observations Addressed", and the parser returns declared true, resolved equal to (2505, 2506, 2509), an empty partial tuple and no errors

Scenario: [OCL-FR-06] [Tier C - Integration] the explicit close-obs option still works and obs-close-epic refuses an epic that has not landed
Given a temporary workspace with a recorded epic "demo", a temporary log holding the open entries 2600 and 2601, and a temporary git repository in which only branch "epic/demo" holds the Done HLD with the row "2601 | resolved |" while "main" holds "- **Status**: In Progress"
When "resume_context.py --complete demo 'Milestone text' --close-obs 2600" runs and "observation_log_tools.py close-epic demo --base main" runs
Then the first command exits 0 and "archive/2600-*.md" contains 'resolution: "Milestone text"', and the second command exits 2 with "Status" on stderr and leaves entry 2601 open
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_e2e_acceptance_integration.py::test_ocl_hp_06_section_61_registers_suites_and_epic_closes_end_to_end` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_observation_log_hygiene.py tests/test_g4t_verify_flags.py scripts/test_resume_context.py tests/test_phase2b_cli_and_stage4.py tests/test_asdl_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tto_docs_and_slimming.py tests/test_dtrp_docs_contract_integration.py tests/test_pcb_docs_contract_integration.py tests/test_lfwh_runner_worktree_and_release_integration.py tests/test_fpg_checkpoint_and_briefs.py tests/test_fpg_governance_text.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_tto_bilingual_and_surgical.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_close_status_and_parked_integration.py tests/test_ocl_addressed_table_and_close_epic_integration.py tests/test_ocl_check_reports_integration.py tests/test_ocl_readiness_and_audit_integration.py tests/test_ocl_references_integration.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `bash -n scripts/verify.sh && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/finishing-a-development-branch/SKILL.md skills/dev-brainstorming/SKILL.md skills/dev-designer/SKILL.md skills/dev-designer/references/task-template-examples.md CHANGELOG.md && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/observation_closure_loop/bdd_scenarios.md --tasks .devtool/epic/observation_closure_loop/task_01_obs_close_status_and_parked_condition.md .devtool/epic/observation_closure_loop/task_02_observations_addressed_table_and_obs_close_epic.md .devtool/epic/observation_closure_loop/task_03_obs_check_landed_epics_and_staged_batches.md .devtool/epic/observation_closure_loop/task_04_readiness_audit_and_gate5_line.md .devtool/epic/observation_closure_loop/task_05_task_observer_references.md .devtool/epic/observation_closure_loop/task_06_lifecycle_wiring_section61_and_e2e_acceptance.md && ruff check scripts/resume_context.py tests/test_observation_log_hygiene.py tests/test_ocl_e2e_acceptance_integration.py && ruff format --check scripts/resume_context.py tests/test_observation_log_hygiene.py tests/test_ocl_e2e_acceptance_integration.py && mypy scripts/resume_context.py tests/test_observation_log_hygiene.py tests/test_ocl_e2e_acceptance_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/ocl-task-06.xml tests/test_ocl_e2e_acceptance_integration.py` | exit 0; results build/test-results/ocl-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/finishing-a-development-branch/SKILL.md:123-150`, `:219-266`)**:
  - The shell comment `# Append --close-obs <id,...> when the epic resolves cited task-observer entries:` (`L138`) is removed. The text `Append --close-obs` does not occur in the file afterwards.
  - Option 1, after the paragraph "Once landed": the step `d3nexus obs-close-epic <epic_dir> --base <base>` is run from the main checkout for an epic with an HLD, and its output is reported. Exit `2` is reported to Role 1.0 and does not undo the merge.
  - Option 2: the same command is printed for Role 1.0, to be run after the pull request is merged and fetched.
  - The file contains the literal text `obs-close-epic <epic_dir> --base <base>`.
- **Source (`scripts/resume_context.py:4074-4085`)**: the `finish` prompt gains one numbered rule after the dispatch rule: after the integrator returns `LANDED`, run `d3nexus obs-close-epic {target_dir} --base <base_branch>` from the primary checkout and relay its output; on `READY_FOR_PR`, print that command for Role 1.0. The argument is the variable `target_dir` (`epic_dir or epic_slug`, `L3998`), which the function already uses for every `<epic_dir>` argument, so the command is right when `--epic-dir` differs from `--epic`. Later rules are renumbered.
- **Source (`scripts/resume_context.py:3743-3751`, `[SE-04]`)**: the `stage4-integrator` contract text gains the sentence that the Orchestrator runs `d3nexus obs-close-epic` after `LANDED` and the integrator never runs it. The JSON shape of the contract is unchanged.
- **Source (`skills/dev-brainstorming/SKILL.md:199-200`)**: one more bullet in the list of required sections: every spec includes `## Observations Addressed`, whose body is `None.` or the table `Observation | Outcome | Still open` with the outcome `resolved` or `partial`.
- **Source (`skills/dev-designer/SKILL.md`, Step 1 item 1)**: the list of HLD sections names `## Observations Addressed`, copied from the spec and kept current. The file grows by at most `100` bytes and stays at or under `22528` bytes (`wc -c`); no size-cap test is changed.
- **Source (`skills/dev-designer/references/task-template-examples.md:185-204`)**: section 5 describes the section: the two body forms, the three columns, the rule that `Still open` is required for `partial` and empty for `resolved`, and the commands that read it (`check_epic_readiness.py`, `audit_epic.py`, `d3nexus obs-close-epic`).
- **Source (`scripts/verify.sh:893-898`)**: directly after the Section `"60"` entries, add six entries of the form `("61", "pytest", "<path>", 20, <flag>),` for the six `tests/test_ocl_*_integration.py` files, in task order. The fifth element is `True` for `tests/test_ocl_references_integration.py` and `tests/test_ocl_e2e_acceptance_integration.py` (suites that a documentation-only change affects) and `False` for the other four, following the tuple format at `L496`.
- **Source (`tests/test_observation_log_hygiene.py:541-543`)**: the test asserts `"obs-close-epic" in text`; its name becomes `test_finishing_skill_documents_obs_close_epic_after_land`.
- **Source (`CHANGELOG.md`, `## Unreleased`)**: entries in the form of the section: the table and `d3nexus obs-close-epic`, `obs-close --status` with the parked condition kept, the two `obs-check` report lines, the `R7` findings and the `OBSERVATIONS_ADDRESSED:` line, and the corrected task-observer references.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_ocl_hp_0N_...`) and in its docstring (`[OCL-HP-0N]`). Every test builds its git repository and its observation log under `tmp_path` and either passes `--log-dir` or sets `D3NEXUS_OBS_DIR` to a folder under `tmp_path`; no test reads `skill-observations/` of the kit checkout. Every subprocess environment removes `D3NEXUS_OBS_LOG`, which the resolver reads before `D3NEXUS_OBS_DIR` (`scripts/observation_log_tools.py:120-122`). Commands run as subprocesses of `sys.executable`. `OCL-AR-06` reads this epic's HLD from the repository and calls `parse_observations_addressed` on its text; the expected result is `resolved == (2505, 2506, 2509)`.
- **New contract (`(Gate 5)` items)**: the two `(Gate 5)` items below are done by Role 2.1 after Role 1.0 signs Gate 5. No worker runs `d3nexus obs-new`, deletes a folder under `skill-observations/`, or runs `apply_staged_updates.sh`.

## Definition of Done

- [x] The finishing skill names `obs-close-epic <epic_dir> --base <base>` for both options and no longer carries the `--close-obs` comment; both finish prompts name `obs-close-epic` (V2, V3) — V2 exit 0, 5 passed; V3 exit 0, 107 passed
- [x] `dev-brainstorming`, `dev-designer` and its reference require and describe `## Observations Addressed`, and this epic's HLD parses with the shared parser (V2, V4) — V2 exit 0, 5 passed; V4 exit 0, 148 passed
- [x] Section `"61"` of `scripts/verify.sh` lists exactly the six `tests/test_ocl_*_integration.py` files, and the suite audit passes (V2, V3) — V2 exit 0; V3 exit 0, 107 passed (g4t suite audit 15 passed)
- [x] An epic is closed end to end after its merge, a skipped close is reported until the printed command is run, and `--close-obs` still works (V2) — V2 exit 0, 5 passed
- [x] The five suites of Tasks 01 to 05 pass together with this task's changes (V5) — V5 exit 0, 88 passed
- [x] `bash -n`, the document check, the traceability plan, `ruff` and `mypy` pass (V6) — V6 exit 0
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/ocl-task-06.xml` (V7) — V7 exit 0, 5 passed, junit written
- [ ] Role 1.0 confirms the outcomes of this epic's table (`2505`, `2506`, `2509` resolved); after landing, `d3nexus obs-close-epic observation_closure_loop --base main` closes them (Gate 5)
- [ ] One observation for each of the six groups of `batch_2026_11_18_reconciliation.md` is created with `d3nexus obs-new`, then `skill-observations/skill-updates/2026-11-18/` and its entry in `PENDING.md` are deleted (Gate 5)

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/observation_closure_loop/task_02_observations_addressed_table_and_obs_close_epic.md), [Task 03](../../epic/observation_closure_loop/task_03_obs_check_landed_epics_and_staged_batches.md), [Task 04](../../epic/observation_closure_loop/task_04_readiness_audit_and_gate5_line.md), [Task 05](../../epic/observation_closure_loop/task_05_task_observer_references.md)

## References & Rollback

- Reference HLD: [observation_closure_loop.md](../../epic/observation_closure_loop/observation_closure_loop.md)
- Reference BDD: [bdd_scenarios.md](../../epic/observation_closure_loop/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; no data migration is needed.

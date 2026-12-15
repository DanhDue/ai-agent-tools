---
id: "task_09_lifecycle_prose_and_changelog"
status: "done"
priority: "high"
assignee: null
epic: "project_charter_backpressure"
dueDate: null
created: "2026-12-14T16:30:00+07:00"
modified: "2026-12-15T13:26:22Z"
completedAt: "2026-12-15T13:26:22Z"
labels: ["docs", "architecture"]
order: "a09"
review_tier: "full"
---

# Task 09: Lifecycle Prose: Where Each Role Meets the Charter, and the Changelog Entry

Epic: [project_charter_backpressure](../../epic/project_charter_backpressure/project_charter_backpressure.md)

## Requirement Analysis

The scripts of Tasks 01 to 08 do nothing until a role runs them. This task tells each role, in the reference page it already reads at that step, when to run the queue check, how to set `review_tier` for a load-bearing task, what the new reason code means and what Full Auto may not decide. It adds the changelog entry. No `SKILL.md` and no rule file is edited.

## Files

Allowed files:
- `skills/dev-designer/references/design-risk-sections.md`
- `skills/dev-designer/references/task-template-examples.md`
- `skills/dev-implementation/references/entry-point-and-resume.md`
- `skills/dev-implementation/references/gate4-semantic-integrity.md`
- `skills/full-auto-on/arbiter-and-queue-protocol.md`
- `CHANGELOG.md`
- `tests/test_pcb_docs_contract_integration.py` (new)

Read-only context:
- `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md`
- `.devtool/epic/project_charter_backpressure/bdd_scenarios.md`
- `skills/dev-lifecycle/references/project-charter.md` (new)
- `scripts/back_pressure.py` (new)
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `scripts/resume_context.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_dtrp_docs_contract_integration.py`
- `tests/pcb_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Skill files are at their word caps, so each instruction goes into the reference page that already carries the step, and each links to the charter page instead of repeating it.
- `rules/CRITICAL_RULES.md` must stay identical to `main`: an existing test compares it.
- The changelog entry goes under a heading above `## 1.45.0`; the test must not pin that heading, because the release renames it.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-designer/references/design-risk-sections.md`: the section `Gate 2 Quoting Rules` (two numbered rules today); one added rule.
  - `skills/dev-designer/references/task-template-examples.md`: the rules for `review_tier` in the frontmatter of a task; one added rule.
  - `skills/dev-implementation/references/entry-point-and-resume.md`: the section `Entry-Point Detection`; one added step for a fresh Stage 3 entry.
  - `skills/dev-implementation/references/gate4-semantic-integrity.md`: the reason-code list of the `HUMAN_READ_REQUIRED` line; one added code with its sentence.
  - `skills/full-auto-on/arbiter-and-queue-protocol.md`: section 7, `Design Critic Outcome and the Gate 2 Stamp`; one added paragraph, and one rule on the queue check.
  - `CHANGELOG.md`: one new entry above `## 1.45.0 — 2026-12-14`.
- **Downstream Callers**: every agent that loads these pages; the documentation suites of the REGRESSION rows.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: each page links to the charter page and holds the literal it must carry.

### BDD SCENARIOS

Covers: PCB-AR-07

```gherkin
Scenario: [PCB-AR-07] [Tier C - Integration] The lifecycle prose points every role at the charter page
Given the kit repository at HEAD
When the documentation contract test reads the reference pages
Then "skills/dev-lifecycle/references/project-charter.md" exists and names each of "tier", "load_bearing_paths", "behaviour_doc_paths", "max_epics_awaiting_finish", "BACK_PRESSURE:" and "--release"
And each of "skills/dev-designer/references/design-risk-sections.md", "skills/dev-designer/references/task-template-examples.md", "skills/dev-implementation/references/entry-point-and-resume.md", "skills/dev-implementation/references/gate4-semantic-integrity.md" and "skills/full-auto-on/arbiter-and-queue-protocol.md" links to that page
And "skills/dev-implementation/references/gate4-semantic-integrity.md" holds the code "load-bearing-path"
And "CHANGELOG.md" holds the text "BACK_PRESSURE"
And "skills/full-auto-on/arbiter-and-queue-protocol.md" holds the text "BACK_PRESSURE_STOP"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_docs_contract_integration.py::test_pcb_ar_07_the_lifecycle_prose_points_every_role_at_the_charter_page` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_docs_contract_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 -k "not test_tto_ec_06" tests/test_dtrp_design_risk_consumers_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_fam_skill_contracts.py tests/test_lte_docs_and_rules.py tests/test_lte_skill_mass.py tests/test_tto_docs_and_slimming.py tests/test_gfhs_end_to_end_acceptance.py tests/test_fpg_governance_text.py tests/test_rpe_lifecycle_and_docs.py tests/test_fpg_english_only_text.py tests/test_plq_end_to_end_acceptance.py tests/test_awso_end_to_end_acceptance.py tests/test_g4t_pre_review_gate.py tests/test_token_throttling_acceptance.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_ghc_docs_and_rules.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_urc_end_to_end_acceptance.py tests/test_assistant_orchestrator_handoff.py tests/test_phase1a_review_and_streaming.py tests/test_rsdh_orchestration.py tests/test_ohk_python_env_and_doc_refusal.py tests/test_phase2b_cli_and_stage4.py tests/test_g4t_end_to_end_acceptance.py tests/test_polyglot_gate4.py scripts/test_verifiable_handoff_text.py scripts/test_lifecycle_signals.py && python3 scripts/test_lifecycle_document_contract.py` | exit 0 | — |
| V5 | TIER-B | `ruff check tests/test_pcb_docs_contract_integration.py && ruff format --check tests/test_pcb_docs_contract_integration.py && mypy tests/test_pcb_docs_contract_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/dev-designer/references/design-risk-sections.md skills/dev-designer/references/task-template-examples.md skills/dev-implementation/references/entry-point-and-resume.md skills/dev-implementation/references/gate4-semantic-integrity.md skills/full-auto-on/arbiter-and-queue-protocol.md CHANGELOG.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/pcb-task-09.xml tests/test_pcb_docs_contract_integration.py` | exit 0; results build/test-results/pcb-task-09.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: all six pages pass `check_document.py` at HEAD. The charter page `skills/dev-lifecycle/references/project-charter.md` exists (Task 02) and is the link target; from `skills/dev-designer/references/` and `skills/dev-implementation/references/` the relative link is `../../dev-lifecycle/references/project-charter.md`, from `skills/full-auto-on/` it is `../dev-lifecycle/references/project-charter.md`.
- **Decision — `skills/dev-designer/references/design-risk-sections.md`**, Gate 2 Quoting Rules, rule 3: run `d3nexus back-pressure --epic <epic_slug>` and quote its `BACK_PRESSURE:` line above the execution-mode menu; on `status=stop` say that Stage 3 cannot open until Role 1.0 finishes an epic or releases the stop. Link to the charter page.
- **Decision — `skills/dev-designer/references/task-template-examples.md`**: beside the existing rules for `review_tier: "full"`, add that a task whose `Allowed files` name a load-bearing path of the charter is `review_tier: "full"`, that readiness rule `R10` fails otherwise, and the link.
- **Decision — `skills/dev-implementation/references/entry-point-and-resume.md`**, Entry-Point Detection: for a fresh Stage 3 entry (not a resume), beside the quota check, run `d3nexus back-pressure --epic <epic_slug>`; quote a `warn` line to Role 1.0 and continue; on exit code 2 record `python3 scripts/resume_context.py --pending-decision "<the line>" --decision-kind blocker --epic <epic_slug>` and stop; Role 1.0 releases with `d3nexus back-pressure --epic <epic_slug> --release --confirm-text "<words>"`; a release is accepted whenever the queue is full. Link.
- **Decision — `skills/dev-implementation/references/gate4-semantic-integrity.md`**: add `load-bearing-path` to the reason codes: raised when a commit of the epic changed a path the charter calls load-bearing at the merge base or at `HEAD`, the charter file included; never changes `Result:`; listed before the critic code; the Gate 5 sentence is `This epic changed load-bearing paths; read these diffs line by line:` followed by the paths; a path changed only in a merge resolution is listed as `(merge) <path>`, and commits made after the audit are named as not listed. Link.
- **Decision — `skills/full-auto-on/arbiter-and-queue-protocol.md`**: in section 7, one paragraph: on tier `client-production` a `--by full-auto` stamp of Gate 2 is refused when a task of the epic may edit a load-bearing path, and an invalid charter refuses the stamp on every tier; Role 1.0 stamps Gate 2 for such an epic. One rule where the protocol lists what Role 2.1 may not decide: a `BACK_PRESSURE: status=stop` is Role 1.0's to release; Role 2.1 never runs `--release`. Add the way out of a runner halt `BACK_PRESSURE_STOP`, in this order: Role 1.0 finishes an epic of the queue or records the release, re-arms Full Auto Mode, and the runner is started again; the halt has disarmed Full Auto Mode, and no `--reset-stage` is needed because the gate leaves the stage at `implementation`. The page must hold the text `BACK_PRESSURE_STOP`. Link.
- **Decision — `CHANGELOG.md`**: a new section above `## 1.45.0 — 2026-12-14` with the heading `## Unreleased`, whose first lines say that every repository now gets the `BACK_PRESSURE:` check before Stage 3 with limit 3, as a warning, and as a stop under Full Auto; then the charter, the `review_tier` rule `R10`, the reason code `load-bearing-path`, the `behaviour_doc_paths` key and the Full Auto stamp refusal.
- **Decision — a suite left out on purpose**: `tests/test_ohk_docs_and_acceptance.py` is in no REGRESSION row, because outside `scripts/verify.sh` it runs `bash scripts/verify.sh --full` itself. Task 10 runs the script, and so do the Pre-Review Gate and Gate 4.
- **Decision — the test** reads the files from `pcb_support.KIT_ROOT`; it checks the changelog for the text `BACK_PRESSURE` anywhere in the file and never reads a heading of the changelog.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_pcb_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[PCB-EC-04] [Tier C - Integration]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies and give read-only git fixtures module scope.

## Definition of Done

- [x] Each of the five pages links to the charter page, and the reason-code page holds `load-bearing-path` (V2) — exit 0, 10 passed
- [x] The charter page names the six literals of the scenario, and the changelog holds `BACK_PRESSURE` (V2) — exit 0, 10 passed
- [x] The Full Auto page holds the recovery steps for `BACK_PRESSURE_STOP` (V2) — exit 0, 10 passed
- [x] Every documentation and skill-contract suite passes unchanged, including the word caps and the rule-file comparison (V3, V4) — exit 0, V3 192 passed / 2 deselected, V4 105 passed + 22 unittest OK
- [x] The edited pages pass the document check and the static part of `scripts/verify.sh` passes (V5) — exit 0, ruff/mypy clean, 6 documents 0 findings, verify.sh --static-only PASS
- [x] The assigned scenario passes with a fresh JUnit report (V6) — exit 0, 10 passed, build/test-results/pcb-task-09.xml fresh

## Dependencies & Blockers

- Blocked by [Task 02](task_02_kit_charter_template_and_reference.md).
- Blocked by [Task 03](task_03_readiness_charter_rule.md).
- Blocked by [Task 04](task_04_shared_production_classifier.md).
- Blocked by [Task 05](task_05_audit_load_bearing_section.md).
- Blocked by [Task 06](task_06_back_pressure_check.md).
- Blocked by [Task 07](task_07_full_auto_gate2_stamp_refusal.md).
- Blocked by [Task 08](task_08_runner_back_pressure_gate_and_gate5_lines.md).

## References & Rollback

- Reference HLD: [project_charter_backpressure.md](../../epic/project_charter_backpressure/project_charter_backpressure.md)
- Rollback: Revert the five reference pages and `CHANGELOG.md`; delete `tests/test_pcb_docs_contract_integration.py`.

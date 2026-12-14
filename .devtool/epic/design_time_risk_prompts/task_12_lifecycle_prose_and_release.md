---
id: "task_12_lifecycle_prose_and_release"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-14T01:54:13Z"
completedAt: "2026-12-14T01:54:13Z"
labels: ["docs", "release"]
order: "a12"
review_tier: "full"
---

# Task 12: Lifecycle Prose for the Critic Within the Size Caps, and the Release Note

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

The scripts now run a critic and print two new reason codes, but the skills that agents follow do not mention either. This task adds the critic step, the codes and the Gate 5 block to the lifecycle skills and their references without raising any size cap, writes the reference file for the critic, adds the two critic commands to the `dev-designer` reference that Task 05 wrote before the parser accepted them, and records the release note.

## Files

Allowed files:
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/critic-review.md` (new)
- `skills/dev-implementation/references/gate4-semantic-integrity.md`
- `skills/dev-lifecycle/SKILL.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `skills/dev-lifecycle/references/principal-review.md`
- `skills/cross-model-review/SKILL.md`
- `skills/dev-designer/references/design-risk-sections.md`
- `CHANGELOG.md`
- `tests/test_dtrp_docs_contract_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `rules/CRITICAL_RULES.md`
- `tests/test_fam_skill_contracts.py`
- `tests/test_lte_skill_mass.py`
- `skills/dev-brainstorming/references/spec-risk-sections.md` (new)
- `skills/dev-config/references/critic-settings.md` (new)
- `skills/full-auto-on/SKILL.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:writing-skills` and `d3nexus:doc_quality_check`.
- Two `SKILL.md` files sit within twelve words of their caps. New prose goes to `references/`; a `SKILL.md` gains a pointer and gives up words elsewhere when it must. A cap is never raised.
- `rules/CRITICAL_RULES.md` is not edited: the critic is a step of existing stages, not a new rule.
- Task 05 described the design pass and the eligibility line of `design-risk-sections.md` in words, because the parser did not yet accept their commands. This task runs after Tasks 09 to 11, so the commands it writes there are checked by the parser that accepts them (HLD SE-20).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/SKILL.md` (4489 of 4500 words): the Pre-Review Gate, the steps between Cross-Model Review convergence and Gate 4, and Phase 4.1.
  - `skills/dev-implementation/references/gate4-semantic-integrity.md`: the list of `HUMAN_READ_REQUIRED` reason codes and the paragraph on `build/quality/epic_audit.json`.
  - `skills/dev-lifecycle/SKILL.md` (2488 of 2500 words): the Stage 3 review pipeline.
  - `skills/dev-lifecycle/references/orchestration-roles.md`: what Role 2.2 runs.
  - `skills/dev-lifecycle/references/principal-review.md`: the Gate 2 confirmation.
  - `skills/cross-model-review/SKILL.md`: what follows convergence.
  - `skills/dev-designer/references/design-risk-sections.md` (Task 05): rule 2 of `## Gate 2 Quoting Rules` and step 2 of `## Design Pass Under Full Auto Mode`.
- **Downstream Callers**: the documentation suites in V2 and V3.
- **Cross-Platform Bridges**: the skills every project loads through the plugin.
- **Target Coverage Threshold**: each cap, each required link and each required token of DTRP-AR-07 has an assertion.

### BDD SCENARIOS

Covers: DTRP-AR-07

```gherkin
Scenario: [DTRP-AR-07] [Tier C - Integration] Prose stays within its caps and every new reference is linked
Given the repository at the epic head
When the documentation contract test reads the skill files
Then "skills/dev-lifecycle/SKILL.md" has at most 2500 words, "skills/dev-implementation/SKILL.md" at most 4500, "skills/full-auto-on/SKILL.md" at most 450 and contains "DESIGN_CRITIC_OPPOSE"
And "git diff --quiet main -- rules/CRITICAL_RULES.md" exits with code 0
And "critic-review.md", "design-risk-sections.md", "spec-risk-sections.md" and "critic-settings.md" are each linked from the "SKILL.md" of their skill
And "skills/dev-implementation/SKILL.md" names "critic-report" and "--kind critic", and "skills/dev-implementation/references/gate4-semantic-integrity.md" names "critic-concerns" and "critic-missing"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_docs_contract_integration.py` | exit 0; contains "passed" | — |
| V2 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_design_risk_consumers_integration.py tests/test_fam_skill_contracts.py tests/test_lte_docs_and_rules.py tests/test_lte_skill_mass.py tests/test_tto_docs_and_slimming.py tests/test_gfhs_end_to_end_acceptance.py tests/test_fpg_governance_text.py tests/test_rpe_lifecycle_and_docs.py tests/test_fpg_english_only_text.py tests/test_plq_end_to_end_acceptance.py tests/test_awso_end_to_end_acceptance.py tests/test_g4t_pre_review_gate.py tests/test_ohk_docs_and_acceptance.py tests/test_token_throttling_acceptance.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_ghc_docs_and_rules.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_urc_end_to_end_acceptance.py tests/test_assistant_orchestrator_handoff.py tests/test_phase1a_review_and_streaming.py tests/test_rsdh_orchestration.py tests/test_ohk_python_env_and_doc_refusal.py tests/test_phase2b_cli_and_stage4.py tests/test_g4t_end_to_end_acceptance.py tests/test_polyglot_gate4.py scripts/test_verifiable_handoff_text.py scripts/test_lifecycle_signals.py && python3 scripts/test_lifecycle_document_contract.py` | exit 0 | — |
| V4 | TIER-B | `ruff check tests/test_dtrp_docs_contract_integration.py && ruff format --check tests/test_dtrp_docs_contract_integration.py && mypy tests/test_dtrp_docs_contract_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/dev-implementation/SKILL.md skills/dev-implementation/references/critic-review.md skills/dev-implementation/references/gate4-semantic-integrity.md skills/dev-lifecycle/SKILL.md skills/dev-lifecycle/references/orchestration-roles.md skills/dev-lifecycle/references/principal-review.md skills/cross-model-review/SKILL.md skills/dev-designer/references/design-risk-sections.md CHANGELOG.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-12.xml tests/test_dtrp_docs_contract_integration.py` | exit 0; results build/test-results/dtrp-task-12.xml | — |

RED: n/a — documentation only; no executable behaviour changes

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (caps)**: `tests/test_fam_skill_contracts.py` enforces 2500 words for `skills/dev-lifecycle/SKILL.md`, 4500 for `skills/dev-implementation/SKILL.md`, 450 for `skills/full-auto-on/SKILL.md` and 1000 words and 8192 bytes for `rules/CRITICAL_RULES.md`, counted as `len(text.split())`. No cap is raised and no cap test is edited.
- **New contract — `skills/dev-implementation/SKILL.md`**: after the edit the file names `--kind critic` (the Orchestrator runs `run_external_review.py run --kind critic --epic-dir <epic_dir> --base <base_ref> --auto-quota` after Cross-Model Review convergence and before the `gate4-verifier`, and commits the record as `[<EPIC_NAME>] Record critic review`), names `critic-report` (Phase 4.1 prints the output of `run_external_review.py critic-report --epic-dir <epic_dir> --base <base_ref>` under the `HUMAN_READ_REQUIRED:` line), states that the Pre-Review Gate audit carries `--critic-not-due`, and links `references/critic-review.md`. The file stays at or below 4500 words: move or tighten existing prose of the same sections when the additions do not fit.
- **New contract — `critic-review.md`** (new, linked from the `SKILL.md` above): what the critic is and is not (one position per code tree, no fix loop, never fails Gate 4); who may be the critic (another model family than the design author; `review.critic_priority`; `critic-eligibility`); the commands of the kind `critic` with their exit codes 0, 2, 3 and 4; the two record files and their fields; when a record is current, stale or invalid (the code record is bound to the tree outside `.devtool/`, so committing it keeps it current; the design record is bound to the HLD without its Kanban section and to the BDD suite); that the commands never commit and refuse a dirty tree, so the caller commits the subject before a run and the record or overrule after it; that the Orchestrator runs the code pass again after any fix commit that precedes another Gate 4 run; that the runner stops on a refused run (exit code 2) and continues on exit codes 0 and 3; the design pass under Full Auto Mode and `critic-decision`; the Gate 5 block. It has a linked table of contents.
- **New contract — other files**: `gate4-semantic-integrity.md` lists `critic-concerns` and `critic-missing` with their triggers and states that neither changes the audit result. Its paragraph on `build/quality/epic_audit.json` also states that a run with `--critic-not-due` reports nothing about the critic, that the Gate 5 prompt never quotes the `HUMAN_READ_REQUIRED:` line of such a run, and that the runner's final report takes the critic code of its flag line from the critic record at `HEAD` instead of from the receipt (HLD SE-21). `skills/dev-lifecycle/SKILL.md` names the critic step in the Stage 3 pipeline in a word-neutral edit and stays at or below 2500 words. `orchestration-roles.md` adds the critic run and the record commit to what Role 2.2 does. `dev-lifecycle/references/principal-review.md` states that the Gate 2 prompt quotes the `DESIGN_RISKS` block and the `CRITIC_ELIGIBLE:` line. `skills/cross-model-review/SKILL.md` states in one sentence that the critic pass follows convergence and is a different kind with no fix loop.
- **New contract — `design-risk-sections.md`**: rule 2 of `## Gate 2 Quoting Rules` names `run_external_review.py critic-eligibility --epic-dir <epic_dir>` as the command that prints the `CRITIC_ELIGIBLE:` line, and step 2 of `## Design Pass Under Full Auto Mode` gives the command `run_external_review.py run --kind critic --target design --epic-dir <epic_dir> --base <base_ref> --auto-quota`. Keep the headings, the order of the steps and every other line Task 05 wrote.
- **Decision — commands in scanned prose (HLD SE-20)**: `tests/test_fpg_governance_text.py` (L454-L478, in V2) parses every backticked `run_external_review.py run` command that shows an option in `skills/*/SKILL.md` and `skills/*/references/*.md` with the live parser, and requires each of the options that parser marks required. Every such command this task writes, in any of its files, carries `--base <base_ref>` and only options the parser has. The source spec's design pass command has no `--base`; do not copy it as it stands.
- **New contract — release note**: `CHANGELOG.md` gains one entry under the unreleased heading, in the format of the entries above it, covering: the spec sections flag, the design-risk sections and rule `R9`, the RED-row warning, model families and `review critic-priority`, the critic with its two reason codes, and the Full Auto design pass with the sixth hard-halt code. It states the one behaviour change for existing users: an unpackaged HLD without a `Change kind` line now fails readiness.
- **Test**: the new test file asserts every clause of DTRP-AR-07 on the files of the repository under test: the three word caps, `DESIGN_CRITIC_OPPOSE` in `skills/full-auto-on/SKILL.md`, `git diff --quiet main -- rules/CRITICAL_RULES.md`, the four reference files each linked from the `SKILL.md` of their skill, and the four tokens. It also asserts that `skills/dev-designer/references/design-risk-sections.md` holds both commands of its new contract and that the design pass command follows the commit of the checkpoint in the sequence, and that `gate4-semantic-integrity.md` names `--critic-not-due` and `epic_audit.json` in the same paragraph.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] `skills/dev-implementation/SKILL.md` names `--kind critic`, `critic-report` and `--critic-not-due`, links `references/critic-review.md` and holds at most 4500 words (V1) — exit 0, 41 passed; 4483 words (locked cap test_phase3: 4490)
- [x] `skills/dev-lifecycle/SKILL.md` holds at most 2500 words and `rules/CRITICAL_RULES.md` is identical to `main` (V1) — exit 0, 41 passed; 2491 words; `git diff --quiet main -- rules/CRITICAL_RULES.md` exit 0
- [x] `gate4-semantic-integrity.md` names both reason codes and each of the four new reference files is linked from its skill (V1) — exit 0, 41 passed (both codes named; four references linked)
- [x] `gate4-semantic-integrity.md` states, in its paragraph on `epic_audit.json`, that Gate 5 never quotes the line of a run with `--critic-not-due` and that the runner takes the critic code from the record at `HEAD` (V1) — exit 0, 41 passed (one paragraph names `--critic-not-due` and `epic_audit.json`)
- [x] `design-risk-sections.md` names the `critic-eligibility` command and the design pass command with `--base`, and Task 05's suite still passes (V1, V2) — V1 exit 0, 41 passed; V2 exit 0, 159 passed
- [x] `CHANGELOG.md` holds the release entry with the behaviour change for existing users (V4) — exit 0, document check 0 findings
- [x] Every existing documentation suite passes (V2, V3) — V2 exit 0, 159 passed; V3 exit 0, 22 tests OK
- [x] Lint, type, document and static checks pass (V4) — exit 0, ruff/mypy clean, verify.sh static PASS
- [x] The assigned scenario passes with a fresh JUnit report (V5) — exit 0, 41 passed, build/test-results/dtrp-task-12.xml

## Dependencies & Blockers

- Blocked by [Task 02](task_02_spec_sections_flag.md), [Task 05](task_05_design_risk_consumers.md) and [Task 11](task_11_runner_critic_step_and_gate5_reports.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert the eight edited Markdown files; delete `skills/dev-implementation/references/critic-review.md` and `tests/test_dtrp_docs_contract_integration.py`.

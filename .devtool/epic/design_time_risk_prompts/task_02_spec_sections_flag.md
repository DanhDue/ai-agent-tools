---
id: "task_02_spec_sections_flag"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T19:44:13Z"
completedAt: "2026-12-13T19:44:13Z"
labels: ["quality_gate", "docs"]
order: "a02"
review_tier: "full"
---

# Task 02: Spec Sections Flag for Non-Goals and the Shipped Announcement

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

`dev-brainstorming` does not require a spec to state what it leaves out or how the change would be announced. This task adds the flag `--require-spec-sections` to `check_document.py` and makes the Stage 1 verification command use it. It also registers the suites of Tasks 01 to 12 in `scripts/verify.sh`, because several later Verification rows run the full `verify.sh`, which fails on any tracked `tests/test_*.py` file it does not register.

## Files

Allowed files:
- `skills/doc_quality_check/resources/scripts/check_document.py`
- `skills/dev-brainstorming/SKILL.md`
- `skills/dev-brainstorming/references/spec-risk-sections.md` (new)
- `tests/test_dtrp_spec_sections_integration.py` (new)
- `scripts/verify.sh`

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `.devtool/epic/design_time_risk_prompts/2026-12-13-design-time-risk-prompts-design.md`
- `skills/doc_quality_check/resources/scripts/test_check_document.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The check is opt-in by flag, so HLDs, BDD suites and every existing caller of `check_document.py` are unaffected.
- The announcement must be plain prose because it is the sentence a user reads in release notes; a code span there is a sign the spec describes an implementation, not an outcome.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/doc_quality_check/resources/scripts/check_document.py` (337 lines): `check_file` (L66-L182), `main` (L275-L337); new `check_spec_sections`.
  - `skills/dev-brainstorming/SKILL.md`: the verification command under `## After the Design` and the list of sections every spec must include.
  - `tests/test_dtrp_spec_sections_integration.py` (new).
  - `scripts/verify.sh` (741 lines): the `SUITES` list (L384-L662); the new section `47` goes after the last section-`46` tuple (L661) and before the closing bracket (L662).
- **Downstream Callers**: `skills/doc_quality_check/resources/scripts/test_check_document.py`, `scripts/test_lifecycle_document_contract.py`, `tests/test_ohk_docs_and_acceptance.py`, `tests/test_rsdh_orchestration.py`, and for `scripts/verify.sh` `tests/test_g4t_verify_flags.py` (`test_g4t_ec_05_every_test_file_is_registered_exactly_once`).
- **Cross-Platform Bridges**: The Stage 1 command printed by `dev-brainstorming`.
- **Target Coverage Threshold**: each of the four messages and the passing case have a test.

### BDD SCENARIOS

Covers: DTRP-HP-01, DTRP-EC-01, DTRP-EC-02

```gherkin
Scenario: [DTRP-HP-01] [Tier C - Integration] A spec with both sections passes the spec flag
Given a file "spec.md" with a linked table of contents, a "## Non-Goals" section holding the bullet "- No billing changes" and a "## Shipped Announcement" section holding the sentence "Refunds now arrive the same day."
When "check_document.py --require-toc --require-spec-sections spec.md" runs
Then it exits with code 0 and prints no line containing "missing section"

Scenario: [DTRP-EC-01] [Tier C - Integration] A spec without Non-Goals fails the spec flag
Given a file "spec.md" with a "## Shipped Announcement" section and no "## Non-Goals" heading
When "check_document.py --require-spec-sections spec.md" runs
Then it exits with code 1 and prints a line ending in "missing section \"## Non-Goals\""

Scenario: [DTRP-EC-02] [Tier C - Integration] An announcement with a code span or an empty section fails the spec flag
Given a file "a.md" whose "## Shipped Announcement" section holds the sentence "Run `d3nexus doctor` first." and a file "b.md" whose "## Non-Goals" heading is followed directly by the next "##" heading
When "check_document.py --require-spec-sections a.md b.md" runs
Then it exits with code 1
And it prints for "a.md" a line ending in "\"## Shipped Announcement\" must not contain code spans or fenced blocks"
And it prints for "b.md" a line ending in "section \"## Non-Goals\" is empty"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_spec_sections_integration.py::test_dtrp_ec_01_a_spec_without_non_goals_fails_the_spec_flag` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_spec_sections_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/doc_quality_check/resources/scripts/test_check_document.py tests/test_g4t_verify_flags.py tests/test_ohk_docs_and_acceptance.py tests/test_rsdh_orchestration.py && python3 scripts/test_lifecycle_document_contract.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/doc_quality_check/resources/scripts/check_document.py tests/test_dtrp_spec_sections_integration.py && ruff format --check tests/test_dtrp_spec_sections_integration.py && mypy skills/doc_quality_check/resources/scripts/check_document.py tests/test_dtrp_spec_sections_integration.py --ignore-missing-imports --follow-imports=silent && python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc --require-spec-sections .devtool/epic/design_time_risk_prompts/2026-12-13-design-time-risk-prompts-design.md && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/dev-brainstorming/SKILL.md skills/dev-brainstorming/references/spec-risk-sections.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-02.xml tests/test_dtrp_spec_sections_integration.py` | exit 0; results build/test-results/dtrp-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`check_document.py`)**: `check_file(path, require_toc)` returns the findings of one file; `main` prints each as `  FAIL <path>[:<line>] — <message>` and exits with code 1 when there is any. The existing flags are `--require-toc` and `--check-git-ignore`; the `--check-git-ignore` branch of `main` (L287-L305 at HEAD) returns before any content flag is evaluated. The file does not pass `ruff format --check` at HEAD; do not reformat it.
- **New contract — flag**: `--require-spec-sections` (store true). `check_file` keeps its signature. A new function `check_spec_sections(path)` returns findings of the same type and `main` calls it for every file when the flag is set.
- **New contract — messages**: `missing section "## Non-Goals"` when no such heading exists; `missing section "## Shipped Announcement"` likewise; `section "## <name>" is empty` when a present section has no non-blank line before the next `##` heading or the end of the file; `"## Shipped Announcement" must not contain code spans or fenced blocks` when the announcement body holds a backtick character or a fence line. A missing section produces only its `missing section` finding. Findings for `Non-Goals` precede those for `Shipped Announcement`.
- **New contract — matching**: a heading matches when the line, with trailing whitespace removed, equals `## Non-Goals` or `## Shipped Announcement`. Headings inside fenced blocks are ignored. A section body runs to the next line that starts a level-two heading, so `###` headings belong to the body.
- **New contract — prose**: in `skills/dev-brainstorming/SKILL.md` split the `check_document.py` command under `## After the Design` in two, `--check-git-ignore <spec>` first and `--require-toc --require-spec-sections <spec>` second, so that both content flags run; and add one bullet stating that every spec includes `## Non-Goals` and `## Shipped Announcement`, linking to `references/spec-risk-sections.md`. Add at most 40 words to `SKILL.md`. The reference file states what each section holds, the plain-prose rule for the announcement (two to five sentences written as if the change had shipped, for the person it affects, as the spec's `## Stage 1 Spec Sections` states; the flag does not count sentences), one example of each, and the four messages.
- **New contract — suite registration**: after the last section-`46` tuple of `SUITES` in `scripts/verify.sh` (L661) add one blank line, the comment `# 47. Design-Time Risk Prompts suites` indented like the `# 46.` comment (L648), and one tuple `("47", "pytest", "<path>", 20, False),` for each of these fourteen paths, in this order: `tests/test_dtrp_model_family_and_critic_priority_integration.py`, `tests/test_dtrp_spec_sections_integration.py`, `tests/test_dtrp_design_risks_unit.py`, `tests/test_dtrp_readiness_r9_integration.py`, `tests/test_dtrp_red_row_hint_integration.py`, `tests/test_dtrp_design_risk_consumers_integration.py`, `tests/test_dtrp_critic_core_unit.py`, `tests/test_dtrp_critic_record_integration.py`, `tests/test_dtrp_full_auto_design_pass_integration.py`, `tests/test_dtrp_critic_run_integration.py`, `tests/test_dtrp_critic_design_pass_integration.py`, `tests/test_dtrp_audit_critic_integration.py`, `tests/test_dtrp_runner_critic_and_reports_integration.py`, `tests/test_dtrp_docs_contract_integration.py`. `verify.sh` skips a registered path whose file does not exist yet (L664-L668), so the paths of later tasks are inert until those tasks create them, and `tests/test_g4t_verify_flags.py::test_g4t_ec_05_every_test_file_is_registered_exactly_once` then finds each file registered exactly once. Do not register `tests/dtrp_support.py` or `tests/test_dtrp_e2e_acceptance.py`; Task 13 registers the latter. Change no other line of `scripts/verify.sh`.
- The spec of this epic already holds both sections and passes the flag; V4 runs the worktree copy of the script on it.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] A spec with both sections passes and each of the four messages is produced by its condition (V2) — exit 0, 20 passed
- [x] Without the flag the output of `check_document.py` is unchanged for every existing suite (V3) — exit 0, 45 passed; test_lifecycle_document_contract.py exit 0
- [x] `scripts/verify.sh` registers the fourteen suites of Tasks 01 to 12 in section `47`, and every tracked `tests/test_*.py` file is registered exactly once (V3) — exit 0; 14 section-47 tuples, 16 lines added and 0 removed; test_g4t_ec_05 passed
- [x] `dev-brainstorming` names the flag and links the new reference file (V4) — exit 0; SKILL.md runs the flag in a second command and links references/spec-risk-sections.md
- [x] Lint, type and document checks pass, and the epic's own spec passes the flag (V4) — exit 0; ruff, ruff format, mypy and both check_document runs clean
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 20 passed; build/test-results/dtrp-task-02.xml

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `skills/doc_quality_check/resources/scripts/check_document.py`, `skills/dev-brainstorming/SKILL.md` and `scripts/verify.sh`; delete `skills/dev-brainstorming/references/spec-risk-sections.md` and `tests/test_dtrp_spec_sections_integration.py`.

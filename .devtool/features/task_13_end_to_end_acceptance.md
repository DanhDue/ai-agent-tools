---
id: "task_13_end_to_end_acceptance"
status: "todo"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-14T01:30:00+07:00"
completedAt: null
labels: ["acceptance", "quality_gate"]
order: "a13"
review_tier: "full"
---

# Task 13: End-to-End Acceptance and Suite Registration

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

Each earlier task proves one part. This task proves the chain on one scratch repository, from an HLD that fails readiness to the block Role 1.0 reads at Gate 5, and registers the epic's suites in `scripts/verify.sh` so a release run executes them.

## Files

Allowed files:
- `tests/test_dtrp_e2e_acceptance.py` (new)
- `scripts/verify.sh`

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `tests/dtrp_support.py` (new)
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/test_vint_e2e_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check` and `d3nexus:verification-before-completion`.
- The acceptance test uses the real scripts as subprocesses or through `main`, and the stub provider only where a model would be called; nothing else is mocked.
- Epic 1 found three groups of pre-existing suites broken only by a full `scripts/verify.sh` run at the epic head. This task runs it once before the Pre-Review Gate.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `tests/test_dtrp_e2e_acceptance.py` (new).
  - `scripts/verify.sh`: the `SUITES` list (L384 onwards; the last section is `46`, L650-L661).
- **Downstream Callers**: `scripts/verify.sh` is the release gate named in `CLAUDE.md`.
- **Cross-Platform Bridges**: the HLD's `Integration results:` command, which Gate 4 runs.
- **Target Coverage Threshold**: one test walks the whole chain; one test pins the registration of every `tests/test_dtrp_*.py` file.

### BDD SCENARIOS

Covers: DTRP-HP-11

```gherkin
Scenario: [DTRP-HP-11] [Tier C - Integration] End to end from a failing HLD to the Gate 5 block
Given the fixture repository whose HLD has no "Change kind" line and no "handoff.md"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R9 FAIL Meta Data line \"- **Change kind**:\" is missing"
When the HLD is replaced by a valid feature HLD and readiness runs again
Then it exits with code 0 and prints the "DESIGN_RISKS:" block
When a production change is committed and the critic code pass runs with the stub provider replying "oppose" with strongest_objection "the cache is never invalidated"
And the record is committed and "audit_epic.py --epic-dir demo --base main" runs
Then the "HUMAN_READ_REQUIRED:" line names "critic-concerns" and the audit exit code equals the exit code of the same audit run with "--critic-not-due"
And "run_external_review.py critic-report --epic-dir demo --base main" prints "position=oppose", "Strongest objection: the cache is never invalidated" and "- LCD-1: Cache key shape"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_e2e_acceptance.py::test_dtrp_suites_are_registered_in_verify_script` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_e2e_acceptance.py tests/test_lte_docs_and_rules.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_dtrp_e2e_acceptance.py && ruff format --check tests/test_dtrp_e2e_acceptance.py && mypy tests/test_dtrp_e2e_acceptance.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan --scenarios .devtool/epic/design_time_risk_prompts/bdd_scenarios.md --tasks .devtool/epic/design_time_risk_prompts/task_*.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/design-time-risk-prompts.xml tests/test_dtrp_model_family_and_critic_priority_integration.py tests/test_dtrp_spec_sections_integration.py tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py tests/test_dtrp_red_row_hint_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_dtrp_critic_core_unit.py tests/test_dtrp_critic_record_integration.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dtrp_critic_run_integration.py tests/test_dtrp_critic_design_pass_integration.py tests/test_dtrp_audit_critic_integration.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_e2e_acceptance.py` | exit 0; results build/test-results/design-time-risk-prompts.xml | — |
| V6 | TIER-C | `bash scripts/verify.sh --quiet` | exit 0; contains "PASS — safe to publish" | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh`)**: `SUITES` is a list of tuples `(section, mode, path, priority_weight, affects_doc_only)`; the VINT suites are registered as `("46", "pytest", "tests/test_vint_....py", 20, False)`. The script ends with `PASS — safe to publish` and exit code 0, or `FAILED — fix the above before publishing`.
- **New contract — registration**: add a section `47` with one `pytest` tuple, weight 20, `affects_doc_only` `False`, for each of the fifteen test files of this epic: `tests/test_dtrp_model_family_and_critic_priority_integration.py`, `tests/test_dtrp_spec_sections_integration.py`, `tests/test_dtrp_design_risks_unit.py`, `tests/test_dtrp_readiness_r9_integration.py`, `tests/test_dtrp_red_row_hint_integration.py`, `tests/test_dtrp_design_risk_consumers_integration.py`, `tests/test_dtrp_critic_core_unit.py`, `tests/test_dtrp_critic_record_integration.py`, `tests/test_dtrp_full_auto_design_pass_integration.py`, `tests/test_dtrp_critic_run_integration.py`, `tests/test_dtrp_critic_design_pass_integration.py`, `tests/test_dtrp_audit_critic_integration.py`, `tests/test_dtrp_runner_critic_and_reports_integration.py`, `tests/test_dtrp_docs_contract_integration.py`, `tests/test_dtrp_e2e_acceptance.py`. `tests/dtrp_support.py` is a helper and is not registered. Add the section header the script prints for a section, in the form the section `46` header has.
- **New contract — registration test**: `test_dtrp_suites_are_registered_in_verify_script` lists `tests/test_dtrp_*.py` on disk and asserts that each path occurs in `scripts/verify.sh`. It fails before the registration and passes after it.
- **New contract — acceptance test**: `test_dtrp_hp_11_end_to_end_from_a_failing_hld_to_the_gate_5_block` follows DTRP-HP-11 step by step on one fixture repository built with `tests/dtrp_support.py`: readiness fails on the missing `Change kind` line; with the valid feature HLD it passes and prints the block; a production change is committed; the critic code pass runs with the stub provider replying `oppose`; the record is committed; the audit names `critic-concerns` and its exit code equals that of the same audit with `--critic-not-due`; `critic-report --epic-dir demo --base main` prints the position, the objection and the first LCD title.
- V6 runs the full release gate once. A failure there in a suite this epic did not write is a finding for Role 2.1, not something to repair inside this task: stop and report the suite name and its last lines.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [ ] The acceptance test walks from the failing HLD to the Gate 5 block on one repository (V2)
- [ ] Every `tests/test_dtrp_*.py` file is registered in `scripts/verify.sh` (V1, V2)
- [ ] The plan-level traceability check passes for all 54 scenarios and the static checks pass (V4)
- [ ] All fifteen suites of the epic pass together with a fresh JUnit report at the HLD's results path (V5)
- [ ] One full `scripts/verify.sh` run passes at the task head (V6)

## Dependencies & Blockers

- Blocked by [Task 12](task_12_lifecycle_prose_and_release.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `scripts/verify.sh` and delete `tests/test_dtrp_e2e_acceptance.py`.

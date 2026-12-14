---
id: "task_08_audit_critic_section_and_flag"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T22:30:06Z"
completedAt: "2026-12-13T22:30:06Z"
labels: ["quality_gate", "audit"]
order: "a08"
review_tier: "full"
---

# Task 08: Audit: the Critic Section, Two Reason Codes and the --critic-not-due Flag

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

A critic record that nobody is told about changes nothing. This task makes the audit print a `Critic` section for every epic and turn a missing, invalid or stale record, or a record with an objection, into a `HUMAN_READ_REQUIRED` reason code. The audit result and exit code never change because of the critic.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/dtrp_support.py`
- `tests/test_vint_audit_and_flag_integration.py`
- `tests/test_vint_e2e_acceptance.py`
- `tests/test_dtrp_audit_critic_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/critic_review.py` (new)
- `skills/dev-implementation/resources/scripts/test_audit_epic.py`
- `tests/vint_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The critic informs Gate 5; it does not gate. A model's opinion must never be able to fail a mechanical audit, and a missing opinion must not either.
- The section is added in `main`, not in `build_audit`, because an existing test pins the section list and the reasons that `build_audit` returns; in-process callers keep the contract they have.
- Before the Cross-Model Review converges the code is still changing, so the Pre-Review Gate passes `--critic-not-due` and reports nothing about the critic.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/audit_epic.py` (522 lines): `code_tree_fingerprint` (L343), `build_audit` (L411-L455), `build_report` (L457-L459), `write_audit_receipt` (L462-L472), `main` (L475-L522); new `audit_critic`.
  - `tests/test_vint_audit_and_flag_integration.py`: the `audit` helper (L134-L143), one inserted line.
  - `tests/test_vint_e2e_acceptance.py`: the `audit` helper (L122-L131), one inserted line.
  - `tests/dtrp_support.py`: new `audit_fixture_epic` for the audit fixture epic, appended to the module of `make_design_repo` and `readiness` (Task 03).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `tests/test_vint_audit_and_flag_integration.py`, `tests/test_vint_e2e_acceptance.py`, `tests/test_vint_runner_fixtures.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_task_contract_ergonomics_e2e.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_fpg_english_only_and_ownership.py`, `tests/test_phase2a_validator_parity.py`.
- **Cross-Platform Bridges**: the audit's stdout, quoted in Gate 4 and Gate 5 briefs; `build/quality/epic_audit.json`, whose `reasons` the lifecycle runner reads (Task 11).
- **Target Coverage Threshold**: each state of the critic section, both reason codes and the unchanged result under five critic states and both integrity modes have a test.

### BDD SCENARIOS

Covers: DTRP-HP-08, DTRP-HP-09, DTRP-EC-13, DTRP-AR-06, DTRP-FR-05

```gherkin
Scenario: [DTRP-HP-08] [Tier C - Integration] A current no-objection record adds no reason code
Given the audit fixture epic with a production change and a committed "critic_review.json" with position "no-objection", provider "codex", family "openai", bound to the current code tree
When "audit_epic.py --epic-dir demo --base main" runs
Then the "Critic" section holds the line "position=no-objection provider=codex family=openai (current)"
And the "HUMAN_READ_REQUIRED:" line names neither "critic-concerns" nor "critic-missing"

Scenario: [DTRP-HP-09] [Tier C - Integration] A current concerns record raises critic-concerns with the objection
Given the same epic with a committed record whose position is "concerns" and strongest_objection is "src/calc.py:4 retries forever"
When "audit_epic.py --epic-dir demo --base main" runs
Then the "Critic" section holds "position=concerns provider=codex family=openai (current)" followed by "strongest objection: src/calc.py:4 retries forever"
And the "HUMAN_READ_REQUIRED:" line is "HUMAN_READ_REQUIRED: yes reasons=critic-concerns"
And "build/quality/epic_audit.json" has "reasons" equal to ["critic-concerns"]

Scenario: [DTRP-EC-13] [Tier C - Integration] The audit needs no critic for a documentation-only epic or before review
Given the audit fixture epic whose only non-evidence commit changes "docs/guide.md"
When "audit_epic.py --epic-dir demo --base main" runs
Then the "Critic" section holds a line beginning "not required — no production change in" and no critic reason code is printed
Given the audit fixture epic with a production change and no record
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs
Then the "Critic" section holds exactly "not due (pre-review)" and no critic reason code is printed

Scenario: [DTRP-AR-06] [Tier C - Integration] No critic state changes the audit result
Given the audit fixture epic with a production change and a passing audit
When "audit_epic.py --epic-dir demo --base main" runs with no record, with a current "no-objection" record, with a current "oppose" record, with a stale record and with "--critic-not-due"
Then all five runs exit with the same code and print the same "Result:" line
And the same holds when the quality registry sets "verification_integrity" to "report"

Scenario: [DTRP-FR-05] [Tier C - Integration] An invalid record counts as missing
Given the audit fixture epic with a production change and a committed "critic_review.json" bound to the current code tree whose "family" is "anthropic" while the HLD's Design model is "claude-opus-5-5"
When "audit_epic.py --epic-dir demo --base main" runs
Then the "Critic" section holds a line beginning "invalid — " that names the family "anthropic" and the "HUMAN_READ_REQUIRED:" line names "critic-missing"
When the record is replaced by the text "not json" and the audit runs again
Then the "Critic" section holds a line beginning "invalid — " and the "HUMAN_READ_REQUIRED:" line names "critic-missing"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_audit_critic_integration.py::test_dtrp_hp_09_a_current_concerns_record_raises_critic_concerns_with_the_objection` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_audit_critic_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_audit_epic.py tests/test_vint_audit_and_flag_integration.py tests/test_vint_e2e_acceptance.py tests/test_vint_runner_fixtures.py tests/test_vint_reports_and_briefs_integration.py tests/test_g4t_pre_review_gate.py tests/test_task_contract_ergonomics_e2e.py tests/test_gfhs_end_to_end_acceptance.py tests/test_fpg_english_only_and_ownership.py tests/test_phase2a_validator_parity.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/audit_epic.py tests/dtrp_support.py tests/test_vint_audit_and_flag_integration.py tests/test_vint_e2e_acceptance.py tests/test_dtrp_audit_critic_integration.py && ruff format --check tests/dtrp_support.py tests/test_vint_audit_and_flag_integration.py tests/test_vint_e2e_acceptance.py tests/test_dtrp_audit_critic_integration.py && mypy skills/dev-implementation/resources/scripts/audit_epic.py tests/dtrp_support.py tests/test_vint_audit_and_flag_integration.py tests/test_vint_e2e_acceptance.py tests/test_dtrp_audit_critic_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-08.xml tests/test_dtrp_audit_critic_integration.py` | exit 0; results build/test-results/dtrp-task-08.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`audit_epic.py`)**: `build_audit(root, epic_dir, base, *, require_proof=False)` returns `(sections, failed, reasons)`; `build_report` returns its first two values. `main` prints each section as `### <name>` followed by `- <item>` lines or `None`, then `Result: PASS|FAIL`, then `HUMAN_READ_REQUIRED: <yes|no> reasons=<codes joined by commas|none>`, then `EPIC_AUDIT: result=<PASS|FAIL> human_read=<yes|no>`, and writes `build/quality/epic_audit.json` through `write_audit_receipt`. The file is written at a 120-column width and does not pass `ruff format --check` at HEAD; do not reformat it.
- **Source (pinned behaviour)**: `tests/test_vint_audit_and_flag_integration.py` L715-L721 asserts that the section names of `build_audit` equal a fixed list of nine and that its reasons are empty for a legacy epic. `build_audit`, `build_report` and `human_read_reasons` therefore keep their signatures and return values.
- **New contract — function**: `audit_critic(root, epic_dir, base, *, due=True) -> tuple[list[str], str | None]` returns the items of the `Critic` section and the reason code. With `due=False` it returns `(["not due (pre-review)"], None)`. Otherwise it computes the merge base of `base` and `HEAD` as `build_audit` does and returns `([line, *detail_lines], reason_code)` from `critic_review.evaluate_code_record(root, epic_dir, merge_base)`. Import `critic_review` inside the function.
- **New contract — `main`**: add `--critic-not-due` (store true). After `build_audit` returns, append `("Critic", items)` to the sections and, when the code is not `None`, append it to the reasons, so a critic code always follows `integrity-report-mode`. `failed`, the `Result:` line, the `EPIC_AUDIT:` result and the exit code are computed from `build_audit` alone. `human_read` and the `reasons` of `epic_audit.json` include the critic code.
- **Decision — pre-existing tests**: the two VINT files compare the `HUMAN_READ_REQUIRED:` line of fixtures that change production code and hold no critic record. In each file insert the single line `"--critic-not-due",` into the argument list of the `audit` helper, before `cwd=epic.worktree,`. Do not change or remove an existing line of either file. Those tests keep testing the five older reason codes; the critic states are tested in the new file.
- **New contract — `tests/dtrp_support.py`**: add `audit_fixture_epic(tmp_path, *, production=True, docs_only=False, registry=None)` returning the audit fixture epic of the BDD suite: a `vint_support` fixture epic whose HLD carries `- **Design model**: claude-opus-5-5`, whose task mirrors are done with committed evidence, and for which `audit_epic.py --epic-dir demo --base main --critic-not-due` exits with code 0 and prints `HUMAN_READ_REQUIRED: no reasons=none`. Every audit subprocess of the new tests receives `HOME` and `REAL_HOME` inside `tmp_path`.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] A current `no-objection` record adds no code; a current `concerns` or `oppose` record raises `critic-concerns` and prints the objection (V2) — exit 0, 12 passed
- [x] A missing, stale or invalid record raises `critic-missing`, and an invalid record names its reason (V2) — exit 0, 12 passed
- [x] A documentation-only epic prints `not required`, and `--critic-not-due` prints exactly `not due (pre-review)` with no code (V2) — exit 0, 12 passed
- [x] The exit code and the `Result:` line are identical under five critic states, in `enforce` and in `report` mode (V2) — exit 0, 12 passed
- [x] `build/quality/epic_audit.json` lists the critic code in `reasons` (V2) — exit 0, 12 passed
- [x] Every existing audit suite passes, with one inserted line in each of the two VINT helpers (V3) — exit 0, 236 passed, 10 subtests passed
- [x] Lint and type checks pass on all five files and the format check passes on the four test files (V4) — exit 0, ruff clean, 4 files formatted, mypy no issues in 5 files
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 12 passed, build/test-results/dtrp-task-08.xml

## Dependencies & Blockers

- Blocked by [Task 06](task_06_critic_core.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/audit_epic.py`, `tests/dtrp_support.py` and the two VINT test files; delete `tests/test_dtrp_audit_critic_integration.py`.

---
id: "task_10_registration_and_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "claim_evidence_rules"
dueDate: null
created: "2026-12-27T00:00:00Z"
modified: "2026-12-27T19:35:06Z"
completedAt: "2026-12-27T19:35:06Z"
labels: ["feature", "docs"]
order: "a10"
review_tier: "full"
---

# Task 10: Registration, Change Log and the Whole Way

Epic: [claim_evidence_rules](../../epic/claim_evidence_rules/claim_evidence_rules.md)

## Requirement Analysis

The new test files are not part of the full check yet, and the change log says nothing about this epic.

1. **Registration**: section 71 of `scripts/verify.sh` runs the eight test files of this epic.
2. **Change log**: the section `Unreleased` names the changed messages, the new manifest field, the rules and the result of the measurement.
3. **The whole way**: one test goes through `render`, readiness, the brief, the safe runner and the gate in one repository.

## Files

Allowed files:
- `scripts/verify.sh`
- `CHANGELOG.md`
- `tests/test_cer_end_to_end_integration.py` (new)

Read-only context:
- `.devtool/epic/claim_evidence_rules/claim_evidence_rules.md`
- `.devtool/epic/claim_evidence_rules/bdd_scenarios.md`
- `.devtool/epic/claim_evidence_rules/2026-12-27-claim-evidence-rules-design.md`
- `tests/test_g4t_verify_flags.py`
- `tests/test_gmt_end_to_end_integration.py`
- `evals/results/2026-12-27-claim-evidence-rules/report.md` (new)
- `tests/test_cer_scenarios_integration.py` (new)
- `tests/test_cer_render_integration.py` (new)
- `tests/test_cer_downstream_tests_integration.py` (new)
- `tests/test_cer_limit_messages_integration.py` (new)
- `tests/test_cer_briefs_integration.py` (new)
- `tests/test_cer_design_texts_integration.py` (new)
- `tests/test_cer_work_texts_integration.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- This is the last task, because only now all test files exist. `tests/test_g4t_verify_flags.py` fails until each one is registered.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run` and no `<profile>-cli` alias.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `acf7203a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/verify.sh`: the list of suites, behind the last entry of section 70 (`L993-L1003`)
  - `CHANGELOG.md`: section `## Unreleased` (`L11-L40`)
- **Downstream Callers**: `scripts/verify.sh` runs at Gate 4 and before a release. Suites: `tests/test_g4t_verify_flags.py`, `tests/test_ghc_docs_and_rules.py`, `tests/test_gmt_end_to_end_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: CER-ST-03, CER-ST-04, CER-AR-03

```gherkin
Scenario: [CER-ST-03] [Tier C - Integration] one epic shows each changed message from render to the gate
Given a repository with the demo epic, a hand-written card with its label, a test script that the kit cannot read, and a command that runs too long
When render, readiness, the brief for the first task, the safe runner and the epic gate run one after the other
Then render names the kept card and exits 0, readiness names the same card and exits 1, the brief names the file under ".devtool/epic/", the safe runner exits 124 with the command for more time, and the gate prints one "GATE_NOTE:" line and keeps the verdict "PASS"

Scenario: [CER-ST-04] [Tier C - Integration] the epic is registered for every full run and announced
Given the files "scripts/verify.sh" and "CHANGELOG.md"
When a test reads them
Then every file "tests/test_cer_*_integration.py" of git is an entry of section "71", and the section "Unreleased" of the change log names "test_suite_capabilities", "GATE_NOTE" and "render"

Scenario: [CER-AR-03] [Tier C - Integration] the longer rules keep every link and every size limit
Given the skill files that this epic changes
When a test resolves their relative links with anchors and counts the words of "skills/dev-implementation/SKILL.md"
Then each link leads to an existing file and heading, the count is at most 4470, and the frontmatter of each "SKILL.md" has exactly the keys "name" and "description"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_end_to_end_integration.py::test_cer_st_04_the_epic_is_registered_for_every_full_run_and_announced` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_end_to_end_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_verify_flags.py tests/test_ghc_docs_and_rules.py tests/test_gmt_end_to_end_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_scenarios_integration.py tests/test_cer_render_integration.py tests/test_cer_downstream_tests_integration.py tests/test_cer_limit_messages_integration.py tests/test_cer_briefs_integration.py tests/test_cer_design_texts_integration.py tests/test_cer_work_texts_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 skills/doc_quality_check/resources/scripts/check_document.py CHANGELOG.md` | exit 0 | — |
| V6 | TIER-B | `ruff check tests/test_cer_end_to_end_integration.py && ruff format --check tests/test_cer_end_to_end_integration.py && mypy --ignore-missing-imports --follow-imports=silent tests/test_cer_end_to_end_integration.py && bash -n scripts/verify.sh` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/cer-task-10.xml tests/test_cer_end_to_end_integration.py` | exit 0; results build/test-results/cer-task-10.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (section 71)**: one entry for each of the eight files `tests/test_cer_*_integration.py`, in the form `("71", "pytest", "<file>", 20, <bool>)` of section 70. The last field is `True` for the two text suites and the end-to-end suite, which read the working tree. The comment above the entries gives the title `Claim Evidence Rules`. When another session has taken the number 71, the next free number is used.
- **New contract (`CHANGELOG.md`)**: entries in the existing section `## Unreleased`, in the style of the entries there. Under `### Changed`: the rules in the skills with the numbers of the report (how many rules were better, without a difference, and without a case), `test_suite_capabilities`, the line `GATE_NOTE`, the briefs. Under `### Fixed`: `render` keeps the cards of a person, downstream tests come from git, the messages of the safe runner. It says that no gate became stricter, except that a wrong value of the new field is refused. No version number changes.
- **New contract (`CER-ST-03`)**: one test function with the steps in the order of the scenario, each started as a program: `sync_task_status.py render`, `check_epic_readiness.py`, `resume_context.py --emit-prompt brief`, `safe_command_runner.py`, `verify_polyglot_registry.py --profile epic --execute --compact`.
- **New contract (`CER-AR-03`)**: the list of the changed skill files stands in the test. A link leads somewhere when the file exists and, with an anchor, when the file has a heading that gives this anchor. Files with the ending `.vi.md` are never opened.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_cer_st_03_...`) and in its docstring (`[CER-ST-03] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it. Each `assert` that proves the scenario has a message, so that a failure prints `AssertionError`. The module under test is imported inside the test function or a fixture, never at the top of the test file. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. Mail addresses in tests use the reserved domains only.

## Definition of Done

- [x] All eight suites run in section 71 of the full check (V2, V3) — V2 exit 0, 3 passed (CER-ST-04 reads the 8 entries of section 71, flag `True` for the design-texts, work-texts and end-to-end suites); V3 exit 0, 31 passed (includes `test_g4t_verify_flags.py`)
- [x] The change log names the new field, the note, `render` and the result of the measurement (V2, V5) — V2 exit 0, 3 passed (CER-ST-04 finds `test_suite_capabilities`, `GATE_NOTE`, `render` and the report numbers: 6 cases, 3 runs, 5 better, 18 no difference, 0 worse, 4 without a case); V5 exit 0, 1 document, 0 findings
- [x] One repository shows each changed message, and every exit code is the one of before (V2) — V2 exit 0, 3 passed; CER-ST-03: `render` exit 0 with the `Kept:` line, readiness exit 1 naming the card, brief names the file under `.devtool/epic/`, safe runner exit 124 with the command for more time, gate exit 0 with one `GATE_NOTE:` line and `GATE_VERDICT: PASS`, no agent stand-in started
- [x] Every link of the changed skill files leads somewhere, and the size limits hold (V2) — V2 exit 0, 3 passed; CER-AR-03 checks 17 changed skill files; `skills/dev-implementation/SKILL.md` has 4460 words (limit 4470); each `SKILL.md` has exactly the keys `name` and `description`
- [x] The suites of the epic pass together (V4) — V4 exit 0, 27 passed (the seven other `tests/test_cer_*_integration.py` files)
- [x] Each new test of a RED row failed on the code before the change, for the reason that the task describes (V1) — V1 exit 1 at HEAD `9842f6f4` with `scripts/verify.sh` and `CHANGELOG.md` as committed: `AssertionError: section 71 of verify.sh does not hold the eight suites`
- [x] The static checks pass on the files of this task (V6) — V6 exit 0: `ruff check` clean, `ruff format --check` 1 file formatted, `mypy` no issues in 1 source file, `bash -n scripts/verify.sh` clean
- [x] The 3 assigned scenarios pass with a fresh JUnit report at `build/test-results/cer-task-10.xml` (V7) — V7 exit 0, 3 passed; report has 3 testcases, 0 failures, 0 errors, 0 skipped

## Dependencies & Blockers

- Blocked by: [Task 09](../../epic/claim_evidence_rules/task_09_new_text_runs_and_report.md)

## References & Rollback

- Reference HLD: [claim_evidence_rules.md](../../epic/claim_evidence_rules/claim_evidence_rules.md)
- Reference BDD: [bdd_scenarios.md](../../epic/claim_evidence_rules/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

---
id: "task_08_registration_and_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "gate_parity_round2"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T07:12:22Z"
completedAt: "2026-12-25T07:12:22Z"
labels: ["test", "docs"]
order: "a08"
review_tier: "full"
---

# Task 08: Registration and Acceptance

Epic: [gate_parity_round2](../../epic/gate_parity_round2/gate_parity_round2.md)

## Requirement Analysis

The parts are tested one by one in the earlier tasks. This task proves that they fit together, registers the eight suites and writes the change log:

1. **End to end**: an epic with a red base names an owner, repairs the check, passes the full gate, is reviewed, completed and landed, and leaves a green result for the next epic.
2. **`scripts/verify.sh`**: section `66` with the eight suites of this epic.
3. **`CHANGELOG.md`**: the entry under `Unreleased`, with what a project has to do after the update.

## Files

Allowed files:
- `scripts/verify.sh`
- `CHANGELOG.md`
- `tests/test_gpr_end_to_end_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_parity_round2/gate_parity_round2.md`
- `.devtool/epic/gate_parity_round2/bdd_scenarios.md`
- `.devtool/epic/gate_parity_round2/2026-12-25-gate-parity-round2-design.md`
- `skills/quality_check/resources/scripts/base_gate.py` (new)
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`
- `skills/dev-implementation/resources/scripts/check_bdd_traceability.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/gpr_support.py` (new)
- `tests/test_g4t_pre_review_gate.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The end-to-end scenarios use the commands as a person or an agent would, not the Python functions.
- Four of the five scenarios already pass when this task starts, because they test earlier tasks together. `GPR-AR-08` is the one that fails first, so it carries the `RED` row.
- `tests/test_g4t_verify_flags.py` fails while a tracked suite is not registered. It runs here and not in the earlier tasks.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `0689f829`; an earlier task may have moved them, the symbol names stay):
  - `scripts/verify.sh` (`L905-L948`): the list of suites, where the section goes after section `65` at `L932`; the list of timing-sensitive suites (`L943`) does not change.
  - `CHANGELOG.md`: `## Unreleased` (`L11-L68`), which already holds the entries of earlier epics: introduction `L13`, `### Added` `L15`, `### Changed` `L32`, `### Fixed` `L47`, `### After updating` `L63`.
- **Downstream Callers**: `scripts/verify.sh` runs before a release. Suites: the ones in the row V3. Other acceptance suites check that their own entries are in the list; the full verification at Stage 4 runs them.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GPR-HP-08, GPR-EC-08, GPR-ST-08, GPR-AR-08, GPR-FR-08

```gherkin
Scenario: [GPR-HP-08] [Tier C - Integration] an epic repairs a red base and leaves a green one behind
Given the audited epic before its task is done, in a repository whose check "test" fails until "src/app.py" holds "VALUE = 2" and counts its runs
When "base-gate run --epic-dir demo" runs, the HLD gains "Base gate owner: python:test -> task_01", "base-gate show --epic-dir demo" runs, the task repairs the file and is done, an epic run passes, the receipt is marked with "--mark-pre-review-complete", a recorded review follows, "--finalize-pre-review --epic-dir demo" completes the receipt, and "integrate_branch.py land --allow-open-epic demo" lands the branch
Then the first command exits 1 and the second exits 0 with "BASE_GATE: RED python:test (owner task_01)", the landing exits 0 with "base_gate" equal to "base-gate: stored", and "base-gate show" afterwards prints "BASE_GATE: PASS" while the counter did not change after the epic run

Scenario: [GPR-EC-08] [Tier C - Integration] a repeated report still shows a second test with the same ID
Given a JUnit report with three repeats each of "test_demo_hp_01_x" and "test_demo_hp_01_y", written as "[1]", "[2]" and "[3]" behind the names
When "check_bdd_traceability.py tests --results" reads it
Then it exits 1 and prints "DEMO-HP-01: duplicate scenario ID tagged on 2 distinct test cases"

Scenario: [GPR-ST-08] [Tier C - Integration] the next epic starts from the stored result in its own worktree
Given a quality repository with a counting check, a stored PASS, and a linked git worktree on a new branch "epic/next"
When "base-gate run" runs in the linked worktree, and then "base-gate run --force" runs there
Then both exit 0 with "BASE_GATE: PASS", the counter does not change in the first run and grows by one line in the second, and the store still holds one JSON file

Scenario: [GPR-AR-08] [Tier C - Integration] the new suites are registered and the change log names every change
Given "scripts/verify.sh" and "CHANGELOG.md" of the repository
When the test reads the suite list and the section "Unreleased"
Then the list holds every tracked file "tests/test_gpr_*.py" once with the section "66", and the section names "base-gate", "--mark-pre-review-complete", "--finalize-pre-review", "--repeat-each", "(delete)", "base_behind", "R11" and "Base gate owner:"

Scenario: [GPR-FR-08] [Tier C - Integration] a failure that only the full profile sees is found before the review
Given the epic branch in a quality repository whose check "test_coverage" fails and is in the profile "epic" but not in "pr"
When a run with "--profile pr" and then an epic run execute, and "run_external_review.py run --epic-dir demo --base main" starts with a stub reviewer
Then the first exits 0, the second does not and leaves no epic receipt, and the review exits 2 without starting the reviewer
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_end_to_end_integration.py::test_gpr_ar_08_the_new_suites_are_registered_and_the_change_log_names_every_change` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_end_to_end_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_verify_flags.py tests/test_gpr_base_gate_integration.py tests/test_gpr_evidence_rules_integration.py tests/test_gpr_pre_review_receipt_integration.py tests/test_gpr_task_checks_integration.py tests/test_gpr_runner_order_integration.py tests/test_gpr_readiness_and_landing_integration.py tests/test_gpr_docs_contract_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_gpr_end_to_end_integration.py && ruff format --check tests/test_gpr_end_to_end_integration.py && mypy tests/test_gpr_end_to_end_integration.py --ignore-missing-imports --follow-imports=silent && bash -n scripts/verify.sh && python3 skills/doc_quality_check/resources/scripts/check_document.py CHANGELOG.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gpr-task-08.xml tests/test_gpr_end_to_end_integration.py` | exit 0; results build/test-results/gpr-task-08.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`scripts/verify.sh`)**: the comment `# 66. Gate Parity, Round 2 suites` and eight tuples `("66", "pytest", "tests/test_gpr_<name>_integration.py", 20, <bool>)` for `base_gate`, `evidence_rules`, `pre_review_receipt`, `task_checks`, `runner_order`, `readiness_and_landing`, `docs_contract` and `end_to_end`. The last field is `True` for `docs_contract` and `end_to_end`, and `False` for the others. The list of timing-sensitive suites does not change.
- **New contract (`CHANGELOG.md`)**: one sentence more in the introduction of `## Unreleased`, and new entries under its existing headings `### Added`, `### Changed`, `### Fixed` and `### After updating`, in the style of the entries there. No existing entry changes, and no heading is added. The section names `base-gate`, `--mark-pre-review-complete`, `--finalize-pre-review`, `--repeat-each`, `(delete)`, `base_behind`, `R11` and `Base gate owner:`. `After updating` gains one paragraph that says: the gate before the review takes the time of the full profile; a base that is red today stops the next epic until a task owns the check; a `pr` receipt no longer admits a review; after a review without code changes `--finalize-pre-review --epic-dir <name>` completes the receipt, and a rebind does not; epics past Gate 2 are not asked for `--repeat-each`. The version in the plugin manifests does not change.
- **New contract (`GPR-AR-08`)**: the test compares the entries of section `66` with the files `tests/test_gpr_*_integration.py` on disk, so that it also sees a file that is not committed yet, and reads the change log between `## Unreleased` and the next `## ` heading.
- **New contract (`GPR-HP-08`)**: the check counts its runs in a file outside the repository, so that the count changes neither the code key nor the working tree. The epic comes from `audited_epic` with `done=False` and is finished with `finish_task`, because the command that completes the receipt runs the real audit. Its task is then done and the epic is not closed, so the landing passes `--allow-open-epic demo`. The review comes from `record_review`, and the proof receipt is written as in `tests/gpr_support.py`.
- **New contract (`GPR-ST-08`)**: the linked worktree is created with `git worktree add` inside `tmp_path`, and the test counts the files of `d3nexus/base-gate/` in the common git directory.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gpr_hp_08_...`) and in its docstring (`[GPR-HP-08] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] An epic repairs a red base, lands and leaves `BASE_GATE: PASS` without another run (V2) — `test_gpr_hp_08_...` passed in V2 (exit 0, 5 passed); counter unchanged after the epic run
- [x] The next worktree reuses the stored result, and `--force` runs the checks again (V2) — `test_gpr_st_08_...` passed in V2 (exit 0, 5 passed)
- [x] A failure that only the full profile sees is found before a reviewer starts (V2) — `test_gpr_fr_08_...` passed in V2 (exit 0, 5 passed)
- [x] A repeated report with a second test for one ID is still refused (V2) — `test_gpr_ec_08_...` passed in V2 (exit 0, 5 passed)
- [x] Section `66` lists the eight suites once each, and the change log names every change (V2, V3) — `test_gpr_ar_08_...` failed in RED (V1 exit 1), passed in V2 (exit 0, 5 passed); V3 exit 0
- [x] The other suites of this epic and the flag test of `verify.sh` pass (V3) — V3 exit 0; 9 files, none failed
- [x] The static checks, `bash -n` and `check_document.py` pass (V4) — ruff check, ruff format --check and mypy exit 0; bash -n exit 0; `checked 1 documents, 0 findings`
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/gpr-task-08.xml` (V5) — exit 0, 5 passed; JUnit: tests=5 failures=0 errors=0 skipped=0

## Dependencies & Blockers

- Blocked by: [Task 07](../../epic/gate_parity_round2/task_07_skill_texts.md)

## References & Rollback

- Reference HLD: [gate_parity_round2.md](../../epic/gate_parity_round2/gate_parity_round2.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_parity_round2/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

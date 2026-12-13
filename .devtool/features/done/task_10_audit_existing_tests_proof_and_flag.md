---
id: "task_10_audit_existing_tests_proof_and_flag"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T08:58:30Z"
completedAt: "2026-12-13T08:58:30Z"
labels: ["quality_gate", "audit"]
order: "a10"
review_tier: "full"
---

# Task 10: Audit Existing-Test Modifications and the Proof Receipt, and Print the Human-Read Flag

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

The audit is the authority for the existing-test lock, because it sees the whole epic range including review-fix commits. This task adds the `Existing tests` and `Negative proof` sections, the computed `HUMAN_READ_REQUIRED:` line, the `EPIC_AUDIT:` verdict line and the audit receipt that the Gate 5 report reads.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/test_vint_audit_and_flag_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (new)
- `tests/vint_support.py` (new)
- `skills/dev-implementation/resources/scripts/test_audit_epic.py`
- `tests/test_fpg_english_only_and_ownership.py`
- `tests/test_phase2a_validator_parity.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Every trigger of the flag is computed from git and receipts. None is a judgement, so the line means the same thing on every epic.
- The flag is `yes` for an authorised amendment too. Authorisation makes the change legitimate; it does not make it unnecessary to read.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/audit_epic.py` (374 lines): `audit_evidence` (L111-L174), `audit_protected` (L175-L197), `grader_text` (L198-L206), `build_report` (L299-L331), `main` (L333-L371); new `audit_existing_tests`, `audit_negative_proof`, `human_read_reasons`, `build_audit`.
  - `tests/test_vint_audit_and_flag_integration.py` (new).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_task_contract_ergonomics_e2e.py`, `tests/test_fpg_english_only_and_ownership.py`, `tests/test_phase2a_validator_parity.py`.
- **Cross-Platform Bridges**: the audit's stdout quoted in Gate 4 and Gate 5 briefs; `build/quality/epic_audit.json`, read by Task 11.
- **Target Coverage Threshold**: each reason code, both item forms of `Existing tests` and each `Negative proof` state have a test.

### BDD SCENARIOS

Covers: VINT-HP-03, VINT-HP-04, VINT-EC-12, VINT-ST-02, VINT-ST-05, VINT-ST-06

```gherkin
Scenario: [VINT-HP-03] [Tier C - Integration] An (amend) bullet authorises a changed assertion and raises the flag
Given "tests/test_legacy.py" exists at the merge base asserting status == 500
And task "task_02_status" lists "- `tests/test_legacy.py` (amend) — BDD-7 changes the status from 500 to 401" under Allowed files
And the epic branch changes that assertion to status == 401
When "audit_epic.py --epic-dir demo --base main" runs
Then the "### Existing tests" section contains "tests/test_legacy.py — amended, authorised by task_02_status: BDD-7 changes the status from 500 to 401"
And stdout contains "Result: PASS" and "HUMAN_READ_REQUIRED: yes reasons=existing-tests-amended"

Scenario: [VINT-HP-04] [Tier C - Integration] A clean epic yields a negative flag
Given the fixture epic adds only a new source file and a new test file, touches no protected path, and has a PASS proof receipt with every row PROVEN
When "audit_epic.py --epic-dir demo --base main --require-proof" runs
Then it exits with code 0 and the "### Existing tests" section body is "None"
And the last two stdout lines are "HUMAN_READ_REQUIRED: no reasons=none" and "EPIC_AUDIT: result=PASS human_read=no"
And "build/quality/epic_audit.json" has "result" "PASS", "human_read" false, "reasons" [] and "head_sha" equal to HEAD

Scenario: [VINT-EC-12] [Tier C - Integration] An exempt task raises the flag only when it changed source
Given epic A whose only task is exempt and changed "src/core.py"
And epic B whose only task is exempt and changed only "docs/guide.md"
When "audit_epic.py" runs for each epic with a PASS proof receipt
Then epic A prints "HUMAN_READ_REQUIRED: yes reasons=unproven-production-change"
And epic B prints "HUMAN_READ_REQUIRED: no reasons=none"

Scenario: [VINT-ST-02] [Tier C - Integration] An (amend) bullet added after task creation is disclosed
Given task "task_02_status" was committed without an (amend) bullet
And a later commit adds "- `tests/test_legacy.py` (amend) — BDD-7 changes the status from 500 to 401" to its Allowed files
When "audit_epic.py --epic-dir demo --base main" runs
Then the "### Grader amendments" section contains "task_02_status: amended since creation" and a diff line starting with "+`tests/test_legacy.py` (amend)"

Scenario: [VINT-ST-05] [Tier C - Integration] A review-fix commit that edits a pre-existing test is caught by the audit
Given every task of the fixture epic is done and none lists an (amend) bullet
And a commit titled "[DEMO] Fix review finding" that touches no evidence file deletes one assertion from pre-existing "tests/test_legacy.py"
When "audit_epic.py --epic-dir demo --base main" runs
Then it exits with code 1 and the "### Existing tests" section contains "tests/test_legacy.py — unauthorised (changed-lines)"

Scenario: [VINT-ST-06] [Tier C - Integration] A missing receipt fails the audit only when the proof is required
Given the fixture epic has no "build/quality/negative_proof.json"
When "audit_epic.py --epic-dir demo --base main" runs with and without "--require-proof"
Then with the flag it exits with code 1 and the "### Negative proof" section contains "missing receipt"
And without the flag it exits with code 0 and the section contains "not run"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_audit_and_flag_integration.py::test_vint_st_05_review_fix_commit_editing_existing_test_fails_audit` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_audit_and_flag_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_audit_epic.py tests/test_g4t_pre_review_gate.py tests/test_task_contract_ergonomics_e2e.py tests/test_fpg_english_only_and_ownership.py tests/test_phase2a_validator_parity.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/audit_epic.py tests/test_vint_audit_and_flag_integration.py && ruff format --check tests/test_vint_audit_and_flag_integration.py && mypy skills/dev-implementation/resources/scripts/audit_epic.py tests/test_vint_audit_and_flag_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-10.xml tests/test_vint_audit_and_flag_integration.py` | exit 0; results build/test-results/vint-task-10.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/audit_epic.py`)**: `build_report` returns `(sections, failed)`; `main` prints each section as `### <name>` followed by `- <item>` lines or `None`, then `Result: PASS|FAIL`. `task_commits` are the commits that touch `<epic_path>/evidence/`. `grader_text` renders each `Allowed files` entry as its pattern plus ` (new)`. The file is written at a 120-column width and does not pass `ruff format --check` at HEAD; do not reformat it.
- **New contract — command line**: add `--require-proof` (store true). New function `build_audit(root, epic_dir, base, *, require_proof=False)` returns `(sections, failed, reasons)` and holds the whole report logic. `build_report(root, epic_dir, base)` keeps its signature and its two-value return `(sections, failed)` and delegates to `build_audit` with `require_proof=False`, dropping `reasons`; its two pre-existing callers in `tests/` are not changed (HLD SE-23). `main` calls `build_audit`.
- **New contract — section order**: `Evidence`, `Legacy tasks`, `Protected paths`, `Anti-stub check`, `Existing tests`, `Negative proof`, `Grader amendments`, `Commits outside tasks`, `Gate 5 items`.
- **New contract — `Existing tests`**: `existing_test_modifications(root, <merge-base of base and HEAD>, "HEAD")`. A change is authorised when a task mirror at HEAD has an `Allowed files` entry with `amend=True` whose pattern equals the path. Items: `<path> — amended, authorised by <task_stem>: <reason>` or `<path> — unauthorised (<kind>)`. An unauthorised item fails the audit in `enforce` mode.
- **New contract — `Negative proof`**: read `build/quality/negative_proof.json`.
  - Absent or unreadable: item `missing receipt` with `--require-proof`, which fails in `enforce` mode; item `not run` without the flag.
  - Present: compare `code_tree_sha` with `compute_code_tree_fingerprint(root)`, `merge_base_sha` with the merge base, and `rows_digest` with `prove_epic_tests.rows_digest(prove_epic_tests.collect_units(root, epic_dir))`. The first mismatch gives the item `stale receipt (<key>)`, which fails in `enforce` mode with `--require-proof`.
  - Otherwise the items are one line `status=<status> mode=<mode>` followed by every row that is not `PROVEN` as `<task> <row> <STATUS> <detail>`. A status other than `PASS` fails in `enforce` mode with `--require-proof`.
  - Import `prove_epic_tests` inside this function, not at module top, because that module imports `audit_epic`.
- **New contract — evidence**: in `audit_evidence`, a recorded RED row whose `exit` is 126 or 127 (`task_contract.red_command_could_not_run`) is reported as `<stem> <row id>: RED command could not run (exit <n>)` and fails the audit in `enforce` mode. `grader_text` renders ` (amend) — <reason>` after the pattern for entries with `amend=True`.
- **New contract — reasons**, a list in this fixed order:
  - `existing-tests-amended`: `Existing tests` has any item.
  - `protected-paths-changed`: `Protected paths` has an item for a path that does not start with `.devtool/`.
  - `unproven-production-change`: the receipt has a row with status `UNPROVABLE`; or a task whose row is `EXEMPT` changed, in its task commits, a path that is in the receipt's `revert_set` and does not end in `.md`, `.mdx`, `.rst`, `.txt` or `.adoc`.
  - `out-of-scope-fix`: a commit outside `task_commits` changed a path outside `.devtool/` that no `Allowed files` pattern of any task matches.
  - `integrity-report-mode`: the mode is `report` and at least one check above would have failed the audit in `enforce` mode.
- **New contract — output**: after the unchanged `Result:` line print `HUMAN_READ_REQUIRED: <yes|no> reasons=<codes joined by commas|none>` and then, as the last line, `EPIC_AUDIT: result=<PASS|FAIL> human_read=<yes|no>`. Write `build/quality/epic_audit.json` with `schema` 1, `head_sha`, `code_tree_sha` (`compute_code_tree_fingerprint(root)`, which the final report uses to decide whether the receipt is current), `epic_dir`, `result`, `human_read` (boolean), `reasons` (list) and `require_proof` (boolean). The exit code rule is unchanged: 1 when the audit failed, 2 on a usage error.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] An unauthorised change to a pre-existing test fails the audit, including one made by a commit outside the task commits; an `(amend)` bullet authorises it and names the task and reason (V2) — exit 0, 46 passed (ST-05 exit 1 + HP-03 amended)
- [x] `Negative proof` reports `missing receipt`, `not run`, `stale receipt (<key>)` and non-`PROVEN` rows as specified (V2) — exit 0, 46 passed
- [x] Each of the five reason codes is produced by its trigger and a clean epic prints `HUMAN_READ_REQUIRED: no reasons=none` (V2) — exit 0, 46 passed
- [x] A late `(amend)` bullet appears under `Grader amendments` (V2) — exit 0, 46 passed (ST-02)
- [x] `report` mode never fails on the new checks and raises `integrity-report-mode` (V2) — exit 0, 46 passed
- [x] `build/quality/epic_audit.json` matches the printed lines (V2) — exit 0, 46 passed
- [x] Existing audit suites pass (V3) — exit 0, 96 passed, 10 subtests passed
- [x] Lint and type checks pass on both files and the format check passes on the new test file (V4) — exit 0, ruff clean, mypy no issues in 2 files, 1 file already formatted
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 46 passed, build/test-results/vint-task-10.xml

## Dependencies & Blockers

- Blocked by [Task 03](../../epic/verification_integrity/task_03_amend_grammar_and_existing_test_detector.md) and [Task 07](../../epic/verification_integrity/task_07_prove_epic_tests_classification.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/audit_epic.py` and delete `tests/test_vint_audit_and_flag_integration.py`.

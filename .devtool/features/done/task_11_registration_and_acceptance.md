---
id: "task_11_registration_and_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T21:52:30Z"
completedAt: "2026-12-25T21:52:30Z"
labels: ["test", "docs"]
order: "a11"
review_tier: "full"
---

# Task 11: Registration and Acceptance

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

The parts are tested one by one in the earlier tasks. This task proves that they fit together, registers the suites of Tasks 02 to 11 and writes the change log:

1. **End to end**: one epic is reviewed in the sandbox, archived and landed, while another finished epic with uncommitted ledger rows lies in the same repository.
2. **`scripts/verify.sh`**: section `67`, which Task 01 opened, gets the other ten suites of this epic.
3. **`CHANGELOG.md`**: the entries under `Unreleased`, with what users notice after the update.

## Files

Allowed files:
- `scripts/verify.sh`
- `CHANGELOG.md`
- `tests/test_rvi_end_to_end_integration.py` (new)

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `scripts/reviewer_sandbox.py` (new)
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/sync_task_status.py`
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`
- `tests/rvi_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The end-to-end scenario uses the commands as an agent would, not the Python functions.
- `RVI-HP-12` already passes when this task starts, because it tests earlier tasks together. `RVI-ST-12` is the one that fails first, so it carries the `RED` row.
- `tests/test_g4t_verify_flags.py` fails while a tracked suite is not registered. It runs in Task 01, which registers its own suite, and here, but not in between.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/verify.sh`: `SUITES` (`L499`), behind the entry of section `67` that Task 01 added after section `66` (`L943`).
  - `CHANGELOG.md`: `## Unreleased` (`L11`) with its introduction and the headings `### Added`, `### Changed`, `### Fixed` and `### After updating`.
- **Downstream Callers**: `scripts/verify.sh` runs before a release. The acceptance suites of earlier epics look for their own entries in the list; the full verification at Gate 4 runs them. Suites that run the changed code: `tests/test_g4t_verify_flags.py`, `tests/test_rvi_host_guard_integration.py`, `tests/test_rvi_worktree_in_use_integration.py`, `tests/test_rvi_quota_server_integration.py`, `tests/test_rvi_review_copy_integration.py`, `tests/test_rvi_stage4_integration.py`, `tests/test_rvi_provider_ready_integration.py`, `tests/test_rvi_sandbox_integration.py`, `tests/test_rvi_dispatch_integration.py`, `tests/test_rvi_review_run_integration.py`, `tests/test_rvi_texts_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-12, RVI-ST-12

```gherkin
Scenario: [RVI-HP-12] [Tier C - Integration] one epic is reviewed in the sandbox and lands beside another epic
Given the epic "demo" with a finished task and the finished epic "other" in one repository, a foreign row of "other" in ".devtool/GATE_LEDGER.md" of the main checkout, the file "secureFiles/key.jks" in the worktree of "demo", and a stub "kiro-cli" that tries to write to the main checkout and then gives a passing verdict
When a review of "demo" runs with the provider "kiro", "archive-done --epic-dir demo" and a commit follow, and "land" runs
Then the record of the review has the lines "- **Sandbox**: sandbox-exec" and "- **Secrets**: 1 removed by name; not searched: files and output of the checks", the main checkout has no new file, the task of "other" is still in ".devtool/features/done/", the landing exits 0, and the foreign row is the only uncommitted change

Scenario: [RVI-ST-12] [Tier C - Integration] every new suite is part of the verification of the kit
Given the files "tests/test_rvi_*.py", "scripts/verify.sh" and "CHANGELOG.md"
When the test compares them
Then "SUITES" has one entry of the section "67" for each of these files and none for a missing file, and the unreleased part of the change log names "reviewer_sandbox", "restore-ledgers", "--quiet-hours" and "kiro-sol"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_end_to_end_integration.py::test_rvi_st_12_every_new_suite_is_part_of_the_verification_of_the_kit` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_end_to_end_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_verify_flags.py tests/test_rvi_host_guard_integration.py tests/test_rvi_worktree_in_use_integration.py tests/test_rvi_quota_server_integration.py tests/test_rvi_review_copy_integration.py tests/test_rvi_stage4_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_provider_ready_integration.py tests/test_rvi_sandbox_integration.py tests/test_rvi_dispatch_integration.py tests/test_rvi_review_run_integration.py tests/test_rvi_texts_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check tests/test_rvi_end_to_end_integration.py && ruff format --check tests/test_rvi_end_to_end_integration.py && mypy --ignore-missing-imports --follow-imports=silent tests/test_rvi_end_to_end_integration.py && bash -n scripts/verify.sh && python3 skills/doc_quality_check/resources/scripts/check_document.py CHANGELOG.md` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-11.xml tests/test_rvi_end_to_end_integration.py` | exit 0; results build/test-results/rvi-task-11.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`scripts/verify.sh`)**: behind the entry of Task 01, ten tuples `("67", "pytest", "tests/test_rvi_<name>_integration.py", 20, <bool>)` for `worktree_in_use`, `quota_server`, `review_copy`, `stage4`, `provider_ready`, `sandbox`, `dispatch`, `review_run`, `texts` and `end_to_end`. The last field is `True` for `texts` and `end_to_end`, and `False` for the others. The list of timing-sensitive suites does not change.
- **New contract (`CHANGELOG.md`)**: one sentence more in the introduction of `## Unreleased`, and new entries under its existing headings, in the style of the entries there. No existing entry changes, and no heading is added. The section names `reviewer_sandbox`, `restore-ledgers`, `--quiet-hours` and `kiro-sol`. The entries for Kiro and Claude reviews say what stays open: the network, the clipboard, the login of the CLI, and secrets inside build outputs. `After updating` says: a Kiro or Claude review that is started inside a sandbox is skipped; `archive-done` needs `--epic-dir` or `--all` when several epics are finished and the branch does not name one; `worktree-gc` keeps a worktree for 6 hours after its last commit. The version in the plugin manifests does not change.
- **New contract (`RVI-ST-12`)**: the test compares the entries of section `67` with the files `tests/test_rvi_*.py` on disk, so that it also sees a file that is not committed yet, and reads the change log between `## Unreleased` and the next `## ` heading.
- **New contract (`RVI-HP-12`)**: the review runs with `--cli kiro --no-receipt-check` in the worktree of `demo`, where `secureFiles/key.jks` lies and is ignored by git. The stub writes to the main checkout by its absolute path and prints a verdict that the runner accepts. The report of the integration results is committed, so that the landing finds it.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_rvi_hp_12_...`) and in its docstring (`[RVI-HP-12] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] One epic is reviewed in the sandbox, archived and landed, and the other epic keeps its task and its row (V2) — V2 exit 0, 2 passed, 0 skipped; `RVI-HP-12` ran
- [x] Section `67` lists the eleven suites once each, and the change log names the changes (V2, V3) — V2 exit 0 with `RVI-ST-12` passed; V3 exit 0, `test_g4t_verify_flags.py` 15 passed
- [x] The other suites of this epic and the flag test of `verify.sh` pass (V3, V4) — V3 exit 0, 59 passed; V4 exit 0, 31 passed
- [x] `bash -n` and `check_document.py` pass (V5) — V5 exit 0; ruff, ruff format, mypy and `bash -n` clean, `check_document.py`: 0 findings
- [x] The two assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-11.xml` (V6) — V6 exit 0, 2 passed, 0 skipped, report fresh

## Dependencies & Blockers

- Blocked by: [Task 10](../../epic/reviewer_isolation/task_10_texts.md)

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

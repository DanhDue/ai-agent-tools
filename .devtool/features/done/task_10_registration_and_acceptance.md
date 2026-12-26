---
id: "task_10_registration_and_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T15:20:12Z"
completedAt: "2026-12-26T15:20:12Z"
labels: ["feature"]
order: "a10"
review_tier: "full"
---

# Task 10: Registration, Change Log and End-to-End Acceptance

Epic: [gate_message_truthfulness](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

The new suites must run in every full check, the change must be announced, and one test must show all messages together.

1. **Registration**: `scripts/verify.sh` gets section 70 with the ten suites of this epic.
2. **Change log**: an entry in the section "Unreleased".
3. **End-to-end acceptance**: one epic goes through readiness, `check-conflicts`, `review --epic`, `quota-check --review`, a RED run, the compact gate and the audit.

## Files

Allowed files:
- `scripts/verify.sh`
- `CHANGELOG.md`
- `tests/test_gmt_end_to_end_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `tests/test_g4t_verify_flags.py`
- `tests/vint_support.py`
- `tests/gpr_support.py`
- `tests/dtrp_support.py`
- `tests/rvi_support.py`
- `tests/pcb_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `tests/test_g4t_verify_flags.py` fails while a tracked suite is not registered, so only this task runs it.
- `scripts/verify.sh` is a load-bearing path of `.agents/config/charter.json`, so this task gets a full review.
- `CHANGELOG.md` and `scripts/verify.sh` are the two files that other sessions change as well. They change in the last task, right before the base is taken over.
- The acceptance test has no RED row, because the units before it build what it shows.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - `scripts/verify.sh`: the list of suites behind the comment for section 68, and the usage text; the highest section is 68 today.
  - `CHANGELOG.md`: the section `## Unreleased`.
- **Downstream Callers**: `scripts/verify.sh` runs before a release. `tests/test_g4t_verify_flags.py` compares the usage text, the list of suites and the tracked files. Many acceptance suites look up their own entry in this list and do not see the new ones. Suites that run or read the changed code: `tests/test_g4t_verify_flags.py`, `tests/test_ghc_docs_and_rules.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-12, GMT-ST-07

```gherkin
Scenario: [GMT-HP-12] [Tier C - Integration] one epic from the design to the audit shows each new message
Given a repository with the demo epic, one contract problem, an unmerged branch that changes a file of the epic, a quota without any free reviewer, and a compiled test that does not load
When readiness, "check-conflicts", "review --epic", "quota-check --review", the red run, the compact gate and the Gate 4 audit run one after another, with the contract problem repaired after the first
Then each output holds its new message, and each exit code is the one that the same step had before this epic

Scenario: [GMT-ST-07] [Tier C - Integration] the epic is registered for every full run and announced
Given the files "scripts/verify.sh" and "CHANGELOG.md" of the kit
When the list of suites and the section "Unreleased" are read
Then each file "tests/test_gmt_*_integration.py" is registered exactly once in one section of its own, the usage text and the list agree on the last section, and the change log names "check-conflicts --files", "review --epic", "quota-check --review" and "red_kind"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_end_to_end_integration.py::test_gmt_st_07_the_epic_is_registered_for_every_full_run_and_announced` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_end_to_end_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_verify_flags.py tests/test_ghc_docs_and_rules.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_gmt_end_to_end_integration.py && ruff format --check tests/test_gmt_end_to_end_integration.py && mypy --ignore-missing-imports --follow-imports=silent tests/test_gmt_end_to_end_integration.py` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-10.xml tests/test_gmt_end_to_end_integration.py` | exit 0; results build/test-results/gmt-task-10.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (section 70)**: one entry for each of the ten files `tests/test_gmt_*_integration.py`, in the form `("70", "pytest", "<file>", 20, <bool>)` that the entries of section 68 have. The last field is `True` for the texts and the end-to-end suite, as section 68 does it for suites that read the working tree. The usage text names the section `70` with the title `Gate Message Truthfulness`. When another session has taken the number 70, the next free number is used.
- **New contract (`CHANGELOG.md`)**: an entry in the existing section `## Unreleased`, behind what stands there, in the style of the entries of 1.49.0. It names `check-conflicts --files`, `review --epic`, `quota-check --review` and `red_kind`, says that no gate became stricter, and says that load failures are weak evidence and are not equal to a failed assertion. No version number changes.
- **New contract (`GMT-HP-12`)**: one test function with the seven steps in the order of the scenario. The exit codes are: readiness 1 and then 0, `check-conflicts` 0, `review --epic` 0, `quota-check --review` 2, the red run 0, the gate 1, the audit 0. The quota data come from the hooks of the runner module, the compiled test from a stub. All state lies in the temporary folder.
- **Source (`tests/test_g4t_verify_flags.py`)**: it is not changed.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_12_...`) and in its docstring (`[GMT-HP-12] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] All ten suites run in section 70 of the full check (V2, V3) — exit 0, V2 2 passed, V3 29 passed; the other nine suites run one by one: 46 passed; `scripts/verify.sh` itself not run
- [x] The change log names the three commands and the new field, and says that a load failure is weak evidence (V2) — exit 0, 2 passed
- [x] One epic shows each new message, and every exit code is the one of before (V2) — exit 0; readiness 1 then 0, check-conflicts 0, review 0, quota-check 2, red 0, gate 1, audit 0
- [x] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1) — exit 1, 1 failed: no entry of section 70
- [x] The static checks pass on the files of this task (V4) — exit 0, ruff and mypy clean
- [x] The 2 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-10.xml` (V5) — exit 0, 2 passed

## Dependencies & Blockers

- Blocked by: [Task 09](../../epic/gate_message_truthfulness/task_09_texts.md)

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

---
id: "task_01_readiness_messages"
status: "done"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T07:41:35Z"
completedAt: "2026-12-26T07:41:35Z"
labels: ["feature", "bugfix"]
order: "a01"
review_tier: "standard"
---

# Task 01: Readiness Names the First Problem

Epic: [gate_message_truthfulness](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

Readiness runs three sub-checks and quotes the last line of their output (Unit 1 of the spec, observation 2525). The design check prints warnings to stderr and problems to stdout, so the quoted line can be a warning while the epic fails for another reason.

1. **Name the problem**: an R1 line of a sub-check holds the number of problems, the first problem and the command that prints them all.
2. **Keep crashes readable**: when a sub-check prints no problem line, its last line is quoted, from stderr when stdout is empty.
3. **One rule for all three**: the order check and the scenario coverage use the same function.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `tests/test_gmt_readiness_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `skills/dev-implementation/resources/scripts/compute_execution_order.py`
- `skills/dev-implementation/resources/scripts/check_bdd_traceability.py`
- `tests/dtrp_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The reader is an agent that repairs what the line names. A line without the cause costs a whole round.
- stdout comes before stderr, because all three programs print their problems to stdout and their warnings to stderr. Only the order check prints its errors to stderr, and it prints nothing to stdout then.
- The number is left out when no problem line was found, so the text never claims a count that nobody made (`[SE-01]`).
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py`: a new function `sub_check_failure` beside `get_last_non_empty_line` (`L137-L140`) and `get_document_failure` (`L143-L148`); three places in `check_preflight` (`L151-L332`).
- **Downstream Callers**: `check_preflight` is called by `main` of the same file. `package_epic.py`, `lifecycle_runner.py` and `run_external_review.py` start the script and read its exit code; no program reads the text behind the name of a sub-check. Suites that run or read the changed code: `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`, `tests/test_vlh_host_gate_and_contract_warn_integration.py`, `tests/test_rpcph_readiness_traceability_and_baseline_integration.py`, `tests/test_tpdr_revise_links_and_readiness_integration.py`, `tests/test_dtrp_readiness_r9_integration.py`, `tests/test_pcb_readiness_r10_integration.py`, `tests/test_ocl_readiness_and_audit_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-01, GMT-EC-01, GMT-ST-01, GMT-AR-01

```gherkin
Scenario: [GMT-HP-01] [Tier C - Integration] readiness quotes the first contract problem, their number and the command
Given the demo epic, whose first task lints the folder "tests" that holds an ignored generated file, for which the design check prints a warning, and names "tools/one.py", "tools/two.py" and "tools/three.py" in three commands although no such file exists
When "check_epic_readiness.py demo" runs
Then it exits 1, the line "R1 FAIL check_task_contract.py --design:" continues with "3 problems; first: " and the first problem line that the design check prints, the warning stands only on a line "R1 WARN", and the command behind "all: " exits 1 in the repository root and prints "Result: 3 problems — FAIL"

Scenario: [GMT-EC-01] [Tier C - Integration] a sub-check without a problem line keeps its last line
Given two stand-ins for the design check that end with 1: one prints a traceback to stderr and nothing to stdout, the other prints "something else" to stdout and a warning to stderr
When readiness runs with each of them
Then the R1 line quotes the last line of the traceback in the first case and "something else" in the second, neither names a number of problems, both name the command, and both stay "FAIL"

Scenario: [GMT-ST-01] [Tier C - Integration] the number falls as the problems are repaired
Given the epic of GMT-HP-01
When the three commands are repaired one after another and readiness runs after each repair
Then the R1 line names 2 problems, then "1 problem", and in the last run there is no R1 line of the design check with "FAIL" while its "WARN" line is still there

Scenario: [GMT-AR-01] [Tier C - Integration] the order check and the scenario coverage follow the same rule
Given the demo epic with two tasks that block each other, and the demo epic with two scenarios that no task covers
When readiness runs for each
Then the first prints an R1 line of "compute_execution_order.py" with its error text and the command, and the second prints "check_bdd_traceability.py plan: 2 problems; first: " with the id of the first uncovered scenario and the command
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_readiness_integration.py::test_gmt_hp_01_readiness_quotes_the_first_contract_problem_their_number_and_the_command` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_readiness_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_vlh_host_gate_and_contract_warn_integration.py tests/test_rpcph_readiness_traceability_and_baseline_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_revise_links_and_readiness_integration.py tests/test_dtrp_readiness_r9_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_ocl_readiness_and_audit_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_gmt_readiness_integration.py && ruff format --check skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_gmt_readiness_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_gmt_readiness_integration.py` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-01.xml tests/test_gmt_readiness_integration.py` | exit 0; results build/test-results/gmt-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`sub_check_failure(stdout: str, stderr: str, problems: Sequence[str], command: Sequence[str]) -> str`)**: the text behind the name of the sub-check. With problems: `<n> problems; first: <first problem>; all: <command>`, and `1 problem; first: ...` for one. Without: the last non-empty line of stdout, or of stderr when stdout has none, then `; all: <command>`. When both are empty the text is `no output; all: <command>`.
- **New contract (the command)**: `shlex.join` of `python3`, the script and its arguments. The script and the files are relative to the repository root when they lie in it, else absolute. The task files are listed one by one. The command holds the same options as the call of readiness, among them `--allow-existing-done-new` after the design phase. It runs from the repository root.
- **New contract (problem lines)**: for the design check, the non-empty lines of stdout before the line that starts with `Implicit protected paths:` or `Result:`, whichever comes first. For the order check there are none, because it prints its error to stderr. For the scenario coverage, which runs in the process of readiness, they are the problems of the scenario file, or else one line `<id>: no task covers it` for each uncovered id in the order of the report, then the problems of the plan. A usage error of the coverage keeps its text and gets the command.
- **Source (`check_preflight`)**: the names `check_task_contract.py --design`, `compute_execution_order.py` and `check_bdd_traceability.py plan` at the start of a line, the exit codes, the `R1 WARN` lines and the messages of the document check do not change.
- **New contract (tests)**: the demo epic comes from `tests/dtrp_support.py`. `GMT-HP-01` builds the case of the observation: the folder `tests` holds `gen.py`, which `.gitignore` names, so the design check warns about the folder in the TIER-B row, and three commands name files that do not exist. It runs the command from the line in a shell in the repository root. `GMT-EC-01` puts stand-ins for the design check in a copy of the script folder or replaces the call of the sub-check; it does not change files of the kit.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_01_...`) and in its docstring (`[GMT-HP-01] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] An R1 line of the design check names the number of problems, the first one and a command that prints them all (V2) — exit 0, 4 passed
- [x] A crash of a sub-check still shows its last line, and no line claims a number that nobody counted (V2) — exit 0, 4 passed
- [x] The order check and the scenario coverage use the same function (V2) — exit 0, 4 passed
- [x] The suites that read readiness lines pass without a change (V3, V4) — exit 0, 54 passed and 62 passed, no existing test changed
- [x] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1) — exit 1 before the change: the line quoted the gen.py warning
- [x] The static checks pass on the files of this task (V5) — exit 0
- [x] The 4 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-01.xml` (V6) — exit 0, 4 passed

## Dependencies & Blockers

- None

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

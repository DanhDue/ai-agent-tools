---
id: "task_05_limit_messages"
status: "done"
priority: "medium"
assignee: null
epic: "claim_evidence_rules"
dueDate: null
created: "2026-12-27T00:00:00Z"
modified: "2026-12-27T15:43:13Z"
completedAt: "2026-12-27T15:43:13Z"
labels: ["feature"]
order: "a05"
review_tier: "standard"
---

# Task 05: A Limit Says How to Raise It

Epic: [claim_evidence_rules](../../epic/claim_evidence_rules/claim_evidence_rules.md)

## Requirement Analysis

When the safe runner stops a command, it prints which limit was reached and nothing else (Unit 9 of the spec, observation 2514). A reader takes it for a failed test, or does not know that the limit can be raised.

1. **Two messages**: the messages for time and for memory keep their first sentence and add that this is a limit of the runner, the highest memory that was seen, and a command that raises the limit.
2. **Nothing else**: the limits, the exit codes `124` and `137` and the way the processes are ended do not change.

## Files

Allowed files:
- `scripts/safe_command_runner.py`
- `tests/test_cer_limit_messages_integration.py` (new)

Read-only context:
- `.devtool/epic/claim_evidence_rules/claim_evidence_rules.md`
- `.devtool/epic/claim_evidence_rules/bdd_scenarios.md`
- `.devtool/epic/claim_evidence_rules/2026-12-27-claim-evidence-rules-design.md`
- `tests/test_cross_repo_oom_guardrails.py`
- `hooks/pre_tool_command_guard.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The hook starts the runner for a pytest command that a person or an agent typed without it. So the reader does not know the runner, and the message names its full path (`[SE-06]`).
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run` and no `<profile>-cli` alias.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `acf7203a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/safe_command_runner.py`: `execute_supervised` (`L847-L966`) with the two messages (`L931`, `L945-L946`); new `_limit_hint`
- **Downstream Callers**: `hooks/pre_tool_command_guard.py` starts the runner; `d3nexus safe-run` calls it. No program reads the messages. Suite: `tests/test_cross_repo_oom_guardrails.py`, which pins `exceeded 32 MB RSS ceiling`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: CER-HP-07, CER-EC-05

```gherkin
Scenario: [CER-HP-07] [Tier C - Integration] a run that is stopped for its time says how to get more
Given a command that sleeps for 30 seconds
When "safe_command_runner.py --wall-timeout-secs 1 -- <command>" runs, and again with "--profile raw"
Then it exits 124, and the line "KILLED: PGID " with "exceeded 1.0s wall timeout" goes on with "This is a limit of the runner, not a test failure.", "Highest memory seen: ", and a command that holds the full path of the runner, "--profile raw" and "--wall-timeout-secs <seconds> -- <command>"

Scenario: [CER-EC-05] [Tier C - Integration] a run that is stopped for its memory says how to get more
Given a command that takes 120 MB of memory and stays
When "safe_command_runner.py --max-pgid-rss-mb 32 -- <command>" runs
Then it exits 137, and the line with "exceeded 32 MB RSS ceiling" goes on with "This is a limit of the runner, not a test failure." and a command with "--max-pgid-rss-mb <megabytes> -- <command>"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_limit_messages_integration.py::test_cer_hp_07_a_run_that_is_stopped_for_its_time_says_how_to_get_more` | exit 1; contains "AssertionError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cer_limit_messages_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cross_repo_oom_guardrails.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/safe_command_runner.py tests/test_cer_limit_messages_integration.py && ruff format --check scripts/safe_command_runner.py tests/test_cer_limit_messages_integration.py && mypy --ignore-missing-imports --follow-imports=silent scripts/safe_command_runner.py tests/test_cer_limit_messages_integration.py` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/cer-task-05.xml tests/test_cer_limit_messages_integration.py` | exit 0; results build/test-results/cer-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`_limit_hint(cfg: RunnerConfig, peak_rss_mb: float, option: str) -> str`)**: `. This is a limit of the runner, not a test failure. Highest memory seen: <peak> MB of <cap> MB. To raise the limit: python3 <full path of this file> --profile <profile> <option> -- <command>`. The option is `--wall-timeout-secs <seconds>` or `--max-pgid-rss-mb <megabytes>`, with the angle brackets, and `<command>` stays as it is written here. Memory is printed without decimals. A path with a space is quoted with `shlex.quote`.
- **New contract (`execute_supervised`)**: it keeps the highest value of `_measure_pgid_rss_mb` in a local variable. The hint follows directly behind the first sentence on the same line, so the line is `KILLED: PGID <pgid> exceeded <n>s wall timeout. This is a limit of the runner, ...`.
- **Source (peak)**: memory is measured every 0.2 to 0.5 seconds. A run that ends by time before the first measurement shows `0 MB`.
- **New contract (`CER-EC-05`)**: the command is `python3 -c` with a text of 120 MB that is held for 30 seconds. The test ends when the runner has stopped it.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_cer_hp_07_...`) and in its docstring (`[CER-HP-07] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it. Each `assert` that proves the scenario has a message, so that a failure prints `AssertionError`. The module under test is imported inside the test function or a fixture, never at the top of the test file. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. Mail addresses in tests use the reserved domains only.

## Definition of Done

- [x] Both messages keep their first sentence and name the reason, the memory and the command (V2) — V2 exit 0, 2 passed; `test_cer_hp_07` and `test_cer_ec_05` match the whole `KILLED:` line: first sentence, `This is a limit of the runner, not a test failure.`, `Highest memory seen: N MB of CAP MB.` and the command
- [x] The exit codes `124` and `137` stay (V2, V3) — V2 exit 0, 2 passed (the tests assert `124` and `137`); V3 exit 0, 62 passed
- [x] The printed command starts the runner of this checkout (V2) — V2 exit 0, 2 passed; the line holds `python3 <full path of scripts/safe_command_runner.py>`, quoted for a copy of the runner in a folder with a space
- [x] Each new test of a RED row failed on the code before the change, for the reason that the task describes (V1) — V1 exit 1, `AssertionError`: the old line ended at `wall timeout` with no hint; `test_cer_ec_05` failed the same way on the old line (`... exceeded 32 MB RSS ceiling`)
- [x] The static checks pass on the files of this task (V4) — V4 exit 0: ruff check, ruff format --check, mypy on 2 files
- [x] The 2 assigned scenarios pass with a fresh JUnit report at `build/test-results/cer-task-05.xml` (V5) — V5 exit 0, 2 tests, 0 failures in the report

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/claim_evidence_rules/task_02_old_text_runs.md)

## References & Rollback

- Reference HLD: [claim_evidence_rules.md](../../epic/claim_evidence_rules/claim_evidence_rules.md)
- Reference BDD: [bdd_scenarios.md](../../epic/claim_evidence_rules/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

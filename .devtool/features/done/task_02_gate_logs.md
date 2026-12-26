---
id: "task_02_gate_logs"
status: "done"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T07:33:59Z"
completedAt: "2026-12-26T07:33:59Z"
labels: ["feature", "bugfix"]
order: "a02"
review_tier: "standard"
---

# Task 02: The Compact Gate Shows Only Logs of This Run

Epic: [gate_message_truthfulness](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

When a check has no log reference, the compact gate looks for a file with the name of the check and prints its end (Unit 2 of the spec, observation 2558). For a capability that was skipped, this file comes from an earlier run, so the output shows an error that does not exist any more.

1. **Remove the lookup**: a log is shown only through a reference in the result of this run.
2. **Say the reason**: a check without a log shows its summary, for example `skipped_after_failure: clippy`.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/test_gmt_gate_logs_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `tests/test_polyglot_gate4.py`
- `tests/test_g4t_fail_fast_and_web_steps.py`
- `tests/test_web_quality_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Each executed check of the gate and of the web provider already has a reference to a log in the folder of its run, so the lookup only ever finds something for checks that did not run.
- The spec wanted another text for skipped capabilities. The existing text is part of stored results and says the same (`[SE-02]`).
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py`: `format_compact_output` (`L4712-L4827`), the block `if log_path is None:` with the loop over `(p_id, "web")`; `_compact_log_tail` (`L4588-L4594`) does not change.
- **Downstream Callers**: `format_compact_output` is called by `main` of the same file. Suites that run or read the changed code: `tests/test_polyglot_gate4.py`, `tests/test_rsdh_heartbeat_quality.py`, `tests/test_web_quality_integration.py`, `tests/test_qgcch_polyglot_runner_integration.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_tpdr_provenance_and_c2_integration.py`, `tests/test_gate_step_events.py`, `tests/test_g4t_fail_fast_and_web_steps.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-02, GMT-EC-02, GMT-FR-01

```gherkin
Scenario: [GMT-HP-02] [Tier C - Integration] a capability that did not run shows its own reason and no old log
Given a repository whose provider "rust-core" has the light capability "clippy", which fails, and the heavy capability "coverage", and a file "build/quality/rust-core/coverage.log" of an earlier run with the line "error[E0432]: unresolved import"
When the gate runs with "--profile epic --execute --compact"
Then the line "GATE_BLOCKED: rust-core:coverage" is followed by "  skipped_after_failure: clippy", and the output contains "E0432" nowhere

Scenario: [GMT-EC-02] [Tier C - Integration] a check with a log shows the end of this log and nothing else
Given a gate result with one failed check whose log of this run has 40 numbered lines, one failed check whose log was deleted, and for both an old file "build/quality/rust-core/<check>.log" with the text "OLD RUN"
When "format_compact_output" prints the result
Then the first check shows the lines 16 to 40 and not line 15, the second shows its summary, and "OLD RUN" is not printed

Scenario: [GMT-FR-01] [Tier C - Integration] a failed web capability shows the log of this run
Given a repository with a web provider whose capability "lint" fails with the text "lint broke now", and an old file "build/quality/web/unit_test.log" with the text "OLD RUN"
When the gate runs with "--profile epic --execute --compact"
Then the line "GATE_FAIL:" of "lint" is followed by "lint broke now", the line of the skipped "unit_test" is followed by its reason, and "OLD RUN" is not printed
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_gate_logs_integration.py::test_gmt_hp_02_a_capability_that_did_not_run_shows_its_own_reason_and_no_old_log` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_gate_logs_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_polyglot_gate4.py tests/test_rsdh_heartbeat_quality.py tests/test_web_quality_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_polyglot_runner_integration.py tests/test_trc_worker_pool_triage.py tests/test_tpdr_provenance_and_c2_integration.py tests/test_gate_step_events.py tests/test_g4t_fail_fast_and_web_steps.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_gmt_gate_logs_integration.py && ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_gmt_gate_logs_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_gmt_gate_logs_integration.py` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-02.xml tests/test_gmt_gate_logs_integration.py` | exit 0; results build/test-results/gmt-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`format_compact_output`)**: a log is taken only from the references of the check in the result, and only when the file exists. The loop that looks for `build/quality/<provider>/<check>.log` and `build/quality/web/<check>.log` is deleted. What a check without a log prints today, its summary, now also stands for a check whose log was deleted.
- **Source (`format_compact_output`)**: the names `GATE_PASS:`, `GATE_FAIL:`, `GATE_BLOCKED:`, `GATE_NOT_APPLICABLE:`, the 25 lines of a log and the hints behind them do not change.
- **Source (skipped capability)**: the summary `skipped_after_failure: <capability>` is written where the gate skips it and does not change.
- **New contract (tests)**: `GMT-HP-02` and `GMT-FR-01` run the gate as a program in a repository under `tmp_path` with small shell commands as capabilities. `GMT-EC-02` calls `format_compact_output` with a result that the test builds. No capability compiles or needs a network.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_02_...`) and in its docstring (`[GMT-HP-02] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] A skipped capability shows its own reason and no text of an earlier run (V2) — exit 0, 3 passed
- [x] A failed check shows the last 25 lines of the log of this run (V2) — exit 0, 3 passed
- [x] The web provider follows the same rule (V2) — exit 0, 3 passed
- [x] The suites that read the compact output pass without a change (V3, V4) — exit 0, 19 passed and 103 passed
- [x] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1) — exit 1, the old log line was printed in place of the skip reason
- [x] The static checks pass on the files of this task (V5) — exit 0, ruff and mypy clean
- [x] The 3 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-02.xml` (V6) — exit 0, 3 tests, 0 failures, 0 errors, 0 skipped

## Dependencies & Blockers

- None

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

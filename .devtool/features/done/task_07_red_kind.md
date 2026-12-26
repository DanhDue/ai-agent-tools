---
id: "task_07_red_kind"
status: "done"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T11:16:49Z"
completedAt: "2026-12-26T11:16:49Z"
labels: ["feature", "architecture"]
order: "a07"
review_tier: "full"
---

# Task 07: A RED Run That Did Not Load Is Weak Evidence

Epic: [gate_message_truthfulness](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

When a new test does not compile, every RED row of its task passes, because the runner exits with 1 as expected. Such a run does not show that each scenario fails for its own reason, and nobody is told (Unit 7 of the spec, observation 2545, decision `D3`).

1. **Recognise it**: each known runner says in its own report that a test file did not load.
2. **Mark it**: a RED row that passed in this way gets `red_kind: "load-failure"` in its evidence, and the commands print it.
3. **Tell the reviewer**: the brief of the task reviewer asks for each scenario why its test fails without the change.
4. **Disclose it**: the Gate 4 audit counts these rows and calls them weak evidence. The negative proof names the reason in its detail.
5. **Change no result.**

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py`
- `scripts/resume_context.py`
- `tests/test_vint_prove_classification_integration.py` (amend) — it expects an empty detail for a compile error of Cargo, which now is `load failure`
- `tests/test_gmt_red_kind_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `tests/vint_support.py`
- `tests/gpr_support.py`
- `tests/pcb_support.py`
- `tests/fixtures/vint_runner_output/MANIFEST.json`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `LCD-2`: the report of the runner identifies the case. A single line does not, because a test can print it; Principal Review showed this for Node and Gradle, and a recorded run showed it for a pytest fixture. The runner that the command names decides which rule counts. Attack this first.
- A compile error is a valid RED for a new symbol, and 188 of 443 RED rows of one repository are of this kind. That is why nothing fails (`D3`).
- The evidence of a task lies in the worker slot. Where the brief is written it can be missing, so the brief always holds the rule and names rows only when it can read them (`[SE-06]`).
- The words "weak evidence" and "not equal to a failed assertion" are part of the contract: Role 1.0 asked for them.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`: a new function `load_failure` beside `no_tests_ran` (`L2344-L2370`); `_no_tests_runner` (`L2330-L2341`) does not change.
  - `skills/dev-implementation/resources/scripts/run_task_checks.py`: `run_row` (`L640-L691`), the output of the run and of `status` (about `L1285`).
  - `skills/dev-implementation/resources/scripts/audit_epic.py`: `build_audit` (`L635-L717`); `audit_evidence` (`L163-L286`) does not change its result.
  - `skills/dev-implementation/resources/scripts/prove_epic_tests.py`: `classify` (`L132-L168`), its last line; `verdict_line` (`L522-L532`) does not change.
  - `scripts/resume_context.py`: the contract of `task-reviewer` (from `L3728`) and the branch for briefs in `emit_handoff_prompt` (`L4014-L4329`).
  - `tests/test_vint_prove_classification_integration.py`: `test_vint_ec_14_unsplittable_file_makes_a_failing_rust_row_unprovable` (`L508-L545`).
- **Downstream Callers**: `run_row` is called by the runs `red`, `measure` and `verify`. Evidence files are read by the done gate, `audit_epic.py`, `manage_worker_pool.py` and the dashboard; an additional key of a row changes none of them. `classify` is called by `prove_epic_tests.py` only, and its detail stands in the proof receipt; functions of the same name in other modules are not touched. `emit_handoff_prompt` writes the briefs of the Orchestrator and of the lifecycle runner. Suites that run or read the changed code: `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `tests/test_gpr_pre_review_receipt_integration.py`, `tests/test_pcb_audit_load_bearing_integration.py`, `tests/test_phase2a_validator_parity.py`, `tests/test_tto_external_review.py`, `tests/test_vint_audit_and_flag_integration.py`, `tests/test_vint_prove_classification_integration.py`, `tests/test_vint_prove_reuse_and_faults_integration.py`, `tests/test_vint_registry_signals.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_vint_task_checks_integration.py`, `tests/test_vint_runner_fixtures.py`, `tests/test_hwt_wait_telemetry.py`, `tests/test_rwc_rust_concurrency.py`, `tests/test_tsl_test_state_lock.py`, `tests/test_gpr_task_checks_integration.py`, `tests/test_polyglot_gate4.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py`, `tests/test_stack_lifecycle_registry.py`, `tests/test_fpg_governance_text.py`, `tests/test_tto_bilingual_and_surgical.py`, `scripts/test_resume_context.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-08, GMT-EC-11, GMT-EC-12, GMT-ST-05, GMT-AR-05, GMT-AR-06

```gherkin
Scenario: [GMT-HP-08] [Tier C - Integration] a RED run whose test file did not load is marked as weak evidence
Given a task with the RED row "V1" that runs "cargo test --test demo" through a stub that prints the recorded output of a test that does not compile, and the RED row "V2" whose stub prints the recorded output of a failed assertion
When "run_task_checks.py red" and "run_task_checks.py status" run
Then both rows pass, only the record of "V1" has "red_kind" with the value "load-failure", and both commands print "RED_KIND: load-failure (V1): a test file did not load, so this run does not show that each scenario fails"

Scenario: [GMT-EC-11] [Tier C - Integration] each known runner is recognised by its own output
Given the recorded output of Cargo, pytest, Node, Flutter and Swift for a test that does not load and for one that fails an assertion, a hand-written pair for Gradle that the test marks as hand-written, for each of the six runners an output in which a test ran, failed and also printed the line of a load failure of this runner, and five more of this kind: a pytest fixture that prints "Interrupted: 1 error during collection" and raises, two Node tests that fail with assert.fail("test failed") and with throw "test failed", and two that throw "test failed" and have the name "case.js" and the name of their own file
When "load_failure" judges each with the command of its runner
Then it is True for the six that did not load and False for all the others

Scenario: [GMT-EC-12] [Tier C - Integration] a run that nobody can judge gets no mark
Given a RED row with the command "make check" whose output holds "error: could not compile", a RED row of Cargo that fails its Expect, a GREEN row whose output holds the same line, and evidence of an older kit without the new field
When the rows run, and "run_task_checks.py status" and the audit read the older evidence
Then no record has "red_kind", the older evidence is accepted as before, and nothing is counted as a load failure

Scenario: [GMT-ST-05] [Tier C - Integration] the mark and the brief follow the last red run
Given a task with a marked RED row, and a stub that then prints a failed assertion because the author has written a stub for the new symbol
When the brief for the task reviewer is printed, the red run is repeated, and the brief is printed again
Then the first brief names the row and asks for each scenario why its test fails without the change, the evidence of the second run has no "red_kind", and the second brief names no row

Scenario: [GMT-AR-05] [Tier C - Integration] the Gate 4 audit discloses load failures as weak evidence and changes no result
Given an audited epic with three RED rows of two done tasks, and the same epic with the mark on one row
When "audit_epic.py" runs for both
Then only the second prints a section "RED by load failure" that says "1 of 3 rows", calls it weak evidence that is not equal to a failed assertion, and names the task and the row, while the exit code, "HUMAN_READ_REQUIRED" and "EPIC_AUDIT" are the same in both

Scenario: [GMT-AR-06] [Tier C - Integration] the negative proof names a load failure and stays the same otherwise
Given a done task whose test does not compile without the change of the epic, and one whose test fails an assertion without it
When "prove_epic_tests.py" classifies both rows
Then both are "PROVEN", only the first has the detail "load failure", and the line "NEGATIVE_PROOF:" has the same form as before
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_red_kind_integration.py::test_gmt_hp_08_a_red_run_whose_test_file_did_not_load_is_marked_as_weak_evidence` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_red_kind_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_task_checks.py skills/dev-implementation/resources/scripts/test_audit_epic.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gpr_pre_review_receipt_integration.py tests/test_pcb_audit_load_bearing_integration.py tests/test_phase2a_validator_parity.py tests/test_tto_external_review.py tests/test_vint_audit_and_flag_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_prove_classification_integration.py tests/test_vint_prove_reuse_and_faults_integration.py tests/test_vint_registry_signals.py tests/test_vint_reports_and_briefs_integration.py tests/test_vint_task_checks_integration.py tests/test_vint_runner_fixtures.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_hwt_wait_telemetry.py tests/test_rwc_rust_concurrency.py tests/test_tsl_test_state_lock.py tests/test_gpr_task_checks_integration.py tests/test_polyglot_gate4.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_trc_reviewer_briefs_and_governance.py tests/test_fpg_checkpoint_and_briefs.py tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py tests/test_stack_lifecycle_registry.py tests/test_fpg_governance_text.py tests/test_tto_bilingual_and_surgical.py` | exit 0; contains "passed" | — |
| V8 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_resume_context.py` | exit 0; contains "passed" | — |
| V9 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py skills/dev-implementation/resources/scripts/run_task_checks.py skills/dev-implementation/resources/scripts/audit_epic.py skills/dev-implementation/resources/scripts/prove_epic_tests.py scripts/resume_context.py tests/test_vint_prove_classification_integration.py tests/test_gmt_red_kind_integration.py && ruff format --check skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py skills/dev-implementation/resources/scripts/run_task_checks.py skills/dev-implementation/resources/scripts/audit_epic.py skills/dev-implementation/resources/scripts/prove_epic_tests.py scripts/resume_context.py tests/test_vint_prove_classification_integration.py tests/test_gmt_red_kind_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py skills/dev-implementation/resources/scripts/run_task_checks.py skills/dev-implementation/resources/scripts/audit_epic.py skills/dev-implementation/resources/scripts/prove_epic_tests.py scripts/resume_context.py tests/test_vint_prove_classification_integration.py tests/test_gmt_red_kind_integration.py` | exit 0 | — |
| V10 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-07.xml tests/test_gmt_red_kind_integration.py` | exit 0; results build/test-results/gmt-task-07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`load_failure(command: str, output: str) -> bool`)**: it finds the runner from the words of the command, like `_no_tests_runner`, with an own table: `pytest`; `cargo test` and `cargo nextest`; `node --test` and `run_safe_node_test.py`; `dart test` and `flutter test`; `swift test`; `gradle`, `gradlew` and `./gradlew`. For another command the answer is `False`. The first runner in the command decides.
- **New contract (signatures, `LCD-2`)**: only the report of the runner itself decides, never a line that a test can print alone. Colour codes are removed first and Windows line ends become `\n`; `^` and `$` stand for the start and the end of a line. Each rule counts for its own runner only:
  - Cargo: a line starts with `error: could not compile `, and no line is `running <n> test` or `running <n> tests` or starts, behind blanks, with `Starting <n> test`. Cargo prints one of these two before any test runs.
  - pytest: a whole line of `!` characters stands around `Interrupted: <n> error during collection` or `errors` (`[SE-05]`), and the line directly behind it is the summary, which holds ` in <n>s`. These two lines end the output, so output of another command behind them gives no mark.
  - Node: a line starts, also behind `# `, with `Error [ERR_MODULE_NOT_FOUND]:`, `Error: Cannot find module` or `SyntaxError:`, and Node reports the whole file as failed. It does so in one of two forms. The first are three lines directly behind each other: `test at <file>:1:1`, then `✖ <file> (<n>ms)` with the same file, which may have an absolute folder in front of it, then a line that holds only `'test failed'`, behind blanks. For a test inside a file the first line names the line of the test, so a test with the name of a file does not fit. The second are the lines `exitCode: <n>`, `signal: <text>` (may be missing) and `error: 'test failed'` directly behind each other.
  - Dart and Flutter: a line of the form `<time> +<n> -<n>: loading <file>.dart [E]`, also with `~<n>` between the counts, is directly followed by a line that starts, behind blanks, with `Failed to load "`.
  - Swift: a line is `error: fatalError`, and no line starts with `Test Suite '` or holds `Test run started`. One of these two stands in the output of every run that started a test.
  - Gradle: a line `* What went wrong:` is directly followed by `Execution failed for task '<name>'`, and in every such pair the last part of the name starts with `compile`.
- **Source (measured on 2026-12-26)**: these rules gave the right answer for every sample: real runs of Cargo, nextest, pytest, Node, Flutter and Swift, and two of Gradle written by hand. Among them are 22 runs of Node 25.6 with both reporters, two of them with tests that have the name of a file. Another version of Node with another form of its report gives no mark, as today.
- **New contract (limit)**: a test that prints the whole report of its runner, line for line, is not told apart. Nothing depends on the mark but a question to the reviewer and a line in the audit.
- **New contract (`run_row`)**: a RED row whose outcome is `PASS` and whose output is a load failure gets the key `red_kind` with the value `load-failure`. No other record gets the key. The whole output is judged, not only the stored tail. There is no second value.
- **New contract (output of `run_task_checks.py red` and `status`)**: behind the rows, one line `RED_KIND: load-failure (<ids, separated by ", ">): a test file did not load, so this run does not show that each scenario fails`, only when a row has the key. Exit codes and the done gate do not change.
- **New contract (brief)**: the contract of `task-reviewer` always holds the sentence `For each RED row whose evidence has red_kind "load-failure", say for each scenario of the row why its test would fail without the change; a run whose test file did not load does not show it.` It stands in the variant for `agy` in read-only mode as well. When `.devtool/epic/<epic_dir>/evidence/<task>.json` can be read and marks rows, the line `RED rows with red_kind load-failure: <ids>` stands behind the boundaries of the brief, in front of the review delta. The file is read in the checkout for which the brief is built, else in the current worktree. A missing or unreadable file adds nothing. The brief of pass 2 has neither.
- **New contract (audit)**: `build_audit` gets the section `RED by load failure` behind `Negative proof`, only when the evidence of a done task at `HEAD` marks a row. Its first item is `<n> of <m> rows: weak evidence, not equal to a failed assertion; the test file did not load, so the run does not show that each scenario fails`. One item `<task>: <ids>` for each task follows. `m` counts all RED rows with evidence of done tasks. The verdict, `HUMAN_READ_REQUIRED` and `EPIC_AUDIT` do not change.
- **New contract (`classify`)**: the last line returns `("PROVEN", "load failure")` when `load_failure` is true for the output of the run without the change, else `("PROVEN", "")` as today. All earlier rules stay in front of it.
- **New contract (`tests/test_vint_prove_classification_integration.py`)**: the assertion about the captured compile error of Cargo without unsplittable files becomes `("PROVEN", "load failure")`. Nothing else in the file changes.
- **Source (older evidence)**: evidence without the key is accepted as before and is not counted as a load failure.
- **New contract (tests)**: stub programs for Cargo, Flutter, Swift and Gradle print recorded text. The samples stand in the test file; those of Cargo, pytest, Node, Flutter and Swift were recorded from real runs on 2026-12-26, and the pair for Gradle has the comment that it is written by hand. pytest and Node may run for real on files of the test. The kit's own samples in `tests/fixtures/vint_runner_output/` for a compile error of Cargo and nextest are load failures as well. No test compiles.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_08_...`) and in its docstring (`[GMT-HP-08] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] A RED row whose test file did not load is marked, and both commands say what that means (V2) — exit 0, 6 passed (HP-08)
- [x] Six runners are recognised by their own output, and an assertion is not, also when it prints the line of a load failure; the sample for Gradle is marked as written by hand (V2) — exit 0, 6 passed (EC-11; the Gradle pair says it is written by hand)
- [x] The brief asks the reviewer about each scenario of such a row (V2) — exit 0, 6 passed (ST-05)
- [x] The audit calls these rows weak evidence that is not equal to a failed assertion, and no result changes (V2) — exit 0, 6 passed (AR-05)
- [x] Older evidence, the done gate and the line of the negative proof stay as they are (V3, V4, V5, V6, V7, V8) — exit 0; 73 passed and 36 subtests (V3), 85 (V4), 285 (V5), 101 (V6), 90 (V7), 27 (V8)
- [x] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1) — exit 1, 1 failed: `assert None == 'load-failure'` (V1); outside the row, EC-11, ST-05, AR-05 and AR-06 also failed on the old code; EC-12 passes there because it states what is not marked
- [x] The static checks pass on the files of this task (V9) — exit 0; ruff check and format clean, mypy: no issues in 7 source files
- [x] The 6 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-07.xml` (V10) — exit 0, 6 passed; the report holds one passed case for each of the six scenarios

## Dependencies & Blockers

- Blocked by: [Task 06](../../epic/gate_message_truthfulness/task_06_task_checks.md)

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

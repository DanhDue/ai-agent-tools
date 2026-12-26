---
id: "task_06_task_checks"
status: "done"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T09:52:58Z"
completedAt: "2026-12-26T09:52:58Z"
labels: ["feature", "bugfix"]
order: "a06"
review_tier: "full"
---

# Task 06: Design Checks That Warn Early and Do Not Fail Wrongly

Epic: [gate_message_truthfulness](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

One defect of a task text is found only at the end of the work, and three correct texts are refused (Unit 6 of the spec).

1. **Ids that nobody sees** (2235): the done gate counts scenario ids only from TIER-C reports. The design check warns when a planned test file for a Tier A scenario is in no TIER-C row.
2. **Brackets in a parameter** (2530): two parameters of one pytest function that hold a bracket are one case and not a duplicate.
3. **Browser tests** (2576): the command that runs a planned test decides first whether it is a browser test; a mention in a comment does not.
4. **Files that the epic created** (2579): a file that another task of the epic marks `(new)` needs no anchor, also after it exists.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `skills/dev-implementation/resources/scripts/result_reports.py`
- `tests/test_gmt_task_checks_integration.py` (new)
- `tests/test_gpr_task_checks_integration.py` (amend) — one of its commands runs a Playwright file with Vitest and expects a request for a repeated run (`[SE-16]`)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `skills/dev-implementation/resources/scripts/check_bdd_traceability.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-designer/references/verification-row-grammar.md`
- `tests/dtrp_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The warning is no failure (`D2` of the spec). It would flag 79 of 1,416 finished tasks, and most of these had a second test with the same id.
- The rule for brackets asks for the shape of a pytest name, a word that starts with `test` and is followed directly by a bracket. Names of other runners keep the rule of today, so an id in brackets at the end of a Dart name survives.
- For a browser test the planned command says more than the neighbours of a file. Neighbours count only when no row runs the file.
- After the first commit of a task its `(new)` file exists. The texts of the other tasks are the same as before and were accepted then.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/check_task_contract.py`: `check_surgical_anchors` (`L3309-L3340`) and its call in `check_task` (about `L6634`); `_imports_playwright_directly` (`L4937-L4939`), `_imports_playwright` (`L4942-L4958`), `_is_playwright_spec` (`L4961-L4978`), `check_playwright_repeats` (`L4981-L5006`); a new function `warn_ids_outside_tier_c` beside `check_tier_c_provenance` (`L5936-L6036`), which uses `_target_covers_path` (`L2106-L2115`) and `_command_target_operands` (from `L5315`); the maps `created` and `new_by_stem` in `main` (`L6790-L6967`).
  - `skills/dev-implementation/resources/scripts/result_reports.py`: `normalize_case_name` (`L135-L169`).
  - `tests/test_gpr_task_checks_integration.py`: `test_gpr_fr_13_a_command_that_does_not_run_playwright_on_the_spec_repeats_nothing` (`L376-L403`).
- **Downstream Callers**: `check_task` is called by `main` of the same file, which readiness, `package_epic.py` and Phase 1 of `dev-implementation` start as a program. `normalize_case_name` is called by `result_reports.py`, `check_bdd_traceability.py` and `check_task_contract.py`. Suites that run or read the changed code: `skills/dev-implementation/resources/scripts/test_check_task_contract.py`, `skills/dev-implementation/resources/scripts/test_result_reports.py`, `skills/dev-implementation/resources/scripts/test_check_bdd_traceability.py`, `tests/test_tpdr_provenance_and_c2_integration.py`, `tests/test_tpdr_revise_links_and_readiness_integration.py`, `tests/test_gpr_evidence_rules_integration.py`, `tests/test_gpr_task_checks_integration.py`, `tests/test_gpr_end_to_end_integration.py`, `tests/test_plq_task_contract_polyglot.py`, `tests/test_plq_end_to_end_acceptance.py`, `tests/test_rpcph_parser_and_cli_flags_integration.py`, `tests/test_slqr_task_and_plan_contracts.py`, `tests/test_vlh_host_gate_and_contract_warn_integration.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_stack_lifecycle_registry.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-07, GMT-EC-08, GMT-EC-09, GMT-EC-10, GMT-ST-04, GMT-FR-05

```gherkin
Scenario: [GMT-HP-07] [Tier C - Integration] the design check names a test file whose ids never reach a TIER-C report
Given the demo epic with a task that covers the Tier A scenario "DEMO-HP-01" and the Tier C scenario "DEMO-HP-02", plans the new files "tests/test_rules.py" and "tests/test_demo_integration.py", runs the first in its RED row "V1" and only the second in its TIER-C row
When the design check and "check_epic_readiness.py demo" run
Then both exit 0, and both print a warning that names "tests/test_rules.py", "V1" and "DEMO-HP-01" and says that ids count only from TIER-C reports

Scenario: [GMT-EC-08] [Tier C - Integration] the warning about lost ids stays silent when nothing is lost
Given tasks like the one of GMT-HP-07 with one difference each: the TIER-C row also runs the file, the TIER-C row runs its folder, the task covers no Tier A scenario, no RED or GREEN row runs the file, the file is only read, and the task is done
When the design check runs for each
Then none of the six prints the warning

Scenario: [GMT-EC-09] [Tier C - Integration] brackets inside a parameter do not make a duplicate
Given a report with the passed cases "test_demo_hp_01[a[b]", "test_demo_hp_01[a]b]" and "test_demo_hp_01[plain]", and the names "handles x [DEMO-HP-01]", "test handles x [DEMO-HP-01]" and "test_y::case_1_a"
When "normalize_case_name" reads each name, and "check_bdd_traceability.py tests --results" reads the report
Then the first three names become "test_demo_hp_01", the next two stay as they are, the last becomes "test_y", and the command exits 0 without a duplicate

Scenario: [GMT-EC-10] [Tier C - Integration] commands decide first whether a planned test is a browser test
Given six planned test files without a repeated run: a new one that "npx --no-install playwright test" runs, a new one that "node --test" runs beside a Playwright file, an existing one that names "@playwright/test" only in a string and a comment, an existing one that imports it, a new one that no row runs beside three files of which one imports it, and the same with two of the three
When the design check looks at each of them
Then it asks for a repeated run in the first, fourth and sixth case only

Scenario: [GMT-ST-04] [Tier C - Integration] a file that the epic itself created does not make a ready epic unready
Given the demo epic, in which the first task creates "src/big.py" as "(new)" and the second changes it without an anchor, and the design check passes
When the first task is done and its commit holds "src/big.py" with 300 lines, and the design check runs with "--allow-existing-done-new", and again after the second task also names "src/old.py", a file of 300 lines that was there before the epic
Then the first run exits 0, and the second exits 1 and names only "src/old.py"

Scenario: [GMT-FR-05] [Tier C - Integration] a real browser test without a repeated run still fails
Given an existing file "e2e/login.spec.ts" that imports "@playwright/test" through one relative helper, and a task that amends it and runs it once with "npx --no-install playwright test e2e/login.spec.ts"
When the design check runs
Then it exits 1 and asks for "--repeat-each=3"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_task_checks_integration.py::test_gmt_hp_07_the_design_check_names_a_test_file_whose_ids_never_reach_a_tier_c_report` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_task_checks_integration.py::test_gmt_ec_09_brackets_inside_a_parameter_do_not_make_a_duplicate` | exit 1; contains "FAILED" | — |
| V3 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_task_checks_integration.py::test_gmt_ec_10_commands_decide_first_whether_a_planned_test_is_a_browser_test` | exit 1; contains "FAILED" | — |
| V4 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_task_checks_integration.py::test_gmt_st_04_a_file_that_the_epic_itself_created_does_not_make_a_ready_epic_unready` | exit 1; contains "FAILED" | — |
| V5 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_task_checks_integration.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_task_contract.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_result_reports.py skills/dev-implementation/resources/scripts/test_check_bdd_traceability.py` | exit 0; contains "passed" | — |
| V8 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_provenance_and_c2_integration.py tests/test_tpdr_revise_links_and_readiness_integration.py tests/test_gpr_evidence_rules_integration.py tests/test_gpr_task_checks_integration.py tests/test_gpr_end_to_end_integration.py` | exit 0; contains "passed" | — |
| V9 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_plq_task_contract_polyglot.py tests/test_plq_end_to_end_acceptance.py tests/test_rpcph_parser_and_cli_flags_integration.py tests/test_slqr_task_and_plan_contracts.py tests/test_vlh_host_gate_and_contract_warn_integration.py tests/test_v142_task_contract_and_dispatch.py tests/test_stack_lifecycle_registry.py` | exit 0; contains "passed" | — |
| V10 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/result_reports.py tests/test_gmt_task_checks_integration.py tests/test_gpr_task_checks_integration.py && ruff format --check skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/result_reports.py tests/test_gmt_task_checks_integration.py tests/test_gpr_task_checks_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/result_reports.py tests/test_gmt_task_checks_integration.py tests/test_gpr_task_checks_integration.py` | exit 0 | — |
| V11 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-06.xml tests/test_gmt_task_checks_integration.py` | exit 0; results build/test-results/gmt-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`warn_ids_outside_tier_c(check, stem, text, rows, allowed_entries, scenario_tiers)`)**: it runs only with `--design`, and not for a task whose status is `done` or that is read for its history. It needs at least one id in `Covers:` whose tier is A, and at least one TIER-C row with `results`. For each entry of `Allowed files` that is `(new)` or `(amend)`, is a test path and holds no wildcard, it looks for a RED or GREEN row that runs the file. When there is one, and no TIER-C row with `results` runs the file, it adds one warning for the file. At most one warning for a file.
- **New contract (a row runs a file)**: one of the target operands of the row covers the path (`_target_covers_path`, so a folder or a wildcard counts), or the stem of the file stands as a whole word in the command (`cargo test --test demo`). Three limits hold. The value of `--cwd` and `--root` (also `--cwd=<folder>`) is a working folder and no target; a target behind it is also read below that folder. The value of an option that leaves files out (`--exclude`, `--ignore`, `--ignore-glob`, `--deselect`, `--testPathIgnorePatterns`, also with `=`) is no target and no stem. A command does not run a file that such a value covers, also when it names the folder of the file; a value with `::` leaves out one test only. Each command of a `&&` or `;` chain is judged alone. A stem with folders in front of it (`src/login.spec.ts`) counts only when the folder of the file is or ends with these folders.
- **New contract (a row runs every file)**: a TIER-C row with `results` whose command starts a known test runner and names no path or only `.` runs every planned file, so the warning is not printed. Known are the runners of `_no_tests_runner`, Playwright, the other runners of `_is_playwright_spec`, and `dart test`, `gradle`, `gradlew` and `xcodebuild test`. A Cargo target (`--test`, `--lib` and the like) names a part of the tests, unless `--tests` or `--all-targets` stands beside it. A filter by name without a path counts as no path. A command with an option that leaves files out does not run every file. A wrapper script or another program is no known runner.
- **New contract (files without tests)**: a planned file named `conftest.py`, or one whose suffix is no source code (`.json`, `.txt`, `.xml` and the like), holds no test and gets no warning.
- **New contract (text of the warning)**: `<task>:<row>: <file> is run here but by no TIER-C row, and scenario ids count only from TIER-C reports; run it in a TIER-C row or give <Tier A ids> a test there`. It is a warning like the others: `check.warnings`, the prefix `warning: ` on stderr, exit code 0, and an `R1 WARN` line in readiness.
- **New contract (`normalize_case_name`)**: a name that matches `^(test\w*)\[.*\]$` (`re.DOTALL`) becomes its first group. This rule stands before the search for the last bracket pair. All other names go through the rules of today. Examples: `test_demo_hp_01[a[b]`, `test_demo_hp_01[a]b]` and `test_demo_hp_01[plain]` become `test_demo_hp_01`; `handles x [DEMO-HP-01]` and `test handles x [DEMO-HP-01]` stay; `test_y::case_1_a` becomes `test_y`.
- **New contract (order in `_is_playwright_spec`)**: first the conditions of today for the entry and the name. Then: (1) a filter of a `playwright test` command selects the file: yes. (2) A RED, GREEN, REGRESSION or TIER-C command of another test runner that the module knows (Vitest, Jest, Mocha, AVA, tap, uvu, `node --test`, `run_safe_node_test.py`, `bun test`, `deno test`) runs the file: no. (3) The file exists: its imports decide. (4) No row runs the file: yes when more than half of the files beside it with the same last two suffixes import Playwright.
- **New contract (the one existing test that changes, `[SE-16]`)**: `test_gpr_fr_13_...` in `tests/test_gpr_task_checks_integration.py` loses the command `npx --no-install vitest run {SPEC} --repeat-each=3`, and its count becomes `12`. The other twelve commands, the assertion and the docstring stay. The fourth of the six files of `GMT-EC-10` and `GMT-FR-05` hold the other side: a file that Playwright runs still needs its repeated run.
- **New contract (rows that run a file)**: only RED, GREEN, REGRESSION and TIER-C rows count, for rule (2) and for rule (4). A static check that names the file does not run it.
- **New contract (imports)**: comments, strings and template literals are blanked before the search for an import, except the module name of an `import ... from`, `import(...)` or `require(...)` itself. A name in a comment or in another string does not count. `export ... from` and a bare `import '...'` count as imports. One relative import is still followed.
- **New contract (`check_surgical_anchors`)**: it gets the paths that other tasks of the epic mark `(new)` and skips an entry whose path is one of them. The task's own `(new)` entries are skipped as today. Files that were there before the epic still need an anchor.
- **Source (exit codes)**: nothing that passes today fails after this task.
- **New contract (tests)**: `GMT-EC-08` builds one epic for each of its six cases or six tasks in one epic; `GMT-EC-10` gives the check a list of six entries. The JavaScript files are text; no test starts Node or a browser.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_07_...`) and in its docstring (`[GMT-HP-07] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] The design check names the file, the row and the ids that no TIER-C report will hold, and stays silent in six harmless cases (V5) — exit 0, 6 passed; six harmless cases silent, also for a TIER-C folder given as `.` or not named
- [x] Brackets in a parameter make no duplicate, and an id in brackets at the end of a name survives (V5) — exit 0, 6 passed
- [x] A mention of Playwright in a string or a comment asks for no repeated run, and a real browser test still does (V5) — exit 0, 6 passed
- [x] A file that the epic created does not make the epic unready, and an old file without an anchor still does (V5) — exit 0, 6 passed
- [x] No text that passed before fails now (V6, V7, V8, V9) — exit 0, 65, 51, 47 and 98 passed
- [x] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1, V2, V3, V4) — 4 of 4 RED rows exit 1 with the expected failure
- [x] The static checks pass on the files of this task (V10) — exit 0, ruff and mypy clean on 4 files
- [x] The 6 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-06.xml` (V11) — exit 0, 6 tests, 0 failures, 0 skipped

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/gate_message_truthfulness/task_01_readiness_messages.md)

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

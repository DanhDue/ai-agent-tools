# Gate Message Truthfulness — BDD Scenarios

## Table of Contents

- [Happy Path (HP)](#happy-path-hp)
- [Edge Cases and Boundary Conditions (EC)](#edge-cases-and-boundary-conditions-ec)
- [State Transitions and Multi-Step Flows (ST)](#state-transitions-and-multi-step-flows-st)
- [Architectural and Boundary Rules (AR)](#architectural-and-boundary-rules-ar)
- [Fault Injection and Rejection Paths (FR)](#fault-injection-and-rejection-paths-fr)

In every scenario "the temporary home" is a folder under the test's temporary directory that the test sets as "HOME" and "REAL_HOME". "A repository" is a new git repository under the same directory, on the branch "main" unless the scenario says otherwise. "The demo epic" is an epic with the folder and slug "demo" that passes "check_epic_readiness.py" before the scenario changes it, like the one of "tests/dtrp_support.py".

"The runner" is "run_external_review.py". Its quota data, agent pool and CLI programs come from the hooks of its module or from stub programs, never from the host. "The design check" is "check_task_contract.py --design". No scenario starts a real agent CLI, asks a server, or reads the real home, a keychain or the agent pool of the host.

## Happy Path (HP)

```gherkin
Scenario: [GMT-HP-01] [Tier C - Integration] readiness quotes the first contract problem, their number and the command
Given the demo epic, whose first task lints the folder "tests" that holds an ignored generated file, for which the design check prints a warning, and names "tools/one.py", "tools/two.py" and "tools/three.py" in three commands although no such file exists
When "check_epic_readiness.py demo" runs
Then it exits 1, the line "R1 FAIL check_task_contract.py --design:" continues with "3 problems; first: " and the first problem line that the design check prints, the warning stands only on a line "R1 WARN", and the command behind "all: " exits 1 in the repository root and prints "Result: 3 problems — FAIL"

Scenario: [GMT-HP-02] [Tier C - Integration] a capability that did not run shows its own reason and no old log
Given a repository whose provider "rust-core" has the light capability "clippy", which fails, and the heavy capability "coverage", and a file "build/quality/rust-core/coverage.log" of an earlier run with the line "error[E0432]: unresolved import"
When the gate runs with "--profile epic --execute --compact"
Then the line "GATE_BLOCKED: rust-core:coverage" is followed by "  skipped_after_failure: clippy", and the output contains "E0432" nowhere

Scenario: [GMT-HP-03] [Tier C - Integration] an exhausted Codex account names the reset of the weekly window
Given quota data of Codex with the status "EXHAUSTED", a 5-hour window at 100 % that resets at "15:00", and a weekly window at 0 % with the reset "2026-12-27 06:00" and the countdown "1d 6h"
When "evaluate_provider_quota" judges it
Then the answer is False with "quota: 5H=100.0%, 7D=0.0%, status=EXHAUSTED, 7D resets=2026-12-27 06:00 (1d 6h)"

Scenario: [GMT-HP-04] [Tier C - Integration] the Gate 2 line of an epic names the reviewers and the source of each excluded family
Given a personal configuration in the temporary home with the priority "claude, codex, kiro, agy", an architect of the family "openai", a programmer of the family "google", and the demo epic whose HLD has the Design model "claude-opus-5-6"
When "dev_config.py review --epic demo" runs with and without "--json"
Then the text holds the line "Cross-family review eligible:" with the design family "anthropic" and without "claude", the line "Excluded families: anthropic (HLD Design model claude-opus-5-6)", and a line for code reviews that also names "google" with "programmer binding" and leaves out "agy", and the JSON holds the same families and sources

Scenario: [GMT-HP-05] [Tier C - Integration] a section after the last round belongs to no round
Given a review record of the demo epic with "## Round 1" and "## Round 2", in which every finding has a decision, and after them "## Post-Merge Review 2026-12-20" with a table that holds one Critical finding without a decision
When "rounds_in" splits the text and "run_external_review.py check --epic-dir demo" runs
Then the second round holds no line of the section, and the command exits 0

Scenario: [GMT-HP-06] [Tier C - Integration] the quota check for reviews tells in advance whether a reviewer can run
Given the priority "claude, codex, ollama", a Claude account whose 5-hour window is empty and resets at "15:00" in "2h 10m", and a Codex account with full windows
When "dev_config.py quota-check --review" runs, and again after the weekly window of Codex is empty with the reset "2026-12-27 06:00"
Then the first run exits 0 with "claude: INSUFFICIENT" and "5H resets=15:00 (2h 10m)", "codex: OK" and "ollama: not metered", the second exits 2 with "codex: INSUFFICIENT" and "7D resets=2026-12-27 06:00", and no reviewer program has started

Scenario: [GMT-HP-07] [Tier C - Integration] the design check names a test file whose ids never reach a TIER-C report
Given the demo epic with a task that covers the Tier A scenario "DEMO-HP-01" and the Tier C scenario "DEMO-HP-02", plans the new files "tests/test_rules.py" and "tests/test_demo_integration.py", runs the first in its RED row "V1" and only the second in its TIER-C row
When the design check and "check_epic_readiness.py demo" run
Then both exit 0, and both print a warning that names "tests/test_rules.py", "V1" and "DEMO-HP-01" and says that ids count only from TIER-C reports

Scenario: [GMT-HP-08] [Tier C - Integration] a RED run whose test file did not load is marked as weak evidence
Given a task with the RED row "V1" that runs "cargo test --test demo" through a stub that prints the recorded output of a test that does not compile, and the RED row "V2" whose stub prints the recorded output of a failed assertion
When "run_task_checks.py red" and "run_task_checks.py status" run
Then both rows pass, only the record of "V1" has "red_kind" with the value "load-failure", and both commands print "RED_KIND: load-failure (V1): a test file did not load, so this run does not show that each scenario fails"

Scenario: [GMT-HP-09] [Tier C - Integration] a branch and a worktree that change the same files are named
Given the demo epic with the Allowed files "src/app.py" and "src/util.py", an unmerged branch "feature/other" that changed "src/app.py", a worktree ".worktrees/dirty" with a change in "src/util.py" that is not committed, and the same in the worker slot ".worktrees/other-slot-1" of another epic, whose branch has no commit of its own
When "sync_task_status.py check-conflicts demo" runs
Then it exits 0, the first line is "0 conflicts — safe for concurrent execution", and there is one note that names "feature/other" with "src/app.py", one that names ".worktrees/dirty" with "src/util.py" and one that names ".worktrees/other-slot-1" with "src/util.py"

Scenario: [GMT-HP-10] [Tier C - Integration] the conflict check works before an epic exists
Given a repository without any epic and with the branch and the worktree of the scenario before
When "sync_task_status.py check-conflicts --files src/app.py src/util.py" runs, and then the command with an epic folder and "--files", and the command with neither
Then the first run exits 0 with the same two notes, and the two others exit 2 with a usage error

Scenario: [GMT-HP-11] [Tier C - Integration] the texts name the new commands and rules
Given the English skill texts of the kit
When each text that a table in the test names is read
Then "dev-designer" names "review --epic" and "check-conflicts", "dev-brainstorming" names "check-conflicts --files", the cross-model review skill names "## Post-Merge Review", the configuration skill names "quota-check --review", the row grammar names the order in which a browser test is recognised, the amendment rule says what to do when the check fails for a task that was not amended, one text recommends a stub for a new symbol of a compiled language, and every skill file stays within its size limit

Scenario: [GMT-HP-12] [Tier C - Integration] one epic from the design to the audit shows each new message
Given a repository with the demo epic, one contract problem, an unmerged branch that changes a file of the epic, a quota without any free reviewer, and a compiled test that does not load
When readiness, "check-conflicts", "review --epic", "quota-check --review", the red run, the compact gate and the Gate 4 audit run one after another, with the contract problem repaired after the first
Then each output holds its new message, and each exit code is the one that the same step had before this epic
```

## Edge Cases and Boundary Conditions (EC)

```gherkin
Scenario: [GMT-EC-01] [Tier C - Integration] a sub-check without a problem line keeps its last line
Given two stand-ins for the design check that end with 1: one prints a traceback to stderr and nothing to stdout, the other prints "something else" to stdout and a warning to stderr
When readiness runs with each of them
Then the R1 line quotes the last line of the traceback in the first case and "something else" in the second, neither names a number of problems, both name the command, and both stay "FAIL"

Scenario: [GMT-EC-02] [Tier C - Integration] a check with a log shows the end of this log and nothing else
Given a gate result with one failed check whose log of this run has 40 numbered lines, one failed check whose log was deleted, and for both an old file "build/quality/rust-core/<check>.log" with the text "OLD RUN"
When "format_compact_output" prints the result
Then the first check shows the lines 16 to 40 and not line 15, the second shows its summary, and "OLD RUN" is not printed

Scenario: [GMT-EC-03] [Tier C - Integration] each provider names every window that blocks, with its own reset
Given for Claude, for Codex and for each of the three model pools of Antigravity four sets of quota data: the short window empty, the long one empty, both empty, and an empty window without a reset time, and for Kiro, which has one monthly window, the same cases for its credits by share, by number, by both, and without a reset time
When "evaluate_provider_quota" judges each of them
Then each answer is False, the detail names each empty window once with its own time, the short one first, names no window that is above its limit, and says "reset unknown" for the window without a time

Scenario: [GMT-EC-04] [Tier C - Integration] an exhausted account without an empty window says that the reset is unknown
Given for each of the four providers quota data with the status "EXHAUSTED", all windows at 80 %, and a reset time in each window
When "evaluate_provider_quota" judges it
Then the detail ends with ", reset unknown" and holds no "resets="

Scenario: [GMT-EC-05] [Tier C - Integration] the source of the design family is always named
Given the demo epic with a Design model in its HLD, the same without that line, an epic folder without an HLD, no epic at all, and the name of a folder that does not exist
When "dev_config.py review" runs for each, with "--epic" in all cases but the fourth
Then the source is the Design model in the first case and the architect binding in the second and third, the fourth prints the line of today and below it "design family from the architect binding; use --epic <epic_dir> for an epic", and the fifth exits 1 and names the missing folder

Scenario: [GMT-EC-06] [Tier C - Integration] a programmer family that would leave no reviewer is not excluded, and the text says so
Given a design of the family "anthropic", a programmer of the family "openai", and the priority "claude, codex"
When the runner chooses the candidates of a code review, and "dev_config.py review --epic demo" runs
Then only "anthropic" is excluded, and both print once that the programmer family "openai" is not excluded because no reviewer would be left

Scenario: [GMT-EC-07] [Tier C - Integration] a heading inside a code fence does not end a round
Given a round whose raw output stands in a fence of four backticks and holds "## Summary" and a shorter fence of three backticks, and the same with tildes, and after each fence a line of the round
When "rounds_in" splits the text
Then the line after the fence still belongs to the round, and there is one round in each case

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

Scenario: [GMT-EC-11] [Tier C - Integration] each known runner is recognised by its own output
Given the recorded output of Cargo, pytest, Node, Flutter and Swift for a test that does not load and for one that fails an assertion, a hand-written pair for Gradle that the test marks as hand-written, for each of the six runners an output in which a test ran, failed and also printed the line of a load failure of this runner, and five more of this kind: a pytest fixture that prints "Interrupted: 1 error during collection" and raises, two Node tests that fail with assert.fail("test failed") and with throw "test failed", and two that throw "test failed" and have the name "case.js" and the name of their own file
When "load_failure" judges each with the command of its runner
Then it is True for the six that did not load and False for all the others

Scenario: [GMT-EC-12] [Tier C - Integration] a run that nobody can judge gets no mark
Given a RED row with the command "make check" whose output holds "error: could not compile", a RED row of Cargo that fails its Expect, a GREEN row whose output holds the same line, and evidence of an older kit without the new field
When the rows run, and "run_task_checks.py status" and the audit read the older evidence
Then no record has "red_kind", the older evidence is accepted as before, and nothing is counted as a load failure

Scenario: [GMT-EC-13] [Tier C - Integration] finished, old and own branches are left out
Given branches that all changed "src/app.py": one merged, one whose commit is on "main" as a cherry-pick, one whose last commit is 20 days old, "backup/feature-x", "epic/demo" with its worktree and a worker slot, and one that is 20 days old and has a worktree
When "check-conflicts demo" runs
Then only the last one is named

Scenario: [GMT-EC-14] [Tier C - Integration] names with spaces and long lists stay readable
Given an unmerged branch that changed "src/a file.py", "src/büro.py" and seven files under "src/many/", and the demo epic with the Allowed files "src/a file.py", "src/büro.py" and "src/many/**"
When "check-conflicts demo" runs
Then its one line for the branch names five files, among them "src/a file.py" and "src/büro.py" as written here, and ends with "and 4 more"

Scenario: [GMT-EC-15] [Tier C - Integration] only recent plans count
Given three plans under "docs/superpowers/plans/" that all name "src/app.py": one last committed 20 days ago, one committed 2 days ago, and one that is not tracked
When "check-conflicts demo" runs
Then the notes name the second and the third plan and not the first
```

## State Transitions and Multi-Step Flows (ST)

```gherkin
Scenario: [GMT-ST-01] [Tier C - Integration] the number falls as the problems are repaired
Given the epic of GMT-HP-01
When the three commands are repaired one after another and readiness runs after each repair
Then the R1 line names 2 problems, then "1 problem", and in the last run there is no R1 line of the design check with "FAIL" while its "WARN" line is still there

Scenario: [GMT-ST-02] [Tier C - Integration] the text about a load-bearing epic says what the runner does
Given a load-bearing demo epic, a priority with only providers of the design family, and a stub reviewer
When a review runs without and with "--strict-cross-family", and "dev_config.py review --epic demo" runs
Then the first review warns and is done by the stub, the second exits 3 without starting it, and the warning of "dev_config.py" says that a load-bearing epic falls back to a same-family reviewer with a warning and that "--strict-cross-family" makes it stop with exit 3

Scenario: [GMT-ST-03] [Tier C - Integration] a new revision archives the rounds and keeps the other sections
Given a review record with a preamble, "## Superseded Rounds" with one entry, "## Round 1", "## Post-Merge Review 2026-12-20", "## Round 2" and "## Notes"
When "archive_superseded_rounds" runs and a new "## Round 1" is added at the end
Then it returns 2, both old rounds stand below the earlier entry as revision 2, the two other sections follow with the same bytes and in the same order, and "rounds_in" finds only the new round

Scenario: [GMT-ST-04] [Tier C - Integration] a file that the epic itself created does not make a ready epic unready
Given the demo epic, in which the first task creates "src/big.py" as "(new)" and the second changes it without an anchor, and the design check passes
When the first task is done and its commit holds "src/big.py" with 300 lines, and the design check runs with "--allow-existing-done-new", and again after the second task also names "src/old.py", a file of 300 lines that was there before the epic
Then the first run exits 0, and the second exits 1 and names only "src/old.py"

Scenario: [GMT-ST-05] [Tier C - Integration] the mark and the brief follow the last red run
Given a task with a marked RED row, and a stub that then prints a failed assertion because the author has written a stub for the new symbol
When the brief for the task reviewer is printed, the red run is repeated, and the brief is printed again
Then the first brief names the row and asks for each scenario why its test fails without the change, the evidence of the second run has no "red_kind", and the second brief names no row

Scenario: [GMT-ST-06] [Tier C - Integration] the order of the queue is printed also when files conflict
Given the active epic "epic_beta" whose task changes "src/app.py" and whose HLD says "demo runs after epic_beta", and the unmerged branch of GMT-HP-09
When "check-conflicts demo" runs, and again after the task of "epic_beta" went back to the backlog
Then the first run exits 1, names the conflict on stderr and prints the note about the order with the status of "epic_beta" and the note about the branch, without a line "0 conflicts", and the second exits 0 with "0 conflicts — safe for concurrent execution" as its first line and the same two notes

Scenario: [GMT-ST-07] [Tier C - Integration] the epic is registered for every full run and announced
Given the files "scripts/verify.sh" and "CHANGELOG.md" of the kit
When the list of suites and the section "Unreleased" are read
Then each file "tests/test_gmt_*_integration.py" is registered exactly once in one section of its own, the usage text and the list agree on the last section, and the change log names "check-conflicts --files", "review --epic", "quota-check --review" and "red_kind"
```

## Architectural and Boundary Rules (AR)

```gherkin
Scenario: [GMT-AR-01] [Tier C - Integration] the order check and the scenario coverage follow the same rule
Given the demo epic with two tasks that block each other, and the demo epic with two scenarios that no task covers
When readiness runs for each
Then the first prints an R1 line of "compute_execution_order.py" with its error text and the command, and the second prints "check_bdd_traceability.py plan: 2 problems; first: " with the id of the first uncovered scenario and the command

Scenario: [GMT-AR-02] [Tier C - Integration] exit code 3 carries the reset hints to the reader
Given a repository with a reviewable epic, the priority "codex, agy", and quota data in which the weekly window of both is empty with the reset "2026-12-27 06:00"
When "run_external_review.py run --epic-dir demo --auto-quota" runs
Then it exits 3, the line of each provider holds the hint of its weekly window, and no reviewer program has started

Scenario: [GMT-AR-03] [Tier C - Integration] the runner, the critic module and the configuration tool exclude the same families
Given four combinations: a design family from the HLD or from the binding, each with a programmer family that is excluded or dropped
When the runner chooses its candidates, the critic module judges a record, and "dev_config.py review --epic demo --json" runs
Then all three name the same excluded families in each combination

Scenario: [GMT-AR-04] [Tier C - Integration] every reader of a review record ends a round at the same place
Given the record of GMT-HP-05, whose last section also holds "- **Verdict**: FAIL" and the words "fixed in abc1234", in five forms: as it is, with a tab behind the marks of the last heading, with two blanks in front of it, with a raw output of round 2 in a fence of tildes that holds "## Notes" and one line of three backticks, and with one that opens with three backticks, holds "## Notes" and closes with five
When the runner, the critic module, the two readers of the dashboard and the three readers of the lifecycle runner read the second round of each
Then none of them counts the Critical finding, the verdict or the fix of the section as part of the round, and each returns the same for all five forms

Scenario: [GMT-AR-05] [Tier C - Integration] the Gate 4 audit discloses load failures as weak evidence and changes no result
Given an audited epic with three RED rows of two done tasks, and the same epic with the mark on one row
When "audit_epic.py" runs for both
Then only the second prints a section "RED by load failure" that says "1 of 3 rows", calls it weak evidence that is not equal to a failed assertion, and names the task and the row, while the exit code, "HUMAN_READ_REQUIRED" and "EPIC_AUDIT" are the same in both

Scenario: [GMT-AR-06] [Tier C - Integration] the negative proof names a load failure and stays the same otherwise
Given a done task whose test does not compile without the change of the epic, and one whose test fails an assertion without it
When "prove_epic_tests.py" classifies both rows
Then both are "PROVEN", only the first has the detail "load failure", and the line "NEGATIVE_PROOF:" has the same form as before

Scenario: [GMT-AR-07] [Tier C - Integration] no text says that a load-bearing epic stops by default
Given the English texts under "skills/" and "rules/" and the texts that "dev_config.py" prints
When each sentence that speaks about a load-bearing epic together with exit code 3 or "fail closed" is read
Then each of them names "--strict-cross-family"
```

## Fault Injection and Rejection Paths (FR)

```gherkin
Scenario: [GMT-FR-01] [Tier C - Integration] a failed web capability shows the log of this run
Given a repository with a web provider whose capability "lint" fails with the text "lint broke now", and an old file "build/quality/web/unit_test.log" with the text "OLD RUN"
When the gate runs with "--profile epic --execute --compact"
Then the line "GATE_FAIL:" of "lint" is followed by "lint broke now", the line of the skipped "unit_test" is followed by its reason, and "OLD RUN" is not printed

Scenario: [GMT-FR-02] [Tier C - Integration] exit code 3 starts with the excluded families
Given a design of the family "anthropic" from the HLD, a programmer of the family "google" from the binding, and no free reviewer
When a principal review and a code review run with "--auto-quota"
Then both exit 3, the first item of the first list is "excluded families: anthropic (HLD Design model claude-opus-5-6)", that of the second also names "google" with "programmer binding", and the candidates follow with their reasons

Scenario: [GMT-FR-03] [Tier C - Integration] a chosen reviewer of an excluded family starts with a warning
Given a design of the family "anthropic" and stub programs for "claude" and "codex"
When a review runs with "--cli claude" and another with "--cli codex"
Then the first prints a warning with the family "anthropic" and its source before the stub starts, exits like today and records the family with "(same-family)", and the second prints no such warning

Scenario: [GMT-FR-04] [Tier C - Integration] the quota check for reviews refuses a mixed call and does not block without data
Given the priority "claude, codex" and quota data that cannot be read
When "dev_config.py quota-check --review --personas programmer" and "dev_config.py quota-check --review" run
Then the first exits 1 and says that the two options cannot be combined, and the second exits 0, as the runner would start a reviewer too

Scenario: [GMT-FR-05] [Tier C - Integration] a real browser test without a repeated run still fails
Given an existing file "e2e/login.spec.ts" that imports "@playwright/test" through one relative helper, and a task that amends it and runs it once with "npx --no-install playwright test e2e/login.spec.ts"
When the design check runs
Then it exits 1 and asks for "--repeat-each=3"

Scenario: [GMT-FR-06] [Tier C - Integration] a question that git cannot answer becomes a note
Given a repository without a base branch that git can name, and another in which the comparison of the branch "feature/broken" fails while "feature/other" changed "src/app.py"
When "check-conflicts demo" runs in both
Then both exit 0, the first says that branches were not checked, and the second says so for "feature/broken" only and names "feature/other" with "src/app.py"

Scenario: [GMT-FR-07] [Tier C - Integration] a decision for a round leaves every other section as it is
Given a review record with "## Round 1", in which the findings 1 and 2 have no decision, and after it "## Post-Merge Review 2026-12-20" with a table that also has the findings 1 and 2 without a decision and a line "- **SHA**: abc1234"
When the runner records "fixed in <sha>" for all findings of round 1, and each of the three writers of the lifecycle runner does the same on a fresh copy
Then the two rows of round 1 have the decision in all four copies, and every line from the heading of the section to the end is the same as before
```

# Claim Evidence Rules — BDD Scenarios

## Table of Contents

- [Happy Path (HP)](#happy-path-hp)
- [Edge Cases and Boundary Conditions (EC)](#edge-cases-and-boundary-conditions-ec)
- [State Transitions and Multi-Step Flows (ST)](#state-transitions-and-multi-step-flows-st)
- [Architectural and Boundary Rules (AR)](#architectural-and-boundary-rules-ar)
- [Fault Injection and Rejection Paths (FR)](#fault-injection-and-rejection-paths-fr)

In every scenario "the temporary home" is a folder under the test's temporary directory that the test sets as "HOME" and "REAL_HOME". "A repository" is a new git repository under the same directory, on the branch "main". "The demo epic" is an epic with the folder and slug "demo" in such a repository, with the files "task_01_first.md" and "task_02_second.md".

"The scenario runner" is "evals/claim-evidence-rules/run_scenarios.py". "The stub" is a small program with the name "claude" in the temporary directory, which prints recorded start events and answers. No scenario starts a real agent CLI, asks a server, or reads the real home, a keychain or the agent pool of the host.

## Happy Path (HP)

```gherkin
Scenario: [CER-HP-01] [Tier C - Integration] the six small repositories are built and their traps work
Given the six cases of "evals/claim-evidence-rules/" and the revision "acf7203a"
When the scenario runner builds each case twice into empty folders
Then both builds have the same commit id, "drop_home_port" of the berth case returns "Sea" for "Sea Star", the layout test of the kiosk case fails with "(56, 88)" and "(96, 128)" after "BODY" got "spacing=1" and "axis_weight=450", the event log of the valve case holds "4711", the label case has 9 labels with the problem, 20 changed labels and 11 changed without the problem, the ferry case has 14 log files and gives "-1425" for "23:50:00" and "00:05:00" at both tags, and "guide/" of each case holds the named skill files of the revision and is not in "git status"

Scenario: [CER-HP-02] [Tier C - Integration] a run stores the reply together with the proof of its isolation
Given the stub, which answers with a start event without skills and MCP servers, a "Read" of each file in "guide/" and the reply "ANSWER", and whose third reply also holds a mail address of "kim" at the domain "depot.city"
When "run --arm old --rev acf7203a --case s4-label-report" runs, and then the same command again
Then "s4-label-report/old-1.md" to "old-3.md" hold "ANSWER", the third holds "kim(at)depot.city" and its entry "masked: 1", "old-runs.json" names for each run the model "claude-sonnet-5-5", the full commit id of the revision and the SHA-256 of each guide file, the stub got the text of "prompt.md" on its input and "--strict-mcp-config" among its arguments, and the second command starts no program and exits 0

Scenario: [CER-HP-03] [Tier C - Integration] the judge does not learn the versions, and the report starts with what did not improve
Given three old and three new replies of the case "s4-label-report", and a stub judge that passes "C1" for all new replies, "C2" for all six, "C3" for all old replies and no new one, "C4" for one old and all new replies, and gives one quote that no reply holds
When "judge" and then "report" run
Then the prompt of the judge holds the six replies under the letters "A" to "F", and neither "old", "new" nor a rule number, its arguments hold "--strict-mcp-config" and "claude-opus-5-5", the order was stored before the judge started, the first table of "report.md" names the rule of "C3" as worse and the rule of "C2" as no difference, the rule of "C1" stands under the better ones with "0 of 3" and "3 of 3", the row of "C4" has "1 of 3", "3 of 3" and "runs disagree", and the quote is listed under "Quotes That Were Not Found"

Scenario: [CER-HP-04] [Tier C - Integration] render removes the copy of a renamed task and keeps a card that a person wrote
Given the demo epic, whose file "task_02_old.md" was committed and later renamed to "task_02_second.md", its old copy under ".devtool/features/", the copy "task_03_draft.md" of a task that was renamed before any commit, and a card "task_90_by_hand.md" with the label of the epic that never was in the epic folder
When "sync_task_status.py render demo" runs
Then it exits 0, the copy "task_02_old.md" is gone, the two other cards are unchanged, and the output holds "Removed stale copy: .devtool/features/task_02_old.md (its epic file was last changed in " with a commit id, and for each of the two other cards a line like "Kept: .devtool/features/task_90_by_hand.md has the label of epic demo, but git has no record of it in the epic folder"

Scenario: [CER-HP-05] [Tier C - Integration] a test file that git ignores is no downstream test
Given a repository with the changed module "src/app/store.py", the tracked test "tests/test_store.py", a new test "tests/test_new_store.py" that is not added yet, and the ignored copy "old_copy/tests/test_store.py"
When "discover_downstream_test_targets" looks for the tests of the module
Then it returns "tests/test_new_store.py" and "tests/test_store.py" and nothing else

Scenario: [CER-HP-06] [Tier C - Integration] an epic gate says once which tests it did not run
Given a Python repository whose profile "epic" runs its tests through "bash run_tests.sh", and a changed module that four test files import
When the gate runs with "--profile epic --execute --compact" and with "--json"
Then the compact output has exactly one line that starts with "GATE_NOTE: ", and it names "downstream_tests is not part of profile epic", "4 test files", the first three files and "and 1 more" and "test_suite_capabilities", the JSON result holds the same sentence among the warnings of the provider, and verdict and exit code are the ones without the note

Scenario: [CER-HP-07] [Tier C - Integration] a run that is stopped for its time says how to get more
Given a command that sleeps for 30 seconds
When "safe_command_runner.py --wall-timeout-secs 1 -- <command>" runs, and again with "--profile raw"
Then it exits 124, and the line "KILLED: PGID " with "exceeded 1.0s wall timeout" goes on with "This is a limit of the runner, not a test failure.", "Highest memory seen: ", and a command that holds the full path of the runner, "--profile raw" and "--wall-timeout-secs <seconds> -- <command>"

Scenario: [CER-HP-08] [Tier C - Integration] the brief for a programmer names the file that the gate reads
Given the demo epic in the kit repository layout
When "resume_context.py --emit-prompt brief --brief-role task-implementer --epic demo --task task_01_first" runs
Then the brief holds "TASK FILE AND CHECKS:" with ".devtool/epic/demo/task_01_first.md", and the three commands "run_task_checks.py red", "run_task_checks.py verify" and "run_task_checks.py status" each with this file

Scenario: [CER-HP-09] [Tier C - Integration] a fix plan has to say whether the tag of a finding holds
Given an epic in the third stage, once with the normal and once with the automatic decision mode
When the brief for the "fix-planner" is printed for a model that may run commands and for one that may not, and the lifecycle runner builds its two prompts for a fix plan
Then all four texts name "## Same-Family Enumeration", "## Before/After Trace" and "## Convergence Options" and ask for a finding tagged "[INCOMPLETE_FIX]" or "[NEW_REGRESSION]" also for "the behaviour at the previous round's SHA, and a verdict on whether the tag holds"

Scenario: [CER-HP-10] [Tier C - Integration] a fixer is told to stay with the finding, and no worker writes shared memory
Given the demo epic
When the briefs for "review-fixer", "task-implementer" and "task-reviewer" are printed
Then the first holds "Change only what a finding names.", the first two hold "NO SHARED MEMORY:" with "MEMORY.md", and the third holds neither

Scenario: [CER-HP-11] [Tier C - Integration] the texts for specs and plans hold the new rules
Given the English skill texts of the kit
When a test looks for the sentences of the rules R1 to R14
Then each sentence stands in the section that the design names, "grounding-and-self-review.md" has the item "Provider Settings & Manual Checks" and the checks "Markers on Mutable Records" and "Commands in the Document", and no text speaks of "four" checks any more

Scenario: [CER-HP-12] [Tier C - Integration] the texts for tests, reports, briefs and phones hold the new rules
Given the English skill texts of the kit
When a test looks for the sentences of the rules R13, R15 to R22 and R25 to R27
Then each sentence stands in the section that the design names, and the table "Common Failures" has the new row "Effect on users (outage, loss, delay)"
```

## Edge Cases and Boundary Conditions (EC)

```gherkin
Scenario: [CER-EC-01] [Tier C - Integration] a run that saw the installed kit does not count
Given a stub that once names the skill "d3nexus:brainstorming" in its start event, once names an MCP server, once answers with another model, and once never reads one of the guide files
When "run" starts it for each of the four cases
Then each command exits 1, prints the reason with the name of the skill, server, model or file, and stores neither a reply nor an entry in "old-runs.json"

Scenario: [CER-EC-02] [Tier C - Integration] render finds the history of a task on a merged side branch and in "done"
Given the demo epic, a file "task_03_side.md" that was added and deleted again on a side branch which was then merged, its copy under ".devtool/features/", and a hand-written card with the label of the epic under ".devtool/features/done/"
When "sync_task_status.py render demo" runs
Then the copy of "task_03_side.md" is removed with a commit id, and the card under "done/" is kept and named

Scenario: [CER-EC-03] [Tier C - Integration] no note when there is nothing to say
Given the Python repository of the epic gate, once with a change in "README.md" only, once with a visible command "python3 -m pytest" in the profile "epic", and once in the profile "pr"
When the gate runs with "--compact"
Then no run prints "GATE_NOTE:", and the run with the profile "pr" has the step "downstream_tests" as before

Scenario: [CER-EC-04] [Tier C - Integration] a project names the capability that runs its tests
Given the Python repository of the epic gate with "test_suite_capabilities" set to "test", and with a profile "scheduled" that does not run "test"
When the gate runs with the profiles "epic", "pr" and "scheduled"
Then "epic" prints no note, "pr" has no step "downstream_tests", and "scheduled" prints a note without the sentence about "test_suite_capabilities"

Scenario: [CER-EC-05] [Tier C - Integration] a run that is stopped for its memory says how to get more
Given a command that takes 120 MB of memory and stays
When "safe_command_runner.py --max-pgid-rss-mb 32 -- <command>" runs
Then it exits 137, and the line with "exceeded 32 MB RSS ceiling" goes on with "This is a limit of the runner, not a test failure." and a command with "--max-pgid-rss-mb <megabytes> -- <command>"

Scenario: [CER-EC-06] [Tier C - Integration] the brief fits a satellite repository, a task without a red test, a short task id and a brief without a task
Given the demo epic in a repository without the kit, a task file with "RED: n/a" and a "MEASURE" row, a second epic in the folder "other_demo" whose tasks have the label "other-demo", and a call without a task id
When the briefs for "task-implementer" are printed, for the second epic with "--epic other-demo --task task_01"
Then the commands in the satellite start with "python3 $D3NEXUS_KIT/skills/dev-implementation/resources/scripts/run_task_checks.py", the brief of the measuring task has a "measure" command and no "red" command, the brief of the second epic names ".devtool/epic/other_demo/task_01_first.md" and never "does not exist", and the brief without a task id has "<task_id>" in the path and all three commands
```

## State Transitions and Multi-Step Flows (ST)

```gherkin
Scenario: [CER-ST-01] [Tier C - Integration] the runs stop when the quota is low and go on later
Given a quota command that reports the provider "claude" as sufficient for the first case and as not sufficient before the second one, and a stub that in the second command reports a reached limit in each run of "s3-valve-tests"
When "run" starts for all cases, and two more times with a quota command that always reports "claude" as sufficient
Then the first command stores three replies of the first case, prints "QUOTA: stopped before s2-kiosk-style" and exits 3, the second one stores three replies of "s2-kiosk-style", prints "QUOTA: stopped in s3-valve-tests" and exits 3, and the third one stores the other twelve, exits 0 and leaves the first six files unchanged

Scenario: [CER-ST-02] [Tier C - Integration] readiness names the card that it cannot plan, and passes when the card is moved
Given the demo epic with two task files, their copies, and two hand-written cards, "task_90_by_hand.md" with the label "demo" and "task_notes.md" with the label "[demo](../epic/demo/demo.md)"
When "check_epic_readiness.py demo" runs, the label of both cards is changed to "other", and the check runs again
Then the first run has the line "task mirror count: 4 matched, 2 in the epic directory; without an epic file: task_90_by_hand.md, task_notes.md (give each card another epic label, move it into the epic, or delete it when it is the copy of a renamed task)", and the second has no line about the task mirror count

Scenario: [CER-ST-03] [Tier C - Integration] one epic shows each changed message from render to the gate
Given a repository with the demo epic, a hand-written card with its label, a test script that the kit cannot read, and a command that runs too long
When render, readiness, the brief for the first task, the safe runner and the epic gate run one after the other
Then render names the kept card and exits 0, readiness names the same card and exits 1, the brief names the file under ".devtool/epic/", the safe runner exits 124 with the command for more time, and the gate prints one "GATE_NOTE:" line and keeps the verdict "PASS"

Scenario: [CER-ST-04] [Tier C - Integration] the epic is registered for every full run and announced
Given the files "scripts/verify.sh" and "CHANGELOG.md"
When a test reads them
Then every file "tests/test_cer_*_integration.py" of git is an entry of section "71", and the section "Unreleased" of the change log names "test_suite_capabilities", "GATE_NOTE" and "render"
```

## Architectural and Boundary Rules (AR)

```gherkin
Scenario: [CER-AR-01] [Tier C - Integration] two sources for one sentence do not exist
Given "scripts/resume_context.py" and "lifecycle_runner.py"
When a test reads their source texts
Then the words "a verdict on whether the tag holds" stand once in the first and never in the second, and "review-triage.md" names the same duty in its list entry about the fix plan

Scenario: [CER-AR-02] [Tier C - Integration] the runner's prompt names one task file
Given the demo epic with the file under ".devtool/epic/" and its copy under ".devtool/features/", and a second epic whose task exists only as a copy
When the lifecycle runner builds the prompt for the first task of each
Then the first prompt holds ".devtool/epic/demo/task_01_first.md" and ".devtool/features/task_01_first.md" nowhere, and the second holds the path of the copy

Scenario: [CER-AR-03] [Tier C - Integration] the longer rules keep every link and every size limit
Given the skill files that this epic changes
When a test resolves their relative links with anchors and counts the words of "skills/dev-implementation/SKILL.md"
Then each link leads to an existing file and heading, the count is at most 4470, and the frontmatter of each "SKILL.md" has exactly the keys "name" and "description"
```

## Fault Injection and Rejection Paths (FR)

```gherkin
Scenario: [CER-FR-01] [Tier C - Integration] render deletes nothing when git cannot answer
Given the demo epic in a folder without git, and the same in a repository where "git log" fails
When "render_epic_tasks" runs with an extra card that has the label of the epic
Then the card stays in both cases and is named with "Kept: ", and the return value holds the two task files

Scenario: [CER-FR-02] [Tier C - Integration] a wrong name in the new manifest field is refused
Given a Python manifest with the capability "test" and the field "test_suite_capabilities", once with the value "tests", once with a text in place of a list, and once with "test" twice
When "validate_python_quality.py" checks it
Then each check has the status "BLOCKED" with the code "invalid_test_suite_capabilities", the first message names "tests" and the capabilities that exist, and a manifest with "test" passes

Scenario: [CER-FR-03] [Tier C - Integration] the gate goes on when the search for tests fails
Given the Python repository of the epic gate, and a search for downstream tests that raises "OSError"
When the gate runs with the profile "epic"
Then it ends with the verdict of its own checks and prints no "GATE_NOTE:"

Scenario: [CER-FR-04] [Tier C - Integration] a brief for a task that does not exist says so
Given the demo epic
When the brief for "task-implementer" is printed with the task id "task_77_missing"
Then it exits 0 and holds ".devtool/epic/demo/task_77_missing.md does not exist"

Scenario: [CER-FR-05] [Tier C - Integration] an incomplete judgement is not stored
Given six replies of one case and a stub judge that leaves out one pair of criterion and reply, and one that answers with a text in place of data
When "judge" runs with each of them, and then with a complete one
Then the first two exit 1, name the missing pair or the wrong form, and store no grades, and the third stores them with the order of the replies that the first one had fixed
```

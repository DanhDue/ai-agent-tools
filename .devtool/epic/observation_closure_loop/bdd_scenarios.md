# Observation Closure Loop — BDD Scenarios

## Table of Contents

- [Happy Path (HP)](#happy-path-hp)
- [Edge Cases and Boundary Conditions (EC)](#edge-cases-and-boundary-conditions-ec)
- [State Transitions and Multi-Step Flows (ST)](#state-transitions-and-multi-step-flows-st)
- [Architectural and Boundary Rules (AR)](#architectural-and-boundary-rules-ar)
- [Fault Injection and Rejection Paths (FR)](#fault-injection-and-rejection-paths-fr)

## Happy Path (HP)

```gherkin
Scenario: [OCL-HP-01] [Tier C - Integration] obs-close --status declined archives an open entry with the declined status and prints only temporary paths
Given a temporary observation log holding "2600-open-entry.md" with "status: open" and "D3NEXUS_OBS_DIR" set to the parent of that log
When "observation_log_tools.py close 2600 --status declined --resolution 'Not a kit defect'" runs
Then the command exits 0, "2600-open-entry.md" is absent from the log directory, "archive/2600-open-entry.md" contains "status: declined", "resolved: <today>" and 'resolution: "Not a kit defect"', and every path printed on stdout starts with the temporary directory

Scenario: [OCL-HP-02] [Tier C - Integration] obs-close-epic closes the resolved id and notes the partial id of an epic whose HLD is Done on the base branch
Given a temporary git repository whose branch "main" holds ".devtool/epic/demo/demo.md" with "- **Status**: Done" and an Observations Addressed table with the rows "2600 | resolved |" and "2601 | partial | The check runs for Python tasks only.", and a temporary log holding open entries 2600 and 2601
When "observation_log_tools.py close-epic demo --base main" runs
Then the command exits 0, "archive/2600-*.md" contains "status: actioned" and a resolution that starts with "Resolved by epic demo, on main at ", entry 2601 stays in the log directory with "status: open", and its body ends with a paragraph that starts with "**Status note (" and contains "epic demo" and "Partly delivered. Still open: The check runs for Python tasks only."

Scenario: [OCL-HP-03] [Tier C - Integration] obs-check warns for an open observation that a Done epic lists as resolved
Given a temporary git repository holding ".devtool/epic/demo/demo.md" with "- **Status**: Done" and the table row "2600 | resolved |", and a temporary log in which entry 2600 has "status: open"
When "observation_log_tools.py obs-check" runs from the repository root
Then stdout contains the line "  WARN landed epic demo lists #2600 as resolved but it is open: run d3nexus obs-close-epic demo", stdout contains "ok   checked 1 active observation files", and the command exits 0

Scenario: [OCL-HP-04] [Tier C - Integration] readiness accepts a valid table and the audit prints the declared outcomes before the Result line
Given a temporary epic whose current HLD holds the table rows "2600 | resolved |" and "2601 | partial | Only Python is covered.", a temporary log holding open entries 2600 and 2601, and a completed fixture epic for the audit with the same table
When "check_epic_readiness.py demo" and "audit_epic.py --epic-dir demo --base main" run
Then readiness prints no line that contains "observations addressed" and exits 0, the audit prints "OBSERVATIONS_ADDRESSED: resolved=2600 partial=2601" on the line directly before the line that starts with "Result:", the last two audit lines start with "HUMAN_READ_REQUIRED:" and "EPIC_AUDIT:", and "build/quality/epic_audit.json" holds "observations_addressed" equal to {"state": "declared", "resolved": [2600], "partial": [2601]}

Scenario: [OCL-HP-05] [Tier C - Integration] the Archival sections state that obs-close archives at once and takes a status
Given the files "skills/task-observer/references/observation-log.md" and "skills/task-observer/references/how-to-log.md" of the repository
When the section "## Archival" of the first file and the section "## Archival on Write" of the second file are read
Then each section contains "d3nexus obs-close --status", each section contains the sentence "The entry is in `archive/` when the command returns.", each section contains the sentence "A resolved entry never stays in `observation-log/`.", and each section contains the sentence "On every write, first move any already-resolved file that a hand edit left in `observation-log/` to `archive/`."

Scenario: [OCL-HP-06] [Tier C - Integration] Section 61 registers the six suites and an epic is closed end to end after its merge
Given the file "scripts/verify.sh" of the repository, and a temporary git repository in which branch "epic/demo" holds an HLD with "- **Status**: Done" and the table row "2600 | resolved |", branch "main" holds the same HLD with "- **Status**: In Progress", and a temporary log holds the open entry 2600
When the Section "61" entries of "scripts/verify.sh" are read, "epic/demo" is merged into "main" with "git merge --no-ff", and "observation_log_tools.py close-epic demo --base main" runs
Then Section "61" lists exactly the six files "tests/test_ocl_*_integration.py" that exist on disk, the close command exits 0, "archive/2600-*.md" contains "status: actioned", and a following "observation_log_tools.py obs-check" prints no line that contains "landed epic"
```

## Edge Cases and Boundary Conditions (EC)

```gherkin
Scenario: [OCL-EC-01] [Tier C - Integration] obs-close keeps actioned as the default, accepts superseded and rejects a status that is not a resolved one
Given a temporary log holding the open entries 2600, 2601 and 2602
When "close 2600 --resolution 'Fixed in abc1234'" runs, then "close 2601 --status superseded --resolution 'by #2600'" runs, then "close 2602 --status open --resolution 'x'" runs
Then "archive/2600-*.md" contains "status: actioned", "archive/2601-*.md" contains "status: superseded" and 'resolution: "by #2600"', the third command exits 2 with "invalid choice" on stderr, and entry 2602 is still in the log directory with "status: open"

Scenario: [OCL-EC-02] [Tier C - Integration] obs-close-epic exits 0 with one line for an epic that declares None and does not need the observation log
Given a temporary git repository whose branch "main" holds a Done HLD whose Observations Addressed section body is the single line "None.", and "D3NEXUS_OBS_DIR" set to a folder that does not exist
When "observation_log_tools.py close-epic demo --base main" runs
Then the command exits 0, stdout is exactly the one line "obs-close-epic: epic demo declares no observations; nothing to close", and stderr is empty

Scenario: [OCL-EC-03] [Tier C - Integration] obs-check gives no landed-epic warning for the five cases that are not a missed close
Given a temporary git repository with five epics: "nosection" (Done, no Observations Addressed section), "inflight" (Status "In Progress", row "2600 | resolved |"), "partialonly" (Done, row "2601 | partial | Rest is open."), "archived" (Done, row "2602 | resolved |") and "lowercase" (Status "done", row "2603 | resolved |"), and a temporary log in which 2600, 2601 and 2603 are open and 2602 is in "archive/"
When "observation_log_tools.py obs-check" runs from the repository root
Then stdout contains exactly one line that contains "landed epic", that line names "lowercase" and "#2603", and the command exits 0

Scenario: [OCL-EC-04] [Tier C - Integration] a missing table is a warning on a current HLD, nothing on a legacy HLD, and None is clean
Given three temporary epics: "current" (HLD with a "Change kind" line and no Observations Addressed section), "legacy" (packaged, HLD without a "Change kind" line and without the section) and "declared" (current HLD whose section body is "None.")
When "check_epic_readiness.py" runs on each epic and "audit_epic.py --epic-dir <epic> --base main" runs on a completed copy of "current" and of "declared"
Then readiness on "current" prints "R7 WARN observations addressed: the HLD has no `## Observations Addressed` section", readiness on "legacy" and on "declared" prints no line that contains "observations addressed", the audit of "current" prints "OBSERVATIONS_ADDRESSED: section missing", and the audit of "declared" prints "OBSERVATIONS_ADDRESSED: none declared"

Scenario: [OCL-EC-05] [Tier C - Integration] no task-observer file keeps a phrase of the grace period or the old staging path
Given every Markdown file under "skills/task-observer/" whose name does not end in ".vi.md"
When each file is searched for the phrases "stay until the next", "stays until tomorrow", "grace period", "Do NOT archive same-session" and "[workspace folder]/skill-updates"
Then no file contains any of the five phrases

Scenario: [OCL-EC-06] [Tier C - Integration] the finish instructions name obs-close-epic with its base and drop the close-obs comment
Given the file "skills/finishing-a-development-branch/SKILL.md" and a temporary workspace with a recorded epic "demo"
When the skill file is read and "resume_context.py --emit-prompt finish --epic demo" and "resume_context.py --emit-prompt brief --brief-role stage4-integrator --epic demo" run
Then the skill file contains "obs-close-epic <epic_dir> --base <base>" and does not contain "Append --close-obs", and the output of each of the two commands contains "obs-close-epic"
```

## State Transitions and Multi-Step Flows (ST)

```gherkin
Scenario: [OCL-ST-01] [Tier C - Integration] closing a parked entry prints its condition, keeps it in the resolution and leaves a log that passes the strict check
Given a temporary log holding "2080-parked-entry.md" with "status: parked" and 'parked_until: "Wait for upstream merge"'
When "close 2080 --resolution 'Delivered in abc1234'" runs and then "obs-check --log-dir <log>" runs
Then the first command prints "note: #2080 was parked until: Wait for upstream merge", "archive/2080-parked-entry.md" contains "status: actioned", the line "parked_until:" with no value, and 'resolution: "Delivered in abc1234 (was parked until: Wait for upstream merge)"', and the second command exits 0

Scenario: [OCL-ST-02] [Tier C - Integration] obs-close-epic changes nothing on a dry run, is safe to run twice and leaves a parked partial entry parked
Given a temporary git repository whose branch "main" holds a Done HLD with the rows "2600 | resolved |" and "2601 | partial | Rest is open.", and a temporary log in which 2600 is open and 2601 is parked with 'parked_until: "Upstream ships"'
When "close-epic demo --base main --dry-run" runs, then "close-epic demo --base main" runs twice
Then after the dry run both files are byte-for-byte unchanged and stdout names "2600" and "2601", after the first real run 2600 is in "archive/" and 2601 still has "status: parked" and 'parked_until: "Upstream ships"', the second real run exits 0 and prints "#2600 is already archived", and the body of 2601 contains the text "**Status note (" exactly once

Scenario: [OCL-ST-03] [Tier C - Integration] obs-check reports the age of a staged batch and names only the staged skill whose live directory changed on a later day
Given a temporary git repository holding "skills/alpha/SKILL.md" and "skills/beta/SKILL.md" committed with the committer date "2026-11-10T12:00:00", one more commit to "skills/alpha/SKILL.md" with the committer date "2026-11-20T12:00:00", an untracked folder "skill-observations/skill-updates/2026-11-18/" holding the sub-folders "alpha", "beta" and "gamma", and the log directory "skill-observations/observation-log/" with one open entry
When "observation_log_tools.py obs-check --log-dir skill-observations/observation-log" runs from the repository root
Then stdout contains "  WARN staged batch 2026-11-18 is <n> days old" where <n> is the number of days from 2026-11-18 to today, stdout contains "  WARN staged batch 2026-11-18: live skills/alpha changed after staging", stdout contains no line that names "skills/beta" or "skills/gamma", and the command exits 0

Scenario: [OCL-ST-04] [Tier C - Integration] an archived id is a warning before the epic is Done and silent after, and the final report shows the audit line
Given a temporary epic whose current HLD lists "2600 | resolved |" while entry 2600 is in "archive/" of the temporary log, and a "build/quality/epic_audit.json" bound to HEAD that holds "observations_addressed" equal to {"state": "declared", "resolved": [2600], "partial": []}
When "check_epic_readiness.py demo" runs with the HLD Status "Draft (Stage 2)", runs again after the Status is changed to "Done", and "render_final_executive_report" of the lifecycle runner is called
Then the first run prints "R7 WARN observations addressed: #2600 is already archived", the second run prints no line that contains "observations addressed", and the report text contains the line "OBSERVATIONS_ADDRESSED: resolved=2600 partial=none"

Scenario: [OCL-ST-05] [Tier C - Integration] both review references fix the parked_until prefix of a staged fix and the re-check rule that follows from it
Given the files "skills/task-observer/references/weekly-review.md" and "skills/task-observer/references/surfacing-and-acting.md"
When each file is read
Then each file contains the sentence "`staged batch skill-updates/<date>` is the mandatory, exact prefix of `parked_until` for a staged fix.", each file contains 'parked_until: "staged batch skill-updates/<date> is installed"', neither file tells the reader to write "status: actioned" for a fix that is only staged, and "weekly-review.md" contains the sentence "An entry whose `parked_until` starts with that prefix never goes back into the queue."

Scenario: [OCL-ST-06] [Tier C - Integration] a skipped close is reported by obs-check until the printed command is run
Given a temporary git repository in which "epic/demo" with a Done HLD and the row "2600 | resolved |" has been merged into "main", and a temporary log in which entry 2600 is still open
When "observation_log_tools.py obs-check" runs, then the command named in its warning runs as "observation_log_tools.py close-epic demo --base main", then "obs-check" runs again
Then the first check prints one line that contains "landed epic demo lists #2600", the close command exits 0, and the second check prints no line that contains "landed epic"
```

## Architectural and Boundary Rules (AR)

```gherkin
Scenario: [OCL-AR-01] [Tier C - Integration] a close rewrites four frontmatter keys and nothing else, for each resolved status
Given a temporary log holding an open entry whose frontmatter has the keys "id", "title", "status", "type", "skill", "siblings_checked", "date", "parked_until", "resolved", "resolution" and "reference", and whose body is "**Issue:** Keep body verbatim."
When "close <id> --status <status> --resolution 'Done'" runs once for each of "actioned", "declined" and "superseded" on a fresh copy of the entry
Then in each archived file the lines of the keys "id", "title", "type", "skill", "siblings_checked", "date" and "reference" are identical to the original lines, the body is identical to the original body, and only the lines of "status", "parked_until", "resolved" and "resolution" differ

Scenario: [OCL-AR-02] [Tier C - Integration] obs-close-epic decides from the base branch and never from the files of the checkout, and the kit CLI routes the command
Given a temporary git repository in which "main" holds a Done HLD with the row "2600 | resolved |", the checkout is on branch "work" where the committed HLD says "- **Status**: In Progress", and a second repository in which "main" holds "- **Status**: In Progress" while the working file of the checkout was edited to "Done" and not committed
When "close-epic demo --base main" runs in each repository, and the tables "SUBCOMMANDS" and "SUBCOMMAND_PREFIX_ARGS" of "bin/d3nexus" are loaded
Then the first run exits 0 and archives 2600, the second run exits 2 with "Status" on stderr and leaves 2600 open, "SUBCOMMANDS" maps "obs-close-epic" to "scripts/observation_log_tools.py" with its keys in alphabetical order, and "SUBCOMMAND_PREFIX_ARGS" maps "obs-close-epic" to ["close-epic"]

Scenario: [OCL-AR-03] [Tier C - Integration] the new warnings belong to obs-check only and never change an exit code
Given a temporary git repository with a Done epic that lists the open entry 2600 as resolved, a staged batch folder "skill-observations/skill-updates/2026-11-18/alpha/", and a second entry whose frontmatter has an invalid status
When "observation_log_tools.py check --warn-only --log-dir <log>" runs and "observation_log_tools.py obs-check --log-dir <log>" runs
Then the first command prints no line that contains "landed epic" or "staged batch" and exits 0, and the second command prints one "landed epic" line and one "staged batch 2026-11-18 is" line and exits 1 because of the invalid status only

Scenario: [OCL-AR-04] [Tier C - Integration] readiness degrades to one note when the log cannot be resolved and the audit never needs the log
Given a temporary epic whose current HLD lists "2600 | resolved |" and "D3NEXUS_OBS_DIR" set to a folder that does not exist
When "check_epic_readiness.py demo" and "audit_epic.py --epic-dir demo --base main" run
Then readiness prints "R7 NOTE observations addressed: observation log not found; ids not checked", prints no "R7 FAIL" line, and its Result line counts 0 FAIL, and the audit prints "OBSERVATIONS_ADDRESSED: resolved=2600 partial=none"

Scenario: [OCL-AR-05] [Tier C - Integration] the references name one staging path and still pass the document check
Given the files "weekly-review.md", "skill-authoring.md", "session-start.md", "observation-log.md", "how-to-log.md" and "surfacing-and-acting.md" under "skills/task-observer/references/"
When "check_document.py" runs on the six files and the files are searched for the staging path
Then "check_document.py" exits 0 with "0 findings", "weekly-review.md" and "skill-authoring.md" each contain "skill-observations/skill-updates/", and "session-start.md" contains "d3nexus obs-check" in its step about staged work

Scenario: [OCL-AR-06] [Tier C - Integration] the design skills require the table and this epic's own HLD parses with the shared parser
Given the files "skills/dev-brainstorming/SKILL.md", "skills/dev-designer/SKILL.md", "skills/dev-designer/references/task-template-examples.md" and ".devtool/epic/observation_closure_loop/observation_closure_loop.md"
When the three skill files are read and "parse_observations_addressed" is called on the text of the HLD
Then each of the three skill files contains "## Observations Addressed", and the parser returns declared true, resolved equal to (2505, 2506, 2509), an empty partial tuple and no errors
```

## Fault Injection and Rejection Paths (FR)

```gherkin
Scenario: [OCL-FR-01] [Tier C - Integration] a batch with one unknown id changes no file, whatever status was asked
Given a temporary log holding the open entries 2600 and 2601 and no entry 2999
When "close 2600,2999,2601 --status declined --resolution 'x'" runs
Then the command exits 2, stderr contains "#2999 not found", entries 2600 and 2601 are still in the log directory and byte-for-byte unchanged, and "archive/" holds no file whose name starts with "2600" or "2601"

Scenario: [OCL-FR-02] [Tier C - Integration] obs-close-epic refuses each invalid input with exit 2 and changes nothing
Given a temporary git repository, a temporary log holding the open entry 2600, and one variant per case: base "epic/demo"; no HLD on the base; a Done HLD with no Observations Addressed section; a section whose body is the text "See below."; the rows "abc | resolved |", "2600 | resolved |" twice, "2600 | fixed |", "2600 | partial |" and "2600 | resolved | Some text."; and a valid row "2999 | resolved |" for an id that is in neither directory
When "close-epic demo --base <base>" runs for each variant
Then every run exits 2, stderr names the reason (the base, the missing HLD, the missing section, or the row), and entry 2600 is byte-for-byte unchanged after every run

Scenario: [OCL-FR-03] [Tier C - Integration] obs-check survives a malformed table, a log outside git and folders that are not batches
Given a temporary git repository with a Done epic "broken" whose table has the row "2600 | fixed |", a staged folder "skill-observations/skill-updates/" holding "PENDING.md", a sub-folder "notes" and a sub-folder "2026-11-18" with the skill folder "alpha" whose live "skills/alpha" was last committed with the committer date "2026-11-18T23:00:00", and a second log directory under a temporary folder that is not inside a git repository with a sibling "skill-updates/2026-11-18/alpha/"
When "obs-check" runs on each log
Then the first run prints "  WARN landed epic broken: malformed Observations Addressed table", prints the age line of "2026-11-18" and no line that contains "changed after staging", "notes" or "PENDING", and exits 0, and the second run prints the age line only and exits 0

Scenario: [OCL-FR-04] [Tier C - Integration] readiness fails on each malformed row and on an unknown id, and the audit marks the table malformed
Given a temporary epic with a current HLD and a temporary log holding the open entry 2600, with one variant per case: the rows "abc | resolved |", "2600 | resolved |" twice, "2600 | fixed |", "2600 | partial |", "2600 | resolved | Some text.", and "2999 | resolved |"
When "check_epic_readiness.py demo" runs for each variant and "audit_epic.py --epic-dir demo --base main" runs on a completed copy of the "2600 | fixed |" variant
Then every readiness run exits 1 and prints a line that starts with "R7 FAIL observations addressed:", the line of the last variant contains "#2999 is not in the observation log", and the audit prints "OBSERVATIONS_ADDRESSED: malformed"

Scenario: [OCL-FR-05] [Tier C - Integration] the field tables allow a resolved date for all three resolved statuses and keep one fallback sentence
Given the files "skills/task-observer/references/observation-log.md" and "skills/task-observer/references/how-to-log.md"
When the row of the field "resolved" in the field table of the first file, the comment of the key "resolution:" in the frontmatter template of the second file, and both Archival sections are read
Then the row names "actioned", "declined" and "superseded", the comment names "actioned/declined/superseded", and each Archival section contains exactly once the sentence "Without the kit CLI, write the fields and move the file in the same step."

Scenario: [OCL-FR-06] [Tier C - Integration] the explicit close-obs option still works and obs-close-epic refuses an epic that has not landed
Given a temporary workspace with a recorded epic "demo", a temporary log holding the open entries 2600 and 2601, and a temporary git repository in which only branch "epic/demo" holds the Done HLD with the row "2601 | resolved |" while "main" holds "- **Status**: In Progress"
When "resume_context.py --complete demo 'Milestone text' --close-obs 2600" runs and "observation_log_tools.py close-epic demo --base main" runs
Then the first command exits 0 and "archive/2600-*.md" contains 'resolution: "Milestone text"', and the second command exits 2 with "Status" on stderr and leaves entry 2601 open
```

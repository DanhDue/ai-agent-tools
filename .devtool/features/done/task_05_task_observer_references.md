---
id: "task_05_task_observer_references"
status: "done"
priority: "high"
assignee: null
epic: "observation_closure_loop"
dueDate: null
created: "2026-12-23T17:40:00+07:00"
modified: "2026-12-23T12:28:29Z"
completedAt: "2026-12-23T12:28:29Z"
labels: ["docs", "task-observer"]
order: "a05"
review_tier: "full"
---

# Task 05: Task-Observer References: One Close Path, Staged Is Not Delivered

Epic: [observation_closure_loop](../../epic/observation_closure_loop/observation_closure_loop.md)

## Requirement Analysis

Make the task-observer references say what the tools do (`#2509`, `#2506`):

1. **One close path**: a resolved status is written with `d3nexus obs-close --status`; the entry is in `archive/` when the command returns. Every passage that describes the one-day wait before archival, or that tells the reader to write a resolved status by hand, is rewritten.
2. **Staged is not delivered**: a fix that is only staged is recorded as `status: parked` with `parked_until: "staged batch skill-updates/<date> is installed"`. The prefix `staged batch skill-updates/<date>` is mandatory and exact (Gate 1 condition 2), and an entry that carries it never goes back into the review queue.
3. **One staging path**: `skill-observations/skill-updates/<date>/`, the sibling of `observation-log/`.
4. **Tool-reported staleness**: the session-start step relays the `staged batch` lines of `d3nexus obs-check`.
5. **Install rules**: a staged skill whose live directory changed after staging is installed file by file after a diff; a review writes no script that copies whole directories over live skills.

## Files

Allowed files:
- `skills/task-observer/references/observation-log.md`
- `skills/task-observer/references/how-to-log.md`
- `skills/task-observer/references/weekly-review.md`
- `skills/task-observer/references/surfacing-and-acting.md`
- `skills/task-observer/references/session-start.md`
- `skills/task-observer/references/skill-authoring.md`
- `tests/test_ocl_references_integration.py` (new)

Read-only context:
- `.devtool/epic/observation_closure_loop/observation_closure_loop.md`
- `.devtool/epic/observation_closure_loop/bdd_scenarios.md`
- `.devtool/epic/observation_closure_loop/2026-12-23-observation-closure-loop-design.md`
- `scripts/observation_log_tools.py`
- `skills/task-observer/SKILL.md`
- `skills/task-observer/references/environments.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:writing-skills`.
- The strict check already rejects a resolved file in the active directory (`scripts/observation_log_tools.py:876-880`), so the references are the side that changes.
- No heading is added, removed or renamed in the six files, so every existing anchor and contents entry stays valid.
- `skills/task-observer/SKILL.md` is not edited; its size cap (`tests/test_lte_skill_mass.py`) is not touched.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/task-observer/references/observation-log.md`: layout comment (`L18`), field table row of the resolved date (`L53`), section `## Archival` (`L337-L372`).
  - `skills/task-observer/references/how-to-log.md`: frontmatter template comment of the resolution key (`L138`), section `## Archival on Write` (`L190-L200`).
  - `skills/task-observer/references/weekly-review.md`: Step 1 load sentence (`L121-L122`), Step 1 (`L133-L134`), parked entries (`L159-L169`), supersession check (`L210-L213`), staging path in the snippet (`L291`), already-applied rule (`L328-L330`), Step 6 (`L408-L414`), delivery path (`L460-L461`), staging manifest (`L510-L511`).
  - `skills/task-observer/references/surfacing-and-acting.md`: the rule "Set the status in the same turn you act" (`L77-L83`).
  - `skills/task-observer/references/session-start.md`: step 6 "Targets and staged work" (`L96-L101`).
  - `skills/task-observer/references/skill-authoring.md`: staging path (`L429-L430`).
- **Downstream Callers**: `tests/test_lte_skill_mass.py`, `tests/test_task_observer_id_allocator.py`, `tests/test_observation_log_hygiene.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: OCL-HP-05, OCL-EC-05, OCL-ST-05, OCL-AR-05, OCL-FR-05

```gherkin
Scenario: [OCL-HP-05] [Tier C - Integration] the Archival sections state that obs-close archives at once and takes a status
Given the files "skills/task-observer/references/observation-log.md" and "skills/task-observer/references/how-to-log.md" of the repository
When the section "## Archival" of the first file and the section "## Archival on Write" of the second file are read
Then each section contains "d3nexus obs-close --status", each section contains the sentence "The entry is in `archive/` when the command returns.", each section contains the sentence "A resolved entry never stays in `observation-log/`.", and each section contains the sentence "On every write, first move any already-resolved file that a hand edit left in `observation-log/` to `archive/`."

Scenario: [OCL-EC-05] [Tier C - Integration] no task-observer file keeps a phrase of the grace period or the old staging path
Given every Markdown file under "skills/task-observer/" whose name does not end in ".vi.md"
When each file is searched for the phrases "stay until the next", "stays until tomorrow", "grace period", "Do NOT archive same-session" and "[workspace folder]/skill-updates"
Then no file contains any of the five phrases

Scenario: [OCL-ST-05] [Tier C - Integration] both review references fix the parked_until prefix of a staged fix and the re-check rule that follows from it
Given the files "skills/task-observer/references/weekly-review.md" and "skills/task-observer/references/surfacing-and-acting.md"
When each file is read
Then each file contains the sentence "`staged batch skill-updates/<date>` is the mandatory, exact prefix of `parked_until` for a staged fix.", each file contains 'parked_until: "staged batch skill-updates/<date> is installed"', neither file tells the reader to write "status: actioned" for a fix that is only staged, and "weekly-review.md" contains the sentence "An entry whose `parked_until` starts with that prefix never goes back into the queue."

Scenario: [OCL-AR-05] [Tier C - Integration] the references name one staging path and still pass the document check
Given the files "weekly-review.md", "skill-authoring.md", "session-start.md", "observation-log.md", "how-to-log.md" and "surfacing-and-acting.md" under "skills/task-observer/references/"
When "check_document.py" runs on the six files and the files are searched for the staging path
Then "check_document.py" exits 0 with "0 findings", "weekly-review.md" and "skill-authoring.md" each contain "skill-observations/skill-updates/", and "session-start.md" contains "d3nexus obs-check" in its step about staged work

Scenario: [OCL-FR-05] [Tier C - Integration] the field tables allow a resolved date for all three resolved statuses and keep one fallback sentence
Given the files "skills/task-observer/references/observation-log.md" and "skills/task-observer/references/how-to-log.md"
When the row of the field "resolved" in the field table of the first file, the comment of the key "resolution:" in the frontmatter template of the second file, and both Archival sections are read
Then the row names "actioned", "declined" and "superseded", the comment names "actioned/declined/superseded", and each Archival section contains exactly once the sentence "Without the kit CLI, write the fields and move the file in the same step."
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_references_integration.py::test_ocl_ec_05_no_grace_period_or_old_staging_path_phrase` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_references_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_skill_mass.py tests/test_task_observer_id_allocator.py tests/test_observation_log_hygiene.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/task-observer/references/observation-log.md skills/task-observer/references/how-to-log.md skills/task-observer/references/weekly-review.md skills/task-observer/references/surfacing-and-acting.md skills/task-observer/references/session-start.md skills/task-observer/references/skill-authoring.md && ruff check tests/test_ocl_references_integration.py && ruff format --check tests/test_ocl_references_integration.py && mypy tests/test_ocl_references_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/ocl-task-05.xml tests/test_ocl_references_integration.py` | exit 0; results build/test-results/ocl-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (pinned sentences)**: the tests search for these exact strings, so they are written exactly as given.
  - In `## Archival` of `observation-log.md` and in `## Archival on Write` of `how-to-log.md`, each once: ``The entry is in `archive/` when the command returns.``, ``A resolved entry never stays in `observation-log/`.``, `Without the kit CLI, write the fields and move the file in the same step.` and ``On every write, first move any already-resolved file that a hand edit left in `observation-log/` to `archive/`.`` Each of the two sections names the command as `d3nexus obs-close --status`.
  - In `weekly-review.md` and in `surfacing-and-acting.md`, each: ``` `staged batch skill-updates/<date>` is the mandatory, exact prefix of `parked_until` for a staged fix.``` and the example `parked_until: "staged batch skill-updates/<date> is installed"`.
  - In `weekly-review.md`: ``An entry whose `parked_until` starts with that prefix never goes back into the queue.``
- **New contract (forbidden phrases)**: no Markdown file under `skills/task-observer/` contains `stay until the next`, `stays until tomorrow`, `grace period`, `Do NOT archive same-session` or `[workspace folder]/skill-updates` after this task. Before the task they occur in `observation-log.md` (3 lines), `how-to-log.md` (2), `weekly-review.md` (5) and `skill-authoring.md` (1).
- **Source (`skills/task-observer/references/observation-log.md`)**:
  - `L18`: the comment becomes `# resolved observations, moved here by obs-close`.
  - `L53`: the row of `resolved` reads ``Resolution date; set by `d3nexus obs-close` when status is `actioned`, `declined` or `superseded`.``
  - `L337-L372`: the section states that `d3nexus obs-close --status actioned|declined|superseded` writes the four fields and moves the file in one call, carries the four pinned sentences, and keeps the paragraph on `parked` being exempt from archival and the paragraph on the flat archive. The sweep on every write stays as a repair step for a file that a hand edit left behind; it no longer compares the `resolved` date with today, so the helper `older_than_today` and the text on comparing dates are removed.
- **Source (`skills/task-observer/references/how-to-log.md`)**: `L138`: the comment becomes `# what was done — set only when actioned/declined/superseded`. `L190-L200`: the section is rewritten to the same rule as `## Archival`, with the four pinned sentences (the repair sweep included) and the pointer to `references/observation-log.md`.
- **Source (`skills/task-observer/references/weekly-review.md`)**:
  - `L121-L122`: the first sentence of Step 1 becomes: move any already-resolved file that a hand edit left in `observation-log/` to `archive/` (`references/how-to-log.md`, Archival on Write). The words "resolved in *previous* sessions" and the pointer to `SKILL.md` are removed; that section lives in `how-to-log.md`.
  - `L133-L134`: the sentence that leaves a file resolved today in place is replaced: a file reported as `must be moved to archive/` is closed again with `d3nexus obs-close`, or moved by hand when the CLI is absent.
  - `L159-L169`: the paragraph gains the rule for an entry whose `parked_until` starts with the fixed prefix: when the change is confirmed in the live file, close the entry with `d3nexus obs-close`; when it is not, leave it parked and list it in the summary with the age of its batch. The pinned queue sentence closes the rule.
  - `L210-L213`: the earlier observation is closed with `d3nexus obs-close <id> --status superseded --resolution "by #N"`.
  - `L328-L330`: an already-applied entry is closed with `d3nexus obs-close` and a resolution that names the earlier session.
  - `L408-L414` (Step 6): the step records the outcome. A fix that is live (edited in the live file, or merged) is closed with `d3nexus obs-close`. A fix that is only staged gets `status: parked` and the pinned `parked_until` value, with the pinned prefix sentence; the text does not write `status: actioned` for a staged fix.
  - `L291`, `L460-L461`, `L510-L511`: the path is `skill-observations/skill-updates/` in place of `[workspace folder]/skill-updates/`.
  - The Delivery section gains two rules: a staged skill whose live directory changed after staging is installed file by file after a diff against the live file, never by copying the directory; a review does not write a script that copies whole directories over live skills. It names a branch that the user merges as the normal path for a repository that holds its own skills (`skills/task-observer/references/environments.md:258-268`): nothing is copied to `skill-updates/`, and the observation is closed after the merge.
- **Source (`skills/task-observer/references/surfacing-and-acting.md:77-83`)**: the rule keeps its first sentence. A fix that is live is closed with `d3nexus obs-close` before the turn ends; a fix that is only staged gets `status: parked` and the pinned `parked_until` value, with the pinned prefix sentence.
- **Source (`skills/task-observer/references/session-start.md:96-101`)**: the last sentence of step 6 becomes: relay in one line each `staged batch` line that `d3nexus obs-check` prints. The step no longer reads `skill-updates/PENDING.md`.
- **Source (`skills/task-observer/references/skill-authoring.md:429-430`)**: the path is `skill-observations/skill-updates/[date]/[skill-name]/`.
- **New contract (tests)**: each test function carries its scenario id in its name (`test_ocl_hp_05_...`) and in its docstring (`[OCL-HP-05]`). The phrase test walks `skills/task-observer/` and skips every file whose name ends in `.vi.md` without opening it.

## Definition of Done

- [x] Both Archival sections state the one close path with the four pinned sentences, the repair sweep included, and the field table and the template name all three resolved statuses (V2) — exit 0, 5 passed (hp_05, fr_05)
- [x] `weekly-review.md` and `surfacing-and-acting.md` record a staged fix as `parked` under the fixed prefix, and `weekly-review.md` states the re-check rule (V2) — exit 0, 5 passed (st_05)
- [x] No task-observer file keeps one of the five forbidden phrases, and the references name one staging path (V2) — exit 0, 5 passed (ec_05, ar_05)
- [x] The six files pass `check_document.py` with `0 findings`, and no heading changed (V4) — exit 0, checked 6 documents, 0 findings; heading lines identical to HEAD in all six files
- [x] The existing task-observer suites pass (V3) — exit 0, 79 passed
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/ocl-task-05.xml` (V5) — exit 0, 5 passed, 0 failed, fresh report

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/observation_closure_loop/task_01_obs_close_status_and_parked_condition.md), [Task 03](../../epic/observation_closure_loop/task_03_obs_check_landed_epics_and_staged_batches.md)

## References & Rollback

- Reference HLD: [observation_closure_loop.md](../../epic/observation_closure_loop/observation_closure_loop.md)
- Reference BDD: [bdd_scenarios.md](../../epic/observation_closure_loop/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; no data migration is needed.

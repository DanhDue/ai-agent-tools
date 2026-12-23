# Observation Closure Loop Design

- **Date**: 2026-12-23
- **PIC**: danhdue
- **Epic name**: `observation_closure_loop`
- **Scope**: Make the step that lands a fix also close the observation it fixes, make `d3nexus obs-close` and its documentation agree, and stop a staged skill update from being recorded as delivered.
- **Source**: Section 4 of [the kit open-work checklist](../../reports/2026-12-23-kit-open-work-checklist.md), observations 2505, 2506 and 2509.
- **Status**: Draft (awaiting Gate 1)

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Problem](#problem)
- [Decisions for Role 1.0 at Gate 1](#decisions-for-role-10-at-gate-1)
- [Evaluated Approaches](#evaluated-approaches)
- [Design](#design)
- [Error Handling](#error-handling)
- [Testing](#testing)
- [Existing Tests That Change](#existing-tests-that-change)
- [Observations Addressed](#observations-addressed)
- [Dependencies and Risks](#dependencies-and-risks)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Premises Checked Against the Repository

The three observations were written on 2026-12-23. Each claim below was checked against `main` at `1cdc1f14`.

| Claim in the observation | Result | Evidence |
| :--- | :--- | :--- |
| 2505: no lifecycle step calls `obs-close`. | Partly wrong. `resume_context.py --complete` accepts `--close-obs <ids>` since commit `787df926` of 2026-12-07. | `scripts/resume_context.py:4735-4746` (the flag), `scripts/resume_context.py:5119-5145` (the close before the epic state rotates). |
| 2505: three epics landed between 2026-12-19 and 2026-12-23 and left 57 cited observations open. | Holds. The flag is optional and takes a list typed by hand. The finishing skill names it only in a shell comment. | `skills/finishing-a-development-branch/SKILL.md:138`. |
| 2505: the cited ids are in a fixed place in the HLD. | Wrong. Each HLD cites them in prose, in three different notations. | `Obs 2363, 2414` in the HLD of `dispatch_supervision_pool_and_full_auto_safety`, `#0052` in the HLD of `tierc_provenance_done_gate_and_shift_left_replay`, backticked ids in the HLD of `quality_providers_bootstrap_and_stage4_integration`. |
| 2509: `obs-close` archives in the same call. | Holds. | `scripts/observation_log_tools.py:734-824`: the file is rewritten and moved with `os.replace` in one loop. |
| 2509: the references describe a one-day grace period. | Holds, in three places. | `skills/task-observer/references/observation-log.md:337-346`, `skills/task-observer/references/how-to-log.md:190-198`, `skills/task-observer/references/weekly-review.md:408-414`. |
| 2509: nothing says which side is right. | Wrong. The strict check of the kit already rejects a resolved file in the active directory, so the grace period cannot be followed without failing `d3nexus obs-check`. | `scripts/observation_log_tools.py:25` (`ACTIVE_ROOT_STATUSES` holds `open` and `parked` only) and `scripts/observation_log_tools.py:877`. |
| 2509: closing a parked entry empties `parked_until` without a message. | Holds. The schema requires the field to be empty for every status other than `parked`. | `scripts/observation_log_tools.py:604-609`, `scripts/observation_log_tools.py:920-928`. |
| 2506: the review marks an observation `actioned` when its fix is staged. | Holds. Step 6 runs before the delivery step and writes `status: actioned`. | `skills/task-observer/references/weekly-review.md:408-421`. |
| 2506: the session-start reminder does not give the age of a batch. | Holds. The reminder is one prose instruction with a count. | `skills/task-observer/references/session-start.md:96-101`. |
| 2506: `apply_staged_updates.sh` should refuse a stale target. | Not a kit file. A review session wrote it into the git-ignored batch folder; no tracked file produces or runs it. | `grep -rn apply_staged_updates skills scripts rules` returns nothing. |

Two more facts shape the design:

- `obs-close` can only write `status: actioned` (`scripts/observation_log_tools.py:605`). An entry is declined or superseded by hand, and a hand edit is the only path on which the grace period still applies.
- The folder `skill-observations/` is git-ignored. A close cannot be undone with git, so it must not run before the fix has landed.

## Problem

An observation is closed by a separate manual step, and that step is skipped.

1. **A landed epic leaves its observations open (2505).** On 2026-12-23 a third of the active log described finished work. A check of 57 cited observations found 42 resolved and 15 partly fixed; the HLDs had claimed 56 as resolved. The reviewer of the log has to verify each entry against the code again.
2. **The close command and its documentation disagree (2509).** A reader of the references predicts that a file closed today is still in `observation-log/`. A document reviewer reported a correct archive link as broken for that reason. The parked condition of an entry is lost when the entry is closed.
3. **A staged fix is recorded as delivered (2506).** Seven observations are archived as `actioned` with a resolution that starts with "Staged to". The batch of 2026-11-18 was never installed, and three functions it names do not exist in the live scripts. The staged copies are whole skill directories from that date; installing them now would overwrite five weeks of later work.

## Decisions for Role 1.0 at Gate 1

Each decision has a recommended answer, which the design below assumes. Changing an answer changes the section named in the last column.

| # | Decision | Recommended | Alternative | Section affected |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Which side of 2509 is right? | `obs-close` archives at once; the references lose the grace period. The strict check already requires it. | Keep the grace period: `obs-close` leaves the file for a day and `obs-check` accepts a resolved file dated today. | [Unit 2](#unit-2-one-close-path) |
| D2 | When does an epic close its observations? | After the merge into the base branch, by a command that refuses to run before that. | During `--complete`, before the merge, as `--close-obs` does today. | [Unit 1](#unit-1-an-epic-closes-what-it-addresses) |
| D3 | How is a staged fix recorded? | As `parked`, with the batch named in `parked_until`. No new status. | A new status `staged`. | [Unit 3](#unit-3-staged-is-not-delivered) |
| D4 | What happens to the batch of 2026-11-18 after it is reconciled? | Its folder and its entry in `PENDING.md` are deleted. The folder is git-ignored, so the deletion cannot be undone. | Keep the folder and mark the entry as reconciled. | [Unit 4](#unit-4-reconcile-the-batch-of-2026-11-18) |
| D5 | Is a missing `Observations Addressed` section an error at Gate 2? | A warning, because one kit epic is packaged and not started, and consumer repositories have epics in flight. | A failure for every epic. | [Unit 1](#unit-1-an-epic-closes-what-it-addresses) |

## Evaluated Approaches

One scenario is used for all three: an epic fixes observation 2600 in full and half of 2601, and the reviewer stages a fix for 2602 that nobody installs.

| | A: Reminder text only | B: Close inside `--complete` | C: Declared in the HLD, closed after landing (recommended) |
| :--- | :--- | :--- | :--- |
| What changes | The skills say more firmly that observations must be closed. | `--complete` reads the ids from the HLD and closes them. | The HLD holds a table of ids with an outcome. A command closes them after the merge, and the log check reports what it missed. |
| 2600 | Stays open unless the agent remembers. This is the state of today. | Closed before the merge. If the merge fails, it is closed for a fix that is not on the base branch, and git cannot restore it. | Closed after the merge, with the commit in the resolution. |
| 2601 | Closed as resolved, or left with no note. | Closed as resolved, unless the HLD format can say "partial". | Left open with a dated note that names what is still missing. |
| A missed close | Found by a manual sweep. | Found by a manual sweep. | `d3nexus obs-check` prints one line for each. |
| Cost | None. | One parser, one change in `--complete`. | One parser, one command, one readiness check, one line in two reports. |

Approach A is rejected because it is the current state: one HLD already states the close step in prose and it was not run. Approach B is rejected because the close happens in a git-ignored folder before the fix is on the base branch.

For the staged fix (2602), three options were compared:

| | New status `staged` | Reuse `parked` (recommended) | Git branch as the only staging medium |
| :--- | :--- | :--- | :--- |
| Mechanism | A sixth status value, allowed in the active directory. | `status: parked` with `parked_until` naming the batch. | The review commits to a branch; the pending list is the list of unmerged branches. |
| What it touches | The status set, the schema check, the queue rule of the review, every scan snippet and the field table. | Step 6 of the review and one sentence of the delivery section. | The whole delivery section, the manifest and the session-start step. |
| Re-check each review | Has to be added. | Exists: every review re-checks each `parked_until` condition (`skills/task-observer/references/weekly-review.md:159-168`). | Not needed; git knows. |
| Weak point | A larger change for the same information. | `parked` now covers two reasons to wait. The condition text tells them apart. | Removes directory staging, which the references keep for environments without git. |

## Design

### Structural Inventory

- One new section in the HLD and in the spec: `## Observations Addressed`.
- One new command: `d3nexus obs-close-epic`.
- One new option: `d3nexus obs-close --status`.
- New output lines in three existing commands: `check_epic_readiness.py`, `audit_epic.py` and `d3nexus obs-check`.
- No new status value, no new file format, no new background job.

```mermaid
flowchart TD
    SPEC["Spec and HLD: Observations Addressed table"] --> READY["check_epic_readiness.py: table is well formed, ids exist"]
    READY --> G5["audit_epic.py at Gate 5: one line with the declared outcomes"]
    G5 --> MERGE["Merge into the base branch"]
    MERGE --> CLOSE["d3nexus obs-close-epic: close resolved, note partial"]
    CLOSE --> LOG["Observation log"]
    MERGE -. "close step skipped" .-> NET["d3nexus obs-check: one warning for each open id of a Done epic"]
    NET --> CLOSE
```

### Unit 1: An Epic Closes What It Addresses

**The table.** A spec and an HLD carry the section `## Observations Addressed`. Its body is either the single line `None.` or one table:

```markdown
| Observation | Outcome | Still open |
| :--- | :--- | :--- |
| 2600 | resolved | |
| 2601 | partial | The check runs for Python tasks only. |
```

`Outcome` is `resolved` or `partial`. `Still open` is required for `partial` and must be empty for `resolved`. An id appears once. `dev-brainstorming` writes the section into the spec, and `dev-designer` copies it into the HLD and keeps it current; the HLD is the copy that tools read. One parser reads the section; every tool below calls that parser.

**Stage 2.** `check_epic_readiness.py` reports:

- a warning when the HLD has no such section (decision D5);
- a failure for a malformed row: an id that is not a number, a repeated id, an unknown outcome, `partial` without text, or `resolved` with text;
- a failure for an id that is in neither `observation-log/` nor its `archive/`;
- a warning for an id that is already archived;
- one note and no check of ids when the observation log cannot be found on the machine.

**Gate 5.** `audit_epic.py` prints one line, for example `OBSERVATIONS_ADDRESSED: resolved=2600 partial=2601`, or `OBSERVATIONS_ADDRESSED: none declared`. Role 1.0 confirms the outcomes with the sign-off. An outcome that turned out wrong during Stage 3 is corrected in the HLD before Gate 5.

**After the merge.** `d3nexus obs-close-epic <epic_dir>` reads the HLD in the current checkout and:

1. refuses unless the HLD `Status` starts with `Done`, the checkout is the primary checkout (not a linked worktree), and the current branch is not `epic/*`. Together these mean the completed epic is on the branch the developer works from;
2. validates every row before it changes a file, as `close_observations` does for its own batch;
3. closes each `resolved` id with the resolution `Resolved by epic <epic_dir>, on <branch> at <short sha>`;
4. appends to each `partial` id the paragraph `**Status note (<date>, epic <epic_dir>, <short sha>):** Partly delivered. Still open: <text>` and leaves it open. A note that names the same epic is not added twice;
5. skips an id that is already archived, with one line;
6. prints the plan and changes nothing with `--dry-run`.

The finishing skill runs the command after a successful local merge. For the pull-request path it prints the command, to be run after the pull request is merged and pulled. The shell comment about `--close-obs` is removed from the hook. The option `--close-obs` itself is unchanged.

**The net.** `d3nexus obs-check` prints one warning for each active observation that an HLD of the current repository, with `Status` `Done`, lists as `resolved`: the id, the epic and the command to run. It is a warning and does not change the exit code, because another session may have landed the epic a minute ago. An HLD without the section is ignored, so the epics that landed before this change produce nothing.

### Unit 2: One Close Path

`d3nexus obs-close` becomes the only supported way to give an observation a resolved status, and the references say so.

- **`--status`**: `obs-close --status actioned|declined|superseded`, default `actioned`. `--resolution` stays required for all three.
- **Parked entries**: when the closed entry was `parked`, the command prints `note: #<id> was parked until: <condition>` and stores the resolution as `<resolution> (was parked until: <condition>)`. The field `parked_until` is still emptied, because the schema requires it.
- **Archival**: unchanged in the code. The file moves to `archive/` in the same call.
- **References**: the Archival section of `observation-log.md`, the section Archival on Write of `how-to-log.md`, and Step 6 of `weekly-review.md` are rewritten. They state that a resolved entry is closed with `d3nexus obs-close` and is in `archive/` when the command returns, and that there is no grace period. For an environment without the kit CLI they keep one sentence: write the three fields and move the file in the same step. The sweep "on every write, first move already-resolved files" stays as a repair step for a file that a hand edit left behind; the comparison of its `resolved` date with today is removed. The layout comment `moved here after the grace period` is corrected.

### Unit 3: Staged Is Not Delivered

- **Status at staging time.** Step 6 of the review no longer writes `actioned` for a fix that is only staged. It writes `status: parked` and `parked_until: "staged batch skill-updates/<date> is installed"`. The entry stays in `observation-log/`. Every later review re-checks the condition, which the review already does for parked entries. The observation is closed with `obs-close` when the change is confirmed in the live file.
- **A fix that lands through git.** When the review edits the kit on a branch and the branch is merged, nothing is staged, and the observation is closed after the merge. The references name this as the normal path for a repository that holds its own skills.
- **Age and staleness, reported by a tool.** `d3nexus obs-check` prints one warning for each dated folder under `skill-updates/`: its age in days and, when the folder that holds `skill-observations/` is a git repository, each staged skill whose live directory has commits after the batch date. Step 6 of `session-start.md` relays these lines; it no longer counts the entries of `PENDING.md` by reading it.
- **Install rule.** The delivery section of `weekly-review.md` gains two rules. A staged skill whose live directory changed after staging is installed file by file after a diff against the live file, never by copying the directory. A review does not write a script that copies whole directories over live skills.

### Unit 4: Reconcile the Batch of 2026-11-18

This unit is done once, by hand, with a committed record.

1. For each per-change line of the batch in `skill-observations/skill-updates/PENDING.md`, decide against the live code: `live`, `superseded` (the live code solves it another way; name where), or `not live`.
2. Commit the result as a report under `docs/reports/`.
3. For each `not live` item, create one observation with `d3nexus obs-new` that cites the archived id. This epic does not implement those items.
4. After Role 1.0 confirms decision D4, delete the folder `skill-observations/skill-updates/2026-11-18/` and the batch entry in `PENDING.md`.

The script `apply_staged_updates.sh` in that folder is never run.

## Error Handling

- `obs-close-epic` exits `2` and changes nothing when a precondition fails, when the HLD has no table, when a row is malformed, or when an id is in neither directory. The message names the row.
- `obs-close-epic` is safe to run twice: closed ids are skipped, and a status note is not repeated.
- A close and a note each rewrite one file with the existing atomic write (`scripts/observation_log_tools.py:566`). The existing lock `.obs.lock` guards only the id floor. Two sessions that close the same id at the same moment are not serialised today: the later one fails on the missing file and exits `2` (`scripts/observation_log_tools.py:1146-1148`). This epic does not change that; a second run of the command then finds the id in `archive/` and skips it.
- The new lines of `obs-check` are warnings. A repository without `.devtool/epic/` or without `skill-updates/` prints nothing.
- `check_epic_readiness.py` never fails because the observation log is absent.

## Testing

Each behaviour gets a failing test first. Variations of one rule are one parametrised test.

- The parser: a valid table, `None.`, a missing section, and each malformed row.
- Readiness: the warning, each failure and the note, on a fixture epic.
- `obs-close-epic`: each refusal, a mixed table (resolved, partial, already archived), `--dry-run`, and a second run that changes nothing.
- `obs-close`: each `--status` value, and a parked entry whose condition appears in the output and in the stored resolution.
- `obs-check`: the warning for an open id of a `Done` epic, no warning for an epic without the section, the age line of a batch, and the stale line in a git fixture.
- `audit_epic.py`: both forms of the line.
- The references: a test that fails when a file under `skills/task-observer/` contains the phrase `stay until the next` or `Do NOT archive same-session`.

## Existing Tests That Change

- `tests/test_observation_log_hygiene.py:351` (`test_obs_close_updates_frontmatter_clears_parked_moves_and_bumps_id_floor`) asserts that the parked condition text is absent from the archived file. With Unit 2 the text is in `resolution`; the assertion on the empty `parked_until` field stays.
- `tests/test_kfhm_observation_log_tooling_integration.py:255` and `:260` assert the summary line of `obs-check` with `in`. New warning lines do not break them; the summary line keeps its text.
- Seven test files pin a readiness result line of the form `<n> FAIL, <m> WARN`. A fixture HLD without the section gains one warning, so each fixture builder used by those files gets the section with `None.` (for example `tests/dtrp_support.py`), which keeps the pinned counts.
- No test pins the shell comment removed from the finishing skill.

The HLD lists the exact assertions after a grep of the suites; this list is the result of the grep done for the spec.

## Observations Addressed

| Observation | Outcome | Still open |
| :--- | :--- | :--- |
| 2505 | resolved | |
| 2506 | resolved | |
| 2509 | resolved | |

## Dependencies and Risks

- **Order with Epics B and C.** This epic changes `check_epic_readiness.py` and `audit_epic.py`, which Epic C also changes. Epic A lands first.
- **Plugin copies.** The skills that sessions load come from the installed plugin, which is `1.47.0`. The new section and command reach other sessions only after the next release. Until then a session on the kit reads the skills from the working tree.
- **One packaged epic in the kit** (`project_charter_backpressure`) has no table. With decision D5 it gets a warning, and `obs-close-epic` refuses it with a message that says the table is missing.
- **The log is shared by every project on this machine.** `obs-check` reads HLDs of the repository it runs in, so an epic of a consumer repository is reported only when the check runs there.
- **A wrong `resolved` mark closes an observation that is not fixed.** The Gate 5 line is the control. A closed observation can be found with `d3nexus obs-search` over the archive.
- **`parked` gains a second meaning.** The fixed wording of `parked_until` for a staged batch keeps the two apart; the review summary lists every parked entry with its condition.

## Shared Contract Warnings

This repository has no `shared-contracts/` directory. No contract check applies.

## Non-Goals

- No change to how an observation is created, numbered or searched.
- No removal of `resume_context.py --close-obs`.
- No close step for work that has no HLD: a fix branch or a standalone plan is still closed by hand with `obs-close`.
- No implementation of the items of the 2026-11-18 batch that turn out not to be live.
- No fix for the quality gate walking into git-ignored folders (observation 2512); deleting the batch folder removes the trigger on this machine only.
- No change to the upstream wording of the task-observer skill beyond the three references named in Unit 2 and Unit 3.
- No backfill of the table into epics that are already `Done`.

## Shipped Announcement

When an epic lands, the observations it fixed are now closed by the finish step, and the ones it fixed only in part stay open with a note that says what is missing. You no longer review a log in which a third of the entries describe finished work. Closing an observation now behaves the way its documentation says: the entry is archived at once, and a parked entry keeps the condition it was waiting for. A fix that is only staged stays visible as waiting until it is really installed, and the log check tells you how old a staged batch is.

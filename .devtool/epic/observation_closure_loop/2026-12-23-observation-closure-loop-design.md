# Observation Closure Loop Design

- **Date**: 2026-12-23
- **PIC**: danhdue
- **Epic name**: `observation_closure_loop`
- **Scope**: Make the step that lands a fix also close the observation it fixes, make `d3nexus obs-close` and its documentation agree, and stop a staged skill update from being recorded as delivered.
- **Source**: Section 4 of [the kit open-work checklist](../../../docs/reports/2026-12-23-kit-open-work-checklist.md), observations 2505, 2506 and 2509.
- **Status**: Approved (Gate 1, 2026-12-23)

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
| 2509: the references describe a one-day grace period. | Holds. Three places state it and two more refer to it (listed in Unit 2). | `skills/task-observer/references/observation-log.md:337-346`, `skills/task-observer/references/how-to-log.md:190-198`, `skills/task-observer/references/weekly-review.md:408-414`. |
| 2509: nothing says which side is right. | Wrong. The strict check of the kit already rejects a resolved file in the active directory, so the grace period cannot be followed without failing `d3nexus obs-check`. | `scripts/observation_log_tools.py:25` (`ACTIVE_ROOT_STATUSES` holds `open` and `parked` only) and `scripts/observation_log_tools.py:877`. |
| 2509: closing a parked entry empties `parked_until` without a message. | Holds. The schema requires the field to be empty for every status other than `parked`. | `scripts/observation_log_tools.py:604-609`, `scripts/observation_log_tools.py:920-928`. |
| 2506: the review marks an observation `actioned` when its fix is staged. | Holds. Step 6 runs before the delivery step and writes `status: actioned`. | `skills/task-observer/references/weekly-review.md:408-421`. |
| 2506: the session-start reminder does not give the age of a batch. | Holds. The reminder is one prose instruction with a count. | `skills/task-observer/references/session-start.md:96-101`. |
| 2506: `apply_staged_updates.sh` should refuse a stale target. | Not a kit file. A review session wrote it into the git-ignored batch folder; no tracked file produces or runs it. | `grep -rn apply_staged_updates skills scripts rules` returns nothing. |

Two more facts shape the design:

- `obs-close` can only write `status: actioned` (`scripts/observation_log_tools.py:605`). An entry is declined or superseded by hand, and a hand edit is the only path on which the grace period still applies.
- The folder `skill-observations/` is git-ignored. A close cannot be undone with git, so it must not run before the fix has landed.
- `integrate_branch.py land` can move the base branch with `git update-ref` while no checkout has that branch checked out (`skills/finishing-a-development-branch/resources/scripts/integrate_branch.py:836`), and Stage 4 can run in a linked worktree. "Landed" therefore has to be read from the base branch itself, not from the files of a checkout.
- The references place staged updates in `[workspace folder]/skill-updates/` (`skills/task-observer/references/weekly-review.md:291`). In this kit the only batch is in `skill-observations/skill-updates/`, beside `observation-log/`. The two paths differ, and no tool reads either.

## Problem

An observation is closed by a separate manual step, and that step is skipped.

1. **A landed epic leaves its observations open (2505).** On 2026-12-23 a third of the active log described finished work. A check of 57 cited observations found 42 resolved and 15 partly fixed; the HLDs had claimed 56 as resolved. The reviewer of the log has to verify each entry against the code again.
2. **The close command and its documentation disagree (2509).** A reader of the references predicts that a file closed today is still in `observation-log/`. A document reviewer reported a correct archive link as broken for that reason. The parked condition of an entry is lost when the entry is closed.
3. **A staged fix is recorded as delivered (2506).** Seven observations are archived as `actioned` with a resolution that starts with "Staged to". The batch of 2026-11-18 was never installed, and three functions it names do not exist in the live scripts. The staged copies are whole skill directories from that date; installing them now would overwrite five weeks of later work.

## Decisions for Role 1.0 at Gate 1

Role 1.0 approved the recommended answer of all five decisions at Gate 1 on 2026-12-23, with two additions that the design below includes: the `None.` case of `obs-close-epic` exits `0`, and the `parked_until` prefix of a staged fix is fixed. The alternatives are kept as a record of what was not chosen.

| # | Decision | Recommended | Alternative | Section affected |
| :--- | :--- | :--- | :--- | :--- |
| D1 | Which side of 2509 is right? | `obs-close` archives at once; the references lose the grace period. The strict check already requires it. | Keep the grace period: `obs-close` leaves the file for a day and `obs-check` accepts a resolved file dated today. | [Unit 2](#unit-2-one-close-path) |
| D2 | When does an epic close its observations? | After the merge into the base branch, by a command that refuses to run before that. | During `--complete`, before the merge, as `--close-obs` does today. | [Unit 1](#unit-1-an-epic-closes-what-it-addresses) |
| D3 | How is a staged fix recorded? | As `parked`, with the batch named in `parked_until`. No new status. | A new status `staged`. | [Unit 3](#unit-3-staged-is-not-delivered) |
| D4 | What happens to the batch of 2026-11-18 after it is reconciled? | Its folder and its entry in `PENDING.md` are deleted. The folder is git-ignored, so the deletion cannot be undone. | Keep the folder and mark the entry as reconciled. | [Unit 4](#unit-4-reconcile-the-batch-of-2026-11-18) |
| D5 | Is a missing `Observations Addressed` section an error at Gate 2? | A warning, because consumer repositories have epics in flight that were designed without it. | A failure for every epic. | [Unit 1](#unit-1-an-epic-closes-what-it-addresses) |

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
- New text in the two places that describe the finish sequence: the finishing skill and the finish prompt that `resume_context.py` emits.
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
- a warning for an id that is already archived, unless the HLD `Status` is `Done`;
- one note and no check of ids when the observation log cannot be resolved, whatever the reason (no log on the machine, or an environment variable that points to a missing folder).

The log is resolved as `d3nexus obs-check` resolves it. That resolution falls back to the log of the kit installation (`scripts/observation_log_tools.py:92-108`), so a readiness test in a temporary repository would read the live log of the host. Every readiness fixture therefore sets `D3NEXUS_OBS_DIR` to a folder of its own.

**Gate 5.** `audit_epic.py` prints one line, for example `OBSERVATIONS_ADDRESSED: resolved=2600 partial=2601`, or `OBSERVATIONS_ADDRESSED: none declared`. The line comes before the two closing lines `HUMAN_READ_REQUIRED:` and `EPIC_AUDIT:`, whose position is a contract (`skills/dev-implementation/resources/scripts/audit_epic.py:8`), and it is stored in `epic_audit.json`. The audit runs inside a verifier subagent, so the Gate 5 instructions of `dev-implementation` and the final report of `lifecycle_runner.py` are changed to show this line to Role 1.0. Role 1.0 confirms the outcomes with the sign-off. An outcome that turned out wrong during Stage 3 is corrected in the HLD before Gate 5.

**After the merge.** `d3nexus obs-close-epic <epic_dir> [--base <branch>]` reads the HLD from the base branch with `git show <base>:<path>`, not from the files of the checkout. `--base` defaults to the current branch. The command:

1. refuses when the base is an `epic/*` branch, when the HLD is not on the base branch, or when its `Status` there does not start with `Done` (compared without regard to case). The epic is marked `Done` on its own branch before the merge, so `Done` on the base branch means the epic has landed, in any checkout and for either way of landing;
2. when the section body is the valid line `None.`, prints one line that says the epic declares no observations, changes nothing and exits `0`. The finish step runs the command for every epic, so an epic with nothing to close must not fail it;
3. validates every row before it changes a file, as `close_observations` does for its own batch;
4. closes each `resolved` id with the resolution `Resolved by epic <epic_dir>, on <base> at <short sha>`, where the sha is the tip of the base branch;
5. appends to each `partial` id the paragraph `**Status note (<date>, epic <epic_dir>, <short sha>):** Partly delivered. Still open: <text>`. The frontmatter is not touched, so an `open` entry stays `open` and a `parked` entry stays `parked`. A note that names the same epic is not added twice;
6. skips an id that is already archived, with one line;
7. prints the plan and changes nothing with `--dry-run`.

The finishing skill and the finish prompt of `resume_context.py` (which also briefs the `stage4-integrator` role) run the command with `--base <base>` after a successful `land`. For the pull-request path they print the command, to be run after the pull request is merged and fetched. The hook of the finishing skill names `obs-close-epic` in place of the shell comment about `--close-obs`. The option `--close-obs` itself is unchanged. The new entry in `bin/d3nexus` keeps the alphabetical order of its command table.

**The net.** `d3nexus obs-check` prints one warning for each active observation that an HLD in the checkout it runs from, with `Status` `Done`, lists as `resolved`: the id, the epic and the command to run. It is a warning and does not change the exit code, because another session may have landed the epic a minute ago. An HLD without the section is ignored, so the epics that landed before this change produce nothing.

### Unit 2: One Close Path

`d3nexus obs-close` becomes the only supported way to give an observation a resolved status, and the references say so.

- **`--status`**: `obs-close --status actioned|declined|superseded`, default `actioned`. `--resolution` stays required for all three.
- **Parked entries**: when the closed entry was `parked`, the command prints `note: #<id> was parked until: <condition>` (the id with four digits, as in file names) and stores the resolution as `<resolution> (was parked until: <condition>)`. The field `parked_until` is still emptied, because the schema requires it.
- **Archival**: unchanged in the code. The file moves to `archive/` in the same call.
- **References**: every passage under `skills/task-observer/references/` that tells the reader to write a resolved status by hand, or that describes the grace period, is rewritten. The passages found for this spec are: in `observation-log.md` the layout comment (line 18), the field table (line 52, which limits `resolved` to two statuses) and the Archival section (lines 337-346); in `how-to-log.md` the frontmatter template (line 138) and Archival on Write (lines 190-198); in `weekly-review.md` Step 1 (lines 133-135, "stays until tomorrow"), the supersession check (line 212), the already-applied rule (line 329) and Step 6 (lines 408-414); in `surfacing-and-acting.md` the rule "Set the status in the same turn you act" (lines 77-83). After the change they state that a resolved status is written with `d3nexus obs-close --status`, that the entry is in `archive/` when the command returns, and that there is no grace period. For an environment without the kit CLI they keep one sentence: write the fields and move the file in the same step. The sweep "on every write, first move already-resolved files" stays as a repair step for a file that a hand edit left behind; the comparison of its `resolved` date with today is removed.

### Unit 3: Staged Is Not Delivered

- **One location.** Staged updates live in `skill-observations/skill-updates/<date>/`, the sibling of `observation-log/`, which is where the kit has them and which is git-ignored. Every passage of the references that writes `[workspace folder]/skill-updates/` is corrected to that path, and the tool below reads only that path.
- **Status at staging time.** Step 6 of the review, and the rule "Set the status in the same turn you act" of `surfacing-and-acting.md`, no longer write `actioned` for a fix that is only staged. They write `status: parked` and `parked_until: "staged batch skill-updates/<date> is installed"`. The entry stays in `observation-log/`.
- **A fixed prefix.** `staged batch skill-updates/<date>` is the mandatory, exact prefix of `parked_until` for a staged fix, with `<date>` as the name of the batch folder. Both `weekly-review.md` and `surfacing-and-acting.md` state it in these words and forbid any other wording, because the prefix is what tells a later session which re-check rule applies: the rule for a staged batch below, or the rule for every other parked entry.
- **Re-check at each review.** The review already re-checks every `parked_until` condition and sets a met one back to `open`. For an entry whose `parked_until` starts with the fixed prefix the rule differs, and the parked-entries paragraph of `weekly-review.md` (lines 159-168) says so: when the change is confirmed in the live file, the entry is closed with `obs-close`; when it is not, the entry stays parked and is listed in the summary with the age of its batch. It never goes back into the queue, because that would stage the same fix again.
- **A fix that lands through git.** The references already allow a branch that the user merges as the staging medium (`skills/task-observer/references/environments.md:258-268`). For a repository that holds its own skills they name it as the normal path: the review commits to a branch, nothing is copied to `skill-updates/`, and the observation is closed after the merge.
- **Age and staleness, reported by a tool.** `d3nexus obs-check` prints one warning for each dated folder under `skill-observations/skill-updates/`: its age in days and, when `skill-observations/` is inside a git repository, each staged skill `<name>` for which `skills/<name>` in that repository has a commit whose committer date is on a later calendar day than the batch date. A staged skill with no `skills/<name>` in the repository is skipped. Step 6 of `session-start.md` relays these lines; it no longer counts the entries of `PENDING.md` by reading it.
- **Install rule.** The delivery section of `weekly-review.md` gains two rules. A staged skill whose live directory changed after staging is installed file by file after a diff against the live file, never by copying the directory. A review does not write a script that copies whole directories over live skills.

### Unit 4: Reconcile the Batch of 2026-11-18

This unit is done once, by hand, with a committed record.

1. For each per-change line of the batch in `skill-observations/skill-updates/PENDING.md`, decide against the live code: `live`, `superseded` (the live code solves it another way; name where), or `not live`.
2. Commit the result as a report under `docs/reports/`.
3. For each `not live` item, create one observation with `d3nexus obs-new` that cites the archived id. This epic does not implement those items.
4. After Role 1.0 confirms decision D4, delete the folder `skill-observations/skill-updates/2026-11-18/` and the batch entry in `PENDING.md`.

The script `apply_staged_updates.sh` in that folder is never run.

## Error Handling

- `obs-close-epic` exits `2` and changes nothing when a precondition fails, when the HLD has no `## Observations Addressed` section at all, when the section body is neither `None.` nor a well-formed table, when a row is malformed, when an id is in neither directory, or when the observation log cannot be resolved. The message names the row or the path.
- `obs-close-epic` exits `0` with a one-line message and changes nothing when the section is `None.`. It does not need the observation log in that case.
- `obs-close-epic` is safe to run twice: closed ids are skipped, and a status note is not repeated.
- A close and a note each rewrite one file with the existing atomic write (`scripts/observation_log_tools.py:566`). The existing lock `.obs.lock` guards only the id floor. Two sessions that close the same id at the same moment are not serialised today: the later one fails on the missing file and exits `2` (`scripts/observation_log_tools.py:1146-1148`). This epic does not change that; a second run of the command then finds the id in `archive/` and skips it.
- The new lines of `obs-check` are warnings. A repository without `.devtool/epic/` or without `skill-updates/` prints nothing.
- `check_epic_readiness.py` never fails because the observation log is absent.

## Testing

Each behaviour gets a failing test first. Variations of one rule are one parametrised test.

- The parser: a valid table, `None.`, a missing section, and each malformed row.
- Readiness: the warning, each failure and the note, on a fixture epic.
- `obs-close-epic`: each refusal, the `None.` case (exit `0`, one line, no file changed, also with no observation log on the machine), a mixed table (resolved, partial, already archived), `--dry-run`, and a second run that changes nothing.
- `obs-close`: each `--status` value, and a parked entry whose condition appears in the output and in the stored resolution.
- `obs-check`: the warning for an open id of a `Done` epic, no warning for an epic without the section, the age line of a batch, and the stale line in a git fixture.
- `audit_epic.py`: both forms of the line, its position before the two closing lines, and its copy in `epic_audit.json`.
- The references: a test that fails when a file under `skills/task-observer/` contains one of the phrases `stay until the next`, `stays until tomorrow`, `grace period`, `Do NOT archive same-session` or `[workspace folder]/skill-updates`.
- The references: a test that fails unless both `weekly-review.md` and `surfacing-and-acting.md` contain the fixed prefix `staged batch skill-updates/` as the required start of `parked_until`.
- Every test that runs readiness or `obs-close-epic` sets `D3NEXUS_OBS_DIR` to a temporary folder and asserts nothing about the host.

## Existing Tests That Change

- `tests/test_observation_log_hygiene.py:351` (`test_obs_close_updates_frontmatter_clears_parked_moves_and_bumps_id_floor`) asserts that the parked condition text is absent from the archived file. With Unit 2 the text is in `resolution`; the assertion on the empty `parked_until` field stays.
- `tests/test_kfhm_observation_log_tooling_integration.py:255` and `:260` assert the summary line of `obs-check` with `in`. New warning lines do not break them; the summary line keeps its text.
- `tests/test_observation_log_hygiene.py:541-543` (`test_finishing_skill_documents_close_obs_in_pre_finish_hook`) asserts that the finishing skill contains `--close-obs`. It changes to assert `obs-close-epic`.
- `tests/test_kfhm_e2e_acceptance_integration.py:232-233` asserts that the command table of `bin/d3nexus` is in alphabetical order. It stays green when `obs-close-epic` is inserted in order.
- `tests/test_vint_audit_and_flag_integration.py:176-181` reads the last two lines of the audit output. It stays green because the new line is printed before them.
- Six test files pin a readiness result line of the form `<n> FAIL, <m> WARN`. A fixture HLD without the section gains one warning, so each fixture builder used by those files gets the section with `None.` (for example `tests/dtrp_support.py`), which keeps the pinned counts.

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
- **Epics designed before this change** have no table. With decision D5 readiness gives them a warning, and `obs-close-epic` refuses them with a message that says the table is missing. The kit has no such epic in flight; consumer repositories may.
- **The log is shared by every project on this machine.** `obs-check` reads the HLDs of the checkout it runs from, so an epic of a consumer repository is reported only when the check runs there, and an epic that landed on a branch that is not checked out is reported only after that branch is checked out.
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
- No change to the task-observer skill beyond the passages of its references that Unit 2 and Unit 3 name (`observation-log.md`, `how-to-log.md`, `weekly-review.md`, `surfacing-and-acting.md`, `session-start.md`) and the staging path, which `skill-authoring.md` also names.
- No backfill of the table into epics that are already `Done`.

## Shipped Announcement

When an epic lands, the observations it fixed are now closed by the finish step, and the ones it fixed only in part stay open with a note that says what is missing. You no longer review a log in which a third of the entries describe finished work. Closing an observation now behaves the way its documentation says: the entry is archived at once, and a parked entry keeps the condition it was waiting for. A fix that is only staged stays visible as waiting until it is really installed, and the log check tells you how old a staged batch is.

# Gate Message Truthfulness Design

- **Date**: 2026-12-26
- **PIC**: danhdue
- **Epic name**: `gate_message_truthfulness`
- **Scope**: Make every stop of a gate name its real cause, stop three checks from failing without a reason, and disclose weak evidence instead of hiding it.
- **Source**: observations 2525, 2558, 2564, 2467, 2475, 2235, 2530, 2545, 2132, 2187, and with decision D1 also 2576 and 2579
- **Status**: Approved by Role 1.0 at Gate 1 on 2026-12-26, with decisions D1 to D4 as recommended

## Table of Contents

- [Problem](#problem)
- [Decisions for Gate 1](#decisions-for-gate-1)
- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Evaluated Approaches](#evaluated-approaches)
- [Design](#design)
- [Error Handling](#error-handling)
- [Testing](#testing)
- [Existing Tests That Change](#existing-tests-that-change)
- [Implementation Order](#implementation-order)
- [Observations Addressed](#observations-addressed)
- [Dependencies and Risks](#dependencies-and-risks)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Problem

The gates of the kit stop work for good reasons, but the text they print often sends the reader somewhere else. The reader is mostly an agent, and it acts on the text: it fixes the wrong thing, waits for the wrong hour, or starts a fix round for a check that never ran.

**The message names the wrong cause.**

1. The readiness check quotes the last line of a sub-check. That line can be a warning, while the contract problems that caused the failure are not shown (2525).
2. The quality gate prints an old log for a capability that it skipped in this run (2558).
3. The quota check names the reset time of a window that still has quota (2564).
4. The review runner stops because model families are excluded, but it does not say which ones or why. The Gate 2 line that announces the eligible reviewers does not read the epic at all (2467).

**A check comes too late, or fails without a reason.**

1. A task can pass every design check although its done gate can never pass (2235).
2. Two test cases of one parametrised test count as duplicates when a parameter holds a single bracket (2530).
3. A new Node test is judged a browser test because one neighbour names Playwright (2576).
4. An epic that was ready turns unready because one of its own tasks created a large file (2579).

**Weak evidence looks like strong evidence.** A RED run in which the test file did not even load is recorded like a run in which each test failed (2545).

**Records and parallel work are misread.** Text after the last review round is read as part of that round (2475). The check for concurrent work reads old plans and misses the branches that change the same files today (2132). A queue order that one epic records stays hidden from the other (2187).

## Decisions for Gate 1

| # | Question | Recommended | Other options | Reason |
|---|---|---|---|---|
| D1 | What belongs to this epic? | **1**: the ten observations of the checklist, plus 2576, 2579 and the outdated texts about exit code 3. | (2) Only the ten observations. | The three additions have the same cause and touch the same files. Leaving them out means a second epic in `check_task_contract.py` and `dev_config.py` soon after this one. |
| D2 | What happens when a planned test file is in no report that the done gate reads (2235)? | **1**: a warning that names the file and the scenario ids. | (2) A failure, with a line in the task that switches it off. (3) Only a rule in the skill text. | In 1,416 finished tasks the rule would have flagged 79 that passed (5.6 %). It also finds all three tasks of the known case. That is good for a warning and too coarse for a stop. |
| D3 | Where does the check for concurrent work look (2132)? | **1**: unmerged local branches and changed files in worktrees, and plans of the last 14 days. | (2) Plans only, limited to the last 14 days. (3) A queue file that every epic maintains by hand. | Today it prints 17 notes, all from old plans, and misses every branch that edits the kit now. A queue file is one more thing that goes stale. |
| D4 | What happens to a RED run in which the test file did not load (2545)? | **1**: it still passes, and the evidence, the reviewer brief and the audit say so. | (2) It fails until the author writes a stub. (3) Only a rule in the skill text. | In D3Nexus, 188 of 443 recorded RED rows are such runs. Failing them would stop about two of five rows there, often where a stub is busywork. |

Everything else in this document follows from the observations. Role 1.0 can object to any of it at this gate.

## Premises Checked Against the Repository

Checked on 2026-12-26 at `cc28f9a7` (release 1.49.0), on macOS. "Read" means the code was read; "run" means the case was reproduced or measured. `D` stands for `skills/dev-implementation/resources/scripts`.

| Claim | Result | Evidence |
|---|---|---|
| Readiness hides contract problems (2525) | True, read | `check_preflight` in `D/check_epic_readiness.py` joins stdout and stderr and quotes the last line. The two other sub-checks do the same. `get_document_failure` in that file already quotes the first finding. |
| The gate shows an old log for a skipped capability (2558) | True, run | With a log of an earlier run on disk, `format_compact_output` printed `GATE_BLOCKED: rust-core:coverage`, followed by the old compiler error. |
| The log lookup by name is still needed | False, read | Every check that ran and wrote a log carries a reference to it, for the polyglot runner and the web provider. Only checks that wrote no log in this run have none. |
| An exhausted reviewer shows the wrong reset (2564) | True, run | Codex with 100 % of the 5-hour window and 0 % of the weekly window showed the 5-hour time. The same happened for Antigravity with an empty weekly bucket. When the account status is `ACTIVE`, Codex shows the right time. |
| Exit code 3 does not name the excluded families (2467) | True, read | The three places that print it in `D/run_external_review.py` list candidates only. An explicit `--cli` of an excluded family starts without a word. |
| The Gate 2 line knows the epic's design model | False, read | `_cross_family_review_state` in `scripts/dev_config.py` uses the architect binding only. It reads neither the `Design model` of the HLD nor the programmer binding. |
| Load-bearing epics stop with exit code 3 by default | False since 1.47.0, read | `3e8cadcc` made it a warning with a same-family fallback. Exit code 3 needs `--strict-cross-family`. `dev_config.py` and several skill texts still state the old rule. |
| Text after the last round counts as that round (2475) | True, run | A `## Post-Merge Review` section after Round 2 was returned as part of Round 2. |
| Any level-two heading can end a round | True, measured | In 218 review records of all repositories, no level-two heading stands inside an active round, outside code fences. |
| Design checks pass tasks that can never be done (2235) | True, run | In the packaged version of `nexus_community_tab` (`d1b478f0` in the `nexus` repository), the rule of D2 finds exactly the three broken tasks. |
| Every planned test file must be in a TIER-C report | False, measured | This is the rule that the observation proposes. It would flag 446 of 1,428 finished tasks. |
| Duplicate ids are found only at Gate 4 (2530) | No longer true, read | Since 1.48.0 the done gate reports them. The wrong duplicates remain. |
| Parameters with one bracket look like duplicates (2530) | True, run | `test_x[a[b]` and `test_x[a]b]` keep a part of the parameter. With the new rule all forms give `test_x`, and none of the 967 test cases in reports on this machine changes. |
| One neighbour makes a new file a browser test (2576) | True, read | `_is_playwright_spec` in `D/check_task_contract.py` accepts any neighbour, and it also finds the package name inside a string. |
| A file made inside the epic breaks readiness (2579) | True, measured | The anchor rule ignores who creates a file. In the four repositories, 36 entries concern a file that another task of the same epic marks as `(new)`. |
| A load failure can be recognised | True, run | Cargo, pytest, Node, Dart and Swift each print a distinct line. JVM was not run. |
| Load failures are common (2545) | True, measured | D3Nexus 188 of 443 rows, nexus 45 of 210, lyrics-sync 4 of 558, the kit 0 of 318. |
| `check-conflicts` misses parallel work (2132) | True, run | For `reviewer_isolation` it printed 17 notes, all from plans of October to early December. Four unmerged branches with work of this day were not mentioned. |
| A scan of branches is fast enough | True, measured | Between 0.1 and 0.8 seconds in the four repositories, with at most ten unmerged branches. |
| Ordering notes of a sibling are hidden (2187) | True, read | The plain output prints them only when no file conflicts. That is the case in which they matter least. |

## Evaluated Approaches

### How to repair the messages

Scenario: a task has three contract problems, and the checker also prints a warning about something else. The agent sees only the warning, edits the wrong line and runs the check again.

| Approach | What happens in the scenario | Verdict |
|---|---|---|
| Repair each message where it is printed | The agent sees the first problem, the number of problems and the command that lists them all. | Chosen. The causes differ, so the repairs do too. |
| One shared message format for all gates | The same, after every gate and every consumer that reads its output has moved to the new format. | Rejected. It changes working outputs and pinned tests without a benefit for the reader. |
| Let a model summarise the output of a failed gate | The agent gets readable text that can be wrong in a new way. | Rejected. A gate must quote facts. |

### How to find a task that can never be done

Scenario: a task covers six scenarios. Four of them are tested in a unit test file that only the RED and GREEN rows run. The done gate counts ids only from the reports of TIER-C rows, so four ids are missing for ever.

| Approach | What happens in the scenario | Verdict |
|---|---|---|
| Every planned test file must be in a TIER-C report | Found, but about a third of all sound tasks fail too. | Rejected after the measurement. |
| Warn when the task covers a unit scenario and a RED or GREEN row runs a planned test file that no TIER-C report contains | Found. The warning names the file and the ids. | Chosen, see D2. |
| Let the done gate read the reports of GREEN rows too | The task passes. | Rejected. It weakens the rule that a report of an integration run proves the ids. |

### How to learn about work of others

| Approach | Effect | Verdict |
|---|---|---|
| Plans and state files, as today | It finds plans that were never deleted. | Kept only for plans of the last 14 days. |
| Ask git for unmerged branches and changed files | It finds work that exists now, with or without a plan. | Chosen, see D3. |
| Write each ordering decision into every affected epic | Both sides are up to date on the day of the decision. | Rejected. The other epic can already be packaged, and an edit would break its recorded hashes. |

## Design

### Structural Inventory

- **No** new script, service, background job or stored file.
- **New command options**: `check-conflicts --files <path>...`, `dev_config.py review --epic <epic_dir>`, `dev_config.py quota-check --review`.
- **New warning**: a planned test file that no TIER-C report contains.
- **New field in the task evidence**: `red_kind` on a RED row, only with the value `load-failure`.
- **Changed messages**: readiness R1, compact gate output, quota reset hints, exit code 3, the line `Cross-family review eligible:`.

### Unit 1: Readiness Quotes the Problem

For each sub-check that fails, R1 prints one line:

```text
R1 FAIL check_task_contract.py --design: 3 problems; first: task_02_parser:V3: Covers line but no TIER-C row with results; all: python3 <path>/check_task_contract.py --design --hld <hld> --tasks <tasks>
```

- The first problem and the count come from stdout. Text on stderr is quoted only when stdout is empty, for example after a crash.
- The same rule holds for the execution order and the scenario coverage.
- Warnings stay on their own `R1 WARN` lines, as today.

### Unit 2: The Gate Shows Only Logs of This Run

The lookup of a log by its file name goes away. A check with a reference shows the end of that log. A check without one shows its own summary, for example `skipped: clippy failed first`.

### Unit 3: The Reset Time of the Window That Blocks

The hint names each window that is below its limit, with its own reset time:

```text
quota: 5H=100.0%, 7D=0.0%, status=EXHAUSTED, 7D resets=2026-12-27 06:00 (1d 6h)
```

- Two empty windows give two hints, because both must open before the reviewer can run.
- When no window is below its limit but the account is exhausted, the hint says `reset unknown`. It does not guess.
- The rule is one function for all four providers.

### Unit 4: Excluded Families Are Named

One function returns the excluded families and the source of each: the `Design model` line of the HLD, the architect binding or the programmer binding. The review runner, the critic module and `dev_config.py` use it instead of their three versions.

| Place | New text |
|---|---|
| `dev_config.py review --epic <epic_dir>` | The eligible reviewers of this epic, and each excluded family with its source. A second line follows when a code review excludes more than a design review. |
| `dev_config.py review` without an epic | As today, plus `from the architect binding; use --epic for an epic`. |
| Exit code 3 | The list starts with the excluded families and their sources. |
| `--cli` names an excluded family | A warning before the start. The run continues, and the record says `(same-family)` as today. |
| The programmer family is not excluded because no reviewer would be left | A note that says so. Today it is dropped silently. |

The Gate 2 rule in `dev-designer` quotes the line with `--epic`.

**Texts about exit code 3.** `dev_config.py` and the skill texts say what the code does since 1.47.0: a load-bearing epic falls back to a same-family reviewer with a warning, and `--strict-cross-family` makes it stop. The behaviour itself does not change.

### Unit 5: A Review Record Has Clear Sections

- A round ends at any level-two heading outside a code fence. Such a section belongs to no round, so its findings do not count as open findings.
- `--new-revision` archives the rounds and keeps such sections where they are.
- The skill text says how to record a review of a merged epic: run the review without an epic folder, then add its result under `## Post-Merge Review <date>` at the end of the record.
- `quota-check --review` checks the providers of the review priority with the thresholds of the review runner. It prints the same reset hints as Unit 3, so the waiting time is known before a review starts.

### Unit 6: Task Checks That Warn Early and Do Not Fail Falsely

**A file that the done gate cannot see (2235).** The design check warns when all of this holds:

1. The task covers at least one Tier A scenario.
2. A test file is planned as `(new)` or `(amend)`, and a RED or GREEN row runs it.
3. No TIER-C row with a results file runs it.

The warning names the file, the row and the covered ids, and says that ids count only from TIER-C reports. Readiness already relays warnings of this check, so the author sees it before Gate 2.

**Parameters with brackets (2530).** When a name starts with `test`, is an identifier followed directly by `[`, and ends with `]`, everything from the first `[` on is the parameter. All other names keep today's rule, so `handles x [DEMO-HP-01]` still keeps its id.

**Browser test or not (2576).** The kind of a planned file is decided in this order:

1. A row of the task runs it. A Playwright command makes it a browser test; any other test runner does not.
2. The file exists. Its imports decide, and a package name inside a string does not count.
3. Only a new file that no row runs is judged by its neighbours, and then by more than half of them.

**Files made inside the epic (2579).** The anchor rule skips a file that another task of the same epic marks as `(new)`. Its line numbers cannot be known when the plan is written. The text about amendments in the middle of Stage 3 also says what to do when the check fails for a task that was not amended: commit the amendment now, and run `--revise` when that task is done.

### Unit 7: A RED Run That Did Not Load Is Disclosed

`run_task_checks.py red` compares the full output with the known lines of the test runner that the command names:

| Runner | Line that shows a load failure |
|---|---|
| Cargo | `error: could not compile` |
| pytest | `error during collection` or `errors during collection` |
| Node | `ERR_MODULE_NOT_FOUND`, `does not provide an export named` |
| Dart, Flutter | `Failed to load "` |
| Swift | `error: fatalError`, `cannot find '` followed by `in scope` |
| Gradle | `Execution failed for task`, with a compile task (not tried on a real run) |

On a match, the row passes as before, gets `red_kind: load-failure`, and the command prints:

```text
RED_KIND: load-failure (V1): a test file did not load, so this run does not show that each scenario fails
```

| Reader | What it sees |
|---|---|
| `run_task_checks.py status` | The same line. The done gate does not change. |
| Brief of the task reviewer | The rows, with the request to say for each scenario why its test fails without the change. |
| Gate 4 audit | `RED by load failure: 3 of 12 rows` among the disclosures. |
| Negative proof | The detail `load failure` on such a row. Its status and the `NEGATIVE_PROOF:` line do not change. |

Older evidence without the field stays valid and is not counted as a load failure. The skill texts add one recommendation: when a compiled language needs a new symbol, write a stub first, so that the tests reach their assertions.

### Unit 8: Concurrent Work Comes From Git

`check-conflicts` compares the files of the epic with three sources.

| Source | Taken | Left out |
|---|---|---|
| Local branches that are not merged into the base | The files that the branch changed since it left the base | `backup/*`, the branches of this epic, branches whose commits are all on the base in another form, and branches older than 14 days that have no worktree |
| Worktrees | Changed files that are not committed, also in the main checkout | The worktrees of this epic, and copies made for a review |
| Plans and state files | As today | Plans that were last changed more than 14 days ago |

- Each branch or worktree gives one line with up to five files and the number of further ones.
- These lines are notes. Only a conflict with an active task gives exit code 1, as today.
- `--files <path>...` runs the check without an epic folder. Stage 1 has none yet, so `dev-brainstorming` calls it once the files are known. `dev-designer` runs it with the epic folder, together with its look at the task board.
- When git cannot name the base branch, the output says that branches were not checked.

**Order of the queue (2187).** The notes of sibling epics, each with the status of that epic, are always printed, also when files conflict. The start of Stage 3 for a queued epic already runs this command. The order is therefore written once, by the epic that decides it, and the others read it there.

## Error Handling

- A message helper never turns a failure into a pass. When it finds no problem line, it quotes the last line, as today.
- A failing git call in Unit 8 skips that branch with a note. It never fails the check.
- An HLD that is missing or has no `Design model` line falls back to the architect binding, and the source in the text says so.
- An unknown test runner in Unit 7 gets no `red_kind`. A missing mark does not claim that the tests ran.

## Testing

All new tests are integration tests against the real scripts, in temporary repositories.

- **Failing first**: each unit starts with the reproduced case from the premises table. All of them fail on the current code.
- **No new false alarm**: each rule in Unit 6 has cases that must stay silent, among them a task in which every test file is in a TIER-C report, and `handles x [DEMO-HP-01]`.
- **Real output**: the signatures of Unit 7 are tested with output that was recorded from the real runners. Gradle has a hand-written sample and is marked as such.
- **Reset hints**: a table test covers each provider with the short window empty, the long one empty, both empty, and no known reset time.
- **Branches**: a repository with a merged branch, a rebased one, an old one, a backup, a dirty worktree and a file name with spaces.
- **Host safety**: no test reads the real home folder, keychain or agent pool.

## Existing Tests That Change

| Test | Why |
|---|---|
| `tests/test_mrtr_config_and_limits_integration.py`, `tests/test_dtrp_model_family_and_critic_priority_integration.py` | They pin the old sentence about exit code 3 in `dev_config.py`. |
| `tests/test_mrtr_docs_and_stage1_pointer_integration.py`, `tests/test_dtrp_docs_contract_integration.py` | They read the skill texts that Unit 4 corrects. |
| `tests/test_erif_runner_isolation_and_preflight_integration.py` | It pins the form `resets=15:00 (2h 10m)`. The new hint keeps this part, so it should stay green. |
| `D/test_concurrent_epic_backlog.py`, `tests/test_multi_epic_governance_acceptance.py` | They pin the first line of `check-conflicts`, which stays. They need a look because of the new notes. |

Stage 2 searches once more for each changed text before it writes the tasks.

## Implementation Order

1. Units 1, 2 and 3. They are independent of each other.
2. Unit 4, then Unit 5. Both change the review runner.
3. Unit 6, then Unit 7. Both change the task checks.
4. Unit 8.
5. One end-to-end test of all units, and the change log entry.

Two tasks can run at the same time when they share no file. Stage 2 decides the exact split.

## Observations Addressed

| Observation | Outcome | Still open |
|---|---|---|
| 2525 | resolved | |
| 2558 | resolved | |
| 2564 | resolved | |
| 2467 | resolved | |
| 2475 | resolved | |
| 2235 | partial | The warning can be ignored. A task whose tests hold no scenario id at all is found only by the done gate. |
| 2530 | resolved | |
| 2545 | partial | A test file that changes after RED is not reported on its own. |
| 2132 | partial | Work on another machine that was not fetched stays invisible. |
| 2187 | resolved | |
| 2576 | resolved | |
| 2579 | resolved | |

## Dependencies and Risks

- **Large shared files.** `run_external_review.py`, `check_task_contract.py`, `dev_config.py` and `verify_polyglot_registry.py` have between 3,600 and 11,000 lines, and other sessions change them often. The epic branch should be short-lived and take over the base before each review.
- **Parallel session.** `feature/land-drops-rust-target` is open. It shares only `CHANGELOG.md` and `scripts/verify.sh` with this epic.
- **Too many warnings.** The rule of D2 will appear on about one task in eighteen. If authors start to ignore it, it has to become narrower, not stricter.
- **Branch notes for finished work.** A branch that was rebased with conflicts still looks unmerged. It stays in the notes until somebody deletes it or 14 days have passed.
- **Runner texts change.** A new version of a test runner can print another line. The mark is then missing, and nothing breaks.
- **Skill size limits.** The changed skill files have a size cap that is tested. New sentences replace old ones or go into the references.

## Shared Contract Warnings

None. This repository has no `shared-contracts/` directory.

## Non-Goals

- No gate becomes stricter: no new failure, and no change to the done gate or to the negative proof.
- The fallback to a same-family reviewer stays the default. Only the texts change.
- No common message format for all gates.
- No new way to write a review record automatically. A review of a merged epic is still added by hand.
- No change to how quota is fetched, and no scheduling of reviews by reset time.
- The rules for text in skills (batch F) and the other observation groups stay outside this epic.

## Shipped Announcement

When a gate stops your work, it now tells you what is really wrong. You see the first problem and how many there are, the hour at which your reviewer is available again, and which model families may not review this epic and why. Checks no longer fail because of a neighbouring file or because your own epic made progress. And before you start, you learn who else is changing the same files today.

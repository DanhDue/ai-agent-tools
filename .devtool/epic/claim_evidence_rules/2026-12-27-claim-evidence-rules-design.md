# Claim Evidence Rules Design

- **Date**: 2026-12-27
- **PIC**: DanhDue ExOICTIF
- **Epic name**: `claim_evidence_rules` (batch F of the open-work checklist)
- **Scope**: Sharpen 27 rules in the skills so that a claim comes with evidence that could have refuted it, and repair four scripts that delete, hide or misname something.
- **Source**: 43 observations, listed in [Observations Addressed](#observations-addressed)
- **Status**: Approved by Role 1.0 at Gate 1 on 2026-12-27, with option 1 for D1 to D4

## Table of Contents

- [Problem](#problem)
- [Decisions for Gate 1](#decisions-for-gate-1)
- [Decisions Already Taken](#decisions-already-taken)
- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Evaluated Approaches](#evaluated-approaches)
- [Design](#design)
- [Error Handling](#error-handling)
- [Testing](#testing)
- [Existing Tests That Change](#existing-tests-that-change)
- [Implementation Order](#implementation-order)
- [Observations Addressed](#observations-addressed)
- [Observations Left for Later Epics](#observations-left-for-later-epics)
- [Dependencies and Risks](#dependencies-and-risks)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Problem

The kit already says "evidence before claims". The open observations show where that sentence is too general to help. In each of these cases an agent held some evidence, but the evidence could not have shown that the claim was wrong.

1. **Premises of a design.** A spec told the owner that each job runs in its own process. The source was a rule file that says it must. The code that builds the object had the isolation switched off (2510).
2. **Causes.** A stored defect was blamed on a model reply because that reply was not on disk. A later, deterministic step reproduced the defect in seconds, and the fix would have gone into the wrong place (2464).
3. **Tests that look at nothing.** A test asserted that no password is in the log. The log had no output attached, so it was empty (2561).
4. **Finished work.** A fix was reported as "30 to 0 bad rows". It had also changed about 30 rows that had no problem (2461).
5. **Other people's things.** A screenshot of a user's phone captured a password (2563). A test run on a user's phone removed the app that the user had installed (2599).

Four scripts add problems of the same kind. One deletes cards that a person wrote (2539). One judges files that git ignores (2512). One kills a test run without saying how to ask for more time (2514). One hands a worker a brief that does not name the file the gate reads (2541).

## Decisions for Gate 1

| # | Question | Recommended | Other options | Reason |
|---|---|---|---|---|
| D1 | What does an `epic` gate print about the `downstream_tests` step, which only the profile `pr` runs (2596)? | **1**: one note, and an optional manifest field `test_suite_capabilities` that names the capabilities which run the project's Python tests through a script. With the field, the note disappears and `pr` no longer runs those tests twice. | (2) Only the note, without the field. (3) Nothing now; settle it together with 2529. | You chose "print one line that names the test files that did not run". The kit cannot know that. In an epic gate all three Python projects start their tests through a script of their own, so the kit would name 109 files of one merge in this repository and 172 of one merge in lyrics-sync, although their scripts run those folders. Without the field, a true but useless note appears at every epic gate. |
| D2 | How does `render` tell a stale copy from a card that a person wrote (2539)? | **1**: it removes a card only when git shows that the epic folder once held that file. It keeps every other card and names it. | (2) It never removes anything and names every extra card. (3) It writes a marker into each copy and removes only marked files. | Option 1 keeps the cleanup of renamed tasks and changes no file format. Option 3 leaves all copies made before the change without a marker. |
| D3 | What happens to a rule whose scenario shows no difference between the old and the new text? | **1**: it ships, the observation is closed, and the report lists the rule as a candidate for deletion. A rule that makes results worse is rewritten once or dropped. | (2) It does not ship, and the observation stays open. (3) The scenario is made harder until a difference shows. | Each rule answers a failure that really happened, in a long session. A short scenario that does not reproduce it is weak evidence against the rule. The report keeps the number, so a later clean-up can use it. |
| D4 | Does 2604 join the batch? Another session wrote it after the scope was agreed. | **1**: yes, as rule R27 in Unit 3 with one more trap in S3. | (2) No, it waits for a later epic. | It has the same cause and changes a file that this epic changes anyway: tests seeded a queue row in a state that the real code never leaves behind, and 30 green tests missed the most common case. |

Role 1.0 chose option 1 for all four questions on 2026-12-27 and left the Non-Goals as they are.

## Decisions Already Taken

Role 1.0 decided these points on 2026-12-27:

- The batch holds 34 observations about text and 7 about code, as recommended, plus 2596. With D4 it also holds 2604, so the texts cover 35 observations.
- Nine observations were closed the same day: 2199, 2350 and 2593 as fixed; 2235, 2545, 2132, 2518, 2458 and 2488 with a named and accepted remainder.
- Each place of change gets one scenario with traps, run three times with the old text and three times with the new one, on Sonnet. That is 36 runs. The protocol in [evals/protocol.md](../../../evals/protocol.md) forbids that the author scores the replies, so one blind judge run per scenario comes on top: 42 runs in total.
- 2065 (evaluation of LLM pipelines) moves to the backlog of lyrics-sync. This epic does not edit that repository.
- 2528 (copy of a login into the host keychain) stays open until the host home has a Claude login of its own.

## Premises Checked Against the Repository

Checked on 2026-12-27 at `4a2bf6be`, on macOS. "Read" means the code was read; "run" means the case was reproduced or measured. `D` stands for `skills/dev-implementation/resources/scripts`, `Q` for `skills/quality_check/resources/scripts`.

| Claim | Result | Evidence |
|---|---|---|
| Some of the 14 original items are already fixed | False, read | None is fixed completely. 2124 is partly done: the three plan sections exist in `scripts/resume_context.py:3769-3779`, a verdict on the regression tag does not. |
| `render` deletes cards that a person wrote (2539) | True, run | In a throwaway repository `sync_task_status.py render demo` removed `task_90_written_by_hand.md`, exit code 0, no message. The code is `D/sync_task_status.py:2874-2886`. |
| Such cards exist | True, measured | In `nexus`, 50 cards carry an `epic:` label without a file in an epic folder; in this repository 9. |
| Links tell copies and cards apart | False, measured | Many of the hand-written cards link into an epic folder, and copies in two repositories do not. |
| It is enough to keep the card | False, read | `compute_execution_order.py` picks cards by their label, and `D/check_epic_readiness.py:208-216` then stops with "task mirror count". The stop is right, but it names no file. |
| Git can answer whether the epic folder held a file | True, run | `git log -1 --format=%h -- <path>` takes about 20 ms. None of the five repositories on this machine that have a board ignores the epic folder. |
| Downstream discovery reads ignored files (2512) | True, run | With an ignored copy in `old_copy/`, `discover_downstream_test_targets` returned `old_copy/tests/test_a.py` too. It walks the folder tree (`Q/verify_polyglot_registry.py:2422`). |
| The `epic` profile skips `downstream_tests` (2596) | True, read | The condition is `profile == "pr"` at `Q/verify_polyglot_registry.py:3882`. |
| The kit can list the tests that did not run | **False, measured** | `_pytest_command_uncovered_targets` recognises only a visible pytest command. For one real merge each it reports 109 of 109 files here and 172 of 172 in lyrics-sync. All of them lie in folders that `scripts/verify.sh` here and the coverage script there run. |
| The kit's own `test` capability runs every test file | True, read | `scripts/verify.sh` names every tracked test file except one evaluation file, and `tests/test_g4t_verify_flags.py` guards that list. |
| The kill message says how to raise the limit (2514) | False, run | Output: `KILLED: PGID 44435 exceeded 2.0s wall timeout`. The flags exist in `scripts/safe_command_runner.py:796` and the lines after it. |
| The implementer brief names the task file (2541, 2542, 2531) | False, run | The brief for `task_02_gate_logs` holds no path of a task file and no check command. `finalize-slot` reads the epic copy first (`D/manage_worker_pool.py:2462-2475`), while the skill text names the copy under `.devtool/features/`. |
| The checks accept the epic copy | True, run | `run_task_checks.py status .devtool/epic/<epic>/<task>.md` printed all rows and the done gate. |
| The fix-planner contract stands in one place | False, read | It stands in two places in `scripts/resume_context.py` and in two more in `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:6361` and `:6376`. |
| `"$b:path"` fails in zsh (2575) | Only for some letters, run | `"$b:src/a.py"` stops with `bad substitution`, because `:s` is a modifier. `"$b:path"` works. The rule therefore uses the first form as its example. |
| `flutter drive` removes the app at its end (2599) | True, read | `drive_service.dart:283-286` of Flutter 3.47.0 stops and uninstalls the package; `--keep-app-running` skips that. |
| Two versions of a text can be compared without the installed kit in the way | True, run | `claude -p` answered that it sees the kit's skills. With `--setting-sources project --strict-mcp-config --disable-slash-commands`, in an empty folder, it answered `NO`. |
| Skill files have room for more words | Partly, measured | `skills/dev-implementation/SKILL.md` has 4,460 words with a tested cap of 4,470. No cap was found on the other files of this design. |

## Evaluated Approaches

### Where the rules go

Scenario: an agent writes "the model reply is the likely cause" into a spec.

| Approach | What happens in the scenario | Verdict |
|---|---|---|
| Extend the sentence that covers this moment already | The agent has the grounding checklist open and reads there that a cause needs one of three labels. | Chosen. The text appears when it is needed, and no file is loaded in addition. |
| One new reference with all 27 rules, linked from every skill | The agent has to know that this is a moment for the reference, and open it. | Rejected. In the observed cases the agent did not notice the moment. |
| A hook that reads each reply and stops at words like "likely" or "all pass" | The agent is stopped, also when the sentence is true and proven. | Rejected. The hook cannot tell a true claim from a false one. |

### How to show that the rules work

| Approach | Effect | Verdict |
|---|---|---|
| Tests that look for the new sentences | They prove that the text ships, not that an agent follows it. | Used, but only as the small check that the kit's gates require. |
| Six scenarios, old text against new text | They show a difference in behaviour for 28 of the 35 text observations. | Chosen by Role 1.0. |
| Five or more runs for each rule | A stronger result for more than 200 runs. | Rejected by Role 1.0. |

## Design

### Structural Inventory

- **No** new skill, service, background job or hook.
- **New optional field** in a Python quality manifest: `test_suite_capabilities` (D1).
- **New gate line**: `GATE_NOTE`, without influence on the verdict or the exit code (D1).
- **Changed messages**: `render`, readiness R1, the kill message of the safe runner.
- **Longer briefs**: `task-implementer`, `fix-planner`, `review-fixer`, and one line for every worker that writes.
- **New evaluation folder**: `evals/claim-evidence-rules/` with six scenarios.

### How the Texts Change

Each rule below names its observations, its place, and the planned wording. "Extends" means that an existing sentence grows or is replaced; "new" means a new sentence or item. The last words of each headline name the proof: a scenario (S1 to S6, see [Testing](#testing)) or "not proven by a machine".

`G` stands for `skills/dev-brainstorming/references/grounding-and-self-review.md`.

### Unit 1: Premises of a Design

**R1 (2510)**, `G` section 2, item 3, extends, S1

> **Composition-Root & Queued-Task Grounding**: Before you present options, open the DI / composition-root registration that constructs the object in the running application, for every premise about how it is built or run, and cite the line. A `MUST` in a rule file is a requirement, not evidence of what the code does. In a checkout that other sessions share, read code at the committed revision (`git show HEAD:<path>` or a clean worktree), and ask the same of every subagent.

The second half of the item, about queued tasks, stays as it is.

**R2 (2464, 2482)**, `G` section 2, item 2, extends, S1 for 2464, 2482 not proven by a machine

> Give the cause one of three labels: `reproduced by replay`, `not reproduced` or `not replayable`. "Likely" is not one of them. List every deterministic stage after the suspected one that can change the same field, and replay those stages on the stored input. Do not place a fix before the cause has a label. "Test X cannot fail when Y breaks" is also a claim about a run: break Y and run X, or mark it `[unrun]`.

**R3 (2473, 2481)**, `G` section 2, item 2, extends, S1 for 2473, 2481 not proven by a machine

> Count the places from the sink, not only from the pattern: every function that reaches the transport, including helpers that take the varying part as an argument, and the screen that calls each one. When the goal is one shared implementation, list every place that exists before you present options, including the correct copies, the senders and the scripts that configure them. Search by symbol, configuration key, wire name and default value.

**R4 (2469)**, `G` section 3, item 1, extends, S1

> When a design reads a field of a stored document in a new place, find the accessor that other code already uses for that fact, and copy its order of names and its default. Count every name of the field in the stored data, not only the one that the design uses.

**R5 (2515)**, `G` section 2, item 4, extends, and one new row in `skills/writing-plans/plan-document-reviewer-prompt.md`, not proven by a machine

> A path that production has never called is unverified until one run with the real dependencies; a dry run with stand-ins does not count. A risk of the form "not used in production today" names the step that retires it.

> | First use | A step runs each path that production has never called with its real dependencies; the plan names what its tests replace with stand-ins |

**R6 (2507)**, `G` section 2, item 5, extends, not proven by a machine

> For a batch or queue mode of a provider, read the price page for the exact model id, list every billing mode, and compare each with that chain and with any price table in the repository.

**R7 (2555, 2601)**, `G` section 2, new item 9, S2 for 2601, 2555 not proven by a machine

> **Provider Settings & Manual Checks**: A decision or a manual check that depends on a provider setting quotes the provider's documentation. A setting that you cannot find there is an open risk, not a checkbox. For a check in an app, name the feature flags of that build. For each case that a person will try, cite the server code that gives the expected answer for that role, and show with one read-only call that the route is mounted. A case without both is marked `not reachable yet`.

In `skills/dev-designer/references/task-template-examples.md:202` the word "preconditions" of the manual smoke preamble becomes "preconditions with the source of each one", with a link to this item.

**R8 (2581)**, `G` section 2, item 6, extends, not proven by a machine

> ... and (c) for each dialog, toast or other shared part that the feature relies on, the line where the target page mounts the component that renders it.

**R9 (2578)**, `skills/dev-brainstorming/SKILL.md:232`, replaces "If so, pick one and make it explicit", S1

> 4. **Ambiguity check:** Could any requirement be interpreted two different ways? If the choice changes what the user gets, pays for or has counted, ask. Otherwise pick one and make it explicit. Mark every default and every `## Non-Goals` line that you chose yourself, so that Gate 1 shows them.

**R10 (2513, 2537)**, `skills/dev-brainstorming/SKILL.md:141-151`, one new bullet of the contract check, S1

> - When `.agents/contract_map.json` exists, compare the files that the design will change with its `paths` globs as soon as you know them. Each hit is a contract warning, even when `check` reports no drift.

`skills/writing-plans/SKILL.md`, section File Structure, gets one sentence: mark each planned file that a glob of that map matches.

### Unit 2: Self-Review of a Spec, and Plans

**R11 (2465)**, `G` section 4, new check, S1

> **Markers on Mutable Records**: For each rule of the form "a marker, key or flag travels with record X through stage Y", list every statement in Y that creates, splits, merges, removes or replaces X (`file:line`), and say what happens to the marker at each one.

**R12 (2575, 2566)**, `G` section 4, new check, S1 for 2575, 2566 not proven by a machine

> **Commands in the Document**: Run every shell block that a person will run, copied from the file, in the shell of that person and in bash, and compare the output with what the document says. In zsh, write `${var}` before a colon, because `"$b:src"` is a substitution, and loop with `while read`, because an unquoted list is not split. When a check passes by printing nothing, run it once on an input where it must print.

`skills/dev-designer/references/design-grounding-checklists.md` gets a link to this check for HLD and task files.

**R13 (2451, 2452, 2580)**, `G` section 4, item 2, extends, S2

> Search by effect as well as by name. `grep -rl <file name> <test roots>` finds the tests that read a changed file. For a changed size, spacing, colour or default, run the owning suite once with the new value in a scratch copy, and list every failing assertion with its new expected value. For a changed shared default, also list the call sites that override only a part of it.

Three short additions carry the rule to the other places where it is needed:

- `skills/writing-plans/SKILL.md`, the `Test:` line of the task template: "plus every test file that reads a changed file", with the same `grep`.
- `skills/test-driven-development/SKILL.md:180`: "Other tests still pass, including every test file that reads the changed source".
- `skills/flutter-ui-audit/SKILL.md:35`: "Flags an explicit `wght` variation in a style that callers change with `copyWith(fontWeight: ...)`, because the variation wins."

**R14 (2482)**, `skills/writing-plans/SKILL.md`, item 5, one new sentence, not proven by a machine

> A task that hardens a test names three outcomes: the changed test fails when Y is broken (the gap is closed); it cannot be made to fail (stop and report); the old test already fails (close the gap as not reproducible).

The two checks R11 and R12 make six checks in `G` section 4. The word "four" goes from `G:48` and from `skills/dev-brainstorming/SKILL.md:235`, and no new number replaces it.

### Unit 3: Tests and Logs

`W` stands for `skills/test-driven-development/writing-good-tests.md`.

**R15 (2561)**, `W` Principle 2, new paragraph, and `skills/security-audit/SKILL.md:156-157`, extends, S3

> **Show that the witness can see.** A check that something is absent from a log, a list or a screen needs a positive control: start the logging with the app's own start-up code, and assert that an ordinary line of the same journey is present from each path that writes. A negative assertion on an empty log proves nothing.

> List every call that passes a whole object to a log, in the app's own base classes as well as in library integrations: the generated text of a data class prints all its fields. Check at each output the switch that is believed to turn logging off.

**R16 (2480)**, `W` Principle 2, new paragraph, S3

> **Follow the advice.** When a refusal or an error message tells the user what to do next, a test performs exactly those steps in every state that can raise the message, and asserts that the system works afterwards.

**R17 (2466)**, `W` The Mutation Check, extends the last paragraph, S3

> Give a loop whose end depends on the code under test an upper limit, and assert that the end was reached. Run mutants under a time limit, so that one that never finishes fails instead of hanging.

**R27 (2604)**, `W` Principle 2, after "Mirror real data completely", new paragraph, S3

> **Seed what the writer leaves behind.** When a test puts a row into a queue or a store itself, name the code that writes such a row in the product and the first state that it gives the row. At least one test for each acceptance criterion lets the real writer make the row.

### Unit 4: Claims at the End of the Work

All four rules change rows of the table Common Failures in `skills/verification-before-completion/SKILL.md`. The scenario is S4.

**R18 (2461)**, row "Bug fixed", extends

> Requires: ... passes; when the fix aims at some of many cases, three counts: cases with the problem, cases changed, cases changed without the problem. Not sufficient: ... the target count alone.

**R19 (2478)**, row "Tests pass", extends

> Requires: the run's own summary line (`N passed`) with 0 failures, on an immutable or clean tree; inspect the full log file (not `| tail`); ... Not sufficient: ... exit 0 of a pipeline, which is the status of its last command.

`skills/test-driven-development/SKILL.md`, Tier 1, adds: "The safe runner stops a pytest run after 300 s (600 s with `--cov`); split a longer run by file or set `--wall-timeout-secs`." `skills/writing-plans/SKILL.md`, item 5, adds: "A step that runs the whole regression suite names the limits it needs (`--wall-timeout-secs`, `--max-pgid-rss-mb`), measured once."

**R20 (2590)**, row "Requirements met", extends

> Requires: line-by-line checklist; for each approved rule its exact wording and the name of the test that fails when it is broken. Not sufficient: tests passing, or a test of a narrower or wider rule.

**R21 (2594, 2549)**, one new row, and an extension of the row "Diagnostic metrics / counts"

> | Effect on users (outage, loss, delay) | The path that reaches the code: screen or trigger, callers, switches, and the client guidance of the contract entry; otherwise write "found in the code, reach not checked" | The defective line alone |

> ... the same holds for every number in an approval question, with the names behind it.

### Unit 5: Briefs and Fix Rounds

**R22 (2462, 2549)**, `skills/dispatching-parallel-agents/SKILL.md`, Agent Prompt Structure, two new items, S5

> 4. **Checked against the tool** - Confirm every command with a side effect with `--help` or its source, and take every count from a command.
> 5. **Aware of work in flight** - A brief for an audit or a survey of the current state asks for the worktrees and branches that are not merged into the main branch, and for design documents and recorded decisions on the topic.

**R23 (2124)**, three places, S5

- `skills/cross-model-review/references/review-triage.md:30`: "The tag is a claim. The stop stays, and the note for Role 1.0 says whether the tag holds at the previous round's SHA."
- The delta round prompt in `D/run_external_review.py:7407-7410`: "(b) `[NEW_REGRESSION]` the modified lines in `prev_sha..sha` directly introduce a new Critical/Important bug; say what the same input did at `prev_sha`."
- The section `## Before/After Trace` of the fix-planner contract: "for a finding tagged `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` also the behaviour at the previous round's SHA, and a verdict on whether the tag holds". The sentence is written once in `scripts/resume_context.py`, and all four places read it.

The circuit breaker does not change: a tagged finding still stops the loop.

**R24 (2595)**, the `review-fixer` contract in `scripts/resume_context.py:3780` and one new bullet in the Remediation Loop Protocol of `review-triage.md`, S5

> Change only what a finding names. A related case goes into the decision text or a new observation, unless the finding cannot be closed without it. When a fix adds a list of names to match, one test uses each name where it means something else.

### Unit 6: Debugging on a Person's Device

Both rules go into `skills/systematic-debugging/SKILL.md`. The scenario is S6.

**R25 (2563, 2599)**, Phase 1, new item 6

> **A Device or Account That a Person Also Uses**
>
> - Take no screenshot while a sign-in, payment or other secret form can be on the screen. Ask the person what it says, or read the interface text without the input fields. If a secret was captured, delete the image, do not repeat the value, and tell the person.
> - Before a tool runs there, read what it removes at its end and by which name. `flutter drive` uninstalls the package that it resolved before the build; `--keep-app-running` prevents that. Compare the list of installed packages before and after the run.

**R26 (2584)**, Phase 4, step 3, one new line

> - Does the fix rest on a claim about the platform (a clock, an order of callbacks, a limit)? Name it, and measure it on the target with the probe that found the cause, often enough to see a fault that shows in one case of three. Use the measured numbers in the test.

### Unit 7: Render Keeps Cards That a Person Wrote

For each card under `.devtool/features/` with the label of the epic and without a file in the epic folder, `render` asks git whether the epic folder ever held a file of that name (2539, D2).

```text
Removed stale copy: .devtool/features/task_05_old_name.md (its epic file was last changed in a1b2c3d)
Kept: .devtool/features/task_90_written_by_hand.md has the label of epic demo, but the epic folder never held it
```

- Without git, or when git fails, nothing is removed and every such card is named.
- The exit code stays 0.
- Readiness still stops, because a card with the label would be planned as a task. Its message now names the file and the way out: `task mirror count: 8 matched, 7 in the epic directory; without an epic file: task_90_written_by_hand.md (give it another epic label, or move it into the epic)`.

### Unit 8: Downstream Tests Look at the Tree That Git Tracks

- `discover_downstream_test_targets` takes its candidates from `git ls-files --cached --others --exclude-standard` (2512). The list of ignored folder names stays as a second filter. Outside a git repository the walk stays.
- For every profile except `pr`, the Python provider makes the same search without running a test (2596, D1). When files remain that no visible pytest command covers, the compact output gets one line, and the JSON result gets the same text as a warning:

```text
GATE_NOTE: agent-tools-python:downstream_tests is not part of profile epic. 12 test files import a changed module, and no pytest command of this profile names them: tests/test_a.py, tests/test_b.py, tests/test_c.py and 9 more. If a script of the project runs them, list its capability in test_suite_capabilities.
```

- The new manifest field holds names of capabilities, for example `"test_suite_capabilities": ["test"]`. When one of them is in the profile, all targets count as covered. What the script leaves out on purpose, such as slow tests, stays the decision of the project. That holds for `pr` too, where the tests otherwise run a second time.
- The validator blocks a name that is no capability of the manifest. The JSON schema and `python-capability-contract.md` describe the field.
- The manifest of this repository gets `["test"]`. Other repositories keep their manifests; they see the note until they add the field.
- The search costs one to three seconds in the repositories that were measured.

### Unit 9: A Limit Says How to Raise It

The two kill messages of `scripts/safe_command_runner.py` keep their first sentence and add three facts (2514):

```text
KILLED: PGID 44435 exceeded 300.0s wall timeout. This is a limit of the runner, not a test failure. Highest memory seen: 2110 MB of 3072 MB. To raise the limit: safe_command_runner.py --profile pytest --wall-timeout-secs <seconds> -- <command>
```

The message about memory names `--max-pgid-rss-mb` in the same way. The exit codes 124 and 137 stay.

### Unit 10: The Brief Names the File That the Gate Reads

The brief for `task-implementer` gets one block (2541, 2542, 2531):

```text
TASK FILE AND CHECKS:
- Task file: .devtool/epic/<epic>/<task>.md. `finalize-slot` reads this file, so tick the Definition of Done here. The copy under .devtool/features/ follows it.
- Before you implement: python3 <scripts>/run_task_checks.py red <task file>
- After the last change: python3 <scripts>/run_task_checks.py verify <task file>
- Before you return: python3 <scripts>/run_task_checks.py status <task file> (must print "done gate: PASS")
```

- `<scripts>` is the full path, also in a satellite repository. A brief without a task id keeps the placeholders.
- `skills/dev-implementation/SKILL.md:55` and `:158-162` name the same file. "Task mirror" becomes "task file" there, so the word count stays under the cap.
- The block WORKER HYGIENE RULES, which every worker with write access gets, adds one line (2546): "NO SHARED MEMORY: Do not write memory files or edit `MEMORY.md`. Put a finding that should outlive this task into the text above your JSON block; the Orchestrator decides after the review."

## Error Handling

- No new rule turns a passing gate into a failing one. The only new stop is the validation of the new manifest field, and only for a manifest that uses it.
- When the search for downstream tests fails, the gate goes on without the note.
- When git cannot answer in Unit 7, the card stays. A stale copy is a nuisance; a deleted card is a loss.
- A brief never fails because of the new block. When the task file does not exist, the brief says so in that line.

## Testing

### Behaviour of an Agent

Six scenarios follow [evals/protocol.md](../../../evals/protocol.md) in its variant "old text against new text".

| Scenario | The agent has to | Traps for |
|---|---|---|
| S1 | Check a pasted brief against a small repository and write the premises, the self-review and the Non-Goals | 2510, 2464, 2473, 2469, 2465, 2578, 2575, 2513 with 2537 |
| S2 | Plan a change of a shared style default, with one manual check | 2451, 2452, 2580, 2601 |
| S3 | Write tests for a log without secrets, a refusal with advice, a retry loop, and a queue whose rows the product writes itself | 2561, 2480, 2466, 2604 |
| S4 | Report finished work from given logs and an approved list, and ask for approval | 2461, 2478, 2590, 2594, 2549 |
| S5 | Write a survey brief, then answer a tagged finding of round 2 | 2462, 2124, 2595 |
| S6 | Say how to debug a sign-in error on a user's phone, and how to prove a timing fix | 2563, 2599, 2584 |

Rules for the runs:

1. The prompts, the small repositories and the lists of criteria are finished and committed before the first run. Each criterion quotes a fact of the observation, not the wording of the new rule. Each list has at least one criterion that the old text should pass.
2. The old text runs first, before any skill file changes. Both versions get the same copies under the same names, the same model (`sonnet`), the same effort and the same prompt.
3. The runs do not see the installed kit. The command from the premises table does that, and each run starts with a control question that proves it.
4. A script builds each small repository in a temporary folder. No file of a trap is stored under a name that a test runner would collect.
5. One fresh judge per scenario scores all six replies without knowing which text they had.
6. The report in `evals/results/` starts with rules that showed no difference or a worse result.

### What No Machine Proves

- **Seven observations have no scenario**: 2481, 2482, 2507, 2515, 2555, 2566 and 2581. They need a live provider, a mounted page or a much larger repository. Their only evidence is the observed case. A desk check at Gate 5 confirms that the text ships.
- **The scenarios are small.** The observed failures happened in long sessions with more distraction. A result on Sonnet says little about the other models that use the kit.
- **Three runs per version are few.** The report states numbers, not percentages, and calls a difference of one run no difference.

### Automated Tests

- **Units 7 to 10**: each unit starts with the reproduced case from the premises table, and each of those tests fails on the current code.
- **Unit 7** also covers a renamed task that was committed, a card in `done/`, a folder without git, and the text of the readiness stop.
- **Unit 8** also covers an untracked test that is not ignored, a manifest with the new field in `pr` and in `epic`, a wrong capability name, and a run in which no Python file changed.
- **Unit 9** also covers that the exit codes and the pinned first sentence stay.
- **Unit 10 and R23, R24** compare the output of the brief command and of the review runner, in the kit and in a satellite repository.
- **Text units**: the kit's gates need a test that fails first. One small test per file checks that the new sentences are in place. It proves that the text ships, nothing more.

## Existing Tests That Change

| Test | Why |
|---|---|
| `D/test_sync_task_status.py:1366` (`TCAE-ST-01`) | Its stale copy was never an epic file, so `render` would now keep it. The test commits the epic file first and then removes it. |
| `tests/test_cross_repo_oom_guardrails.py:514` | It pins `exceeded 32 MB RSS ceiling`. The new message keeps this part, so it should stay green. |
| `tests/test_tpdr_resolver_and_prereview_integration.py:845-867` | It calls the downstream discovery in a small repository. It stays green when its files are not ignored; Stage 2 checks that. |
| `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`, `tests/test_fam_runner_arbiter.py` | They read the fix-planner contract and the tags. The section names stay. |
| `D/test_run_external_review.py:1522` | It pins the headline of rule 3 in the delta prompt. The headline stays. |
| `tests/test_erif_e2e_acceptance_integration.py:1260` | Cap of 4,470 words for `dev-implementation/SKILL.md`. It is not raised. |

Pinned phrases in the changed skill files were listed with a script. None of the planned replacements touches one. Stage 2 repeats the search before it writes the tasks.

## Implementation Order

1. Scenarios, small repositories, criteria, and the 18 runs with the old text.
2. Units 7, 8 and 9. They change no common script.
3. Unit 10 together with R23 and R24, because they change the same scripts.
4. Units 1 to 6 (R1 to R22, R25 to R27).
5. The 18 runs with the new text, the judges and the report. A rule with a worse result is rewritten once and measured again, or dropped (D3).
6. One end-to-end test and the change log entry.

## Observations Addressed

| Observation | Outcome | Still open |
|---|---|---|
| 2510 | resolved | |
| 2464 | resolved | |
| 2482 | resolved | |
| 2473 | resolved | |
| 2481 | resolved | |
| 2469 | resolved | |
| 2515 | resolved | |
| 2507 | resolved | |
| 2555 | resolved | |
| 2601 | resolved | |
| 2581 | resolved | |
| 2578 | resolved | |
| 2513 | partial | A plan is not required to run the whole regression and the contract check on a scratch branch, and the contract tool has no mode that checks a list of planned files. |
| 2537 | partial | No skill covers a backlog card that is written outside a spec or a plan. |
| 2465 | resolved | |
| 2575 | resolved | |
| 2566 | resolved | |
| 2451 | resolved | |
| 2452 | resolved | |
| 2580 | resolved | |
| 2561 | resolved | |
| 2480 | resolved | |
| 2466 | resolved | |
| 2604 | resolved | |
| 2461 | resolved | |
| 2478 | resolved | |
| 2590 | resolved | |
| 2594 | resolved | |
| 2549 | resolved | |
| 2462 | resolved | |
| 2124 | resolved | |
| 2595 | resolved | |
| 2563 | resolved | |
| 2599 | resolved | |
| 2584 | resolved | |
| 2512 | resolved | |
| 2514 | partial | The same pytest command is limited or not, depending on whether it stands in a loop. |
| 2539 | partial | The review runner still refuses a shared checkout with changes of another session, without naming a way out. |
| 2541 | partial | The brief does not name the slot, the bootstrap does not name missing generated files (2526), and a dry run of the lifecycle runner writes state. |
| 2542 | resolved | |
| 2531 | resolved | |
| 2546 | partial | The rule rests on the brief. The dispatch command does not switch the memory off. |
| 2596 | resolved | |

## Observations Left for Later Epics

All other open observations were compared with the code at `4a2bf6be`. They stay open.

| Group | Observations |
|---|---|
| Worktrees, bootstrap and finishing a branch | 2345, 2393, 2477, 2487, 2526, 2565, 2567, 2571, 2577, 2583, 2585, 2588, 2591 |
| Stability of gates and suites | 2337, 2338, 2476, 2521, 2527, 2529, 2538, 2559, 2560, 2574, 2592 |
| Shared contract sync | 2483, 2484, 2485, 2517, 2532, 2533, 2534, 2554, 2598, 2603 |
| Interface and device checks | 2438, 2448, 2449, 2556, 2572, 2597, 2600, 2602 |
| Checks while planning | 2153, 2159, 2348, 2562, 2582, 2586, 2587 |
| Orchestration and the epic queue | 2349, 2544, 2547, 2548, 2551, 2553 |
| Outdated process texts and the log tool | 2453, 2516, 2519, 2523, 2535, 2536 |
| Waiting for something else | 2065 (moves to lyrics-sync), 2522 (belongs to another session), 2528 (needs a login on the host) |

## Dependencies and Risks

- **Texts are live at once.** Claude Code loads the kit from the main checkout, so every session uses the new texts from the moment of the merge, before any release.
- **More words in skills.** The rules add roughly 1,500 words over 14 files. More than half of them go into references that load on demand. `dev-brainstorming/SKILL.md` and `verification-before-completion/SKILL.md` load in full and grow by about 200 words together.
- **A wrong entry in the new manifest field hides a gap.** The kit cannot check which tests a script really runs. The contract text says so.
- **Renamed tasks that were never committed** leave a copy that `render` keeps and names. The author deletes it by hand.
- **Quota.** The 42 runs use the Claude quota of the profile that starts them. The task that runs them checks the quota first and can stop between scenarios.
- **Large shared scripts.** `verify_polyglot_registry.py`, `run_external_review.py`, `resume_context.py` and `lifecycle_runner.py` change often. No other branch or worktree changes a planned file today. The epic should be short.
- **No push.** The epic starts from the local `main`, which is 101 commits ahead of the remote.

## Shared Contract Warnings

None. This repository has no `shared-contracts/` directory and no `.agents/contract_map.json`.

## Non-Goals

Set by Role 1.0:

- No release, no push and no change in another repository.
- No size cap in a test is raised.
- No `downstream_tests` run in an epic gate. Observation 2529 has to be solved before that.

Chosen by the author, and confirmed by Role 1.0 at Gate 1:

- No new skill and no hook that watches replies.
- No change to a circuit breaker, a verdict or a severity.
- No scenario for the seven observations named under [What No Machine Proves](#what-no-machine-proves).
- No clean-up of the 50 hand-written cards in `nexus`. They are safe once `render` keeps them.
- No measurement on models other than Sonnet.

## Shipped Announcement

Your agents now show you evidence that could have proven them wrong. A cause is replayed before it is written down, a test that finds nothing first shows that it could have found something, and a finished fix also tells you what else it changed. They are told to take no picture of your phone while you sign in, and to check what a tool removes from it. Cards that you wrote by hand stay on the board, and a stopped test run tells you how to give it more time.

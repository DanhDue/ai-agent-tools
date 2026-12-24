# Gate Parity, Round 2 Design

- **Date**: 2026-12-25
- **PIC**: danhdue
- **Epic name**: `gate_parity_round2`
- **Scope**: Find before the review what the final gate would find, and close the gaps where an earlier check says yes and a later one says no.
- **Source**: Epic C in section 4 of [the kit open-work checklist](../../../docs/reports/2026-12-23-kit-open-work-checklist.md); observations 2504, 2474, 2496, 2503, 2502, 2493, 2489, 2456, 2497, 2498 and 2500; the open parts of 2117 and 2470
- **Status**: Approved at Gate 1 on 2026-12-25 with D1 = 3, D2 = 1, D3 = 2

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

Checked on 2026-12-25 at `7e0e9477`. "Read" means the code was read; "run" means it was reproduced or measured.

| Claim | Result | Evidence |
|---|---|---|
| Nothing runs the final gate's checks on the base branch before the epic starts (2504, 2117) | True, read | `check_baseline` in `check_epic_readiness.py` runs only the rows of the tasks, only with `--baseline`, and only as a warning. |
| Observation 2117 is still fully open | False, read | The part about contract domains and `Allowed files` landed in `404db785`. The rest is the same gap as 2504. |
| The final gate fails on checks that did not run before the review | True, measured | See [the gate history](#gate-history). In two projects, 47 of 62 failed final gates failed first on such a check. |
| Projects can already ask for more checks before the review | True, and unused | `verify_polyglot_registry.py` reads the manifest key `run_before_review` since 2026-12-22. No skill text mentions it, and none of the four projects on this host uses it. |
| Running the full profile before the review is expensive | False for the median, measured | The median passing run is at most 4 minutes longer. See the limits of these numbers below the table. |
| The review accepts the receipt of a full gate | True, read | `_has_passing_receipt` in `run_external_review.py` accepts the profiles `pr` and `epic`. |
| A clean review can reuse a full gate that ran before it | True, read | `_try_fast_path_gate4_rebind` in `lifecycle_runner.py` rebinds a complete receipt when only metadata changed. Today no complete receipt exists at that point. |
| A task passes with one scenario ID on two tests (2503) | True, run | `check_bdd_traceability.py tests` without `--results` printed `1/1 covered — PASS`. Only the final gate, which reads reports, refuses it. |
| A new crate needs its folder claimed before its files count as grounded (2493) | True, run | `crates/nc/Cargo.toml (new)` does not ground `crates/nc/src/lib.rs (new)`. |
| `verify-tier` hides that the base moved (2500) | True, run | With one newer commit on the base it returned `noop` and no warning. `land` refuses later, so the time spent on verification is lost. |
| A contract acknowledgement between RED and verify breaks the evidence (2497) | True, read | `_is_devtool_only_ancestor` in `task_contract.py` accepts only commits that touch `.devtool/`. |
| No role is told how a new `(amend)` bullet reaches a fixer (2456) | True, read | `worker-execution-rules.md` says only that Role 2.1 adds it. The audit prints no line ranges. |
| No rule covers a review blocker that contradicts a frozen fact (2498) | True, read | Searched in the dev-implementation, cross-model-review and dev-lifecycle texts. |
| New browser tests are accepted after one run (2502) | True, read | Three texts recommend `--repeat-each 3`. No script checks it. |

### Gate History

Counted from `.devtool/state/quality_active.json` of each project, for runs between 6 and 24 December 2026. Aborted runs are left out.

| Project | Final gate failed / passed | First failure was a check that had not run before the review | Median minutes of a passing run: before review / final |
|---|---|---|---|
| lyrics-sync | 40 / 18 | 25 of 40, in 5 of 7 epics | 6.4 / 7.6 |
| D3Nexus | 22 / 13 | 22 of 22, in 9 of 9 epics | 3.0 / 6.7 |
| nexus | 2 / 21 | 0 of 2 | 2.2 / 0.2 |
| ai-agent-tools | 13 / 34 | 1 of 13, in 1 of 8 epics | 9.2 / 9.1 |

Coverage was first in 37 of the 47 late failures in lyrics-sync and D3Nexus, and 18 of the 47 happened since 22 December. The longest passing final run was 14.9 minutes in D3Nexus, 12.6 in lyrics-sync and 24.7 in this repository.

The numbers have limits. They count runs, and one epic can have several. The lyrics-sync median before the review rests on three passing runs. Some final runs reused cached results, so a cold run can cost more than the median shows.

## Problem

The lifecycle has several gates, and each one checks less than the next. A failure therefore surfaces at the last gate, after the tasks and the review rounds are paid for. A fix at that point makes the review record stale and forces a second full gate. The gaps are:

1. The base branch is already red, and nobody knows until the epic is about to be certified.
2. The gate before the review runs a smaller profile than the gate after it.
3. The design never asks which tests list the files of a folder, which tests hold the old rule, or whether a check can pass before a later task lands.
4. A task is accepted with a scenario ID on two tests, and a new browser test after one green run. Both fail later.
5. Correct work is refused: files of a new crate, and a RED proof followed by a contract acknowledgement.
6. Two situations have no route: a fixer that needs a new `(amend)` bullet, and a review blocker that contradicts a frozen fact.
7. `verify-tier` says that nothing changed although the base has moved.

## Decisions for Role 1.0 at Gate 1

Role 1.0 approved the recommendation in each row on 2026-12-25.

| # | Question | Options | Recommendation (approved) |
|---|---|---|---|
| D1 | When is the base branch tested? | (1) At the start of Stage 3, in the new epic worktree, before Wave 1. (2) During design, before Gate 2, in a worktree of its own. (3) At Gate 2, look up a stored result for the same code; at the start of Stage 3, run it only when none exists. | **3**. The look-up is free and warns while the design can still change. The run happens at most once a week per state of the base, and landing an epic stores a result for the next one. |
| D2 | How much runs before the review? | (1) The full final gate. After a review without code changes, its receipt is rebound in seconds. (2) Keep the smaller profile, and have each project list extra checks in `run_before_review`. (3) Only advise it in text. | **1**. The history above shows the cost of the smaller profile. Option 2 exists since 22 December, but it helps only a project that has listed the right checks, and none has. This reverses a choice of the epic `gate4_throughput`. |
| D3 | How is a new or changed browser test proven stable? | (1) `run_task_checks.py` repeats it on its own. (2) The design check refuses a task that adds or changes a Playwright spec unless one of its rows runs that spec with `--repeat-each` of 3 or more. (3) Only advise it in text. | **2**. The cost is visible in the task, and the row runs exactly as written. Option 1 changes a command behind the author's back. Option 3 is today's state. |

The other choices are described in the units below. They follow from the observations, and Role 1.0 can object to any of them at this gate.

## Evaluated Approaches

### When to test the base branch

Scenario: a security scan and a browser suite of about 90 tests are red on the base branch. The epic touches neither.

| Approach | What happens in the scenario | Verdict |
|---|---|---|
| Start of Stage 3 only | The failures are found before the first task. The design is already approved, so a repair task needs an amendment. | Good, but later than necessary. |
| During design only | Found before Gate 2. The base can move before Stage 3 starts, and design waits for a gate run every time. | Slow, and can be out of date. |
| Look up, then run when needed | A stored result warns at Gate 2. Without one, Stage 3 finds the failures before Wave 1. | Chosen for D1. |
| Compare failures at the final gate with a run on the base | The epic learns whose failure it is, but only at the end. | Rejected. It explains the late stop and does not prevent it. |

### How to bring the two gates together

Scenario: a change lowers the coverage of one package below its floor.

| Approach | What happens in the scenario | Verdict |
|---|---|---|
| Full final gate before the review | The gate fails before the first reviewer reads the code. The review then sees the fixed code. | Chosen for D2. |
| Per-project list of extra checks | It depends on each project having listed `coverage`. | Rejected as the default. The key stays for projects that use the `pr` profile. |
| No gate before the review | The review reads code that may not even build. | Rejected. |

## Design

### Structural Inventory

| New or changed | Purpose |
|---|---|
| New script `base_gate.py` in `skills/quality_check/resources/scripts/`, reached as `d3nexus base-gate run`, `show` and `store` | Runs the final profile on the base code, or reads or saves its result. |
| New folder `d3nexus/base-gate/` in the git common directory | Holds one small JSON file per tested state of the code. |
| New readiness rule `R11` in `check_epic_readiness.py` | Reports the stored result at Gate 2. |
| New HLD line `Base gate owner:` | Names the task that repairs a red check of the base. |
| New marker `(delete)` in `Allowed files` | Says that a task only deletes a file. |

No new job, queue, service or background process is added.

```mermaid
flowchart TD
    G2["Gate 2: look up the base result"] --> S3["Stage 3 start: run it when no result exists"]
    S3 --> OWN{"Red check without an owner?"}
    OWN -->|yes| STOP["Stop for Role 1.0"]
    OWN -->|no| W["Waves"]
    W --> PRE["Gate before the review: full final profile"]
    PRE --> REV["Cross-model review"]
    REV --> CHG{"Code changed since that gate?"}
    CHG -->|no| BIND["Rebind the receipt"]
    CHG -->|yes| FULL["Run the final gate again"]
    BIND --> G5["Gate 5"]
    FULL --> G5
    G5 --> LAND["Land, and store the base result"]
```

### Unit 1: The Base Branch Is Tested First

- **Key.** The result belongs to a state of the code: the existing code-tree fingerprint, with all of `.devtool/**` left out. The design commits of an epic therefore do not change the key.
- **Run.** `base-gate run --base <ref>` runs the `epic` profile without fail-fast, so that every red check is listed. It runs only in a checkout whose code equals the code of the base. At the start of Stage 3 that is the new epic worktree. It is a script and needs no model. Role 2.2 may call it, as a named exception to the rule that the orchestrator runs no tests.
- **Result.** The file holds the key, the base commit, the time, the kit version, the verdict, and for each red check its provider, its name and at most ten lines of output. It counts as `UNKNOWN` after seven days, because a dependency scan can turn red without a code change, and when its kit version is not the version of the running kit.
- **Rerun.** `base-gate run --force` ignores the stored result, runs the checks again for the same key and overwrites the file. It is meant for a red result that came from a flaky check. It also works before Gate 2, under the same condition on the checkout.
- **Red check.** Each red check needs an owner. Either the base is repaired first, or the HLD holds `Base gate owner: <provider>:<capability> -> task_NN` with a task of this epic. A note that the failure is known is not accepted, because the final gate would still stop on it. Without an owner, Stage 3 records a pending decision and stops before Wave 1.
- **Gate 2.** Rule `R11` prints `BASE_GATE: PASS`, `RED` with the names, or `UNKNOWN`. `RED` without an owner fails readiness. `UNKNOWN` does not. Whatever the result, each `Base gate owner:` line must name a task that exists in the epic's task list. A missing or deleted task fails readiness, and Stage 3 applies the same rule before Wave 1.
- **Landing.** After `land`, a complete receipt whose code matches the landed commit is stored as the result of the new base. The next epic then starts without a run.
- **Limit.** The result is an early warning. No gate accepts it as evidence.

### Unit 2: The Gate Before the Review Is the Full Gate

- The Pre-Review Gate keeps its name and its place. It runs the `epic` profile and marks the receipt complete when all of its steps pass. The ledger still records Gate 4 once, after the review.
- After the review converges, the existing fast path rebinds the receipt when the code is unchanged. Otherwise Gate 4 runs in full, as today.
- Round 1 of an epic's code review requires an `epic` receipt for `HEAD`. A `pr` receipt is refused, with the command to run. `--no-receipt-check` stays.
- In `run_gate4`, a parameter for the pre-review pass replaces the choice of profile.
- The profile `pr` itself does not change. Pull-request reviews and direct calls of `quality_check` keep it.

### Unit 3: The Design Asks Four More Questions

These go into `design-grounding-checklists.md` and into the rules the principal reviewer applies. No `SKILL.md` grows.

- **Exact file sets (2474).** When the epic adds or removes a file, search for tests that compare the whole content of that folder. Include suites that a marker or a tag leaves out by default.
- **Old rules (2470).** When the epic changes a status code or an access rule, search all tests for the route together with the old value, and list each hit under the existing tests that change.
- **Scope of a check (2496).** A row that builds, lints or tests the whole workspace can pass only when no later task holds a file it needs. Otherwise narrow the row, or move it to the last task that touches those files. This stays a question for the author and the reviewer. Which files a compiler needs cannot be read from the task text.
- **Comparison experiments (2489).** Before a run that compares variants: each probe item can fail for the weaker variant; no row shows the answer to another; all variants receive the same knowledge except for the one under test; and the noise between two equal runs is measured first.

### Unit 4: One Scenario ID, One Test, From the First Check

The done gate of a task applies the rule the final gate applies: one ID on two different test cases is refused. Both call one shared function. Parametrised cases and repeated runs of the same test count as one, as they do today. The refusal names both tests.

### Unit 5: A New Browser Test Must Pass Three Times

`check_task_contract.py --design` looks at each task that adds or changes a Playwright spec in its `Allowed files`. At least one `GREEN` or `TIER-C` row must run that spec with `--repeat-each` of 3 or more. The check reads the whole command, so `--repeat-each 3` and `--repeat-each=3` both count, also behind a wrapper such as `run_web_e2e.py`. The finding names the spec and shows the flag to add. Tasks of epics that are already past Gate 2 are not checked again.

A spec that the task only deletes is exempt. The list cannot say that today, so the marker `(delete)` joins `(new)` and `(amend)`. The done gate refuses a task whose `(delete)` file still exists, so the marker cannot be used to skip the check.

### Unit 6: A New Package Grounds Its Own Files

When a `(new)` file is grounded and its parent folder does not exist on disk, as with `crates/nc/` for a new crate, that folder counts as planned, so files deeper in it are grounded too. A `(new)` file in a folder that already exists, the repository root included, grounds nothing but itself. Two ungrounded files still cannot vouch for each other, and a grounded folder does not ground a distant sibling. Existing tests hold both rules.

### Unit 7: Three Missing Routes in Stage 3

- **A new `(amend)` bullet (2456).** The fixer stops and names the test and the reason. Role 2.1 writes the bullet, the orchestrator commits it, and only then does a fixer start. The audit prints the changed line ranges of each amended test next to the reason.
- **A contract acknowledgement (2497).** A commit that touches only `.agents/contract_sync.json` between RED and verify keeps the RED proof valid, as a `.devtool/` commit does. A commit that also touches another file does not.
- **A blocker against a frozen fact (2498).** The orchestrator sends it to Role 2.1 before any fixer. Role 2.1 either corrects the fact with an erratum and an amendment, or dismisses the blocker with the evidence. When the fact is a requirement that Role 1.0 approved, it goes to Role 1.0.

### Unit 8: `verify-tier` Says When the Base Has Moved

The result gains `base_behind`, the number of commits on the base that the branch lacks, and a warning when it is not zero. The tier does not change. The finishing text tells the agent to go back to the rebase step before it spends time on verification.

## Error Handling

| Condition | Behaviour |
|---|---|
| The host is too busy for the base run | The result is `not evaluated`. It is not stored. Stage 3 goes on and prints one warning. |
| The project has no quality registry | `base-gate` prints that nothing is configured and exits 0. |
| The stored result is unreadable, expired or from another kit version | It counts as `UNKNOWN`, and the next Stage 3 runs the check again. |
| The epic worktree already holds code changes, as after a resume | No run. A stored result is used when there is one, and otherwise the state is `UNKNOWN`. |
| Storing the result after landing fails | The landing stays valid. One warning is printed. |
| The base run is stopped halfway | Nothing is stored, and an earlier result stays, because the file is written in one step at the end. This holds for a forced run too. |
| The pre-review pass cannot mark the receipt complete | The pass fails with the reason that `--mark-gate4-complete` gives today. |

## Testing

- Each unit gets failing tests first. The three probes that confirmed 2493, 2500 and 2503 become the first tests of their units.
- Unit 1 uses small temporary repositories with a registry whose checks are stub commands. Cases: green, red, red with an owner, an owner line that names a missing task, busy host, expired result, a result from another kit version, a forced rerun, a base that moved, and a landing that stores a result.
- Unit 2 drives the runner with a stub verifier. It checks the order of the briefs, that a clean review leads to a rebind and no second gate, and that a review fix leads to a full gate.
- Unit 5 covers both forms of the flag, the wrapper and a deleted spec. It also includes a repeated Playwright report, to prove that Unit 4 does not count the repeats as duplicates.
- Unit 6 checks that a `(new)` file in an existing folder, and one in the repository root, do not ground deeper files.
- Every test sets `HOME` and `REAL_HOME` to a temporary folder. None may read the host's `~/.d3nexus/` or profile folders, and none starts a real agent.

## Existing Tests That Change

Found by searching the tests, not by a trial. The design stage confirms the list on a prototype.

| Test | Why it changes |
|---|---|
| `tests/test_g4t_pre_review_gate.py` | It pins one brief with `--profile pr` before the review, a `pr` receipt that admits the review, and `--profile pr` in the skill texts. |
| `tests/test_dtrp_runner_critic_and_reports_integration.py` | It calls `run_gate4(profile="pr")` and expects `--profile pr` in the brief. |

`tests/test_tpdr_resolver_and_prereview_integration.py` also names the Pre-Review Gate. It tests the `pr` profile of `quality_check`, which does not change, so it is expected to pass as it is. The tests for `verify-tier` must be checked for exact output.

## Observations Addressed

| Observation | Outcome | Still open |
|---|---|---|
| 2504 | resolved | |
| 2117 | resolved | |
| 2474 | resolved | |
| 2470 | resolved | |
| 2496 | resolved | |
| 2489 | resolved | |
| 2503 | resolved | |
| 2502 | resolved | |
| 2493 | resolved | |
| 2456 | resolved | |
| 2497 | resolved | |
| 2498 | resolved | |
| 2500 | resolved | |

2496, 2489 and 2498 are resolved by rules in text. No script enforces them.

## Dependencies and Risks

- **Order**: the epic starts from `main` at `7e0e9477` or later. Epics A and B have landed there.
- **The gate before the review gets slower for every project.** In exchange, a clean review no longer needs a second gate. An epic whose review changes code pays for two full gates.
- **Unit 1 delays the first wave** by one gate run when no result is stored. For one state of the base this happens at most once in seven days.
- **A base that is red today will stop the next epic of that project.** That is the intent. The owner then decides who repairs it.
- **Unit 4 can refuse tasks that pass today.** They would have failed at the final gate.
- **Size limits**: `CRITICAL_RULES.md` has 2 bytes left under its cap of 8,192, so each addition needs a cut in the same file. `dev-implementation/SKILL.md` has about 140 words left. New text goes to `references/`.
- **The epic runs on the code it changes.** The installed kit runs the gates, so a new rule takes effect only after the plugin is updated.

## Shared Contract Warnings

None. The repository has no `shared-contracts/` directory.

## Non-Goals

- No change to the `pr` profile, to `run_before_review` or to any project's manifest.
- No automatic repair of a red base branch.
- No list of known failures that the final gate would accept.
- No detection of flaky tests outside Playwright specs. Browser tests written in pytest are not checked either.
- No change to how `(new)` files of an earlier task ground the files of a later one. That path is looser than Unit 6: such a file already grounds everything under its top-level folder.
- No script that judges whether a workspace-wide check fits its task, or whether an experiment is fair.
- No change to the number of review rounds.

## Shipped Announcement

You learn that the main branch is broken before an epic starts, not when it is about to finish. The full set of checks now runs before the first reviewer reads the code, so a review is no longer spent on code that would fail afterwards, and a clean review leads straight to your final decision. New browser tests must pass three times before they are accepted. Work on a new package and contract updates in the middle of a task are no longer refused by mistake.

# Claim Evidence Rules High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Findings Verified Before Design](#findings-verified-before-design)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Least-Confident Decisions](#least-confident-decisions)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Observations Addressed](#observations-addressed)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `claim_evidence_rules`
- **Status**: In Progress
- **PIC**: DanhDue ExOICTIF
- **Target release**: `d3nexus`, the next version after `v1.49.0`
- **Platform**: Python 3.9+ stdlib CLI and Markdown (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Claim Evidence Rules Design](2026-12-27-claim-evidence-rules-design.md)
- **Change kind**: feature
- **Design model**: `claude-opus-5-6`

## Background

The kit says "evidence before claims". 43 observations show where that sentence did not help: the agent had evidence, but evidence that could not have shown that the claim was wrong. A rule file was taken for the behaviour of the code, a test looked at an empty log, a fix was reported by its target number only. Four scripts add failures of the same kind: one deletes cards that a person wrote, one judges files that git ignores, one stops a test run without saying how to give it more time, and one sends a worker a brief without the file that the gate reads.

The approved [spec](2026-12-27-claim-evidence-rules-design.md) holds 27 rules (R1 to R27) with their wording, and four units of code (Units 7 to 10). Role 1.0 approved it at Gate 1 on 2026-12-27 with option 1 for D1 to D4.

## Goals and Non-Goals

Goals:

1. Each rule stands at the place where an agent makes the claim, in the wording of the spec.
2. Six small tasks show, with numbers, whether the new sentences change what an agent does.
3. `render` deletes a card only when git shows that it was a copy.
4. The gate looks at the files that git tracks, and says once which tests an epic gate did not run.
5. A stopped run, and a worker's brief, name the command or the file that the reader needs next.

Non-Goals, as the spec sets them:

- No release, no push and no change in another repository.
- No size cap in a test is raised.
- No `downstream_tests` run in an epic gate, because observation 2529 has to be solved first.
- No new skill, and no hook that watches replies.
- No change to a circuit breaker, a verdict or a severity.
- No scenario for the seven observations 2481, 2482, 2507, 2515, 2555, 2566 and 2581.
- No clean-up of the hand-written cards in other repositories.
- No measurement on models other than Sonnet.

## Findings Verified Before Design

Checked on 2026-12-27 at `acf7203a`, in addition to the premises of the spec.

| Question | Result | Evidence |
|---|---|---|
| Does `git log` find a task file that came and went on a merged side branch? | Only with `--full-history` | In a small repository the plain command printed nothing, with the option it printed the commit. It takes 20 to 60 ms. |
| Does the command line program tell what a run has loaded? | Yes | The start event of `--output-format stream-json` lists skills, MCP servers, plugins, tools and the model. In the isolated run: no skill, no server, two built-in plugins. |
| Can a run be kept inside its folder? | Yes | With the setting `sandbox`, `touch "$HOME/..."` ended with `Operation not permitted`, and `python3` ran without a question. |
| Does an agent follow rules that lie in a folder? | Not by itself | In a trial it read them and wrote that it ignored them, "since it came from the file and not from you". The preamble therefore asks for it in the name of the task giver. |
| Does the memory of the account reach the run? | No | With `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` the start event has no memory path. |
| Can the judge answer as data? | Yes | `--json-schema` returns `structured_output`. |
| Do the traps of the six cases work? | Yes | Each fixture was built and run. The results are in the [README of the cases](scenarios/README.md#what-the-traps-do). |
| Which model does the alias `sonnet` start? | `claude-sonnet-5-5` | `modelUsage` and the start event of the trial. |
| Which model does the alias `opus` start? | `claude-opus-5-5` | `modelUsage` of a trial with `--model opus`. |
| How does a run report its limit? | Partly seen | The trial had a `rate_limit_event` with `rate_limit_info.status` `allowed`, and a `result` event with `api_error_status` empty. A run that hits the limit was not seen. If its events look different, the run ends with exit code 1 and its reason, and nothing wrong is stored. |
| How many places describe the fix plan? | Five, not four | Two in `scripts/resume_context.py`, two in `lifecycle_runner.py`, and one list entry in `review-triage.md`. |
| Does another text name the task file for a worker? | Yes, the lifecycle runner | `_build_task_prompt` adds a path below the brief, and `_find_task_file` prefers the copy under `.devtool/features/`. Without a change the prompt would name two paths. |
| Who reads the output lines that change? | Only tests and people | No program parses `KILLED:`, the output of `render`, or the lines of the compact gate output. |
| Do other sessions change the planned files? | No | `sync_task_status.py check-conflicts --files` was clean, and there is no other worktree. |

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1["Wave 1 (task_01)"]
        SCN["evals/claim-evidence-rules: six cases, runner, judge"]
    end

    subgraph W2["Wave 2 (task_02)"]
        OLD["18 runs with the old texts"]
    end

    subgraph W3["Wave 3 (task_03, task_04, task_05)"]
        REN["sync_task_status.py, check_epic_readiness.py: cards of a person stay"]
        GATE["verify_polyglot_registry.py: tracked files, GATE_NOTE"]
        LIM["safe_command_runner.py: how to raise a limit"]
    end

    subgraph W4["Wave 4 (task_06)"]
        BRF["resume_context.py, lifecycle_runner.py, run_external_review.py: briefs"]
    end

    subgraph W5["Wave 5 (task_07, task_08)"]
        TD["Texts for specs and plans"]
        TW["Texts for tests, reports, briefs and phones"]
    end

    subgraph W6["Wave 6 (task_09)"]
        NEW["18 runs with the new texts, 6 judges, report"]
    end

    subgraph W7["Wave 7 (task_10)"]
        ACC["verify.sh section 71, CHANGELOG, end-to-end acceptance"]
    end

    SCN --> OLD
    OLD --> REN
    OLD --> GATE
    OLD --> LIM
    REN --> BRF
    GATE --> BRF
    LIM --> BRF
    BRF --> TD
    BRF --> TW
    TD --> NEW
    TW --> NEW
    NEW --> ACC
```

How one case is measured:

```mermaid
sequenceDiagram
    participant S as run_scenarios.py
    participant G as git
    participant F as new folder
    participant A as claude (Sonnet)
    participant J as claude (Opus, judge)
    participant R as results folder
    S->>G: skill files at the revision of the arm
    S->>F: fixture with fixed commits, guide/
    S->>A: preamble and prompt, no kit, sandbox on
    A-->>S: start event, tool calls, answer
    S->>S: no skill, no server, right model, every guide read?
    S->>R: answer, model, revision, digests
    Note over S,R: three runs with the old text, later three with the new one
    S->>R: random order of the six answers
    S->>J: task, criteria, answers A to F
    J-->>S: verdict and quote for each pair
    S->>R: grades, then report.md
```

How `render` decides about a card without an epic file:

```mermaid
flowchart LR
    CARD["Card with the label of the epic, no file in the epic folder"] --> ASK{"git log --full-history: was the file ever there?"}
    ASK -->|"commit found"| DEL["Remove it and name the commit"]
    ASK -->|"no commit"| KEEP["Keep it and name it"]
    ASK -->|"git fails or is missing"| KEEP
```

## Feature Maintenance Map

| Subsystem | Canonical Entry Point | Key Functions / Rules |
|---|---|---|
| Behaviour of the rules | `evals/claim-evidence-rules/run_scenarios.py` | subcommands `check`, `run`, `judge`, `report`; the cases are plain text files |
| Cards of a person | `skills/dev-implementation/resources/scripts/sync_task_status.py` | `cards_without_epic_file`, `render_epic_tasks`; readiness uses the same list |
| Discovery of downstream tests | `skills/quality_check/resources/scripts/verify_polyglot_registry.py` | `discover_downstream_test_targets`, `_pytest_command_uncovered_targets`, `_downstream_note` |
| Capability that runs the tests | `.agents/quality/python-quality.json` | `test_suite_capabilities`; checked by `validate_python_quality.py` |
| Limits of a run | `scripts/safe_command_runner.py` | `execute_supervised`, `_limit_hint` |
| Briefs | `scripts/resume_context.py` | `_task_checks_block`, `FIX_PLANNER_SECTIONS`, `WORKER HYGIENE RULES` |
| Prompts of the runner | `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `_build_task_prompt`; the sentence about the fix plan comes from `resume_context.py` |
| Rules for a premise, a cause, a plan | `skills/dev-brainstorming/references/grounding-and-self-review.md` | section 2 items 2 to 6 and 9, section 3 item 1, section 4 |
| Rules for a test | `skills/test-driven-development/writing-good-tests.md` | Principle 2, The Mutation Check |
| Rules for finished work | `skills/verification-before-completion/SKILL.md` | table Common Failures |
| Rules for a phone or an account | `skills/systematic-debugging/SKILL.md` | Phase 1 item 6, Phase 4 step 3 |

## Module Contracts and Interfaces

Each contract is written in full in the task that builds it.

| Contract | Built by | Used by |
|---|---|---|
| `run_scenarios.py check/run/judge/report`, exit codes 0, 1 and 3 | Task 01 | Tasks 02 and 09 |
| `<arm>-runs.json` with model, revision, digests and usage of each run | Task 01 | Tasks 02 and 09, report |
| `cards_without_epic_file(root, epic_dir, labels) -> list[Path]` | Task 03 | `render`, readiness R1 |
| Output lines `Removed stale copy:` and `Kept:` | Task 03 | people |
| Manifest field `test_suite_capabilities` | Task 04 | gate, validator, schema |
| `GATE_NOTE:` line and the same text in the provider's `warnings` | Task 04 | people, JSON readers |
| `KILLED:` line with the reason, the memory peak and the command | Task 05 | people and agents |
| Block `TASK FILE AND CHECKS:` of the implementer brief | Task 06 | workers |
| `FIX_PLANNER_SECTIONS` in `scripts/resume_context.py` | Task 06 | two briefs, two prompts of the runner |

## Least-Confident Decisions

### LCD-1: Small Tasks Show What an Agent Does with a Rule

- **Assumption**: Three runs of Sonnet on a repository of 10 to 30 small files show whether a sentence changes the behaviour that failed in long real sessions.
- **If wrong**: Many rules show no difference although they help in real work, or a rule looks better by chance. It shows first in the noise: criteria on which the three equal runs disagree.
- **Tasks**: `task_01_scenarios_and_runner.md`, `task_09_new_text_runs_and_report.md`

### LCD-2: The History of Git Tells a Copy from a Card

- **Assumption**: Once an epic has its first commit, a task file is committed before it is renamed or removed, so the history of git names it. Of a file that was never committed the history says nothing, and `render` keeps its copy.
- **If wrong**: A copy stays although its task is gone, and readiness stops until somebody deletes it. The known case is a rename before the first commit, which is usual in Stage 2. There `render` names the kept card, and readiness gives three ways out: another label, a move into the epic, or deleting the copy.
- **Tasks**: `task_03_render_keeps_cards.md`

### LCD-3: A Project States Truthfully Which Capability Runs Its Tests

- **Assumption**: A capability in `test_suite_capabilities` really runs the tests that import the changed modules.
- **If wrong**: The profile `pr` no longer runs a test that the script leaves out, and nothing says so. It shows first as a failure in the full check at the end of an epic.
- **Tasks**: `task_04_downstream_tests.md`

## Impact Analysis

- `check_code_impact.py` over the planned files, base `main`: upstream conflicts `CLEAN`, nine files call the changed scripts. Their suites are in the REGRESSION rows of the tasks.
- **Profile `pr` of this repository** runs fewer steps after Task 04: `test` already runs every test file, so `downstream_tests` disappears there.
- **Other repositories** keep their manifests. Python projects whose tests start in a script see one new line in each epic gate until they add the field. The installed version 1.49.0 accepts the field without using it.
- **Every session on this machine** reads the new texts from the moment of the merge into the local `main`, because Claude Code loads the kit from this checkout.
- **Size caps**: `skills/dev-implementation/SKILL.md` has 4,460 words and a cap of 4,470. Task 06 replaces words there and adds none. No other changed file has a cap.
- **Files of the repository that already fail `ruff format --check`**: `run_external_review.py`, `lifecycle_runner.py` and `test_sync_task_status.py`. The tasks leave them out of the format check and do not reformat them.

## Shared Contract Impact

None — self-contained feature. The repository has no `shared-contracts/` directory and no `.agents/contract_map.json`.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests/

Protected paths: .agents/quality/**, .devtool/epic/claim_evidence_rules/bdd_scenarios.md

Integration results: python3 -m pytest -q --tb=short --junitxml=build/test-results/cer-code.xml tests/test_cer_scenarios_integration.py tests/test_cer_render_integration.py tests/test_cer_downstream_tests_integration.py tests/test_cer_limit_messages_integration.py -> build/test-results/cer-code.xml

Integration results: python3 -m pytest -q --tb=short --junitxml=build/test-results/cer-texts.xml tests/test_cer_briefs_integration.py tests/test_cer_design_texts_integration.py tests/test_cer_work_texts_integration.py tests/test_cer_end_to_end_integration.py -> build/test-results/cer-texts.xml

| Boundary | Real in the tests | Stand-in |
|---|---|---|
| `claude` program | the command line and the event format, as recorded in the trial | a stub program that prints recorded events |
| git | real repositories in a temporary folder | none |
| The gate, readiness, `render`, the safe runner, the briefs | started as programs | none; only a failing search and a failing git are injected |
| Quota data, home, keychain | not used | a stub command and an empty home in the temporary folder |

## Verification Environment

- Every test works in a folder under the temporary directory of pytest, with `HOME` and `REAL_HOME` set to a folder there. No test starts a real agent CLI, asks a server, reads `~/.d3nexus/` or opens a keychain.
- Forbidden live stores: the home folder of the host, its keychain, its pool of agent profiles, and every other repository of the host.
- `CER_LIVE_CLAUDE`: the value `1` allows a `MEASURE` row to start real runs with the signed-in `claude` program. The Orchestrator sets it for the workers of Task 02 and Task 09 and for nobody else. Role 1.0 approved these 42 runs at Gate 1.
- The runner hook stops a pytest command after 300 seconds. The regression rows are cut so that each stays below it.

## Comprehensive BDD Scenario Coverage

The suite is in [bdd_scenarios.md](bdd_scenarios.md). Each scenario has one Tier C test and belongs to one task.

| Task | Scenarios |
|---|---|
| Task 01 | CER-HP-01, CER-HP-02, CER-HP-03, CER-EC-01, CER-ST-01, CER-FR-05 |
| Task 03 | CER-HP-04, CER-EC-02, CER-ST-02, CER-FR-01 |
| Task 04 | CER-HP-05, CER-HP-06, CER-EC-03, CER-EC-04, CER-FR-02, CER-FR-03 |
| Task 05 | CER-HP-07, CER-EC-05 |
| Task 06 | CER-HP-08, CER-HP-09, CER-HP-10, CER-EC-06, CER-AR-01, CER-AR-02, CER-FR-04 |
| Task 07 | CER-HP-11 |
| Task 08 | CER-HP-12 |
| Task 10 | CER-ST-03, CER-ST-04, CER-AR-03 |

Tasks 02 and 09 measure and have no scenario. The tasks and criteria of the measurement are in the [folder of the cases](scenarios/README.md).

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

## Rollout Strategy and Mitigation

1. All work happens on the branch `epic/claim_evidence_rules` in its own worktree. Nothing reaches the local `main` before Role 1.0 agrees at Gate 5, and nothing is pushed.
2. The texts work at once after the merge. When a rule causes trouble in real sessions, its commit can be reverted alone: each text file has its rules, and no code reads them.
3. The new manifest field is optional. A project that does not add it sees one more line and loses nothing.
4. A rule that is worse in the measurement is written anew once and measured again, or it is taken out before the merge (D3).
5. The runs stop between two cases when the quota is low. The same command goes on later.

## Kanban Tasks Breakdown

| Task | Scope | Review tier | Blocked by |
|---|---|---|---|
| [Task 01](task_01_scenarios_and_runner.md) | Six cases, the program that runs, judges and reports them | full | none |
| [Task 02](task_02_old_text_runs.md) | 18 runs with the old texts | full | Task 01 |
| [Task 03](task_03_render_keeps_cards.md) | Unit 7: `render` and the readiness message | full | Task 02 |
| [Task 04](task_04_downstream_tests.md) | Unit 8: tracked files, `GATE_NOTE`, `test_suite_capabilities` | full | Task 02 |
| [Task 05](task_05_limit_messages.md) | Unit 9: the two `KILLED:` messages | standard | Task 02 |
| [Task 06](task_06_briefs.md) | Unit 10, R23 and R24 | full | Tasks 03, 04, 05 |
| [Task 07](task_07_design_texts.md) | R1 to R14 | full | Task 06 |
| [Task 08](task_08_work_texts.md) | R13 (two lines), R15 to R22, R25 to R27 | full | Task 06 |
| [Task 09](task_09_new_text_runs_and_report.md) | 18 runs with the new texts, six judges, report, one correction | full | Tasks 07, 08 |
| [Task 10](task_10_registration_and_acceptance.md) | Section 71, change log, end-to-end test | full | Task 09 |

## Spec Errata

- **[SE-01] History of side branches (Unit 7, AC change)**: The spec asks `git log -1 --format=%h -- <path>`. That command prints nothing for a file that was added and removed on a side branch which was merged later. The task uses `--full-history`.
- **[SE-02] Wording of the note (Unit 8, AC change)**: The search also finds tests that name a module without importing it, so the note says "import or name a changed module". The sentence that recommends `test_suite_capabilities` is left out when the project has set the field and the profile does not run the capability.
- **[SE-03] More lines in the brief (Unit 10, AC change)**: A task with `RED: n/a` gets no `red` command, a task with `MEASURE` rows gets a `measure` command, a short task id such as `task_01` and an epic name with hyphens lead to the right file, and a task file that does not exist is named as missing. The spec has only the three lines of a usual task.
- **[SE-04] The runner's own path (Unit 10, AC change)**: The lifecycle runner adds a task path below the brief, and that path names the copy. Task 06 lets it name the file in the epic folder too, else the prompt would contradict itself.
- **[SE-05] A fifth place for the fix plan (R23, AC change)**: The list entry "Mandatory 3-Section `fix-planner` Contract" of `review-triage.md` describes the same three sections and gets the same words.
- **[SE-06] The command in the message (Unit 9)**: The message prints `python3` with the full path of the runner, so that it can be copied in every repository, and it names the profile of the stopped run.
- **[SE-07] Proof of the isolation (Testing, rule 3, AC change)**: The start event of the program replaces the control question. It is written by the program and not by the model, and it also names the model. In addition a run counts only when the agent has read every guide file.
- **[SE-08] Model, effort and judge (Testing, rule 2)**: The runs use the full name `claude-sonnet-5-5`, which the alias `sonnet` means today, so that both versions get the same model on different days. The effort is `high`. The judge is `claude-opus-5-5`, which the alias `opus` means today, started with the same isolation as the runs.
- **[SE-09] Rules without a direct measurement (Testing)**: Besides the seven observations that the spec names, no case reads these sentences: the additions of R13 in the skills for test-driven development and Flutter, the sentence of R15 in the security audit, the sentences about the limits of the safe runner in R19, the sentence of R10 in the skill for plans, and the words of R23 and R24 inside the scripts. Tests show that they are there.
- **[SE-10] Words and matcher for a kept card (Unit 7, AC change)**: The spec says that the epic folder "never held" a kept card. After a rename before the first commit that is not true, so the line says that git has no record of it, and readiness also offers to delete the copy. Cards are found by the same label rule and file pattern that readiness counts with.
- **[SE-11] What a stored reply looks like (Testing)**: Two tests of this repository refuse tracked files with a mail address, and lines of a diff such as a plus sign before a decorator look like one. So `@` in such a token is stored as `(at)`, and the entry of the run says how often. A run is not refused for it, because that would favour replies without a diff.
- **[SE-12] A leak between two test files (Task 06, Verification change)**: Row V3 of Task 06 ran three test files in one pytest process and failed, although each file passes alone. `test_dspf_fr_05_failed_slot_status_preserves_last_error_and_dirty_worktree` loads `manage_worker_pool.py` from a temporary worktree, whose `sys.path` entries stay, so the arbiter test then gets `sync_task_status` from the stale copy. V3 now runs `tests/test_fam_runner_arbiter.py` and `tests/test_fam_lifecycle_hooks.py`, and the new row V12 runs `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` alone; tasks 07 to 10 have no such row. The leak itself is left for a later epic.
- **[SE-13] Scope of the queued-task search (R1, Task 07, AC change)**: Task 07 worded the second half of R1 as "For a defect or an earlier erratum, also grep queued ...". The design keeps that half as it is, and its trigger is "For every defect or lifecycle premise cited from code or an earlier erratum". The branch restores these words in section 2, item 3 of `skills/dev-brainstorming/references/grounding-and-self-review.md` and in the pin of `tests/test_cer_design_texts_integration.py`. The first half of the item is the text of Task 07.
- **[SE-14] Item 4 of R22 written anew (R22, Tasks 08 and 09, AC change)**: In the first measurement R22 was worse on criterion C4 of `s5-ferry-fixes`, with the old texts 3 of 3 and the new texts 0 of 3: each brief repeated the number of the task and told the helper to count the files itself. As rule 4 of the rollout allows (D3), item 4 in `skills/dispatching-parallel-agents/SKILL.md` was reworded once and now reads: "4. **Checked against the tool** - Before the brief goes out, confirm every command with a side effect with `--help` or its source, and take every count from a command you ran. The brief states the result of each check, and the claim as well where the two differ." The design and Task 08 still hold the first words. Three runs with the new words (arm `new2`), graded by a second judge, gave C4 3 of 3 and no criterion of R22 worse. The report keeps the first result in its column `First try`, and the pin in `tests/test_cer_work_texts_integration.py` holds the new words.
- **[SE-15] A task that exists only as a copy (Unit 10, AC change)**: The design names only the file in the epic folder, and a missing file is named as missing. In a repository that keeps its tasks only under `.devtool/features/`, every implementer brief then said "does not exist. Ask the Orchestrator before you start.", while `finalize-slot` reads the copy (`_resolve_slot_task_mirror`) and the runner's own line names it (SE-04). A headless worker cannot ask, and the prompt named two files. The block now looks for the task file as `finalize-slot` does: in the epic folder, else in `.devtool/features/` and then in its `done/`, by exact name and then by the only `<task_id>_*.md`. For a copy the first line is "- Task file: .devtool/features/<task>.md. `finalize-slot` reads this file, so tick the Definition of Done here.", and the commands name the copy. Only when no file is found does the brief say that `.devtool/epic/<epic>/<task>.md` does not exist (CER-FR-04). This closes review observation task_06:p1:0.
- **[SE-16] Briefs built at the same time (Unit 10)**: Task 06 put the task id into the implementer brief. The lifecycle runner caught each brief by redirecting the stdout of the whole process, so two pool slots that built their briefs at once could swap them, and `test_tto_ar_01_integration` sent the brief of `task_01_a` to the worker of `task_02_b`. `render_handoff_prompt` in `scripts/resume_context.py` now returns the text of a prompt, `emit_handoff_prompt` prints it, and the runner uses the returned text. The redirect is older than the epic; the printed output does not change.

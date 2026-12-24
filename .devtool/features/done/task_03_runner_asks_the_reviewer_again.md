---
id: "task_03_runner_asks_the_reviewer_again"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_truthfulness"
dueDate: null
created: "2026-12-24T09:00:00Z"
modified: "2026-12-24T13:24:32Z"
completedAt: "2026-12-24T13:24:32Z"
labels: ["feature"]
order: "a03"
review_tier: "standard"
---

# Task 03: The Runner Asks the Reviewer Again

Epic: [dispatch_truthfulness](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)

## Requirement Analysis

In the lifecycle runner each review pass starts with an implementer run, so a reviewer that answers nothing sends the implementer back to work and uses a pass (Unit 2 of the spec):

1. **Ask again**: when the reply of a `task-reviewer` holds no JSON object, the runner dispatches the reviewer once more with the same prompt. No implementer runs and no pass is used.
2. **Stop after the second**: a second reply without JSON stops the task with the reason, and the slot keeps its work.
3. **No other change**: a reply that holds JSON is handled as today, also when its verdict or commit is wrong (`[SE-06]`).

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_trc_runner_and_acceptance.py` (amend) — `test_trc_fr_03_unparseable_reviewer_output_fails_closed` pins the second implementer run that this task removes
- `tests/test_dtf_reviewer_asked_again_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_truthfulness/dispatch_truthfulness.md`
- `.devtool/epic/dispatch_truthfulness/bdd_scenarios.md`
- `.devtool/epic/dispatch_truthfulness/2026-12-24-dispatch-truthfulness-design.md`
- `scripts/_dispatch_answer.py` (new)
- `tests/test_fpg_runner_personas.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- "No usable review" means: no JSON object in the reply. This covers an empty answer, a refusal, a timeout, malformed JSON and prose. It is the same test the runner uses today to call a reply `UNPARSEABLE`.
- The second reply gets a log file of its own, because the dispatcher opens the log of a first attempt for writing and would erase the first reply.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `2bdb4ccb`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: `_evaluate_task_reviewer_output` (`L3238-L3327`), `_execute_single_task` (`L3398-L3674`, reviewer dispatch `L3542-L3564`).
- **Downstream Callers**: `_run_task_in_slot` and the single-worktree path call `_execute_single_task`. Suites: `tests/test_trc_runner_and_acceptance.py`, `tests/test_fpg_runner_personas.py`, `tests/test_lifecycle_runner.py`, `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_fam_end_to_end_acceptance.py`, `tests/test_mrtr_e2e_acceptance.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: DTF-HP-03, DTF-EC-03, DTF-ST-03, DTF-AR-03, DTF-FR-03

```gherkin
Scenario: [DTF-HP-03] [Tier C - Integration] a refused reviewer is asked again and no implementer runs for it
Given a task that needs review, and a dispatcher that stores each prompt and answers the implementer with a "DONE" summary, the first reviewer call with exit 1 and the refusal line, and the second with an "APPROVED" verdict for the right commit
When "LifecycleRunner._execute_single_task" runs the task
Then it returns True, one implementer prompt and two reviewer prompts were sent, the two reviewer prompts are equal, and stdout contains "task-reviewer gave no usable review (permission_denied_plan_mode); asking it again"

Scenario: [DTF-EC-03] [Tier C - Integration] a review that holds JSON keeps today's handling
Given a dispatcher whose reviewer answers pass 1 with JSON for another commit and pass 2 with an "APPROVED" verdict for the right commit
When "LifecycleRunner._execute_single_task" runs the task
Then it returns True, two implementer prompts and two reviewer prompts were sent, and the second implementer prompt contains "Reviewer feedback to address:"

Scenario: [DTF-ST-03] [Tier C - Integration] asking again uses no review pass
Given a dispatcher whose reviewer answers "CHANGES_REQUESTED" with one blocker, then "Looks good to me." without JSON, then "APPROVED"
When "LifecycleRunner._execute_single_task" runs the task with the default limit of two review passes
Then it returns True, two implementer prompts and three reviewer prompts were sent, the second and third reviewer prompts are equal and both contain "Pass 2", and stdout contains "gave no usable review (no JSON verdict); asking it again" once

Scenario: [DTF-AR-03] [Tier C - Integration] both replies of a reviewer stay readable
Given a dispatcher that writes its answer to the log path it is given, and whose reviewer answers "first reply" without JSON and then "APPROVED"
When "LifecycleRunner._execute_single_task" runs the task "task_01_a"
Then ".devtool/logs/tasks/task_01_a.review.log" contains "first reply" and ".devtool/logs/tasks/task_01_a.review.retry.log" contains "APPROVED"

Scenario: [DTF-FR-03] [Tier C - Integration] a second unusable reply stops the task and a halted dispatch is not repeated
Given a dispatcher whose reviewer answers exit 1 and the refusal line every time, and in a second case one whose reviewer dispatch halts the run because no profile is left
When "LifecycleRunner._execute_single_task" runs the task in each case
Then both return False; the first sent one implementer prompt and two reviewer prompts and leaves a "last_error" that contains "permission_denied_plan_mode"; the second sent one implementer prompt and one reviewer prompt and leaves the halt reason "QUOTA_LOW"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_reviewer_asked_again_integration.py::test_dtf_hp_03_refused_reviewer_is_asked_again_without_an_implementer_run` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_reviewer_asked_again_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_trc_runner_and_acceptance.py tests/test_fpg_runner_personas.py tests/test_lifecycle_runner.py tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py tests/test_phase3_watchdog_se12_and_c7.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py tests/test_mrtr_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `ruff check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_trc_runner_and_acceptance.py tests/test_dtf_reviewer_asked_again_integration.py && ruff format --check tests/test_trc_runner_and_acceptance.py tests/test_dtf_reviewer_asked_again_integration.py && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_trc_runner_and_acceptance.py tests/test_dtf_reviewer_asked_again_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtf-task-03.xml tests/test_dtf_reviewer_asked_again_integration.py` | exit 0; results build/test-results/dtf-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`lifecycle_runner.py:3319-3327`)**: the returned mapping gains `"usable": rev_summary is not None`. No other key changes.
- **Source (`lifecycle_runner.py:3542-3564`)**: the reviewer dispatch and the call of `_evaluate_task_reviewer_output` move into a loop of at most two rounds:
  - Round 1 uses the log path `<task>.review.log` and round 2 `<task>.review.retry.log`, in the same folder. Every other argument is equal in both rounds, `rev_prompt` included.
  - `if not rev_disp_ok: return False` stays the first check of each round, so a halted dispatch is never repeated.
  - When `eval_res["usable"]` is true the loop ends and the code goes on as today.
  - After an unusable first reply the runner prints `[lifecycle-runner] <task>: task-reviewer gave no usable review (<why>); asking it again`. `<why>` is `permission_denied_plan_mode` when that key is true, else `no JSON verdict`. This is the first reader of the key.
  - After an unusable second reply the runner sets `self.state.last_error = f"Task {task_slug} failed Architect task-reviewer verification: {eval_res['retry_note']}"`, unless `self._halted_by_stop` is set, and returns `False`. The retry note already names `permission_denied_plan_mode` or `verdict=UNPARSEABLE`.
- `review_pass`, `retry_note`, `pass1_tree_sha` and `pass1_blockers` are not touched by the second round.
- **Amended test (`test_trc_fr_03_unparseable_reviewer_output_fails_closed`)**: the count of implementer prompts changes from 2 to 1, the check of the second implementer prompt is removed, the count of reviewer prompts stays 2, and `last_error` must still contain `verdict=UNPARSEABLE`. The task still fails closed.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_dtf_hp_0N_...`) and in its docstring (`[DTF-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). The dispatcher of the suite is a `ModelDispatcher` with a `pool_dispatcher` function that stores each prompt and writes its answer to the given log, so the real `_dispatch_persona` runs.

## Definition of Done

- [x] A reply without JSON leads to one more reviewer dispatch with an equal prompt and no implementer dispatch (V2) — V2 exit 0, 5 passed; DTF-HP-03: 1 implementer prompt, 2 equal reviewer prompts
- [x] The second dispatch uses no review pass (V2) — V2 exit 0, 5 passed; DTF-ST-03: 2 implementer prompts, 3 reviewer prompts, second and third equal with "Pass 2"
- [x] A second reply without JSON stops the task, and `last_error` names the reason (V2) — V2 exit 0, 5 passed; DTF-FR-03: returns False, `last_error` holds permission_denied_plan_mode; TRC-FR-03 keeps verdict=UNPARSEABLE
- [x] A reply with JSON is handled as before, and a halted dispatch is not repeated (V2, V3) — V2 exit 0, V3 exit 0; DTF-EC-03 two implementer and two reviewer prompts; DTF-FR-03 halt: 1 reviewer prompt, QUOTA_LOW
- [x] Both replies are kept in separate log files (V2) — V2 exit 0, 5 passed; DTF-AR-03: review.log holds "first reply", review.retry.log holds APPROVED
- [x] The suites of the callers pass (V3, V4, V5) — V3 exit 0, V4 exit 0, V5 exit 0
- [x] The static checks pass on the files of this task (V6) — V6 exit 0: ruff check, ruff format --check, mypy (3 source files)
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/dtf-task-03.xml` (V7) — V7 exit 0, 5 passed, report written

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/dispatch_truthfulness/task_01_answers_and_empty_replies.md)

## References & Rollback

- Reference HLD: [dispatch_truthfulness.md](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/dispatch_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

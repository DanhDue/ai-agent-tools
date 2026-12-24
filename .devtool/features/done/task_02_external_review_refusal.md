---
id: "task_02_external_review_refusal"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_truthfulness"
dueDate: null
created: "2026-12-24T09:00:00Z"
modified: "2026-12-24T13:34:54Z"
completedAt: "2026-12-24T13:34:54Z"
labels: ["feature"]
order: "a02"
review_tier: "standard"
---

# Task 02: Refused External Reviews

Epic: [dispatch_truthfulness](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)

## Requirement Analysis

An agy reviewer that is refused a tool answers nothing, and the external review reports a bad review (Unit 2 of the spec, observation `#2494`):

1. **Prevention**: every prompt that `run_external_review.py` sends to agy starts with the shared read-only rule, added at the one place where an attempt is launched.
2. **A kind of its own**: the attempt is classified `permission_denied_plan_mode`.
3. **The next candidate**: under `--auto-quota` the run goes on as it does after a timeout. A single requested reviewer stops the run with the reason.
4. **Critic runs** use the same classification.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_dtf_external_review_refusal_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_truthfulness/dispatch_truthfulness.md`
- `.devtool/epic/dispatch_truthfulness/bdd_scenarios.md`
- `.devtool/epic/dispatch_truthfulness/2026-12-24-dispatch-truthfulness-design.md`
- `scripts/_dispatch_answer.py` (new)
- `tests/test_mrtr_cross_family_routing_integration.py`
- `tests/test_rpe_review_exhaustion.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The rule is added in `_execute_candidate`, so it covers code, principal and critic reviews, direct runs and leased profiles, and it cannot be left out by a new prompt builder.
- The check runs after the checks for a verdict and for an unusable profile. A reply with a verdict is a review, and a quota message is the better explanation of an empty reply.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `2bdb4ccb`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/run_external_review.py`: `_load_process_safety_module` (`L1281-L1300`, the loader to copy), `classify_review_attempt` (`L4359-L4467`, before `fallback_reason`), `_execute_candidate` (`L4718-L4851`), the three timeout branches (`L6235-L6256`, `L6488-L6511`, `L6625-L6646`), `_critic_hooks` (`L8356-L8386`).
- **Downstream Callers**: `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` runs the script as a command. Suites: `tests/test_rpe_review_exhaustion.py`, `tests/test_mrtr_cross_family_routing_integration.py`, `tests/test_mrtr_prompts_and_symmetry_integration.py`, `tests/test_erif_runner_isolation_and_preflight_integration.py`, `tests/test_erif_scope_and_revision_integration.py`, `tests/test_erif_e2e_acceptance_integration.py`, `tests/test_dtrp_runner_critic_and_reports_integration.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: DTF-HP-02, DTF-EC-02, DTF-ST-02, DTF-AR-02, DTF-FR-02

```gherkin
Scenario: [DTF-HP-02] [Tier C - Integration] every agy review prompt starts with the tool prohibition and no other prompt changes
Given an epic repository and a launcher override that stores the prompt of each attempt and answers with a complete "PASS" review
When "run_external_review.py run --kind principal" runs once with "--cli agy" and once with "--cli codex"
Then the stored "agy" prompt starts with the value of "_dispatch_answer.AGY_READ_ONLY_RULE", which contains "NEVER invoke shell/command tools", "read_file" and "grep", and the stored "codex" prompt does not contain "NEVER invoke shell/command tools"

Scenario: [DTF-EC-02] [Tier C - Integration] a refusal counts only when the reply holds no verdict
Given the refusal line and a complete review text whose last line is "Verdict: PASS"
When "classify_review_attempt" runs on five attempts: exit 0 with empty stdout and the refusal line on stderr; exit 1 with the refusal line on stdout; exit 0 with the complete review and the refusal line on stderr; exit 0 with empty stdout and the refusal line plus "RESOURCE_EXHAUSTED" on stderr; exit 0 with empty stdout and stderr
Then the kinds are "permission_denied_plan_mode", "permission_denied_plan_mode", "verdict", "profile_unusable" and "bad_review" in this order, and the reason of the first two is "agy refused a tool in plan mode"

Scenario: [DTF-ST-02] [Tier C - Integration] under --auto-quota a refused reviewer is followed by the next candidate
Given the provider priority "agy,codex", quota for both, an "agy" stub that prints the refusal line on stderr and exits 0, and a "codex" stub that answers with a complete "PASS" review
When "run_external_review.py run --kind principal --auto-quota" runs
Then the command exits 0, the one "*.candidates.log" file under "build/reviews" contains one entry that starts with "agy/" and ends with "FAILED at runtime (permission_denied_plan_mode: agy refused a tool in plan mode)", "principal_review.md" holds exactly one round and its "- **CLI**:" line names "codex", and the raw log of the first attempt contains "permission_denied_plan_mode"

Scenario: [DTF-AR-02] [Tier C - Integration] the critic review reports the refusal and keeps a reply that parses
Given a critic candidate and two replies with exit 0: empty stdout with the refusal line on stderr, and a reply that "critic_review.parse_reply" accepts with the refusal line on stderr
When the "classify" hook of "_critic_hooks" runs on both
Then the first is classified "permission_denied_plan_mode" and the second "verdict"

Scenario: [DTF-FR-02] [Tier C - Integration] refused candidates never write a round
Given an "agy" stub that prints the refusal line on stderr and exits 0
When "run_external_review.py run --kind principal" runs once with "--auto-quota" and the provider priority "agy", and once with "--cli agy" and no "--auto-quota"
Then the first command exits 3, the second exits 2 and prints "produced no valid verdict (agy refused a tool in plan mode)" on stderr, and "principal_review.md" does not exist after either
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_external_review_refusal_integration.py::test_dtf_ec_02_refusal_counts_only_without_a_verdict` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtf_external_review_refusal_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpe_review_exhaustion.py tests/test_mrtr_cross_family_routing_integration.py tests/test_mrtr_prompts_and_symmetry_integration.py tests/test_erif_runner_isolation_and_preflight_integration.py tests/test_erif_scope_and_revision_integration.py tests/test_erif_e2e_acceptance_integration.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_phase1a_review_and_streaming.py tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py tests/test_dtf_external_review_refusal_integration.py && ruff format --check tests/test_dtf_external_review_refusal_integration.py && mypy skills/dev-implementation/resources/scripts/run_external_review.py tests/test_dtf_external_review_refusal_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtf-task-02.xml tests/test_dtf_external_review_refusal_integration.py` | exit 0; results build/test-results/dtf-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`run_external_review.py:1281-1300`)**: a loader `_load_dispatch_answer_module()` that finds `scripts/_dispatch_answer.py` the way `_load_process_safety_module` finds its file. When the file is missing it returns `None`: the prompt is then sent unchanged and no attempt gets the new kind.
- **Source (`run_external_review.py:4718-4736`)**: at the top of `_execute_candidate`, for `provider == "agy"`, `prompt = AGY_READ_ONLY_RULE + "\n\n" + prompt`. The launcher override, `execute` and `_spawn_managed_process` all receive this text. `_AGY_PLAN_MODE_STATIC_NOTE` stays where it is.
- **Source (`run_external_review.py:4459-4467`)**: directly before `fallback_reason`, `if verdict is None and refusal_line(out, err): return AttemptClassification("permission_denied_plan_mode", None, None, [], "agy refused a tool in plan mode")`. A prototype of this rule gave the five kinds of `DTF-EC-02`.
- **Source (`run_external_review.py:6235`, `:6488`, `:6625`)**: the condition becomes `cls.kind in ("timeout", "permission_denied_plan_mode") and auto_quota`. The label in the raw log and in the ledger entry is `cls.kind`, and the detail is `_timeout_detail(cls)` for a timeout and `cls.reason` for a refusal, so today's timeout texts stay byte for byte. The profile is not marked as exhausted.
- **Source (`run_external_review.py:8373-8386`)**: in the `classify` hook, the line `if cls.kind == "profile_unusable": return cls` becomes `if cls.kind in ("profile_unusable", "permission_denied_plan_mode"): return cls`. It stays after `parse_reply`, so a reply that parses is used.
- `_handle_stopping_defect` needs no change: its last branch prints `produced no valid verdict (<reason>)` and the function returns `2`.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_dtf_hp_0N_...`) and in its docstring (`[DTF-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`). The suite reuses the helpers of `tests/test_mrtr_cross_family_routing_integration.py` (`_init_epic_repo`, `_write_personas`, `_run_rer`) by import, as `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py` does, and sets its own launcher override.

## Definition of Done

- [x] Every prompt for agy starts with the shared rule, and prompts for other CLIs are unchanged (V2) — V2 exit 0, 5 passed (`test_dtf_hp_02`)
- [x] A refusal without a verdict is classified `permission_denied_plan_mode`; a verdict or a quota message wins over it (V2) — V2 exit 0, 5 passed (`test_dtf_ec_02`)
- [x] Under `--auto-quota` the next candidate runs, and the ledger and the raw log name the kind (V2) — V2 exit 0, 5 passed (`test_dtf_st_02`; ledger entry read from `build/reviews/*.candidates.log`, see deviations)
- [x] A refused attempt writes no review round, and a single requested reviewer stops with the reason (V2) — V2 exit 0, 5 passed (`test_dtf_fr_02`)
- [x] The critic hook returns the same kind and keeps a reply that parses (V2) — V2 exit 0, 5 passed (`test_dtf_ar_02`)
- [x] The suites of the callers pass (V3, V4) — V3 exit 0 (121 passed in 9 files), V4 exit 0 (74 passed, 3 subtests)
- [x] The static checks pass on the files of this task (V5) — V5 exit 0 (ruff check, ruff format --check, mypy: no issues in 2 files)
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/dtf-task-02.xml` (V6) — V6 exit 0, 5 tests 0 failures; build/test-results/dtf-task-02.xml

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/dispatch_truthfulness/task_01_answers_and_empty_replies.md)

## References & Rollback

- Reference HLD: [dispatch_truthfulness.md](../../epic/dispatch_truthfulness/dispatch_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/dispatch_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

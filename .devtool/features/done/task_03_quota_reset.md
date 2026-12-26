---
id: "task_03_quota_reset"
status: "done"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T07:55:45Z"
completedAt: "2026-12-26T07:55:45Z"
labels: ["feature", "bugfix"]
order: "a03"
review_tier: "standard"
---

# Task 03: The Reset Time of the Window That Blocks

Epic: [gate_message_truthfulness](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

A provider whose account is `EXHAUSTED` gets the reset time of the first window that has one, and that is the 5-hour window also when only the weekly window is empty (Unit 3 of the spec, observation 2564). The reader then waits for an hour that changes nothing.

1. **One hint for each blocking window**: every window below its limit is named with its own reset, the short one first.
2. **No guess**: a window without a time says `reset unknown`, and so does an exhausted account without an empty window.
3. **One function for four providers**: Claude, Codex, Kiro and Antigravity use the same function.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_gmt_quota_reset_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `scripts/agy_profile_pool.py`
- `tests/test_erif_runner_isolation_and_preflight_integration.py`
- `tests/test_rpe_pool_headroom_and_buckets.py`
- `tests/rvi_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- A window that is above its limit does not block, so its reset time is noise at best.
- For Claude and Codex the time at the top level of the quota data describes the 5-hour window, for Kiro the month. For Antigravity it belongs to the model pool that was read first, which can be another pool than the one of the reviewer (`[SE-03]`).
- For Antigravity the pool module already knows which windows of which pool block, so its answer is used and no second rule is written.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/run_external_review.py`: `_format_quota_reset_hint` (`L542-L585`) and `evaluate_provider_quota` (`L588-L717`); `_safe_win` (`L479-L491`) does not change.
- **Downstream Callers**: `_format_quota_reset_hint` is called only by `evaluate_provider_quota`. `evaluate_provider_quota` is called by the preflight and the candidate loop of the runner and by `scripts/dev_config.py` (`_evaluate_binding_quota`, the check of the agent pool). Its detail ends up in the list of exit code 3 and in the field `Skipped` of a review record. Suites that run or read the changed code: `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_rvi_provider_ready_integration.py`, `tests/test_urc_external_review_integration.py`, `tests/test_erif_runner_isolation_and_preflight_integration.py`, `tests/test_erif_e2e_acceptance_integration.py`, `tests/test_erif_oauth_and_quota_preflight_integration.py`, `tests/test_rpe_pool_headroom_and_buckets.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-03, GMT-EC-03, GMT-EC-04, GMT-AR-02

```gherkin
Scenario: [GMT-HP-03] [Tier C - Integration] an exhausted Codex account names the reset of the weekly window
Given quota data of Codex with the status "EXHAUSTED", a 5-hour window at 100 % that resets at "15:00", and a weekly window at 0 % with the reset "2026-12-27 06:00" and the countdown "1d 6h"
When "evaluate_provider_quota" judges it
Then the answer is False with "quota: 5H=100.0%, 7D=0.0%, status=EXHAUSTED, 7D resets=2026-12-27 06:00 (1d 6h)"

Scenario: [GMT-EC-03] [Tier C - Integration] each provider names every window that blocks, with its own reset
Given for Claude, for Codex and for each of the three model pools of Antigravity four sets of quota data: the short window empty, the long one empty, both empty, and an empty window without a reset time, and for Kiro, which has one monthly window, the same cases for its credits by share, by number, by both, and without a reset time
When "evaluate_provider_quota" judges each of them
Then each answer is False, the detail names each empty window once with its own time, the short one first, names no window that is above its limit, and says "reset unknown" for the window without a time

Scenario: [GMT-EC-04] [Tier C - Integration] an exhausted account without an empty window says that the reset is unknown
Given for each of the four providers quota data with the status "EXHAUSTED", all windows at 80 %, and a reset time in each window
When "evaluate_provider_quota" judges it
Then the detail ends with ", reset unknown" and holds no "resets="

Scenario: [GMT-AR-02] [Tier C - Integration] exit code 3 carries the reset hints to the reader
Given a repository with a reviewable epic, the priority "codex, agy", and quota data in which the weekly window of both is empty with the reset "2026-12-27 06:00"
When "run_external_review.py run --epic-dir demo --auto-quota" runs
Then it exits 3, the line of each provider holds the hint of its weekly window, and no reviewer program has started
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_quota_reset_integration.py::test_gmt_hp_03_an_exhausted_codex_account_names_the_reset_of_the_weekly_window` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_quota_reset_integration.py::test_gmt_ec_04_an_exhausted_account_without_an_empty_window_says_that_the_reset_is_unknown` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_quota_reset_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpe_review_exhaustion.py tests/test_rvi_provider_ready_integration.py tests/test_urc_external_review_integration.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_runner_isolation_and_preflight_integration.py tests/test_erif_e2e_acceptance_integration.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_rpe_pool_headroom_and_buckets.py` | exit 0; contains "passed" | — |
| V7 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py tests/test_gmt_quota_reset_integration.py && ruff format --check tests/test_gmt_quota_reset_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/dev-implementation/resources/scripts/run_external_review.py tests/test_gmt_quota_reset_integration.py` | exit 0 | — |
| V8 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-03.xml tests/test_gmt_quota_reset_integration.py` | exit 0; results build/test-results/gmt-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`_format_quota_reset_hint(q_data: Mapping[str, Any], windows: Sequence[tuple[str, str]]) -> str`)**: `windows` holds a label and the key of the bucket for each window that blocks, in the order in which they are printed. For each: `, <label> resets=<time> (<countdown>)`, with only the time or only the countdown when the other is missing, and `, <label> reset unknown` when both are missing. With an empty list: `, reset unknown`. The cleaning of the countdown and the list of placeholder texts stay.
- **New contract (labels)**: `5H` (`gemini5h`), `7D` (`geminiWeekly`), `Argon` (`argonWeekly`), `claude5h`, `claudeWeekly`, and `monthly` for the credits of Kiro (`creditsPool`, else `gemini5h`).
- **New contract (time at the top level)**: `resetTimeLocal`, `resetTime`, `remainingCountdown` and `countdown` of the quota data stand in only for `5H` of Claude and Codex and for `monthly` of Kiro, and only when the bucket itself has neither a time nor a countdown.
- **New contract (which windows block)**: for Claude and Codex, `5H` when it is unavailable or below `5h_min_fraction`, and `7D` when it is unavailable or not above `7d_min_fraction`. A window without a share is judged as today. For Kiro, `monthly` when the share or the number of credits is below its limit. For Antigravity, the windows in `failing` of `evaluate_agy_quota(...)` for the pool of the model, mapped to the labels above, the short window first, also when the status of the account starts with `EXHAUSTED`.
- **New contract (texts)**: the hint follows the detail in the same place as today. `quota: 5H=100.0%, 7D=0.0%, status=EXHAUSTED` is followed by `, 7D resets=2026-12-27 06:00 (1d 6h)`. The parts `— below 5h_min_fraction 15.0%`, `— below 7d_min_fraction`, `— below kiro_min_fraction` and `— below kiro_min_credits` stay. When both windows of Claude or Codex are below their limit, the text names the limit of the short one as today, and both resets follow.
- **Source (answers)**: whether a provider is sufficient does not change for any input. A test compares the first value of the answer for all cases of its table with the value that the rule above gives.
- **New contract (tests)**: `GMT-EC-03` is one table in one test function with the four cases for Claude, Codex and the three pools of Antigravity (`gemini5h`, `argonWeekly`, `claude5h`) and the four of Kiro. `GMT-AR-02` runs the runner as a function with the hooks for the fetcher, the pool, the program lookup and the launcher; the launcher fails the test when it is called.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_03_...`) and in its docstring (`[GMT-HP-03] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] The detail names each window that blocks once, with its own reset, and no other window (V3) — exit 0, 4 passed
- [x] A missing time says `reset unknown`, and nothing is guessed from another window (V3) — exit 0, 4 passed; EC-03 and EC-04 assert it
- [x] The table covers the short window, the long window, both and an unknown reset for all four providers (V3) — exit 0, 4 passed; EC-03 table with the three Antigravity pools
- [x] Exit code 3 carries the hints (V3) — exit 0, AR-02 passed with the exact lines of codex and agy
- [x] No provider is judged differently, and the suites of the quota check pass without a change (V4, V5, V6) — exit 0: 74 passed and 3 subtests, 42 passed, 70 passed
- [x] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1, V2) — exit 1 on the old runner: the old hint text failed both assertions
- [x] The static checks pass on the files of this task (V7) — exit 0
- [x] The 4 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-03.xml` (V8) — exit 0, 4 tests, 0 failures, 0 skipped

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/gate_message_truthfulness/task_02_gate_logs.md)

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

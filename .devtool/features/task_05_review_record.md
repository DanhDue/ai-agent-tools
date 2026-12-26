---
id: "task_05_review_record"
status: "todo"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T00:00:00Z"
completedAt: null
labels: ["feature", "architecture", "contract"]
order: "a05"
review_tier: "full"
---

# Task 05: Clear Sections in a Review Record, and Quota Before a Review

Epic: [gate_message_truthfulness](../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

Text that a person adds after the last round of a review record counts as part of that round, so a finding in it blocks an epic that has converged. And nobody can ask before a review whether any reviewer has quota; the answer comes only with exit code 3 (Unit 5 of the spec, observation 2475).

1. **The end of a round**: any level-two heading outside a code fence ends a round, in each of the seven functions that split a record and do not do so yet.
2. **The archive keeps other sections**: `--new-revision` moves rounds to the archive and leaves every other section in the file.
3. **`dev_config.py quota-check --review`**: asks the preflight of the runner for each provider of the priority.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `scripts/dev_config.py`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_gmt_review_record_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `scripts/tune_lifecycle.py`
- `tests/rvi_support.py`
- `tests/dtrp_support.py`
- `skills/cross-model-review/SKILL.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `LCD-1`: the rule is safe because no record of four repositories has such a heading inside a round, and the runner writes only headings of level three into a round. Attack this first.
- All readers change in one task. If two of them disagreed, the dashboard would show an open finding that the runner does not see (`[SE-04]`).
- The modules are loaded on their own and share no module, so each holds the same small expression. `GMT-AR-04` reads one record with all of them.
- The quota check asks the function that decides at the start of a review, so the two answers cannot differ.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/run_external_review.py`: `rounds_in` (`L3704-L3722`) and `archive_superseded_rounds` (`L3725-L3818`).
  - `skills/dev-implementation/resources/scripts/critic_review.py`: `_parse_review_rounds` (`L537-L594`).
  - `skills/check-tasks/resources/scripts/check_tasks.py`: `_scan_round_headings` (`L1127-L1143`) and `_parse_review_rounds_summary` (`L4142-L4426`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: the expression `section_re` (about `L1963`) and `_parse_finding_rows` (`L7147-L7269`).
  - `scripts/dev_config.py`: a new function beside `cmd_quota_check` (`L1888-L1998`), the parser of `quota-check` (about `L3067`) and its dispatch (about `L3462`).
- **Downstream Callers**: `rounds_in` is called in many places of the runner, among them `check`, `triage`, `review-report` and the choice of the next round. `archive_superseded_rounds` is called for `--new-revision`. The two functions of `check_tasks.py` feed the dashboard, those of `lifecycle_runner.py` the automatic mode. `quota-check` is called by the skills before Stage 3, each wave and each fix round; without `--review` nothing changes for them. Readers that already end a round at any level-two heading and do not change: `lifecycle_runner.py` (about `L118`, `L4335`, `L6941`), `_active_round_identity_in_text` of the runner and `scripts/tune_lifecycle.py`. Suites that run or read the changed code: `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_cqra_external_review_proposed.py`, `tests/test_erif_scope_and_revision_integration.py`, `tests/test_mrtr_prompts_and_symmetry_integration.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_tto_external_review.py`, `tests/test_ltsp_harvester_pipeline.py`, `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_dtrp_critic_core_unit.py`, `tests/test_mrtr_audit_and_fallback_integration.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_fpg_agy_profile_pool.py`, `tests/test_fpg_acceptance.py`, `tests/test_lfwh_charter_init_and_quota_integration.py`, `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`, `tests/test_rvi_provider_ready_integration.py`, `tests/test_fam_end_to_end_acceptance.py`, `tests/test_lfwh_doctor_integration.py`, `tests/test_phase1b_pool_and_envelopes.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_lifecycle_runner.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-05, GMT-HP-06, GMT-EC-07, GMT-ST-03, GMT-AR-04, GMT-FR-04

```gherkin
Scenario: [GMT-HP-05] [Tier C - Integration] a section after the last round belongs to no round
Given a review record of the demo epic with "## Round 1" and "## Round 2", in which every finding has a decision, and after them "## Post-Merge Review 2026-12-20" with a table that holds one Critical finding without a decision
When "rounds_in" splits the text and "run_external_review.py check --epic-dir demo" runs
Then the second round holds no line of the section, and the command exits 0

Scenario: [GMT-HP-06] [Tier C - Integration] the quota check for reviews tells in advance whether a reviewer can run
Given the priority "claude, codex, ollama", a Claude account whose 5-hour window is empty and resets at "15:00" in "2h 10m", and a Codex account with full windows
When "dev_config.py quota-check --review" runs, and again after the weekly window of Codex is empty with the reset "2026-12-27 06:00"
Then the first run exits 0 with "claude: INSUFFICIENT" and "5H resets=15:00 (2h 10m)", "codex: OK" and "ollama: not metered", the second exits 2 with "codex: INSUFFICIENT" and "7D resets=2026-12-27 06:00", and no reviewer program has started

Scenario: [GMT-EC-07] [Tier C - Integration] a heading inside a code fence does not end a round
Given a round whose raw output stands in a fence of four backticks and holds "## Summary" and a shorter fence of three backticks, and the same with tildes, and after each fence a line of the round
When "rounds_in" splits the text
Then the line after the fence still belongs to the round, and there is one round in each case

Scenario: [GMT-ST-03] [Tier C - Integration] a new revision archives the rounds and keeps the other sections
Given a review record with a preamble, "## Superseded Rounds" with one entry, "## Round 1", "## Post-Merge Review 2026-12-20", "## Round 2" and "## Notes"
When "archive_superseded_rounds" runs and a new "## Round 1" is added at the end
Then it returns 2, both old rounds stand below the earlier entry as revision 2, the two other sections follow with the same bytes and in the same order, and "rounds_in" finds only the new round

Scenario: [GMT-AR-04] [Tier C - Integration] every reader of a review record ends a round at the same place
Given the record of GMT-HP-05, whose last section also holds "- **Verdict**: FAIL" and the words "fixed in abc1234"
When the runner, the critic module, the two readers of the dashboard and the two readers of the lifecycle runner read the second round
Then none of them counts the Critical finding, the verdict or the fix of the section as part of the round

Scenario: [GMT-FR-04] [Tier C - Integration] the quota check for reviews refuses a mixed call and does not block without data
Given the priority "claude, codex" and quota data that cannot be read
When "dev_config.py quota-check --review --personas programmer" and "dev_config.py quota-check --review" run
Then the first exits 1 and says that the two options cannot be combined, and the second exits 0, as the runner would start a reviewer too
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_review_record_integration.py::test_gmt_hp_05_a_section_after_the_last_round_belongs_to_no_round` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_review_record_integration.py::test_gmt_hp_06_the_quota_check_for_reviews_tells_in_advance_whether_a_reviewer_can_run` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_review_record_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cqra_external_review_proposed.py tests/test_erif_scope_and_revision_integration.py tests/test_mrtr_prompts_and_symmetry_integration.py tests/test_phase1a_review_and_streaming.py tests/test_tto_external_review.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ltsp_harvester_pipeline.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py tests/test_fam_runner_arbiter.py tests/test_dtrp_critic_core_unit.py tests/test_mrtr_audit_and_fallback_integration.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_dispatch_and_quota.py tests/test_fpg_agy_profile_pool.py tests/test_fpg_acceptance.py tests/test_lfwh_charter_init_and_quota_integration.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_rvi_provider_ready_integration.py` | exit 0; contains "passed" | — |
| V8 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_end_to_end_acceptance.py tests/test_lfwh_doctor_integration.py tests/test_phase1b_pool_and_envelopes.py tests/test_phase3_watchdog_se12_and_c7.py` | exit 0; contains "passed" | — |
| V9 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py` | exit 0; contains "passed" | — |
| V10 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/critic_review.py scripts/dev_config.py skills/check-tasks/resources/scripts/check_tasks.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_gmt_review_record_integration.py && ruff format --check scripts/dev_config.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_gmt_review_record_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/critic_review.py scripts/dev_config.py skills/check-tasks/resources/scripts/check_tasks.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_gmt_review_record_integration.py` | exit 0 | — |
| V11 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-05.xml tests/test_gmt_review_record_integration.py` | exit 0; results build/test-results/gmt-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`LCD-1`, the end of a round)**: a line outside a code fence that matches `^ {0,3}##[ \t]+\S` ends the current round, unless it is the heading of the next round. A heading of level three or deeper does not. Each of the four modules has this expression under the name `_LEVEL2_HEADING_RE`. The recognition of a round heading and of code fences stays as it is in each function.
- **New contract (`rounds_in`)**: the lines of a section that is no round belong to no round. The heading itself belongs to none either.
- **New contract (`archive_superseded_rounds`)**: the rounds go to `## Superseded Rounds` as today. Every other section behind the first round, or between two rounds, follows after the archive with the same bytes and in the same order, from its heading to the line before the next level-two heading. Text before the first section stays at the top, and a section that stands before the first round and is not the archive stays there as today. The function returns the number of archived rounds, and the new revision has the next number.
- **New contract (`_parse_finding_rows`)**: only behind a heading `## Round <number>` does another level-two heading end the round. Its rows then belong to no round and are skipped until the next round heading. A text without such a heading, for example the output of `triage`, is read as today, with the option `armed_triage` and without it.
- **New contract (`section_re` of the lifecycle runner)**: the section of a round ends at the next line that starts with `## `, or at the end of the text. Code fences are removed before the search, so that a heading in a raw output does not end it.
- **Source (a file for one round)**: a text without any round heading, whose file name holds the number of the round, is read by `_parse_review_rounds_summary` as today.
- **New contract (`cmd_quota_check_review(project_root, *, json_output=False, real_home=None) -> int`)**: for each provider in `review.provider_priority` it calls `_preflight_has_eligible_candidate` of the runner with `kind="principal"`, one common quota cache and a namespace with `auto_quota=True`, `provider_priority=<provider>`, `cli=None`, `model=None`, `profile=None`, `thinking_level=None`, `epic_dir=None`, `doc=None`, `base=None`, `timeout=1800` and `strict_cross_family=False`. It prints `<provider>: OK` or `<provider>: INSUFFICIENT [<skip reasons, separated by "; ">]`, and `ollama: not metered` for Ollama, which does not count. Exit code 0 when at least one provider can run, else 2.
- **New contract (JSON)**: `{"sufficient": <bool>, "providers": [{"provider", "sufficient", "detail"}]}`; `sufficient` is `null` for Ollama.
- **New contract (mixed call)**: `--review` with `--personas` exits 1 with `Error: --review cannot be combined with --personas`.
- **Source (login)**: like the check of the runner, it may renew a stored Claude login that is about to end (`[SE-09]`). The help text of `--review` says so.
- **New contract (tests)**: `GMT-HP-06` and `GMT-FR-04` set the hooks `_quota_fetcher_override`, `_pool_override`, `_binary_resolver_override`, `_resident_probe_override` and `_launcher_override` of the runner module that `dev_config.py` loads; the launcher fails the test when it is called. `GMT-AR-04` gives the same file to the six readers and asks each for the findings, the verdict and the fixes of round 2.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_05_...`) and in its docstring (`[GMT-HP-05] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [ ] All readers end a round at a level-two heading outside a code fence, and a fence in a raw output does not end it (V3)
- [ ] A new revision keeps every other section with the same bytes (V3)
- [ ] `quota-check --review` says for each provider whether it can run, with the reset of the window that blocks, and starts no reviewer (V3)
- [ ] `quota-check` without the new option and the reading of the triage output do not change (V4, V5, V6, V7, V8, V9)
- [ ] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1, V2)
- [ ] The static checks pass on the files of this task (V10)
- [ ] The 6 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-05.xml` (V11)

## Dependencies & Blockers

- Blocked by: [Task 04](../epic/gate_message_truthfulness/task_04_excluded_families.md)

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

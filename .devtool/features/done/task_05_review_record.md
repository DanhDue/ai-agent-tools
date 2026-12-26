---
id: "task_05_review_record"
status: "done"
priority: "high"
assignee: null
epic: "gate_message_truthfulness"
dueDate: null
created: "2026-12-26T00:00:00Z"
modified: "2026-12-26T14:11:31Z"
completedAt: "2026-12-26T14:11:31Z"
labels: ["feature", "architecture", "contract"]
order: "a05"
review_tier: "full"
---

# Task 05: Clear Sections in a Review Record, and Quota Before a Review

Epic: [gate_message_truthfulness](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)

## Requirement Analysis

Text that a person adds after the last round of a review record counts as part of that round, so a finding in it blocks an epic that has converged, and a decision for the round is also written into that text. And nobody can ask before a review whether any reviewer has quota; the answer comes only with exit code 3 (Unit 5 of the spec, observation 2475).

1. **The end of a round**: any level-two heading outside a code fence ends a round, in each function that reads the rounds of a record and in each that writes a decision into one.
2. **The archive keeps other sections**: `--new-revision` moves rounds to the archive and leaves every other section in the file.
3. **One grammar**: all of them recognise a heading and a code fence in the same way.
4. **`dev_config.py quota-check --review`**: asks the preflight of the runner for each provider of the priority.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `scripts/dev_config.py`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `skills/check-tasks/resources/scripts/tasks_server.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_erif_scope_and_revision_integration.py` (amend) — two of its fixtures put `## Summary` and `## Findings` into a round and expect their findings to count (`[SE-13]`)
- `tests/test_gmt_review_record_integration.py` (new)

Read-only context:
- `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md`
- `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md`
- `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md`
- `scripts/tune_lifecycle.py`
- `skills/check-tasks/resources/scripts/tasks_server.py`
- `tests/rvi_support.py`
- `tests/dtrp_support.py`
- `skills/cross-model-review/SKILL.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `LCD-1`: the rule is safe because no record of four repositories has such a heading inside a round, and the runner writes only headings of level three into a round. An earlier epic decided the opposite on purpose, so its test changes here (`[SE-13]`). Attack this first.
- All readers and writers change in one task. If two of them disagreed, the dashboard would show an open finding that the runner does not see, or "fixed in" would be written into a section that no round owns (`[SE-04]`).
- The modules are loaded on their own and share no module, so each holds the same two expressions and uses its own function for code fences. Three of these functions exist and are equal; the dashboard gets the fourth. `GMT-AR-04` reads one record with all of them.
- The quota check asks the function that decides at the start of a review, so the two answers cannot differ.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `78880c6f`; an earlier task may have moved them, the symbol names stay):
  - `skills/dev-implementation/resources/scripts/run_external_review.py`: the readers `rounds_in` (`L3704-L3722`) and `archive_superseded_rounds` (`L3725-L3818`); the writers `_upsert_round_meta_line` (`L9520-L9573`) and `_record_decision_locked` (`L9683-L9885`).
  - `skills/dev-implementation/resources/scripts/critic_review.py`: `_parse_review_rounds` (`L537-L594`).
  - `skills/check-tasks/resources/scripts/check_tasks.py`: `_scan_round_headings` (`L1242-L1258`), `_strip_fenced_code_blocks` (`L4256-L4273`) and `_parse_review_rounds_summary` (from `L4276`).
  - `skills/check-tasks/resources/scripts/tasks_server.py`: `parse_review_results` (`L1301-L1575`), only the searches for the fields of the header.
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: the readers `_has_pending_arbiter_extra_round` with its expression `section_re` (`L1900-L1978`), `_read_round_metadata` (`L4336-L4368`) and `_parse_finding_rows` (`L7147-L7269`); the writers `_apply_minor_fixes` (`L3891-L4018`), `_apply_aligned_fixes` (`L4020-L4152`), `_upsert_post_sweep_sha` (`L6938-L6987`) and `_record_review_decisions` (`L6989-L7095`).
  - `tests/test_erif_scope_and_revision_integration.py`: `test_erif_ec_05_four_consumers_ignore_fenced_archive_rounds_and_preserve_embedded_headings` (`L582-L733`), with `## Summary` and `## Findings` in its fixture (`L617`, `L619`), and the function `_seed_active_round` inside `test_erif_st_03_new_revision_archives_monotonically_with_lock_serialization_and_resets_parsers` (`L737-L1203`), with `## Findings` (`L964`).
  - `scripts/dev_config.py`: a new function beside `cmd_quota_check` (`L1888-L1998`), the parser of `quota-check` (about `L3067`) and its dispatch (about `L3462`).
- **Downstream Callers**: `rounds_in` is called in many places of the runner, among them `check`, `triage`, `review-report` and the choice of the next round. `archive_superseded_rounds` is called for `--new-revision`. The functions of `check_tasks.py` feed the dashboard; `tasks_server.py` calls `_scan_round_headings` and `_review_own_round_sections` and shows the raw output of a round, so the lines of a fence stay in the round. Those of `lifecycle_runner.py` serve the automatic mode. `quota-check` is called by the skills before Stage 3, each wave and each fix round; without `--review` nothing changes for them. Functions that do not change: `_active_round_identity_in_text` of the runner and `_capture_active_round_identity` of the lifecycle runner, which read only the header of a round, end it at any level-two heading, and need the heading of the archive to count its revisions; `_recorded_review_rounds`, which only counts headings; and `scripts/tune_lifecycle.py`, which follows the rule already. Suites that run or read the changed code: `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_cqra_external_review_proposed.py`, `tests/test_erif_scope_and_revision_integration.py`, `tests/test_mrtr_prompts_and_symmetry_integration.py`, `tests/test_phase1a_review_and_streaming.py`, `tests/test_tto_external_review.py`, `tests/test_ltsp_harvester_pipeline.py`, `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_dtrp_critic_core_unit.py`, `tests/test_mrtr_audit_and_fallback_integration.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_fpg_agy_profile_pool.py`, `tests/test_fpg_acceptance.py`, `tests/test_lfwh_charter_init_and_quota_integration.py`, `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`, `tests/test_rvi_provider_ready_integration.py`, `tests/test_fam_end_to_end_acceptance.py`, `tests/test_lfwh_doctor_integration.py`, `tests/test_phase1b_pool_and_envelopes.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_mrtr_full_auto_oppose_and_stamp_integration.py`, `tests/test_urc_lifecycle_runner_review_config.py`, `tests/test_check_tasks_server.py`, `tests/test_check_tasks_epic_source.py`, `tests/test_check_tasks_harvester.py`, `tests/test_ltsp_state_and_producers.py`, `tests/test_cehm_dashboard_modal_ui.py`, `tests/test_cehm_history_aggregator.py`, `tests/test_cqra_review_action_e2e.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: GMT-HP-05, GMT-HP-06, GMT-EC-07, GMT-ST-03, GMT-AR-04, GMT-FR-04, GMT-FR-07

```gherkin
Scenario: [GMT-HP-05] [Tier C - Integration] a section after the last round belongs to no round
Given a review record of the demo epic with "## Round 1" and "## Round 2", in which every finding has a decision, and after them "## Post-Merge Review 2026-12-20" with a table that holds one Critical finding without a decision
When "rounds_in" splits the text and "run_external_review.py check --epic-dir demo" runs
Then the second round holds no line of the section, and the command exits 0

Scenario: [GMT-HP-06] [Tier C - Integration] the quota check for reviews tells in advance whether a reviewer can run
Given the priority "claude, codex", a Claude account whose 5-hour window is empty and resets at "15:00" in "2h 10m", and a Codex account with full windows
When "dev_config.py quota-check --review" runs, and again after the weekly window of Codex is empty with the reset "2026-12-27 06:00"
Then the first run exits 0 with "claude: INSUFFICIENT" and "5H resets=15:00 (2h 10m)" and "codex: OK", the second exits 2 with "codex: INSUFFICIENT" and "7D resets=2026-12-27 06:00", and no reviewer program has started

Scenario: [GMT-EC-07] [Tier C - Integration] a heading inside a code fence does not end a round
Given a round whose raw output stands in a fence of four backticks and holds "## Summary" and a shorter fence of three backticks, and the same with tildes, and after each fence a line of the round
When "rounds_in" splits the text
Then the line after the fence still belongs to the round, and there is one round in each case

Scenario: [GMT-ST-03] [Tier C - Integration] a new revision archives the rounds and keeps the other sections
Given a review record with a preamble, "## Superseded Rounds" with one entry, "## Round 1", "## Post-Merge Review 2026-12-20", "## Round 2" and "## Notes"
When "archive_superseded_rounds" runs and a new "## Round 1" is added at the end
Then it returns 2, both old rounds stand below the earlier entry as revision 2, the two other sections follow with the same bytes and in the same order, and "rounds_in" finds only the new round

Scenario: [GMT-AR-04] [Tier C - Integration] every reader of a review record ends a round at the same place
Given the record of GMT-HP-05, whose last section also holds "- **Verdict**: FAIL" and the words "fixed in abc1234", in five forms: as it is, with a tab behind the marks of the last heading, with two blanks in front of it, with a raw output of round 2 in a fence of tildes that holds "## Notes" and one line of three backticks, and with one that opens with three backticks, holds "## Notes" and closes with five
When the runner, the critic module, the two readers of the dashboard and the three readers of the lifecycle runner read the second round of each
Then none of them counts the Critical finding, the verdict or the fix of the section as part of the round, and each returns the same for all five forms

Scenario: [GMT-FR-04] [Tier C - Integration] the quota check for reviews refuses a mixed call and does not block without data
Given the priority "claude, codex" and quota data that cannot be read
When "dev_config.py quota-check --review --personas programmer" and "dev_config.py quota-check --review" run
Then the first exits 1 and says that the two options cannot be combined, and the second exits 0, as the runner would start a reviewer too

Scenario: [GMT-FR-07] [Tier C - Integration] a decision for a round leaves every other section as it is
Given a review record with "## Round 1", in which the findings 1 and 2 have no decision, and after it "## Post-Merge Review 2026-12-20" with a table that also has the findings 1 and 2 without a decision and a line "- **SHA**: abc1234"
When the runner records "fixed in <sha>" for all findings of round 1, and each of the three writers of the lifecycle runner does the same on a fresh copy
Then the two rows of round 1 have the decision in all four copies, and every line from the heading of the section to the end is the same as before
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_review_record_integration.py::test_gmt_hp_05_a_section_after_the_last_round_belongs_to_no_round` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_review_record_integration.py::test_gmt_hp_06_the_quota_check_for_reviews_tells_in_advance_whether_a_reviewer_can_run` | exit 1; contains "FAILED" | — |
| V3 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_review_record_integration.py::test_gmt_fr_07_a_decision_for_a_round_leaves_every_other_section_as_it_is` | exit 1; contains "FAILED" | — |
| V4 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gmt_review_record_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cqra_external_review_proposed.py tests/test_erif_scope_and_revision_integration.py tests/test_mrtr_prompts_and_symmetry_integration.py tests/test_phase1a_review_and_streaming.py tests/test_tto_external_review.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ltsp_harvester_pipeline.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py tests/test_fam_runner_arbiter.py tests/test_dtrp_critic_core_unit.py tests/test_mrtr_audit_and_fallback_integration.py` | exit 0; contains "passed" | — |
| V8 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_dispatch_and_quota.py tests/test_fpg_agy_profile_pool.py tests/test_fpg_acceptance.py tests/test_lfwh_charter_init_and_quota_integration.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_rvi_provider_ready_integration.py` | exit 0; contains "passed" | — |
| V9 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_end_to_end_acceptance.py tests/test_lfwh_doctor_integration.py tests/test_phase1b_pool_and_envelopes.py tests/test_phase3_watchdog_se12_and_c7.py` | exit 0; contains "passed" | — |
| V10 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py` | exit 0; contains "passed" | — |
| V11 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_runner_personas.py tests/test_mrtr_full_auto_oppose_and_stamp_integration.py tests/test_urc_lifecycle_runner_review_config.py tests/test_check_tasks_server.py tests/test_check_tasks_epic_source.py tests/test_check_tasks_harvester.py tests/test_ltsp_state_and_producers.py tests/test_cehm_dashboard_modal_ui.py tests/test_cehm_history_aggregator.py tests/test_cqra_review_action_e2e.py` | exit 0; contains "passed" | — |
| V12 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/critic_review.py scripts/dev_config.py skills/check-tasks/resources/scripts/check_tasks.py skills/check-tasks/resources/scripts/tasks_server.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_erif_scope_and_revision_integration.py tests/test_gmt_review_record_integration.py && ruff format --check scripts/dev_config.py skills/check-tasks/resources/scripts/check_tasks.py skills/check-tasks/resources/scripts/tasks_server.py tests/test_erif_scope_and_revision_integration.py tests/test_gmt_review_record_integration.py && mypy --ignore-missing-imports --follow-imports=silent skills/dev-implementation/resources/scripts/run_external_review.py skills/dev-implementation/resources/scripts/critic_review.py scripts/dev_config.py skills/check-tasks/resources/scripts/check_tasks.py skills/check-tasks/resources/scripts/tasks_server.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_erif_scope_and_revision_integration.py tests/test_gmt_review_record_integration.py` | exit 0 | — |
| V13 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gmt-task-05.xml tests/test_gmt_review_record_integration.py` | exit 0; results build/test-results/gmt-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`LCD-1`, one grammar)**: a line inside a code fence is never a heading. Outside of one, the line without the blanks around it decides, as today: `^##\s*Round\s+(\d+)\b` starts a round, and any other line that matches `^##\s+\S` ends the current one. A heading of level three or deeper does neither. Each of the four modules has the second expression under the name `_LEVEL2_HEADING_RE` and keeps the first one, which all four already have.
- **New contract (code fences)**: every function named under Target Files decides with the function of its module whether a line is inside a fence: `_advance_fence` in the runner, `_update_fence` in the critic module, `_advance_markdown_fence` in the lifecycle runner, and in `check_tasks.py` a new `_advance_fence(raw_line, fence)` with the same body, taken out of `_strip_fenced_code_blocks`, which then calls it. The own rules of `_scan_round_headings`, `_read_round_metadata` and `_parse_finding_rows` go away. They need the same number of marks at the end of a fence, or change at each line with three backticks, or do not know tildes.
- **New contract (writers)**: `_upsert_round_meta_line`, `_record_decision_locked`, `_apply_minor_fixes`, `_apply_aligned_fixes`, `_upsert_post_sweep_sha` and `_record_review_decisions` change only the lines of the round that they were called for. In each, only the test for the heading changes, from the heading of the archive to any level-two heading. What they write does not change.
- **New contract (`rounds_in`)**: the lines of a section that is no round belong to no round. The heading itself belongs to none either.
- **New contract (`archive_superseded_rounds`)**: the rounds go to `## Superseded Rounds` as today. Every other section that stands behind the archive or behind a round follows after the new archive with the same bytes and in the same order, from its heading to the line before the next level-two heading; blank lines at its end may go. Text and sections that stand before both the archive and the first round stay at the top as today. The function returns the number of archived rounds, and the new revision has the next number.
- **New contract (`_parse_finding_rows`)**: only behind a heading `## Round <number>` does another level-two heading end the round. Its rows then belong to no round and are skipped until the next round heading. A text without such a heading, for example the output of `triage`, is read as today, with the option `armed_triage` and without it.
- **New contract (`_has_pending_arbiter_extra_round`)**: the expression `section_re` goes away. The function walks through the lines with the common grammar and asks whether a line of the round outside a code fence holds `fixed in `. The words in a raw output of the reviewer no longer count.
- **New contract (`_scan_round_headings`)**: the lines of a code fence stay in the round, because the dashboard shows the raw output from them.
- **New contract (`parse_review_results` of `tasks_server.py`)**: until now `_scan_round_headings` lost the lines of a fence, so the page of a round never showed its raw output. Now it does, and the fields of the header (verdict, SHA, reviewer, model, thinking, kind) are searched in the text of the round without its code fences (`_strip_fenced_code_blocks`), because a quoted record in the raw output holds the same words. The table of findings is read from the same text, because a fence in front of it would hide every row, and gives the same rows as today. `_has_completed_verdict` in `check_tasks.py`, which chooses the round that the page shows first, leaves out the fences as well. The raw output is read from the whole round. `GMT-AR-04` also reads one record whose raw output holds `- **Kind**: principal` and `- **Verdict**: FAIL`, and expects the kind and the verdict of the header, and the raw output.
- **New contract (`tests/test_erif_scope_and_revision_integration.py`)**: the three headings named under Target Files become headings of level three. A prototype showed that both tests pass then. All assertions stay; the first test gets one more, which says that a finding below `## Notes` behind the round does not count, and its docstring says level three. The other tests of the file do not change.
- **Source (a file for one round)**: a text without any round heading, whose file name holds the number of the round, is read by `_parse_review_rounds_summary` as today.
- **New contract (`cmd_quota_check_review(project_root, *, json_output=False, real_home=None) -> int`)**: for each provider in `review.provider_priority` it calls `_preflight_has_eligible_candidate` of the runner with `kind="principal"`, one common quota cache and a namespace with `auto_quota=True`, `provider_priority=<provider>`, `cli=None`, `model=None`, `profile=None`, `thinking_level=None`, `epic_dir=None`, `doc=None`, `base=None`, `timeout=1800` and `strict_cross_family=False`. It prints `<provider>: OK` or `<provider>: INSUFFICIENT [<skip reasons, separated by "; ">]`. A skip reason is the text inside the parentheses of an entry of the preflight, each text once, so no name of a pool profile is printed. The priority accepts only `claude`, `codex`, `kiro` and `agy`, so there is no case for `ollama` (`[SE-22]`). Exit code 0 when at least one provider can run, else 2.
- **New contract (a failed check of `agy`)**: its reason is `quota check error` without the text of the error, because that text can name a pool profile.
- **Source (mypy)**: main brought one line in `check_tasks.py` that mypy refuses (`waiting = ...`, from `8cf5b31c`). It gets a form with the same result, so that V12 can pass.
- **New contract (JSON)**: `{"sufficient": <bool>, "providers": [{"provider", "sufficient", "detail"}]}`; both `sufficient` fields are `true` or `false`.
- **New contract (mixed call)**: `--review` with `--personas` exits 1 with `Error: --review cannot be combined with --personas`.
- **Source (login)**: like the check of the runner, it may renew a stored Claude login that is about to end (`[SE-09]`). The help text of `--review` says so.
- **New contract (tests)**: `GMT-HP-06` and `GMT-FR-04` set the hooks `_quota_fetcher_override`, `_pool_override`, `_binary_resolver_override`, `_resident_probe_override` and `_launcher_override` of the runner module that `dev_config.py` loads; the launcher fails the test when it is called. `GMT-AR-04` gives the same file to every reader and asks each for what it returns of round 2: the findings, the verdict or the fixes. `GMT-FR-07` calls `_apply_minor_fixes` and `_apply_aligned_fixes` with `_dispatch_persona` replaced, as `tests/test_erif_scope_and_revision_integration.py` does (from `L1125`).
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_gmt_hp_05_...`) and in its docstring (`[GMT-HP-05] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario run in a loop inside it, so that the id has one passed case. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, asks a server or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] All readers end a round at a level-two heading outside a code fence, and recognise headings and fences in the same way (V4) — exit 0, 7 passed
- [x] A decision for a round changes only lines of this round, in all writers (V4) — exit 0, 7 passed
- [x] A new revision keeps every other section with the same bytes (V4) — exit 0, 7 passed
- [x] `quota-check --review` says for each provider whether it can run, with the reset of the window that blocks, and starts no reviewer (V4) — exit 0, 7 passed
- [x] `quota-check` without the new option and the reading of the triage output do not change (V5, V6, V7, V8, V9, V10, V11) — all exit 0, 74 + 57 + 196 + 158 + 36 + 36 + 187 passed
- [x] Each new test of a RED row failed on the code before the change, for the reason that its observation describes (V1, V2, V3) — each exit 1 on the old code, `red` result=PASS
- [x] The static checks pass on the files of this task (V12) — exit 0, after a type narrowing in an older line of `check_tasks.py`
- [x] The 7 assigned scenarios pass with a fresh JUnit report at `build/test-results/gmt-task-05.xml` (V13) — exit 0, 7 passed

## Dependencies & Blockers

- Blocked by: [Task 04](../../epic/gate_message_truthfulness/task_04_excluded_families.md)

## References & Rollback

- Reference HLD: [gate_message_truthfulness.md](../../epic/gate_message_truthfulness/gate_message_truthfulness.md)
- Reference BDD: [bdd_scenarios.md](../../epic/gate_message_truthfulness/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its functions; no data migration is needed.

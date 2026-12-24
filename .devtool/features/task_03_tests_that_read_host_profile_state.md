---
id: "task_03_tests_that_read_host_profile_state"
status: "backlog"
priority: "medium"
assignee: null
epic: "account_exposure_hardening_followups"
dueDate: null
created: "2026-12-24T17:38:20+07:00"
modified: "2026-12-24T17:38:20+07:00"
completedAt: null
labels: ["tests", "isolation", "privacy"]
order: "b03"
---

# Follow-up 03: Tests That Still Read The Host Profile State

Source epic: [account_exposure_hardening](../epic/account_exposure_hardening/account_exposure_hardening.md) (Done, merged as
`d98a1a50`). The epic isolated the two suites that failed on it (`d4f8816b`).

This is a backlog card, not a task contract. It has no Verification table yet. Line numbers are as of `d98a1a50`.

## Problem

Some test files start the tasks server or scan repositories without a home of their own. They read the real
profile pool and persona files of the host. No assertion depends on them today, and all of them passed while the
pool was exhausted. A later change can still make them fail on one host only, as it did for the two fixed suites.

## Files

- `tests/test_cehm_e2e_cdp.py`
- `tests/test_cehm_history_aggregator.py`
- `tests/test_check_tasks_server.py`
- `tests/test_cqra_review_action_e2e.py`
- `tests/test_lifecycle_telemetry_and_stage_progress.py`
- `tests/test_rsdh_quota_modal_stack.py`
- `tests/test_rsdh_tasks_dashboard_ui.py`
- `tests/test_tasks_ui_enhancements.py`
- `tests/test_tasks_ui_epic_execution_tabs.py`
- `tests/test_teet_e2e_acceptance.py`

Six more tests pass only when the host has real profile folders. With an empty `HOME` and `REAL_HOME` on
2026-12-24 they failed:

- `test_api_profiles_endpoint` in `tests/test_check_tasks_server.py`
- five tests in `skills/refresh-session/resources/scripts/test_refresh_session.py`: `test_main_profile_dispatch`,
  `test_parse_arguments_multi_targets`, `test_parse_arguments_profile_target`,
  `test_ping_profile_all_three_models_with_argon` and `test_ping_profile_success`

## Proposed Direction

- Give each file the autouse fixture `_isolated_host_env` from
  [`test_ltsp_harvester_pipeline.py`](../../tests/test_ltsp_harvester_pipeline.py). It points `HOME` and
  `REAL_HOME` at an empty temporary folder.
- Do not move the fixture to `tests/conftest.py`. By a reading of the tests, at least nine files commit with
  git and rely on the identity in the host's git configuration.
- `check_tasks.discover_antigravity_profiles` lists profiles through `agy_quota.REAL_HOME`, which is read at import
  time. A fixture that changes the environment later does not reach it. Read the home at call time instead.
- The six tests that need real folders should create them in the temporary home.

These are existing tests, so each change needs an `(amend)` bullet in the task contract, or must only add lines.

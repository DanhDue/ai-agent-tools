---
id: "task_01_host_isolation"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T16:06:23Z"
completedAt: "2026-12-25T16:06:23Z"
labels: ["feature", "security"]
order: "a01"
review_tier: "full"
---

# Task 01: Tests Do Not Read the Host

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

Three groups of tests read the machine they run on (Unit 7 of the spec). Two suites call the keychain tool of macOS, and a window then asks the user for a password. The dashboard tests read the agent pool of the user and fail when that pool is exhausted. The refresh-session tests fail on a machine without agent profiles.

1. **Guard**: a stand-in for `security` comes first on `PATH`, in pytest through `tests/conftest.py` and for every suite of `scripts/verify.sh`. A call fails the test or the suite.
2. **Pool**: `check_tasks.py` takes the home of the agent pool from `D3NEXUS_AGY_POOL_HOME` when it is set.
3. **Fixtures**: the tests that called the keychain tool bring a stand-in of their own, and the refresh-session tests build the two profiles that they need.
4. **Helpers**: `tests/rvi_support.py` holds what the suites of this epic share.

## Files

Allowed files:
- `scripts/verify.sh`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `tests/host_guard/security` (new)
- `tests/rvi_support.py` (new)
- `tests/test_rvi_host_guard_integration.py` (new)
- `tests/conftest.py` (amend) — the pool variable and the guard fixture belong to every pytest suite
- `tests/test_fpg_dashboard_sync.py` (amend) — its fixture sets the home of the agent pool as well
- `tests/test_tdp_pool_quota_sync.py` (amend) — one test gets a stand-in for the keychain tool, another one sets the home of the agent pool
- `tests/test_tasks_dashboard_pool_persona_e2e.py` (amend) — it sets the home of the agent pool
- `skills/audit-account-block/resources/scripts/test_audit_account_block.py` (amend) — one test gets a stand-in for the keychain tool
- `skills/refresh-session/resources/scripts/test_refresh_session.py` (amend) — it builds its own home with two profiles before the module is imported

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `scripts/agy_profile_pool.py`
- `tests/test_ghc_docs_and_rules.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The guard records the subcommand only. The other arguments can hold a password.
- The guard never starts the real tool. A test that needs an answer brings its own stand-in, which it puts before the guard on `PATH`.
- The guard fixture opens its log before the test and reads it through that descriptor, because some tests replace the file functions of Python.
- `_build_agy_pool_view` is the only place of the dashboard that asks for the pool without a home. The variable is read there and nowhere else.
- `refresh_session.py` reads the profiles when it is imported. Its test file therefore sets `REAL_HOME` before the import and gives it back in `tearDownModule`.
- The change of `run_suite` in `scripts/verify.sh` touches every suite. The Orchestrator has the whole file run once after this task (step 3 of the rollout). `tests/test_g4t_verify_flags.py` fails for a tracked suite that is not registered, so this task registers its own one.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/verify.sh`: imports of the inline Python program (`L486-L492`), a new folder for the guard logs behind `serial_suites` (`L979`), `run_suite` (`L980-L992`).
  - `skills/check-tasks/resources/scripts/check_tasks.py`: `_build_agy_pool_view` (`L6486-L6518`, one call of `pool_status`).
  - `tests/conftest.py`: `_aeh_host_state_isolation` (`L110-L120`) gets one line; the new fixture follows it.
  - `tests/test_fpg_dashboard_sync.py`: the fixture that sets the home (`L50-L68`).
  - `tests/test_tdp_pool_quota_sync.py`: `test_agy_quota_update_cached_profile_syncs_pool_leases` (`L169-L203`), `test_tasks_server_invalidates_warmup_cache_when_leases_mtime_changes` (`L206-L264`).
  - `tests/test_tasks_dashboard_pool_persona_e2e.py`: `test_tasks_dashboard_pool_quota_sync_and_persona_selector_e2e` (`L62-L594`, one line).
  - `skills/audit-account-block/resources/scripts/test_audit_account_block.py`: `test_audit_detects_and_remediates_missing_login_keychain_symlink` (`L324-L339`).
  - `skills/refresh-session/resources/scripts/test_refresh_session.py`: the import (`L18`), the function that cleans up behind the module (`L36-L47`) and the two tests that start a refresh with `check_profile_has_argon` or `subprocess.run` patched and rely on a login of the host.
- **Downstream Callers**: `_build_agy_pool_view` is called by the dashboard data of `check_tasks.py` and `tasks_server.py`. The two shared fixtures apply to every pytest suite of the repository; the full run after this task covers them. Suites that name the changed functions: the ones in the rows V3 and V4. Suites that run the changed code: `tests/test_fpg_dashboard_sync.py`, `tests/test_tdp_pool_quota_sync.py`, `tests/test_tasks_dashboard_pool_persona_e2e.py`, `tests/test_ghc_docs_and_rules.py`, `tests/test_check_tasks_cli.py`, `skills/audit-account-block/resources/scripts/test_audit_account_block.py`, `skills/refresh-session/resources/scripts/test_refresh_session.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-01, RVI-EC-01, RVI-ST-01, RVI-AR-01, RVI-FR-01, RVI-FR-02

```gherkin
Scenario: [RVI-HP-01] [Tier C - Integration] the two tests that called the keychain tool bring their own stand-in
Given the files "tests/test_tdp_pool_quota_sync.py" and "skills/audit-account-block/resources/scripts/test_audit_account_block.py", an empty temporary home, and the guard first on "PATH"
When each file runs in a process of its own, the first with pytest and the second with Python
Then both exit 0, and no log of the guard exists

Scenario: [RVI-EC-01] [Tier C - Integration] the refresh-session tests pass on a host without profiles
Given an empty temporary home
When "skills/refresh-session/resources/scripts/test_refresh_session.py" runs in a process of its own
Then it exits 0 with "Ran 48 tests" and "OK", and the temporary home is still empty

Scenario: [RVI-ST-01] [Tier C - Integration] the dashboard tests do not depend on the agent pool of the host
Given two outer homes, one empty and one whose ".d3nexus" describes a pool that is "exhausted"
When "tests/test_fpg_dashboard_sync.py" and "tests/test_tdp_pool_quota_sync.py" run with each home
Then the four runs exit 0 and report the same number of passed tests for each file

Scenario: [RVI-AR-01] [Tier C - Integration] no script of the kit goes around the guard
Given all tracked Python and shell files below "scripts/", "skills/" and "bin/", without test files
When the test searches them for "/usr/bin/security"
Then no file contains it

Scenario: [RVI-FR-01] [Tier C - Integration] a pytest test that calls the keychain tool fails
Given a copy of "tests/conftest.py" and "tests/host_guard/" in a temporary folder with one test that calls "security find-generic-password -w secret-value" and ignores the result, and one that replaces the file functions of Python and calls nothing
When pytest runs in that folder
Then the first test is reported as an error with "the test called the keychain tool of the host: security find-generic-password", the second passes, and "secret-value" stands nowhere in the output

Scenario: [RVI-FR-02] [Tier C - Integration] a unittest suite that calls the keychain tool fails in verify.sh
Given the function "run_suite" of "scripts/verify.sh" and a "unittest" file that calls "security find-generic-password", ignores the result and passes
When "run_suite" runs that file
Then the suite counts as failed, and its output contains "the suite called the keychain tool of the host"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_host_guard_integration.py::test_rvi_fr_02_a_unittest_suite_that_calls_the_keychain_tool_fails_in_verify_sh` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_host_guard_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_dashboard_sync.py tests/test_tdp_pool_quota_sync.py tests/test_tasks_dashboard_pool_persona_e2e.py tests/test_ghc_docs_and_rules.py tests/test_check_tasks_cli.py tests/test_g4t_verify_flags.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/audit-account-block/resources/scripts/test_audit_account_block.py skills/refresh-session/resources/scripts/test_refresh_session.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/check-tasks/resources/scripts/check_tasks.py tests/conftest.py tests/rvi_support.py tests/test_rvi_host_guard_integration.py tests/test_fpg_dashboard_sync.py tests/test_tdp_pool_quota_sync.py tests/test_tasks_dashboard_pool_persona_e2e.py skills/audit-account-block/resources/scripts/test_audit_account_block.py skills/refresh-session/resources/scripts/test_refresh_session.py && ruff format --check skills/check-tasks/resources/scripts/check_tasks.py tests/conftest.py tests/rvi_support.py tests/test_rvi_host_guard_integration.py tests/test_fpg_dashboard_sync.py tests/test_tdp_pool_quota_sync.py tests/test_tasks_dashboard_pool_persona_e2e.py && mypy --ignore-missing-imports --follow-imports=silent skills/check-tasks/resources/scripts/check_tasks.py tests/conftest.py tests/rvi_support.py tests/test_rvi_host_guard_integration.py tests/test_fpg_dashboard_sync.py tests/test_tdp_pool_quota_sync.py tests/test_tasks_dashboard_pool_persona_e2e.py skills/audit-account-block/resources/scripts/test_audit_account_block.py skills/refresh-session/resources/scripts/test_refresh_session.py && bash -n scripts/verify.sh && sh -n tests/host_guard/security` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-01.xml tests/test_rvi_host_guard_integration.py` | exit 0; results build/test-results/rvi-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`tests/host_guard/security`)**: an executable `sh` script. When `D3NEXUS_HOST_GUARD_LOG` is set, it appends the line `security <first argument>` to that file. It prints `host guard: a test called 'security <first argument>'; give the test its own stand-in` to stderr and exits `97`. It uses no argument behind the first one.
- **New contract (`tests/conftest.py`)**: `_aeh_host_state_isolation` also sets `D3NEXUS_AGY_POOL_HOME` to the folder `pool_home` below `host_state`, which does not exist. A new autouse fixture `_host_keychain_guard(monkeypatch, tmp_path_factory)` creates a log file with a unique name below `tmp_path_factory.getbasetemp()` with `os.open(log, os.O_CREAT | os.O_RDONLY, 0o600)`, sets `D3NEXUS_HOST_GUARD_LOG`, puts `tests/host_guard` first on `PATH`, and after the test reads at most 200 bytes through the descriptor. When a line is there, it calls `pytest.fail(f"the test called the keychain tool of the host: {first line}")`. The descriptor is closed in a `finally` block.
- **New contract (`run_suite` in `scripts/verify.sh`)**: a temporary folder `d3nexus-host-guard-*` for the logs is created before the first suite and removed with `atexit`. `run_suite` starts each suite with the absolute path of `tests/host_guard` first on `PATH` and `D3NEXUS_HOST_GUARD_LOG` set to `<folder>/<orig_idx>.log`. When that file exists afterwards, a return code `0` becomes `1`, and the captured stderr gets the line `host guard: <content of the log>: the suite called the keychain tool of the host`. The return value keeps its seven fields.
- **New contract (`SUITES` in `scripts/verify.sh`)**: behind the last entry of section `66` come the comment `# 67. Reviewer Isolation suites` and the tuple `("67", "pytest", "tests/test_rvi_host_guard_integration.py", 20, False)`. Task 11 adds the other ten.
- **New contract (`skills/check-tasks/resources/scripts/check_tasks.py`)**: `status = pool_mod.pool_status(os.environ.get("D3NEXUS_AGY_POOL_HOME") or None)`.
- **Source (`scripts/agy_profile_pool.py:2569`)**: `pool_status` takes the home as its first parameter and falls back to the real home of the user for `None`.
- **New contract (changed fixtures)**: the tests of the dashboard set `D3NEXUS_AGY_POOL_HOME` to the home that they already set as `HOME`. The two tests that called the keychain tool put a script `security` that exits `44` first on `PATH`. The refresh-session tests set `REAL_HOME` to a temporary home with the folders `antigravity_homes/danhdue` and `antigravity_homes/hau` before `import refresh_session  # noqa: E402`, and the two tests that relied on a login of the host replace `refresh_session.check_profile_auth_token` with a function that returns `True`. No assertion of these files changes.
- **New contract (`tests/rvi_support.py`)**: `KIT` (the root of the repository); `environment(tmp_path, **overrides) -> dict[str, str]`, the process environment without git variables, without `AGY_PROFILE`, `CLAUDECODE` and `CLAUDE_CODE_TMPDIR`, with `HOME` and `REAL_HOME` equal to `tmp_path/home`, and with a git configuration in that home that has an identity at `example.invalid`, no signing and the default branch `main`; `git(folder, *args)`; `repository(tmp_path) -> Path`, as `bdd_scenarios.md` describes it; `worktree(repo, name="demo", branch="epic/demo") -> Path`; `running(command, cwd, **options)`, a context manager that yields the process and ends it by its own process number; `until(condition, seconds=10)`, which polls and fails the test when the time is over; and `stub(folder, name, body) -> Path`, which writes an executable shell script. Processes that must be found by name or folder are ready when `until` sees them, not after a fixed time.
- **New contract (`RVI-FR-02`)**: the test takes the text of `run_suite` and of the lines it needs out of `scripts/verify.sh`, runs it with a list of one suite, and compares the return code and the output. It does not start the whole file. On the code before this task the suite passes, so the test fails.
- **New contract (`RVI-FR-01`)**: the copied folder gets the `conftest.py` and the `host_guard` folder in the same places below a temporary root, because the fixture finds the guard relative to its own file.
- **New contract (`RVI-ST-01`)**: the exhausted pool is written into the outer home as `.d3nexus/agy_profiles.json` and `.d3nexus/agy_profile_leases.json` with invented profile names. The test compares the numbers in front of `passed`.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_rvi_hp_01_...`) and in its docstring (`[RVI-HP-01] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] The two suites that called the keychain tool pass with their own stand-in and leave no log of the guard (V2) — exit 0; V2 6 passed (RVI-HP-01: pool suite 13 passed, audit suite 14 tests OK, no guard log); the unamended audit test called the guard twice
- [x] The refresh-session suite runs its 48 tests in an empty home and leaves it empty (V2, V4) — exit 0; "Ran 48 tests" and OK in an empty home that stayed empty (RVI-EC-01, V2 6 passed); V4 62 passed
- [x] The dashboard suites report the same number of passed tests with an empty and with an exhausted pool (V2) — exit 0; four runs exit 0 with equal counts per file (RVI-ST-01, V2 6 passed)
- [x] No tracked Python or shell file of the kit names `/usr/bin/security` (V2) — exit 0; no match in the tracked non-test Python and shell files below scripts/, skills/ and bin/ (RVI-AR-01, V2 6 passed)
- [x] A pytest test and a `unittest` suite that call the keychain tool fail, and the output holds the subcommand only (V2) — exit 0; the test errors with "security find-generic-password", the suite counts as failed with rc 1, "secret-value" is in no output (RVI-FR-01, RVI-FR-02; V1 on unpatched code: rc 0 instead of 1)
- [x] The suites of the dashboard, of the profile audit and of the refresh pass (V3, V4) — V3 exit 0, 78 passed in 6 files; V4 exit 0, 62 passed
- [x] The static checks pass on the files of this task (V5) — exit 0; ruff check, ruff format --check, mypy, bash -n and sh -n clean
- [x] The six assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-01.xml` (V6) — exit 0, 6 passed; build/test-results/rvi-task-01.xml written

## Dependencies & Blockers

- None

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

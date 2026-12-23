---
id: "task_01_keychain_secret_and_unlock_call_sites"
status: "done"
priority: "high"
assignee: null
epic: "account_exposure_hardening"
dueDate: null
created: "2026-12-24T02:10:00+07:00"
modified: "2026-12-23T21:00:43Z"
completedAt: "2026-12-23T21:00:43Z"
labels: ["feature", "security"]
order: "a01"
review_tier: "full"
---

# Task 01: One Source for the Keychain Password and Nine Unlock Call Sites

Epic: [account_exposure_hardening](../../epic/account_exposure_hardening/account_exposure_hardening.md)

## Requirement Analysis

Remove the keychain password from the tracked files and make one module the only place that knows where it comes from (Unit 1 of the spec, first half):

1. **`scripts/keychain_secret.py`**: reads `AGY_KEYCHAIN_PASS`, then the private file `<real home>/.d3nexus/keychain_pass`, and refuses a file that is a link, belongs to another user or is readable by group or others.
2. **One helper for every unlock**: the nine places in four scripts that run `security unlock-keychain` call `unlock_profile_keychain`. The model scan of `scripts/model_discovery.py`, which starts `agy models` right after the token check, calls it as well (`[SE-09]`). A secret read (`find-generic-password` with `-w` or `-g`) and a run of the `agy` CLI for a profile happen only after the helper returned `True` for a keychain file that exists.
3. **No literal left**: the three constants, the inline literal and the value quoted in the reference document are removed.
4. **Tests never reach the host**: `tests/conftest.py` sets a fixture password for every test under `tests/`, the files that run under `unittest` set it themselves, and three older suites whose fixture profile names are names of host profiles point `agy_quota.REAL_HOME` at a temporary folder.

## Files

Allowed files:
- `scripts/keychain_secret.py` (new)
- `scripts/agy_quota.py`
- `skills/refresh-session/resources/scripts/refresh_session.py`
- `skills/audit-account-block/resources/scripts/audit_account_block.py`
- `scripts/remediate_profiles.py`
- `scripts/model_discovery.py`
- `skills/audit-account-block/references/profile-isolation-and-remediation.md`
- `tests/conftest.py` (amend) — adds the autouse fixture that sets `AGY_KEYCHAIN_PASS` to a fixture value, so that the older suites, which record `security` commands, see a configured password and never read the private file of the host
- `skills/refresh-session/resources/scripts/test_refresh_session.py` (amend) — runs under `unittest` without `tests/conftest.py`; the module sets the same variable for its tests and restores the previous state afterwards. The one finding that `ruff check` reports on the file before this task is cleared
- `skills/audit-account-block/resources/scripts/test_audit_account_block.py` (amend) — same reason as the file above; two findings of `ruff check` are cleared
- `tests/test_asdl_account_block_and_companion_integration.py` (amend) — case 3 of `test_asdl_fr_01` sets the variable to an empty value and expects no unlock; with the file as a second source it also sets `REAL_HOME` to a folder under `tmp_path`. An assertion that expects the removed default value expects the value that the test configures
- `tests/test_agy_quota.py` (amend) — Section `"17"` of `scripts/verify.sh` runs it under `unittest` without `tests/conftest.py`, and its fixture profile names are names of host profiles, so three of its tests reach a keychain of the host; the module sets the fixture password and points `agy_quota.REAL_HOME` at a temporary folder for its tests, and restores both afterwards
- `tests/test_check_quota_dynamic_provider_tiers.py` (amend) — the helper `_build_dynamic_4provider_profiles` reaches a keychain of the host for the same reason while `subprocess.run` is not replaced; a module-scoped fixture points `agy_quota.REAL_HOME` at a temporary folder. The two findings that `mypy` reports on the file before this task are cleared
- `tests/test_cqra_quota_ui.py` (amend) — same reason as the file above, for the helper `_build_fixture_profiles`
- `tests/test_aeh_keychain_secret_integration.py` (new)

Read-only context:
- `.devtool/epic/account_exposure_hardening/account_exposure_hardening.md`
- `.devtool/epic/account_exposure_hardening/bdd_scenarios.md`
- `.devtool/epic/account_exposure_hardening/2026-12-24-account-exposure-hardening-design.md`
- `scripts/agy_profile_pool.py`
- `tests/test_cqra_quota_discovery.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The four scripts import the module by its plain name after they put the kit's `scripts/` folder on `sys.path`, so all of them share one module object and one "warned once" state.
- A probe on 2026-12-24 (HLD, Finding 2) ran the quota suites against a stand-in helper. It showed which older tests reach the helper for a keychain of the host, and that they pass and reach none once `agy_quota.REAL_HOME` is a temporary folder for the module. The three test files below are amended for that reason only; no assertion of them changes.
- A locked profile reuses the existing status `AUTH NEEDED` with the reason as its `error`. No new status value is added, so no consumer of the status changes (`[SE-01]`). The gate rests on the assumption recorded as LCD-1 in the HLD: the unlock command exits `0` for a keychain that is already unlocked. If a regression row shows a profile that returned quota before and now reports `keychain unlock failed` with a password configured, stop and report.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile folder: not in command output, not in the JSON summary, not in a commit message. A command that could show one is run with its output discarded or reduced to counts and `path:line`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/agy_quota.py`: `_derive_real_home` and the constant below it (`L768-L776`), `read_antigravity_oauth_record` (`L896-L945`), `probe_blocked_profile` (`L1514-L1560`), `check_profile_auth_token` (`L1715-L1728`), `fetch_quota_for_profile` (`L1807-L1850`), `execute_ping_profile` (`L5408-L5414`).
  - `skills/refresh-session/resources/scripts/refresh_session.py`: the constant (`L35-L36`), `check_profile_auth_token` (`L1296-L1307`), `ping_profile` (`L1692-L1704`), and the twelve `except` blocks that `ruff check` reports (`L53-L1544`).
  - `skills/audit-account-block/resources/scripts/audit_account_block.py`: the constant (`L100`), `_resolve_profile_primary_email` (`L411-L480`).
  - `scripts/remediate_profiles.py`: the import block (`L20-L24`), the keychain read (`L218-L236`), and the four findings of `ruff check` (`L47-L259`).
  - `scripts/model_discovery.py`: `_default_agy_scanner` (`L302-L345`).
  - `tests/test_agy_quota.py`: the module top (`L1-L20`).
  - `tests/test_check_quota_dynamic_provider_tiers.py`: the module top (`L1-L45`) and the two findings of the type checker (`L1179-L1180`, `L1934-L1935`).
  - `tests/test_cqra_quota_ui.py`: the module top (`L1-L50`).
  - `skills/refresh-session/resources/scripts/test_refresh_session.py`: the module top (`L1-L20`) and the nested `with` at `L735-L740`. `skills/audit-account-block/resources/scripts/test_audit_account_block.py`: the module top (`L1-L25`), the unused name at `L240-L241` and the nested `with` at `L354-L358`.
  - `skills/audit-account-block/references/profile-isolation-and-remediation.md`: Rule 2.3 (`L79-L86`), Step 3 (`L175-L190`).
  - `tests/test_asdl_account_block_and_companion_integration.py`: `test_asdl_fr_01` (`L917-L1050`).
- **Downstream Callers**: `scripts/dev_config.py quota-check`, `scripts/agy_profile_pool.py`, `skills/dev-implementation/resources/scripts/run_external_review.py` (all call the quota script); the suites `tests/test_agy_quota.py`, `tests/test_check_quota_dynamic_provider_tiers.py`, `tests/test_cqra_quota_discovery.py`, `tests/test_claude_quota.py`, `tests/test_cqra_refresh_session_argon.py`, `tests/test_asdl_account_block_and_companion_integration.py`, `skills/refresh-session/resources/scripts/test_refresh_session.py`, `skills/audit-account-block/resources/scripts/test_audit_account_block.py`; for the model scan `tests/test_tdp_model_discovery_and_bindings.py` and `tests/test_tasks_dashboard_pool_persona_e2e.py`; for the three amended suites also `tests/test_cqra_quota_ui.py` and `tests/test_kiro_quota.py`, which shares Section `"17"`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: AEH-HP-01, AEH-EC-01, AEH-ST-01, AEH-AR-01, AEH-FR-01

```gherkin
Scenario: [AEH-HP-01] [Tier C - Integration] the password is read from the private file and passed to one unlock call
Given the temporary home holds ".d3nexus/keychain_pass" with mode 600 and the single line "fixture-pass", "AGY_KEYCHAIN_PASS" is unset, and "security" is recorded with exit code 0
When "keychain_secret.read_keychain_pass()" and "keychain_secret.unlock_profile_keychain(<temporary home>/p.keychain-db)" run
Then the first call returns "fixture-pass", the second returns True, exactly one command is recorded, that command has the five elements "security", "unlock-keychain", "-p", the value "fixture-pass" and the keychain path in this order, and "keychain_secret.keychain_pass_path()" is a path under the temporary home

Scenario: [AEH-EC-01] [Tier C - Integration] a password file that is too open, a symbolic link or owned by another user is ignored with one warning
Given "AGY_KEYCHAIN_PASS" is unset and the temporary home holds ".d3nexus/keychain_pass" in one of three states: a regular file with mode 640, a symbolic link to a regular file with mode 600, or a regular file with mode 600 while "os.getuid" is replaced by a function that returns another user id
When "keychain_secret.read_keychain_pass()" runs twice in each state
Then every call returns the empty string, stderr holds exactly one line that starts with "warning: ignoring " for each state, and that line ends with "readable by group or others" for the first state, "not a regular file" for the second and "not owned by the current user" for the third

Scenario: [AEH-ST-01] [Tier C - Integration] the variable wins over the file, an empty variable falls back to the file, and no source gives the empty string
Given the temporary home holds ".d3nexus/keychain_pass" with mode 600 and the line "file-pass"
When "keychain_secret.read_keychain_pass()" runs with "AGY_KEYCHAIN_PASS" set to "env-pass", then with it set to the empty string, then after the file is deleted, and "keychain_secret.keychain_pass_path()" runs with "REAL_HOME" unset and "HOME" set to the temporary home
Then the three results are "env-pass", "file-pass" and the empty string, no line is written to stderr, and the path equals "<temporary home>/.d3nexus/keychain_pass"

Scenario: [AEH-AR-01] [Tier C - Integration] no script holds the password constant and every unlock goes through the helper
Given the files "scripts/agy_quota.py", "skills/refresh-session/resources/scripts/refresh_session.py", "skills/audit-account-block/resources/scripts/audit_account_block.py", "scripts/remediate_profiles.py" and "skills/audit-account-block/references/profile-isolation-and-remediation.md" of the repository
When their text is read
Then none of the five contains "KC_PASS", each of the four scripts contains "unlock_profile_keychain(" and none of them contains the quoted word "unlock-keychain", and the reference document contains "AGY_KEYCHAIN_PASS" and ".d3nexus/keychain_pass"

Scenario: [AEH-FR-01] [Tier C - Integration] a keychain that stays locked is not read and its profile is not handed to the agy CLI
Given the temporary home holds the regular file "antigravity_homes/prof_a/Library/Keychains/prof_a.keychain-db" and is set as "agy_quota.REAL_HOME", every command is recorded, and two cases: "AGY_KEYCHAIN_PASS" is unset and the temporary home holds no ".d3nexus/keychain_pass" while "security" exits 0; "AGY_KEYCHAIN_PASS" is set to "fixture-pass" while "security unlock-keychain" exits 1 and every other "security" command exits 0
When "agy_quota.read_antigravity_oauth_record('prof_a')", "agy_quota.fetch_quota_for_profile('prof_a')", "audit_account_block._resolve_profile_primary_email(<temporary home>/antigravity_homes/prof_a, 'prof_a')" and "model_discovery._default_agy_scanner('prof_a', real_home=<temporary home>)" run in each case
Then in both cases no recorded command contains both "find-generic-password" and one of "-w" and "-g", no recorded command starts with "agy_quota.AGY_BIN", the second call returns a mapping with "success" False and "status" "AUTH NEEDED", the third call returns None, and the fourth call raises RuntimeError whose text contains the "error" text of the same case; in the first case no recorded command contains "unlock-keychain", the "error" of the mapping is "keychain password not configured" and stderr holds exactly one line that starts with "warning: keychain password not configured"; in the second case the "error" is "keychain unlock failed"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_keychain_secret_integration.py::test_aeh_hp_01_password_file_feeds_one_unlock_call` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_keychain_secret_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_agy_quota.py tests/test_cqra_quota_discovery.py tests/test_cqra_quota_ui.py tests/test_kiro_quota.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_check_quota_dynamic_provider_tiers.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_account_block_and_companion_integration.py tests/test_claude_quota.py tests/test_cqra_refresh_session_argon.py tests/test_tdp_model_discovery_and_bindings.py tests/test_tasks_dashboard_pool_persona_e2e.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m unittest skills/refresh-session/resources/scripts/test_refresh_session.py` | exit 0 | — |
| V7 | REGRESSION | `python3 -m unittest skills/audit-account-block/resources/scripts/test_audit_account_block.py && env -u AGY_KEYCHAIN_PASS python3 -m unittest tests/test_agy_quota.py && env -u AGY_KEYCHAIN_PASS python3 -m unittest tests/test_kiro_quota.py` | exit 0 | — |
| V8 | TIER-B | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/audit-account-block/references/profile-isolation-and-remediation.md && ruff check scripts/keychain_secret.py scripts/agy_quota.py skills/refresh-session/resources/scripts/refresh_session.py skills/audit-account-block/resources/scripts/audit_account_block.py scripts/remediate_profiles.py scripts/model_discovery.py tests/conftest.py skills/refresh-session/resources/scripts/test_refresh_session.py skills/audit-account-block/resources/scripts/test_audit_account_block.py tests/test_asdl_account_block_and_companion_integration.py tests/test_agy_quota.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_cqra_quota_ui.py tests/test_aeh_keychain_secret_integration.py && ruff format --check scripts/keychain_secret.py scripts/model_discovery.py tests/conftest.py tests/test_asdl_account_block_and_companion_integration.py tests/test_agy_quota.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_cqra_quota_ui.py tests/test_aeh_keychain_secret_integration.py && mypy scripts/keychain_secret.py scripts/agy_quota.py skills/refresh-session/resources/scripts/refresh_session.py skills/audit-account-block/resources/scripts/audit_account_block.py scripts/remediate_profiles.py scripts/model_discovery.py tests/conftest.py skills/refresh-session/resources/scripts/test_refresh_session.py skills/audit-account-block/resources/scripts/test_audit_account_block.py tests/test_asdl_account_block_and_companion_integration.py tests/test_agy_quota.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_cqra_quota_ui.py tests/test_aeh_keychain_secret_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V9 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/aeh-task-01.xml tests/test_aeh_keychain_secret_integration.py` | exit 0; results build/test-results/aeh-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`scripts/keychain_secret.py`)**: standard library only.
  - `_WARNED: set[str] = set()`; a line is written to `sys.stderr` only when it is not yet in the set. `_reset_warnings() -> None` clears the set; it exists for tests, so that a test that asserts on a warning line does not depend on the tests that ran before it.
  - `real_home() -> str`: `os.environ.get("REAL_HOME") or os.path.expanduser("~")`, cut before `/antigravity_homes` when the value contains it (the rule of `_derive_real_home`, `scripts/agy_quota.py:768-771`).
  - `keychain_pass_path() -> Path`: `Path(real_home()) / ".d3nexus" / "keychain_pass"`.
  - `read_keychain_pass() -> str`: a non-empty `AGY_KEYCHAIN_PASS` is returned as it is. Otherwise the file is opened with `os.open(path, os.O_RDONLY | os.O_NOFOLLOW)`. `FileNotFoundError` gives `""` without a line. An `OSError` whose `errno` is `errno.ELOOP` (the path is a link) gives the reason `not a regular file`; any other `OSError` of the open call gives the reason `cannot be opened`. The three checks then read one `os.fstat(fd)` result of the opened descriptor and never the path, so the file that is checked is the file that is read: not `stat.S_ISREG(st_mode)` gives `not a regular file`; `st_uid != os.getuid()` gives `not owned by the current user`; `st_mode & 0o077` gives `readable by group or others`; the checks run in this order. The descriptor is closed in a `finally` block. A refused file gives `""` and the line `warning: ignoring <path>: <reason>`. An accepted file gives its first line without the line end (`""` for an empty file).
  - `unlock_profile_keychain(path: str | os.PathLike[str], *, timeout: float = 10.0) -> bool`: with no password it writes the line `warning: keychain password not configured (set AGY_KEYCHAIN_PASS or create <keychain_pass_path()>, chmod 600)`, runs nothing and returns `False`. Otherwise it calls `subprocess.run(["security", "unlock-keychain", "-p", password, str(path)], stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)` and returns `returncode == 0`. `OSError` and `subprocess.SubprocessError` give `False`. The call is made through the attribute `subprocess.run`, so a test that replaces it records the command.
  - `lock_reason() -> str`: `keychain password not configured` when `read_keychain_pass()` is empty, else `keychain unlock failed`.
- **New contract (import)**: `scripts/agy_quota.py` and `scripts/remediate_profiles.py` put their own folder on `sys.path` when it is absent; `skills/refresh-session/resources/scripts/refresh_session.py` and `skills/audit-account-block/resources/scripts/audit_account_block.py` put `Path(__file__).resolve().parents[4] / "scripts"` there. Each then runs `import keychain_secret  # noqa: E402` and calls `keychain_secret.unlock_profile_keychain(...)` and `keychain_secret.lock_reason()`.
- **Source (`scripts/agy_quota.py:774-775`, `skills/refresh-session/resources/scripts/refresh_session.py:35-36`, `skills/audit-account-block/resources/scripts/audit_account_block.py:100`)**: the line that assigns the password constant is deleted in each file. No name `KC_PASS` remains in the four scripts and in the reference document.
- **Source (`scripts/agy_quota.py:896-928`)**: in `read_antigravity_oauth_record`, the `-w` read runs only when `keychain_secret.unlock_profile_keychain(kc, timeout=2.0)` returned `True`; otherwise the function goes on to the two token files, as it does today after a failed read.
- **Source (`scripts/agy_quota.py:1548-1551`)**: in `probe_blocked_profile`, when the keychain file exists and the helper returns `False`, the function returns `{"profile": profile, "success": False, "status": "AUTH NEEDED", "is_auth_needed": True, "error": keychain_secret.lock_reason()}` (the shape of `L1534-L1540`) and runs no `agy` command.
- **Source (`scripts/agy_quota.py:1723-1727`, `skills/refresh-session/resources/scripts/refresh_session.py:1302-1306`)**: in both `check_profile_auth_token` functions the unlock becomes one call of the helper whose result is not used; the metadata read without `-w` stays and still decides the result.
- **Source (`scripts/agy_quota.py:1843-1846`)**: in `fetch_quota_for_profile`, when the keychain file exists and the helper returns `False`, the function returns `{"profile": profile, "success": False, "status": "AUTH NEEDED", "is_appeal": False, "duration": 0.05, "error": keychain_secret.lock_reason()}` (the shape of `L1834-L1841`) before it builds the environment or runs `agy`.
- **Source (`scripts/agy_quota.py:5408-5412`)**: in `execute_ping_profile`, the same condition returns `{"profile": profile, "success": False, "status": "AUTH NEEDED", "is_appeal": False, "duration_ms": 5, "error": keychain_secret.lock_reason()}` (the shape of `L5243-L5250`).
- **Source (`skills/refresh-session/resources/scripts/refresh_session.py:1692-1698`)**: in `ping_profile`, the same condition sets `result["status"] = "SKIPPED"` and `result["error"] = keychain_secret.lock_reason()` and returns `result`, as the block at `L1686-L1688` does.
- **Source (`skills/audit-account-block/resources/scripts/audit_account_block.py:445-460`)**: the lookup of the variable with the constant as default, the empty check and the `subprocess.run` unlock are replaced by `if not keychain_secret.unlock_profile_keychain(kc_path, timeout=2): return None`. The metadata read above it (`L433-L443`) and the secret reads below it are unchanged.
- **Source (`scripts/remediate_profiles.py:229-231`)**: the unlock with the inline literal becomes the helper call. The `-g` read runs only when the helper returned `True`; otherwise `raw_err` is the empty string and the block goes on as it does today when no payload is found.
- **Source (`scripts/model_discovery.py:318-332`)**: in `_default_agy_scanner`, after the token check and before `build_profile_cli_env`, the function builds `kc = Path(profile_dir) / "Library" / "Keychains" / f"{profile}.keychain-db"`. When `kc.is_file()` and `quota_mod.keychain_secret.unlock_profile_keychain(kc)` returns `False`, it raises `RuntimeError(f"Profile '{profile}' keychain is locked ({quota_mod.keychain_secret.lock_reason()}); skipping live scan")` and runs no `agy` command. The helper is reached through the attribute `keychain_secret` of the loaded quota module; `scripts/model_discovery.py` gains no import (`[SE-09]`).
- **Source (`skills/audit-account-block/references/profile-isolation-and-remediation.md:83`, `:181`)**: the shell example reads the password with `AGY_KEYCHAIN_PASS="${AGY_KEYCHAIN_PASS:-$(cat ~/.d3nexus/keychain_pass)}"` on the line before it and passes `"$AGY_KEYCHAIN_PASS"` after `-p`. The Python example takes the variable when it is set and otherwise the first line of `~/.d3nexus/keychain_pass`; the quoted default value is deleted. The document names both sources and says that the file must have mode `600`.
- **New contract (`tests/conftest.py`)**: one function-scoped autouse fixture `_aeh_host_state_isolation(monkeypatch)` runs `monkeypatch.setenv("AGY_KEYCHAIN_PASS", "fixture-keychain-secret")`. The value is an argument of that call; the file assigns no quoted literal to a name that ends with `kc_pass` or `keychain_pass`, which rule E2 of Task 05 would flag. Tasks 03 and 04 add one line each to the same fixture.
- **New contract (`skills/refresh-session/resources/scripts/test_refresh_session.py`, `skills/audit-account-block/resources/scripts/test_audit_account_block.py`)**: the module holds the fixture value in the name `_AEH_FIXTURE_SECRET`; `setUpModule` stores the previous value of the variable in the name `_AEH_PREVIOUS` and runs `os.environ["AGY_KEYCHAIN_PASS"] = _AEH_FIXTURE_SECRET`; `tearDownModule` restores it. Neither name ends with `kc_pass` or `keychain_pass`. No assertion of the two files changes.
- **New contract (`tests/test_agy_quota.py`)**: the same `setUpModule` and `tearDownModule` pair with the same two names. `setUpModule` also creates a folder with `tempfile.mkdtemp()`, stores `agy_quota.REAL_HOME` in the name `_AEH_PREVIOUS_HOME` and sets `agy_quota.REAL_HOME` to the folder; `tearDownModule` restores the attribute and removes the folder. No test body and no assertion of the file changes: the tests that build a path from `agy_quota.REAL_HOME` read the attribute when they run, and under an empty home no keychain of a fixture profile exists, so `test_execute_ping_profile_preserves_target_home_and_path`, which clears the environment, never reaches the helper.
- **New contract (`tests/test_check_quota_dynamic_provider_tiers.py`, `tests/test_cqra_quota_ui.py`)**: each file gains one fixture `_aeh_no_host_keychain(tmp_path_factory)` with `scope="module"` and `autouse=True`. It stores `agy_quota.REAL_HOME`, sets it to `str(tmp_path_factory.mktemp("aeh_real_home"))`, yields and restores the stored value. A test or fixture of the file that sets `agy_quota.REAL_HOME` itself keeps doing so. No assertion of the two files changes.
- **Source (`tests/test_check_quota_dynamic_provider_tiers.py:1179`, `:1934`)**: the `TIER-B` row runs `mypy` on every Allowed Python file, and this file fails it on `main` with two findings (`func-returns-value` at `L1179`, `list-item` at `L1934`). They are cleared with a correct annotation or by not using the result of a call that returns `None`; no assertion changes and no `type: ignore` without an error code is added.
- **Source (lint findings before this task)**: the `TIER-B` row runs `ruff check` on every Allowed Python file, and four of them fail it on `main`. The findings are cleared without a change of behaviour: in `skills/refresh-session/resources/scripts/refresh_session.py` the twelve `S110` findings (`L53`, `L138`, `L175`, `L240`, `L249`, `L275`, `L340`, `L429`, `L462`, `L489`, `L1527`, `L1544`) get the comment `# noqa: S110`, as `scripts/agy_quota.py` writes it; in `scripts/remediate_profiles.py` the three `F541` findings (`L47`, `L214`, `L259`) lose the `f` prefix and the `SIM114` finding (`L179`) is combined as `ruff` proposes; in `skills/audit-account-block/resources/scripts/test_audit_account_block.py` the unused name (`L240`, `F841`) is removed and the nested `with` (`L354`, `SIM117`) is joined; in `skills/refresh-session/resources/scripts/test_refresh_session.py` the nested `with` (`L735`, `SIM117`) is joined. `ruff format` is not run on these four files and on `scripts/agy_quota.py` and `skills/audit-account-block/resources/scripts/audit_account_block.py`, which do not pass `ruff format --check` on `main`.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_aeh_hp_0N_...`) and in its docstring (`[AEH-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`, and replaces `subprocess.run` by a recording function wherever a `security` or `agy` command could run. No test reads `~/.d3nexus/` of the host, runs the real `security` binary against a keychain, or prints a value of the host. No test file holds a text that rule E2 of Task 05 flags: a password of a test is held in a name that does not end with `kc_pass` or `keychain_pass` (for example `SECRET`), and a command list in an assertion names that variable after `-p` or `-o`, never a string literal. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.test`). A fixture of `tests/test_aeh_keychain_secret_integration.py` calls `keychain_secret._reset_warnings()` before each test and removes `AGY_KEYCHAIN_PASS` where the scenario says it is unset. `AEH-FR-01` sets `agy_quota.REAL_HOME` and replaces `agy_quota.wait_for_launch_lock` and `agy_quota.check_profile_appeal_status` by functions that return `None`; `agy_quota.AGY_BIN` is the first element of an `agy` command. `AEH-AR-01` reads the five files as text. The suite loads `audit_account_block` from its path under the module name `audit_account_block`. For the fourth call of `AEH-FR-01` the suite imports `model_discovery` from `scripts/`; the scan needs no more than the folder `antigravity_homes/prof_a` of the scenario, and the recorded `security` commands of the scenario make the token check pass.

## Definition of Done

- [x] `scripts/keychain_secret.py` reads the variable, then the private file, and refuses a link, a foreign owner and an open mode with one warning line each (V2) — V2 exit 0, 6 passed
- [x] The nine call sites use the helper; a keychain that stays locked is not read with `-w` or `-g` and its profile is not handed to the `agy` CLI (V2, V3, V4, V5) — V2 exit 0, 6 passed; V3 75 passed; V4 30 passed; V5 102 passed
- [x] The model scan raises with the reason for a keychain that stays locked and runs no `agy` command; the three older suites pass under `pytest`, and `tests/test_agy_quota.py` and `tests/test_kiro_quota.py` pass under `unittest` with no password in the environment (V2, V3, V4, V5, V7) — V2 6 passed; V3 75 passed; V4 30 passed; V5 102 passed; V7 exit 0
- [x] No constant, inline literal or quoted value of the password remains in the four scripts and the reference document (V2) — V2 exit 0, AEH-AR-01 passed; by-value scan of the working tree: 0 files hold it
- [x] The older suites pass with the fixture password and without a change to their assertions, other than the one named for `tests/test_asdl_account_block_and_companion_integration.py` (V3, V4, V5, V6, V7) — V3 75 passed; V4 30 passed; V5 102 passed; V6 exit 0; V7 exit 0
- [x] The document check passes; `ruff check` and `mypy` pass on every Allowed Python file, and `ruff format --check` on the files that passed it before this task (V8) — V8 exit 0, document check 0 findings, ruff and mypy clean on 14 files
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/aeh-task-01.xml` (V9) — V9 exit 0, 6 passed (five scenarios, AEH-FR-01 in two cases), report written

## Dependencies & Blockers

- Blocked by: none

## References & Rollback

- Reference HLD: [account_exposure_hardening.md](../../epic/account_exposure_hardening/account_exposure_hardening.md)
- Reference BDD: [bdd_scenarios.md](../../epic/account_exposure_hardening/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch. It must not be reverted after `d3nexus keychain-rotate --apply` ran on a machine, because the revert restores the old literal.

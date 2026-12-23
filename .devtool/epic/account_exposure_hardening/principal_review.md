# Principal Review: account_exposure_hardening

## Round 1

- **Date**: 2026-12-23T20:04:52Z
- **SHA**: 20a6baab997ac7eb90966accf9055bbe897c3933
- **Base**: main
- **CLI**: agy
- **Profile**: pool
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: google
- **Skipped**: 14 agy pool profiles (13 disabled, 1 quota)
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: Unenumerated callers, frozen import-time paths, and unittest/pinned-test mismatches break locked-keychain isolation, host-state test hermeticity, rule E2 coverage of the fifth historical leak, and two registered regression suites.
- **Raw log**: `build/reviews/account_exposure_hardening_principal_round1_20a6baa.raw.log`

### Red-Team Top-3 Risks

1. `scripts/model_discovery.py:322-333` (`_default_agy_scanner`) trusts metadata-only `check_profile_auth_token` and spawns `agy models` on a locked profile keychain without calling `unlock_profile_keychain`, triggering macOS password modals.
2. `tests/test_agy_quota.py:1185-1208` (`clear=True` env wipe without `REAL_HOME` patch) and `scripts/verify.sh:645-646` (`unittest` runner skipping `tests/conftest.py`), together with `refresh_session.py:534,1336` freezing `_DASHBOARD_HTML_CANDIDATES` at import time, breach host `~/.d3nexus/` isolation or fail `task_01`/`task_03` regression gates.
3. `task_06` mandates an invalid assertion edit on `tests/test_mrtr_cross_family_routing_integration.py:532` (which records `agy/default`, not a pool profile) while omitting `tests/test_erif_runner_isolation_and_preflight_integration.py:1244` (which pins raw `agy/p1:` in `principal_review.md`), and rule E2 misses the `os.environ.get('AGY_KEYCHAIN_PASS', '<literal>')` spelling at `profile-isolation-and-remediation.md:181`.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/account_exposure_hardening/task_01_keychain_secret_and_unlock_call_sites.md:## Files & ## Decisions Already Made | `scripts/agy_quota.py:1715-1728` (`check_profile_auth_token`) ignores `unlock_profile_keychain`'s return value and returns `True` from unencrypted keychain metadata even when locked, while `scripts/model_discovery.py:322-333` (`_default_agy_scanner`) checks only `quota_mod.check_profile_auth_token(profile)` before running `quota_mod._query_agy_models_stdout` (`[AGY_BIN, "models"]`), handing a locked profile keychain to the `agy` CLI in violation of HLD Goal 1 and Module Contract 2. Proposed: Add `scripts/model_discovery.py` to `task_01` `Allowed files` (with `tests/test_tdp_model_discovery_and_bindings.py` in `REGRESSION` and `scripts/model_discovery.py` in `TIER-B`), gate `_default_agy_scanner` so that if `<profile_dir>/Library/Keychains/<profile>.keychain-db` is a file and `keychain_secret.unlock_profile_keychain(kc)` returns `False` it raises `RuntimeError` with `keychain_secret.lock_reason()` before invoking `_query_agy_models_stdout`, and record this call site in `account_exposure_hardening.md` `## Feature Maintenance Map` and `## Module Contracts and Interfaces` item 2. | fixed in 08bf6b59 |
| 2 | Important | .devtool/epic/account_exposure_hardening/task_01_keychain_secret_and_unlock_call_sites.md:## Files, ## Verification & ## Decisions Already Made | `tests/test_agy_quota.py:1185-1208` (`test_execute_ping_profile_preserves_target_home_and_path`) wipes `os.environ` via `patch.dict("os.environ", dirty_env, clear=True)` with `HOME="/Users/testuser"` without patching `agy_quota.REAL_HOME`, so `unlock_profile_keychain` returns `False` when the host keychain file exists and fails `self.assertTrue(res.get("success"))` in `V3` outside `Allowed files`; moreover, `scripts/verify.sh:645-646` runs `tests/test_kiro_quota.py` and `tests/test_agy_quota.py` via `unittest` (which never loads `tests/conftest.py`), leaving `AGY_KEYCHAIN_PASS` and `D3NEXUS_QUOTA_STATE_DIR` unset during Gate 4 and reading live `~/.d3nexus/` host files. Proposed: Add `tests/test_agy_quota.py` to `task_01` `Allowed files` (and `TIER-B`), add `setUpModule`/`tearDownModule` env isolation for `AGY_KEYCHAIN_PASS` (and patch `agy_quota.REAL_HOME` to a mock path or include `AGY_KEYCHAIN_PASS` in `dirty_env` at `tests/test_agy_quota.py:1186-1206`), add `D3NEXUS_QUOTA_STATE_DIR` / `AGY_KEYCHAIN_PASS` `setUpModule`/`tearDownModule` isolation to `tests/test_agy_quota.py` and `tests/test_kiro_quota.py` in `task_03` (or switch Section `"17"` in `scripts/verify.sh` to `"pytest"` in `task_06`), and update `account_exposure_hardening.md` Finding 2 and `## Verification Environment`. | fixed in 08bf6b59 |
| 3 | Important | .devtool/epic/account_exposure_hardening/task_03_dashboard_state_outside_the_repository.md:## Impact Analysis & Blast Radius & ## Decisions Already Made | (1) `skills/refresh-session/resources/scripts/refresh_session.py:534` freezes `_DASHBOARD_HTML_CANDIDATES = _default_dashboard_html_candidates()` at module import time and `_get_cached_profile_argon_mode` (`L1332-1350`) iterates `_DASHBOARD_HTML_CANDIDATES`, so editing only `_default_dashboard_html_candidates` (`L519-527`) ignores per-test `D3NEXUS_QUOTA_STATE_DIR` values set after import (`[SE-08]`) and `REAL_HOME_DIR` updates; (2) `_write_dashboard_state` (`L130`) does not specify deriving write targets from `get_dashboard_html_path()` and `dashboard_cache_path()`, which breaks `tests/test_cqra_quota_discovery.py:116,450,563,577,603,951,993` (`V3`, outside `Allowed files`) where only `get_dashboard_html_path` is monkeypatched while `conftest.py` sets `D3NEXUS_QUOTA_STATE_DIR`. Proposed: In `task_03` (and `account_exposure_hardening.md` Module Contracts 4–5), specify that `refresh_session._get_cached_profile_argon_mode` (`L1332-1350`) calls `_default_dashboard_html_candidates()` dynamically whenever `_DASHBOARD_HTML_CANDIDATES` has not been overridden from its import-time value (and assert `refresh_session.check_profile_has_argon("prof_a")` in `AEH-HP-03`), and specify that `_write_dashboard_state` derives `html_path = get_dashboard_html_path()`, `cache_path = dashboard_cache_path()`, and `folder = html_path.parent`. | fixed in 08bf6b59 |
| 4 | Important | .devtool/epic/account_exposure_hardening/account_exposure_hardening.md:## Module Contracts and Interfaces (item 8) & ## Least-Confident Decisions (LCD-3) | `LCD-3` claims all five historical password occurrences match E2 spellings (a)–(c), which fails on `skills/audit-account-block/references/profile-isolation-and-remediation.md:181` (`kc_pass = os.environ.get('AGY_KEYCHAIN_PASS', '<literal>')`), and `AEH-EC-05` (`bdd_scenarios.md:71`, `task_05:71`) writes sample 2 (`security set-keychain-password` with an unquoted literal after `-o`) without a trailing token even though E2(a) (`HLD:227`, `task_05:120`) requires whitespace and a trailing non-space character after the value. Proposed: Extend rule E2 in `account_exposure_hardening.md` (item 8 and `LCD-3`), `bdd_scenarios.md` (`AEH-EC-05`), and `task_05_exposure_check_and_allowlist.md` (`## Decisions Already Made`) to also flag `os.environ.get(<key>, <literal>)` and `os.getenv(<key>, <literal>)` when `<key>` ends with `kc_pass` or `keychain_pass` (case-insensitive) and `<literal>` is a non-empty quoted literal not starting with `$`, `<`, or `{` (keeping 1-arg `os.environ.get` unflagged), and specify a trailing token for sample 2 in `AEH-EC-05` (e.g. `with an unquoted literal after "-o" and "-p $NEW" after it`). | fixed in 08bf6b59 |
| 5 | Important | .devtool/epic/account_exposure_hardening/task_06_review_records_section63_and_acceptance.md:## Files, ## Verification & ## Decisions Already Made | `task_06` (`L39`, `L143`) and `account_exposure_hardening.md` (`L273`) instruct changing `tests/test_mrtr_cross_family_routing_integration.py:532` to assert `"agy pool profile"` and `"agy/" not in skipped_lines[0]`, but `test_mrtr_ec_02` (`L354-359`, `L478-534`) runs with `AGY_PROFILE=""` and no pool so `run_external_review.py:6465` emits `agy/default: FAILED at runtime (...)` which `summarise_skipped_ledger` leaves unchanged (causing `V3` to fail); meanwhile `tests/test_erif_runner_isolation_and_preflight_integration.py:1244` (Section `"53"`, omitted from `task_06`) asserts `"agy/p1: FAILED at runtime (quota:" in pr_text` on `principal_review.md` and will fail once pool entries are summarised. Proposed: Remove `tests/test_mrtr_cross_family_routing_integration.py` from `task_06` `Allowed files` (keeping it unedited in `V3` `REGRESSION`), add `tests/test_erif_runner_isolation_and_preflight_integration.py` to `task_06` `Allowed files`, `V3` `REGRESSION`, and `V10` `TIER-B` (`ruff check`, `ruff format --check`, `mypy`) to update `L1244` to assert `"1 agy pool profile (1 quota)" in pr_text` (plus `"agy/p1: FAILED at runtime (quota:"` in `build/reviews/*.candidates.log`), and update `account_exposure_hardening.md` `## Impact Analysis`. | fixed in 08bf6b59 |

Raw output:

```text
Position: concerns
Strongest-Objection: Unenumerated callers, frozen import-time paths, and unittest/pinned-test mismatches break locked-keychain isolation, host-state test hermeticity, rule E2 coverage of the fifth historical leak, and two registered regression suites.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-23T20:32:06Z
- **SHA**: 9201fc1045458a7c9e08f91432c42607c51cec25
- **Base**: main
- **CLI**: agy
- **Profile**: pool
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: PASS
- **Family**: google
- **Skipped**: 16 agy pool profiles (13 disabled, 3 quota)
- **Kind**: principal
- **Scope**: delta from round 1 (20a6baa)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/account_exposure_hardening_principal_round2_9201fc1.raw.log`

### Red-Team Top-3 Risks

1. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Position: approve
Strongest-Objection: none
Verdict: PASS
```

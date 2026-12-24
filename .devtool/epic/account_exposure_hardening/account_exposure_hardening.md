# Account Exposure Hardening High-Level Design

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

- **Epic name**: `account_exposure_hardening`
- **Status**: In Progress
- **PIC**: `danhdue`
- **Target release**: `d3nexus` `v1.48.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Account Exposure Hardening Design](2026-12-24-account-exposure-hardening-design.md)
- **Change kind**: feature
- **Design model**: `claude-fable-5-2`

## Background

The repository is public. The source spec checked five kinds of host data in its tracked files against `main`:

1. **A credential**. The password that unlocks every profile keychain is a literal in four scripts and one reference document, and stays in the history.
2. **A live cache**. The quota dashboard page is a tracked file that every refresh rewrites with the status and the address of each account. The committed copy holds 30 entries.
3. **Real addresses as fixtures**. Tests, skill documents and epic records use real account addresses, and the audit script compares against one of them in its logic.
4. **No check**. The release of `1.47.0` pushed new addresses after a manual scan (observation `#2511`).
5. **Host inventory in review records**. A record that skipped pool profiles lists them by name (observation `#2520`).

Role 1.0 approved Gate 1 on 2026-12-24 with decisions D1 to D6 as recommended, and asked for three verifications before any code. Their results are in [Findings Verified Before Design](#findings-verified-before-design).

## Goals and Non-Goals

### Goals

1. **One source for the keychain password**: `scripts/keychain_secret.py` reads `AGY_KEYCHAIN_PASS`, then the private file `~/.d3nexus/keychain_pass`. Every unlock goes through its helper. At each of those sites, and at the model scan that follows the token check, a profile whose keychain stays locked is neither read nor handed to the `agy` CLI.
2. **A rotation command**: `d3nexus keychain-rotate`, a dry run by default, safe to run a second time after a partial run.
3. **Dashboard state outside the repository**: the tracked page is a template with an empty data block; the cache and the rendered page live in `~/.d3nexus/quota_dashboard/`.
4. **No account address at `HEAD`**: every address in a tracked file is on a reserved domain; the host owner's address comes from `AGY_HOST_EMAIL` or `~/.d3nexus/host_email`.
5. **A check that keeps them out**: `d3nexus check-exposure` with rules E1, E2 and E3, run by `scripts/verify.sh` through a registered suite.
6. **Review records without pool profile names**: counts per reason in `Skipped`, `default` or `pool` in `Profile`, the names in a git-ignored log.

### Non-Goals

- No rewrite of the git history and no force-push.
- No run of `d3nexus keychain-rotate --apply` by an agent; Role 1.0 runs it.
- No hiding of the password from the process list while `security` runs.
- No change to the open part of observation `#2528` (the copy of a profile's Claude credential into the host keychain, the kit's own token refresh).
- No replacement of profile directory names that tracked files already hold, including the owner profile name that product code compares against. Rule E3 counts them, and a backlog card records the work.
- No change to records of reviews that already ran.
- No check of what an `agy` worker changed after a run (dispatch epic).
- No change to the markup or the behaviour of the tasks dashboard; one function of its server reads the quota cache from the new place (`[SE-03]`).
- No change to `scripts/release.sh`, which keeps its own list of files that a release leaves alone.
- No detection of a password that a file holds in a form other than the four of rule E2.
- No gate on the launchers that start the `agy` CLI for a profile and never unlocked a keychain (`scripts/agy_dispatch.py` and the reviewer launch of `run_external_review.py`); they keep their behaviour.

## Findings Verified Before Design

### Finding 1: No Parser Depends on a Profile Name in a Review Record

- The field `Profile` is written by the nested `_finish_verdict` (`skills/dev-implementation/resources/scripts/run_external_review.py:5975-5979`), popped by `record_round` (`:9075-9083`) and printed by `format_triage_header` (`:3576-3577`), which is called at `:9146-9155` and at `:10168-10177`. The reader at `:10176` passes the stored value to that header and does nothing else with it.
- The field `Skipped` is written by the nested `_populate_verdict_meta` (`:6018-6019`). The only code that reads it back is the ad-hoc path of `_finish_verdict` (`:5950-5955`), which splits it on `;` to print `## Skipped Candidates` on the terminal.
- No other Python file of the kit reads either field. The Auto-Triage step reads verdicts and findings, not these two fields.
- Result: `Profile` becomes `default` or `pool` and `Skipped` becomes a summary without a change to any parser. The ad-hoc path takes the full list from a variable of the candidate walk, not from the summary.

### Finding 2: Tests That Record `security` for the Quota Script

Nine tests replace `subprocess.run` and let a profile keychain be unlocked:

| File | Test | What it needs after this epic |
| :--- | :--- | :--- |
| `tests/test_agy_quota.py` | `test_fetch_quota_for_profile_runs_agy_with_fallback_oauth_token` | A configured password; no assertion changes. |
| `tests/test_check_quota_dynamic_provider_tiers.py` | `test_antigravity_tier_and_priority_matrix`, `test_dynamic_google_oauth_license_and_vscdb_discovery` | A configured password; the second returns a secret for `-w`, which is read only after an unlock that succeeded. |
| `tests/test_cqra_quota_discovery.py` | `test_cqra_hp_01_…`, `test_cqra_hp_02_…`, `test_cqra_st_01_…`, `test_cqra_ar_01_…`, `test_cqra_fr_01_…`, `test_execute_ping_profile_cold_and_stale_cache_runs_agy_models_once` | A configured password; no assertion changes. |

- No test names the constant, and only `tests/test_asdl_account_block_and_companion_integration.py` asserts on an unlock command (`:948-949`, `:960`, `:981`, `:1023`, `:1045`). Those assertions hold with the helper, which keeps `-p` in the command.
- An autouse fixture in `tests/conftest.py` sets `AGY_KEYCHAIN_PASS` to a fixture value for every test under `tests/`, so the nine tests need no edit and no test reads the private file of the host. The `unittest` files, which run without that fixture, set the same variable for their module.
- One assertion changes its setup: case 3 of `test_asdl_fr_01` (`tests/test_asdl_account_block_and_companion_integration.py:994-1010`) sets the variable to an empty value and expects no unlock. With the file as a second source it also sets `REAL_HOME` to a temporary folder.
- `tests/test_tdp_model_discovery_and_bindings.py:476` asserts that no `security` call happens; it is unaffected.
- A probe on 2026-12-24 confirmed and extended this list. It ran the 23 suites that name `agy_quota` or `refresh_session`, and the suite of the audit script, on a copy of the tree in which the nine sites call a stand-in helper that records each call and never runs `security`:
  - With a fixture password, three suites reach the helper for a keychain of the host while `subprocess.run` is not replaced, because their fixture profile names are names of host profiles and `agy_quota.REAL_HOME` is the home of the host: `test_format_profile_without_argon_group_has_argon_false` in `tests/test_agy_quota.py`, the helper `_build_dynamic_4provider_profiles` in `tests/test_check_quota_dynamic_provider_tiers.py` and the helper `_build_fixture_profiles` in `tests/test_cqra_quota_ui.py`, all through `format_profile_for_dashboard`. On `main` these tests run the real `security` binary on a host keychain; with the fixture password they would try a wrong password on it.
  - `test_execute_ping_profile_preserves_target_home_and_path` in `tests/test_agy_quota.py` clears the environment and fails on a host that has the keychain of its fixture profile.
  - Without a password, which is how Sections `"16"` and `"17"` of `scripts/verify.sh` run their files under `unittest`, two tests of `tests/test_agy_quota.py` and two of `test_refresh_session.py` fail. The suite of the audit script never reaches the helper.
  - With `agy_quota.REAL_HOME` set to an empty temporary folder for the module, the three suites pass (32, 30 and 10 tests) and reach no keychain of the host. `task_01` makes that the setup of the three files.
  - Five tests of `test_refresh_session.py` need profile folders of the host and fail on a host without them; that is the state of `main` and is not changed here.

### Finding 3: The Allowlist of Rule E1

A scan of `HEAD` (file names and counts only) found 165 address-shaped tokens outside the reserved domains in 23 files, and two in one document in Vietnamese. All are account or vendor addresses that Task 03 and Task 04 remove. No SSH remote and no package scope is shaped like an address. The tokens that are public by nature are:

| Entry | Kind | Where |
| :--- | :--- | :--- |
| `example.com`, `example.net`, `example.org` | domain | fixtures |
| `.example`, `.internal`, `.invalid`, `.local`, `.localhost`, `.test` | suffix | fixtures, a connection string in a test |
| `abc123@o1.ingest.sentry.io` | exact | `skills/security-audit/SKILL.md` |
| `n@pytest.mark.skip`, `n@router.post` | exact | a decorator after an escaped newline in two tests and two evidence files |

The product code composes a fallback address from a profile name and a mail domain (`scripts/agy_quota.py:1057`, `:4691`; `audit_account_block.py:1231`). That text has no local part before the `@` in the file, so rule E1 does not match it, and a test that asserts the fallback composes it the same way.

### Finding 4: Four Readers of the Dashboard Cache

Found while grounding Unit 2; the spec names one reader.

- `scripts/agy_quota.py` reads and writes the data block of the page (`load_cached_profiles`, `_peek_cached_profile`, `update_cached_profile`).
- `skills/check-tasks/resources/scripts/tasks_server.py:250-308`, `scripts/model_discovery.py:137-176` and `skills/refresh-session/resources/scripts/refresh_session.py:519-527`, `:1332-1350` each parse the same block out of the tracked page.
- The rendered page keeps the block in the same form, so the three other readers change only the path they read (`[SE-03]`).

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1["Wave 1 (task_01)"]
        SECRET["scripts/keychain_secret.py: read_keychain_pass, unlock_profile_keychain"]
        SITES["nine unlock call sites in four scripts"]
    end

    subgraph W2["Wave 2 (task_02, task_03)"]
        ROTATE["scripts/keychain_rotate.py + bin/d3nexus: keychain-rotate"]
        STATE["agy_quota.py: template, cache and rendered page under the home folder"]
        READERS["tasks_server.py, model_discovery.py, refresh_session.py: read the rendered page"]
    end

    subgraph W3["Wave 3 (task_04)"]
        ADDR["addresses at HEAD replaced by value"]
        HOST["audit_account_block.py: host_email, host_email_notice"]
    end

    subgraph W4["Wave 4 (task_05)"]
        CHECK["scripts/check_exposure.py + exposure_allowlist.json + bin/d3nexus: check-exposure"]
    end

    subgraph W5["Wave 5 (task_06)"]
        RECORD["run_external_review.py: summary in Skipped, label in Profile, candidates log"]
        V63["scripts/verify.sh Section 63 + CHANGELOG"]
    end

    SECRET --> SITES
    SITES --> ROTATE
    SITES --> STATE
    STATE --> READERS
    READERS --> ADDR
    SITES --> HOST
    ADDR --> CHECK
    HOST --> CHECK
    ROTATE --> CHECK
    CHECK --> RECORD
    RECORD --> V63
```

One quota refresh after this epic:

```mermaid
sequenceDiagram
    participant Q as agy_quota.py
    participant K as keychain_secret.py
    participant S as security
    participant H as home folder state
    participant T as tracked template
    Q->>K: unlock_profile_keychain(path)
    K->>K: AGY_KEYCHAIN_PASS, then keychain_pass (owner, mode, no link)
    alt password found
        K->>S: unlock-keychain
        S-->>K: exit code
    else no password
        K-->>Q: False, one warning per process
    end
    Q->>Q: locked keychain, AUTH NEEDED, no secret read and no agy run
    Q->>H: profiles.json (600), then the rendered page (600)
    T-->>Q: template text, read only
```

## Feature Maintenance Map

| Subsystem | Canonical Entry Point | Key Functions / Rules |
|---|---|---|
| Keychain password | `scripts/keychain_secret.py` | `real_home`, `keychain_pass_path`, `read_keychain_pass`, `unlock_profile_keychain`, `lock_reason`; the only module that knows where the password comes from |
| Unlock call sites | `scripts/agy_quota.py`, `skills/refresh-session/resources/scripts/refresh_session.py`, `skills/audit-account-block/resources/scripts/audit_account_block.py`, `scripts/remediate_profiles.py` | nine calls of `unlock_profile_keychain`; no script holds the word `unlock-keychain`; `scripts/model_discovery.py` calls the helper before its model scan (`_default_agy_scanner`) |
| Rotation | `scripts/keychain_rotate.py`, `bin/d3nexus` | `main`, `prompt_password`; `d3nexus keychain-rotate [--apply] [--verbose]` |
| Dashboard state | `scripts/agy_quota.py` | `dashboard_template_path`, `dashboard_state_dir`, `get_dashboard_html_path`, `dashboard_cache_path`, `read_dashboard_cache`, `render_dashboard_html`, `_write_dashboard_state`; `check-quota --render-dashboard`; `D3NEXUS_QUOTA_STATE_DIR` |
| Other cache readers | `tasks_server.py`, `scripts/model_discovery.py`, `refresh_session.py` | `_find_quota_dashboard_html`, `_quota_dashboard_html_path`, `_default_dashboard_html_candidates` |
| Clean-tree list | `scripts/_bookkeeping_paths.py` | `ALWAYS_EXEMPT` |
| Host address | `audit_account_block.py` | `host_email`, `host_email_notice` |
| Exposure check | `scripts/check_exposure.py`, `scripts/exposure_allowlist.json`, `bin/d3nexus` | rules E1, E2, E3; `d3nexus check-exposure [--root] [--allowlist] [--mirrors]` |
| Review record | `skills/dev-implementation/resources/scripts/run_external_review.py` | `summarise_skipped_ledger`, `record_profile_label`, `write_candidate_log` |
| CI registry | `scripts/verify.sh` | Section `"63"` entries in `SUITES` |

Troubleshooting: when a profile shows `AUTH NEEDED` with the text `keychain password not configured`, read the warning line that the same run wrote on stderr. It names either the missing password or the reason why the private file was ignored (owner, mode, link). The text `keychain unlock failed` means that the password is configured and the keychain refused it; `d3nexus keychain-rotate` without `--apply` counts the keychains, and a run with `--apply` reports the ones that fail.

## Module Contracts and Interfaces

1. **`scripts/keychain_secret.py`** (stdlib only):
   - `real_home() -> str`: `REAL_HOME`, else the user's home folder, cut before `/antigravity_homes` when the value contains it (the rule of `_derive_real_home`, `scripts/agy_quota.py:768-771`).
   - `keychain_pass_path() -> Path`: `<real home>/.d3nexus/keychain_pass`.
   - `read_keychain_pass() -> str`: a non-empty `AGY_KEYCHAIN_PASS` wins. Otherwise the file is opened with `O_NOFOLLOW` and `O_NONBLOCK`; a missing file gives the empty string without a message. A link (the open call fails with `ELOOP`) or a non-regular file, a file of another user, and a file with any group or other permission bit are ignored with one line `warning: ignoring <path>: <reason>` on stderr, once per process for each line. The reasons are `not a regular file`, `not owned by the current user` and `readable by group or others`, checked in this order on one `fstat` result of the opened descriptor, never on the path; any other failure of the open call gives the reason `cannot be opened`. A helper for tests clears the once-per-process state. The value is the first line without its line end.
   - `unlock_profile_keychain(path, *, timeout: float = 10.0) -> bool`: without a password it writes one line `warning: keychain password not configured (set AGY_KEYCHAIN_PASS or create <path>, chmod 600)` on stderr, once per process, calls nothing and returns `False`. Otherwise it runs `security` with the five arguments `security`, `unlock-keychain`, `-p`, the password and the keychain path, with `stdin` closed, and returns whether the exit code is `0`. An `OSError` or a timeout gives `False`.
   - `lock_reason() -> str`: `keychain password not configured` without a password, else `keychain unlock failed`.
2. **Unlock call sites**: a secret read (`find-generic-password` with `-w` or `-g`) and a run of the `agy` CLI for a profile happen only after the helper returned `True` for a keychain file that exists. A metadata read without `-w` and `-g` needs no unlock and stays. A profile that stays locked is reported with the existing status `AUTH NEEDED` (quota, probe and ping) or `SKIPPED` (session refresh), and its `error` is the text of `lock_reason()`. No new status value is added, so the dashboard filters, the type file `scripts/types/quota_dashboard.types.ts` and the code that keeps cached model data for an `AUTH NEEDED` entry apply unchanged. `check_profile_auth_token` does not use the result of the helper, and one caller starts the `agy` CLI right after it: `_default_agy_scanner` of `scripts/model_discovery.py`. That function calls the helper for a keychain file that exists and raises `RuntimeError` with the text of `lock_reason()` when it returns `False`, before any `agy` command (`[SE-09]`).
3. **`d3nexus keychain-rotate [--apply] [--verbose]`** (`scripts/keychain_rotate.py`, `main(argv) -> int`):
   - Reads the current password first; without one it prints `error: no current keychain password` and returns `2`.
   - A profile keychain is `<real home>/antigravity_homes/<name>/Library/Keychains/<name>.keychain-db` when it is a regular file and not a link.
   - Without `--apply`: prints `would rotate <n> profile keychains (dry run; pass --apply to change them)` and returns `0`.
   - With `--apply` and no profile keychain: prints `error: no profile keychains found; the password file was not changed` and returns `2` before any prompt (`[SE-12]`).
   - With `--apply`: asks twice through `prompt_password`. `error: the new passwords do not match`, `error: the new password is empty` and `error: the new password equals the current one` return `2` before any command runs.
   - For each keychain it runs `security set-keychain-password` with the old value after `-o` and the new one after `-p`. Exit `0` counts as rotated. Otherwise an unlock with the new password that exits `0` counts as already rotated, and anything else as failed.
   - Prints `rotated=<a> already=<b> failed=<c>`. With no failure it replaces the password file through a temporary file that `os.open` creates with mode `0o600`, prints `updated <path>` and returns `0`; a set `AGY_KEYCHAIN_PASS` adds one `note:` line that the variable still holds the old value. With a failure it prints `kept <path> (<c> keychains not rotated; run again with the same new password)` and returns `1`. Ctrl-C during the loop prints the counts so far and `kept <path> (interrupted; run again with the same new password)`, leaves the password file and returns `1` (`[SE-13]`).
   - `--verbose` adds one line `rotated|already|failed <name>.keychain-db` per keychain. Neither password is ever printed.
4. **Dashboard state** (`scripts/agy_quota.py`):
   - `dashboard_template_path()` is the tracked page. `dashboard_state_dir()` is the value of `D3NEXUS_QUOTA_STATE_DIR` when that variable is set and not empty, else `<REAL_HOME>/.d3nexus/quota_dashboard` (`[SE-08]`). `get_dashboard_html_path()` keeps its name and returns the rendered page in that folder; `dashboard_cache_path()` is `profiles.json` beside the path that `get_dashboard_html_path()` returns.
   - `render_dashboard_html(profiles) -> str` requires the text `const PROFILES_DATA = {};` exactly once in the template, else `RuntimeError` naming `PROFILES_DATA` and the template path. It replaces that text by a literal string replacement with `const PROFILES_DATA = <json>;`, where the JSON has an indent of two and each `<` written as `\u003c` (`[SE-14]`).
   - `_write_dashboard_state(profiles)` creates a missing folder with mode `700` and leaves the mode of an existing one, writes the cache and then the rendered page, each with mode `600` through a temporary file and `os.replace`. Its three targets come from one call: the page is `get_dashboard_html_path()`, the cache is `dashboard_cache_path()` and the folder is the parent of the page, so a suite that replaces `get_dashboard_html_path` moves all three. It works in three stages. A failure to create the folder or to serialise or write the cache (`OSError`, `TypeError`, `ValueError`) gives one line `warning: quota dashboard state not written: <error>` and nothing more is written. A failure to read or render the template (`OSError`, `RuntimeError`, `ValueError`) gives `warning: quota dashboard page not rendered: <error>` after the cache was written. A failure to write the page (`OSError`, `ValueError`) gives `state not written` again (`[SE-15]`). It never raises and never writes the template.
   - `read_dashboard_cache() -> dict` returns the mapping of the cache file. When that file is absent or does not hold a JSON object, it returns the data block of the page at `get_dashboard_html_path()`, read by the parser that the script has today, and the empty mapping when that fails too. It writes nothing and prints nothing.
   - `load_cached_profiles()` and `_peek_cached_profile()` take their data from `read_dashboard_cache()`; `CACHED_HTML_MTIME` holds the modification time of the cache file, or of the page while no cache file exists. The loader writes only when it dropped a key that is no valid profile, and then through `_write_dashboard_state`. The copies under plugin paths and the candidate paths that name a profile home are deleted.
   - The web handler serves `render_dashboard_html(CACHED_PROFILES_DATA or read_dashboard_cache())` at request time and answers `404` when the template is missing, is not UTF-8 or has no data line. `check-quota --render-dashboard` writes the state from `read_dashboard_cache()` without a network call and prints the absolute path of the rendered page; `--static` and `--file` do the same before they open it.
5. **Other readers**: `tasks_server._find_quota_dashboard_html`, `model_discovery._quota_dashboard_html_path` and `refresh_session._default_dashboard_html_candidates` return the rendered page in the folder of `D3NEXUS_QUOTA_STATE_DIR` when that variable is set and not empty, else under the home that the caller passed, else under the real home. `tasks_server` and `model_discovery` take that home as an optional `real_home` in both of their functions, and every caller that holds a home passes it on; `refresh_session` serves its own home `REAL_HOME_DIR` (`[SE-17]`). How they parse the block is unchanged. `refresh_session` computed its candidate list once at import; it now computes the list at each call unless `_DASHBOARD_HTML_CANDIDATES` was set to a list, so a variable that is set after the import is honoured.
6. **`scripts/_bookkeeping_paths.py`**: `ALWAYS_EXEMPT == (".devtool/state",)`.
7. **Host address** (`audit_account_block.py`): `host_email() -> str` reads `AGY_HOST_EMAIL`, then the first line of `<real home>/.d3nexus/host_email`, lower-cased. A value without `@` is ignored with one line `warning: ignoring host address from <source>: not an address`. With no value the bleed check is off and no comparison against the address runs. `host_email_notice() -> str` returns `host_email_bleed: not configured (set AGY_HOST_EMAIL or create <path>)` once per process and the empty string afterwards; the text report prints it.
8. **`d3nexus check-exposure [--root <dir>] [--allowlist <file>] [--mirrors]`** (`scripts/check_exposure.py`):
   - Reads each tracked file of `--root` (`git ls-files -z`); a file with a NUL byte in its first 8000 bytes is skipped.
   - **E1**: a token `local@domain` whose lower-cased form is not in `exact`, whose domain is not in `domains` and does not end with one of `suffixes`.
   - **E2**: (a) one line with `security`, one of `unlock-keychain`, `create-keychain`, `set-keychain-password`, then `-p` or `-o`, a value and one more token, where the value is a non-empty quoted string or a bare word that does not start with `$`, `<`, `{` or `-`; (b) a Python list that names one of the three sub-commands and, before its closing bracket, the string `-p` or `-o` followed by a non-empty string literal, on the same or a later line; (c) a non-empty quoted literal that does not start with `$`, `<` or `{`, assigned with a single `=` to a name that ends with `kc_pass` or `keychain_pass` in any case; (d) a call of `os.environ.get` or `os.getenv` whose first argument is a quoted name that ends with `kc_pass` or `keychain_pass` in any case and whose second argument is a non-empty quoted literal that does not start with `$`, `<` or `{` (`[SE-10]`).
   - **E3**: on a host with `<real home>/antigravity_homes/`, the number of tracked text files that contain, as a whole word, the name of one of its folders with five or more characters other than `default`. One line `WARN E3 <n> tracked files name a host profile directory` when the number is above zero; never a failure.
   - Output: one line `<path>:<line> <rule>` per finding, sorted; the matched text and the profile names are never printed. Findings in files that end with `.vi.md` are one line `<n> findings in Vietnamese documents (run with --mirrors to list)` unless `--mirrors` is given. The last line is `check-exposure: ok (<n> files)` or `check-exposure: <k> findings`.
   - Exit `0` without a finding of E1 or E2, `1` with one, `2` with `error: allowlist <path>: <reason>` or `error: not a git repository: <root>` on stderr.
   - `scripts/exposure_allowlist.json` is `{"version": 1, "domains": [...], "suffixes": [...], "exact": [...]}` with the entries of Finding 3.
   - The loader accepts only the integer `1` as `version`, not `true` or `1.0`, and refuses a suffix that does not start with a dot or is a dot alone (`error: allowlist <path>: every suffix must start with a dot and name a domain`), so a suffix cannot allow every domain or a foreign one (`[SE-16]`).
9. **Review record** (`run_external_review.py`):
   - `summarise_skipped_ledger(entries) -> str`: an entry that starts with `agy/<name>` with a name other than `default` is a pool entry. The others keep their text and order. The pool entries become one item `<n> agy pool profile(s) (<count> <reason>, ...)`, sorted by count, then by reason. The reason is the text in the parentheses of the entry, cut at the first colon, reduced to its leading words without a digit and lower-cased; `other` when nothing is left. Items are joined with `; `.
   - `record_profile_label(provider, profile) -> str`: `pool` for `agy` with a named profile other than `default`, else `default`.
   - `write_candidate_log(root, kind, profile, ledger) -> Path`: writes `build/reviews/<kind>_<UTC stamp>_<pid>.candidates.log` with the line `Profile: <name>` and one line per ledger entry.

## Least-Confident Decisions

### LCD-1: A Keychain That Stays Locked Stops the `agy` Run

- **Assumption**: `security unlock-keychain` with the right password exits `0` for a keychain that is already unlocked, so gating a secret read and an `agy` run on that exit code loses no profile that works today on a host with a configured password, and an `agy` run on a locked keychain is what opens a password dialog. A profile that has a keychain file and also a fallback token file is reported as locked too when its keychain does not unlock; the spec accepts that loss ("A session without a configured password loses quota data for locked profiles").
- **If wrong**: a profile that returned quota before this epic shows `AUTH NEEDED` with the text `keychain unlock failed` although a password is configured; shows first in the existing quota suites of the `REGRESSION` rows of `task_01`, or in the first `check-quota` run on the host after the epic lands.
- **Tasks**: `task_01_keychain_secret_and_unlock_call_sites.md`

### LCD-2: The Dashboard Suites Reach the Data Through Two Names

- **Assumption**: the suites that seed or read quota data do it through `get_dashboard_html_path` and the marker `const PROFILES_DATA =`, so keeping that name for the rendered page, placing the cache beside it, reading the page while no cache file exists and keeping the marker form limits the test edits to the files that `task_03` lists. A probe on a copy of `main` with an emptied data block and the old code supports the second half: nine suites passed unchanged, and three failed on seeding or on a committed entry (`tests/test_cqra_quota_ui.py`, `tests/test_rsdh_quota_modal_stack.py`, `tests/test_check_quota_dynamic_provider_tiers.py`). The probe could not run the new loader, and it did not run `tests/test_runtime_sync_and_dashboard_hardening.py`.
- **If wrong**: a suite outside the Allowed files of `task_03` fails because it seeds the tracked page or expects committed entries; shows first in the `REGRESSION` rows of `task_03` or at the Pre-Review Gate.
- **Tasks**: `task_03_dashboard_state_outside_the_repository.md`

### LCD-3: Four Spellings Cover a Password in a Tracked File

- **Assumption**: a keychain password enters a tracked file as a value of `-p` or `-o` in a `security` command, in shell or in a Python list, as a quoted literal assigned to a name that ends with `kc_pass` or `keychain_pass`, or as the quoted default of a lookup of such a name in the environment; the five places that held it are of the last three forms (three assignments, one list, one default), and the forms do not match the prose, the tests or the documents of the repository.
- **If wrong**: the self-scan of `task_05` fails on a line that is no password (a false finding), or a later change holds the password in a fifth form that the check misses; the first shows in the `GREEN` row of `task_05`, the second only in a review.
- **Tasks**: `task_05_exposure_check_and_allowlist.md`

## Impact Analysis

- **Upstream Git Conflict Analysis**: `CLEAN` against `main` (`99aedca3`); no other epic is in flight in this repository. Epics B and C, which also edit `run_external_review.py` and `scripts/verify.sh`, start after this one lands.
- **Downstream Callers**:
  - Keychain: `scripts/dev_config.py quota-check`, `scripts/agy_profile_pool.py` and `run_external_review.py` call the quota script; `tests/test_agy_quota.py`, `tests/test_check_quota_dynamic_provider_tiers.py`, `tests/test_cqra_quota_discovery.py`, `tests/test_claude_quota.py`, `tests/test_asdl_account_block_and_companion_integration.py`, `skills/refresh-session/resources/scripts/test_refresh_session.py`, `skills/audit-account-block/resources/scripts/test_audit_account_block.py`; for the model scan `tests/test_tdp_model_discovery_and_bindings.py` and `tests/test_tasks_dashboard_pool_persona_e2e.py`.
  - Dashboard: `tests/test_cqra_quota_ui.py`, `tests/test_rsdh_quota_modal_stack.py`, `tests/test_runtime_sync_and_dashboard_hardening.py`, `tests/test_tdp_pool_quota_sync.py`, `tests/test_kiro_quota.py`, `tests/test_tasks_dashboard_pool_persona_e2e.py`, `tests/test_cqra_refresh_session_argon.py`, `tests/test_tdp_model_discovery_and_bindings.py`, `tests/test_tdp_pool_crud_api.py`.
  - Clean-tree list: `run_external_review.py` and `skills/quality_check/resources/scripts/verify_polyglot_registry.py`; `tests/test_bookkeeping_paths.py`, `tests/test_vlh_review_dirty_check_integration.py`.
  - Review record: `tests/test_rpe_review_exhaustion.py`, `tests/test_mrtr_cross_family_routing_integration.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_mrtr_full_auto_oppose_and_stamp_integration.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_erif_runner_isolation_and_preflight_integration.py`.
  - Command table: `tests/test_kfhm_e2e_acceptance_integration.py` (alphabetical order of `SUBCOMMANDS`), `tests/test_lfwh_e2e_acceptance.py`.
- **Pinned outputs found before BDD authoring**:
  - `tests/test_bookkeeping_paths.py:80` and `:95-108` expect the dashboard page to be exempt; `tests/test_vlh_review_dirty_check_integration.py:218-222` expects the same. They change in `task_03`.
  - `skills/cross-model-review/SKILL.md:60` lists the page among the bookkeeping paths; the sentence changes in `task_03`.
  - `tests/test_rpe_review_exhaustion.py:378`, `:380`, `:883` assert a profile name in the record and in the header; `tests/test_erif_runner_isolation_and_preflight_integration.py:1244` asserts the entry of the pool profile `p1` in the `Skipped` line of a record. They change in `task_06`. `tests/test_mrtr_cross_family_routing_integration.py:532` asserts `agy/` in a `Skipped` line whose only `agy` entry is `agy/default`, which the summary leaves as it is; the test stays unchanged. The entries that the tests read from stderr (`tests/test_rpe_review_exhaustion.py:534-540`, `tests/test_mrtr_cross_family_routing_integration.py:582`, `:631`, `tests/test_rpe_lifecycle_and_docs.py:392-446`) keep their names, because the terminal output is not a tracked record.
  - `tests/test_lfwh_runner_worktree_and_release_integration.py:827-952` pins that a release leaves a modified dashboard page alone; `scripts/release.sh:80-81` is not changed, so the test stays.
  - `tests/test_tpdr_e2e_acceptance_integration.py:68-71` pins that no suite changes the tracked page; this epic makes that permanent.
  - `tests/test_kiro_quota.py:186` reads the markup of the page through `get_dashboard_html_path()`; it changes to `dashboard_template_path()` in `task_03`.
  - `tests/test_cqra_quota_ui.py:584-592` and `tests/test_check_quota_dynamic_provider_tiers.py:1959-1966` seed data by matching a multi-line block, and `tests/test_rsdh_quota_modal_stack.py:1467` takes a committed entry as its base; they change in `task_03`.
  - The status `AUTH NEEDED` is read at 14 places of `scripts/agy_quota.py`, in `scripts/types/quota_dashboard.types.ts:14` and in three suites; a locked profile reuses it, so none of them changes.
  - `tests/test_kfhm_e2e_acceptance_integration.py:232-233` asserts the alphabetical order of `SUBCOMMANDS`; `check-exposure` goes between `check-doc` and `check-impact`, `keychain-rotate` between `integrate` and `lifecycle-runner`.
  - Section `"62"` of `scripts/verify.sh` exists (`:908-909`); the new suites go to a new Section `"63"`.
- **Static baseline on `main`** (the `TIER-B` rows are scoped to it): `ruff check` fails on `refresh_session.py`, `scripts/remediate_profiles.py` and the two `unittest` files under `skills/`; `ruff format --check` fails on those four and on `scripts/agy_quota.py`, `audit_account_block.py`, `run_external_review.py` and `scripts/test_resume_context.py`; `mypy` fails on `tests/test_check_quota_dynamic_provider_tiers.py` (cleared in `task_01`, the first task that edits the file). Every other file that a task names passes all three.
- **Cross-Platform Bridges**: none.

## Shared Contract Impact

None — self-contained feature (`shared-contracts/` does not exist in `ai-agent-tools`).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests/
Protected paths: .agents/quality/**, .devtool/epic/account_exposure_hardening/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/aeh-epic.xml tests/test_aeh_keychain_secret_integration.py tests/test_aeh_keychain_rotate_integration.py tests/test_aeh_dashboard_state_integration.py tests/test_aeh_host_email_and_fixtures_integration.py tests/test_aeh_check_exposure_integration.py tests/test_aeh_review_record_and_acceptance_integration.py -> build/test-results/aeh-epic.xml

| Boundary | Task | Tier C1 Suite (`Needs: —`) |
|---|---|---|
| Password sources, file checks, unlock helper, locked profile | Task 01 | `tests/test_aeh_keychain_secret_integration.py` |
| Rotation: dry run, apply, partial run, refusals | Task 02 | `tests/test_aeh_keychain_rotate_integration.py` |
| Cache and rendered page under the home folder, template untouched | Task 03 | `tests/test_aeh_dashboard_state_integration.py` |
| Host address sources, addresses at `HEAD` | Task 04 | `tests/test_aeh_host_email_and_fixtures_integration.py` |
| Rules E1, E2, E3, exit codes, the kit's own scan | Task 05 | `tests/test_aeh_check_exposure_integration.py` |
| Record fields, candidates log, Section `"63"` | Task 06 | `tests/test_aeh_review_record_and_acceptance_integration.py` |

## Verification Environment

- **Data Isolation**: every Tier C test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`, and replaces `subprocess.run` by a recording function wherever a `security` or `agy` command could run. A test that imports `agy_quota` also sets `agy_quota.REAL_HOME`, because the module reads the variable once at import. The autouse fixture of `tests/conftest.py` sets `AGY_KEYCHAIN_PASS` to a fixture value (`task_01`), `D3NEXUS_QUOTA_STATE_DIR` to a folder under the pytest base temporary folder that is unique for the test (`task_03`) and `AGY_HOST_EMAIL` to `owner@example.com` (`task_04`), so a test of an older suite that sets none of them cannot reach the state of the host. A test of a no-password, default-folder or no-address case removes the variable.
- **Suites outside the fixture**: Sections `"16"`, `"17"` and `"33"` of `scripts/verify.sh` run four files under `unittest`, which does not load `tests/conftest.py`. Each sets what it needs in `setUpModule` and restores it in `tearDownModule`: `tests/test_agy_quota.py` the fixture password and `agy_quota.REAL_HOME` (`task_01`), `test_refresh_session.py` the fixture password (`task_01`) and `D3NEXUS_QUOTA_STATE_DIR` (`task_03`), `tests/test_kiro_quota.py` `D3NEXUS_QUOTA_STATE_DIR` (`task_03`), `test_audit_account_block.py` the fixture password (`task_01`).
- **Older suites and host keychains**: `tests/test_agy_quota.py`, `tests/test_check_quota_dynamic_provider_tiers.py` and `tests/test_cqra_quota_ui.py` use names of host profiles as fixture names. Each points `agy_quota.REAL_HOME` at a temporary folder for the module (`task_01`), so no helper call of these suites names a keychain of the host (Finding 2). The probe covered the suites that name `agy_quota` or `refresh_session`; a suite that loads the quota script only through another script was not probed.
- **Forbidden live stores**: `~/.d3nexus/` of the host (`keychain_pass`, `host_email`, `quota_dashboard/`), every profile keychain under `antigravity_homes/` of the host, and the tracked dashboard page as a write target.
- **Live-Store Sentinel**: `AEH-HP-01` asserts that `keychain_pass_path()` is a path under the temporary home before any unlock is recorded.
- **Required `Needs` Variables**: None; all suites are fast host Tier C1 suites. No test runs the real `security` binary against a keychain.

## Comprehensive BDD Scenario Coverage

The adversarial scenarios live in [bdd_scenarios.md](bdd_scenarios.md) with the unique prefix `AEH-` across the five dimensions (`HP`, `EC`, `ST`, `AR`, `FR`), one scenario per dimension for each of Tasks 01 to 06.

## Observations Addressed

| Observation | Outcome | Still open |
| :--- | :--- | :--- |
| 2511 | resolved | |
| 2520 | resolved | |

## Rollout Strategy and Mitigation

1. **Waves**: Task 01, then Tasks 02 and 03 in parallel, then Task 04, then Task 05, then Task 06. Tasks 01 and 03 edit `scripts/agy_quota.py`, `scripts/model_discovery.py`, `refresh_session.py` and four test files; Tasks 01 and 04 edit the audit script; Tasks 02 and 05 edit `bin/d3nexus`; Tasks 03 and 06 edit one skill file. Each pair runs one after the other.
2. **Before landing on this host**: the main checkout holds a modified dashboard page, which is a cache of the old code. Preconditions: Gate 5 signed. Command: `git -C <main checkout> restore -- skills/check-quota/resources/dashboard/quota_dashboard.html`. Pass signal: `git status --porcelain` no longer lists the page. Rollback: none needed; the first refresh rebuilds the data under the home folder. Owner: the `(Gate 5)` item of Task 06.
3. **After landing, by Role 2.1**: create `~/.d3nexus/host_email` (mode `600`) with a script that prints nothing; write the backlog card for the profile names with the count that `d3nexus check-exposure` prints for rule E3 (`[SE-05]`); run `d3nexus obs-close-epic account_exposure_hardening --base main`.
4. **After landing, by Role 1.0**: `d3nexus keychain-rotate`, then `d3nexus keychain-rotate --apply` in a terminal. The old password is in the public history, so the removal has no effect until this step is done on each machine. Pass signal: the line `rotated=<n> already=0 failed=0` and `updated <path>`. Rollback: run the command again with the previous password as the new one.
5. **Installed copies**: a plugin clone that ran the dashboard holds a modified page and cannot fast-forward over the template change. The release notes carry the restore command of step 2. Sessions that run the kit from the plugin keep the old behaviour until the next release.
6. **Rollback of the code**: each task lands as its own commit on the epic branch. Reverting Task 03 brings the tracked cache back and needs the entry of `ALWAYS_EXEMPT` again; reverting Task 01 brings the literal back and must not be done after a rotation.

## Kanban Tasks Breakdown

| Task | Wave | Scope | `Covers:` | `review_tier` |
|---|---|---|---|---|
| [Task 01](task_01_keychain_secret_and_unlock_call_sites.md) | 1 | Password helper, nine unlock call sites, gate before the model scan, literal removed, three older suites kept off host keychains (Unit 1) | `AEH-HP-01`, `AEH-EC-01`, `AEH-ST-01`, `AEH-AR-01`, `AEH-FR-01` | `full` |
| [Task 02](task_02_keychain_rotate_command.md) | 2 | `d3nexus keychain-rotate` (Unit 1) | `AEH-HP-02`, `AEH-EC-02`, `AEH-ST-02`, `AEH-AR-02`, `AEH-FR-02` | `full` |
| [Task 03](task_03_dashboard_state_outside_the_repository.md) | 2 | Template, cache and rendered page, three other readers, clean-tree list (Unit 2) | `AEH-HP-03`, `AEH-EC-03`, `AEH-ST-03`, `AEH-AR-03`, `AEH-FR-03` | `full` |
| [Task 04](task_04_addresses_at_head_and_host_email.md) | 3 | Addresses replaced by value, `host_email()` (Unit 3) | `AEH-HP-04`, `AEH-EC-04`, `AEH-ST-04`, `AEH-AR-04`, `AEH-FR-04` | `full` |
| [Task 05](task_05_exposure_check_and_allowlist.md) | 4 | `d3nexus check-exposure`, allowlist, the kit's own scan (Unit 4, `#2511`) | `AEH-HP-05`, `AEH-EC-05`, `AEH-ST-05`, `AEH-AR-05`, `AEH-FR-05` | `full` |
| [Task 06](task_06_review_records_section63_and_acceptance.md) | 5 | Record fields, candidates log, skill text, Section `"63"`, `CHANGELOG` (Unit 5, `#2520`) | `AEH-HP-06`, `AEH-EC-06`, `AEH-ST-06`, `AEH-AR-06`, `AEH-FR-06` | `full` |

## Spec Errata

- **[SE-01] A locked profile also skips the `agy` run**: Spec section "Unit 1", "Call sites". The spec gates a secret read on the unlock. Four of the nine call sites unlock a keychain and then start the `agy` CLI, which reads the keychain itself and can open a password dialog on a locked one. Those sites return the existing `AUTH NEEDED` result for the profile, with the reason as its `error`, when the helper returns `False` (`LCD-1`). The reason reaches the user through that result and through one warning line per process, not through a new status value or a new field of every profile.
- **[SE-02] The check runs in the verify script as a registered suite**: Spec section "Unit 4", "Wiring", decision D6. The spec adds a section that runs the check. The kit's own scan is the scenario `AEH-AR-05` in the suite of `task_05`, which Section `"63"` registers, so the verify script, every gate and the release run it, and `tests/test_g4t_verify_flags.py` sees one kind of entry.
- **[SE-03] Three more readers move with the cache**: Spec section "Unit 2" and the non-goal "No change to the tasks dashboard". The tasks dashboard server, the model discovery script and the session refresh script parse the data block of the tracked page (Finding 4). Each reads the rendered page under the home folder instead; the rendered page keeps the block in the form their parsers expect. The markup and the behaviour of the tasks dashboard are unchanged.
- **[SE-04] The reader of the rendered page keeps its name**: Spec section "Unit 2", "Loader and writers". `get_dashboard_html_path()` now returns the rendered page in the state folder, and the cache file is `profiles.json` beside it, so the suites that replace that function keep working (`LCD-2`). While no cache file exists, the loader reads the data block of that page with the parser the script has today; four suites seed their data that way, and a state folder that lost its cache file keeps its data. The new function `dashboard_template_path()` names the tracked page.
- **[SE-05] The backlog card is written after the epic lands**: Spec section "Unit 5", "Backlog card". The count of rule E3 depends on the profile folders of the host and on the tree after the merge, and a pooled worker does not write cards of another epic into `.devtool/features/`. Role 2.1 writes the card after Gate 5 (Rollout Strategy, step 3).
- **[SE-06] The summary sorts by count**: Spec section "Unit 5", `Skipped`. The example of the spec lists the reasons in alphabetical order; the summary lists the reason with the highest count first, then by name, so the main cause is read first.
- **[SE-07] Rule E2 also reads `-o` and a bare word**: Spec section "Unit 4", rule E2. `security set-keychain-password` takes the old password after `-o`, and a shell command can hold a password without quotes; both are findings. One line of an older spec that writes a constant name as a bare word after `-p` is reworded in `task_05`.
- **[SE-08] A variable names the state folder**: Spec section "Unit 2", "Where the state lives". `D3NEXUS_QUOTA_STATE_DIR`, when set and not empty, replaces the folder under the home folder for the quota script and for the three other readers. The older suites import these scripts without a temporary home, so without the variable they would read and write the state of the host; the autouse fixture of `tests/conftest.py` sets it for every test. The variable follows the kit's other state variables, such as `D3NEXUS_OBS_DIR`.
- **[SE-09] The model scan is gated as well**: Spec section "Unit 1", "Call sites". The spec lists nine sites that unlock a keychain. `check_profile_auth_token` unlocks without using the result, and `_default_agy_scanner` of `scripts/model_discovery.py` starts `agy models` right after it, so a locked keychain would still reach the `agy` CLI. The scan calls the helper itself and raises with the reason. The launchers that never unlocked a keychain stay as they are (Non-Goals).
- **[SE-10] Rule E2 has a fourth spelling**: Spec section "Unit 4", rule E2. One of the five places that held the password is the quoted default of a lookup in the environment (`skills/audit-account-block/references/profile-isolation-and-remediation.md:181`), which is neither a `security` command nor an assignment of a literal. Spelling (d) covers `os.environ.get` and `os.getenv` with such a default.
- **[SE-11] The password file is opened without blocking**: Supersedes Task 01, Decision for `read_keychain_pass` (`os.open(path, os.O_RDONLY | os.O_NOFOLLOW)`), and HLD Module Contracts item 1. The open also passes `O_NONBLOCK`, so a FIFO at the path is refused as `not a regular file` by the `fstat` check. Before, it blocked every unlock, the scheduled refresh and `d3nexus keychain-rotate`. A regular file reads as before.
- **[SE-12] Rotation needs at least one keychain**: Supersedes HLD Module Contracts item 3 ("With no failure it replaces the password file") and Task 02, Decisions for `--apply`. `--apply` that finds no profile keychain prints `error: no profile keychains found; the password file was not changed` and returns `2` before any prompt. Before, a run that rotated nothing reported success and rewrote the file. The dry run is unchanged.
- **[SE-13] A partial or interrupted rotation names the way to finish it**: Supersedes HLD Module Contracts item 3 ("`kept <path> (<c> keychains still on the old password)`") and Task 02, Decisions for the counts. A partial run prints `kept <path> (<c> keychains not rotated; run again with the same new password)`; a keychain counted as failed refused both the change and an unlock with the new password, so it is not known to hold the old one, and a rerun with another new password would leave the rotated keychains and the file on different passwords. Ctrl-C during the loop prints the counts so far and `kept <path> (interrupted; run again with the same new password)`, and returns `1`.
- **[SE-14] The data block writes every `<` as `\u003c`**: Supersedes HLD Module Contracts item 4 (`render_dashboard_html`, "each `</` written as `<\/`") and Task 03, Decision for `render_dashboard_html`. With only `</` escaped, data that holds `<!--` and then `<script` puts the HTML parser in the double-escaped script state, and the page's own closing tag stops ending the element. `\u003c` is the same character to JSON and to JavaScript, so the four readers of the block are unchanged.
- **[SE-15] The dashboard state names the stage that failed and never raises**: Supersedes HLD Module Contracts item 4 (`_write_dashboard_state` and the web handler) and Task 03, Decisions for both. A failure to serialise or write the cache (`OSError`, `TypeError`, `ValueError`) gives `warning: quota dashboard state not written: <error>`, and nothing more is written. A failure to read or render the template (`OSError`, `RuntimeError`, `ValueError`) gives `warning: quota dashboard page not rendered: <error>` after the cache was written. A failure to write the page gives `state not written`. The page route answers `404` for a template that is not UTF-8 too.
- **[SE-16] The allowlist loader checks the version type and the suffixes**: Supersedes Task 05, Decision for reading the allowlist, and HLD Module Contracts item 8. A `version` that is not the integer `1` (`true`, `1.0`), and a suffix that does not start with `.` or is `.` alone, give `error: allowlist <path>: <reason>` and exit `2`. Such a suffix would allow a foreign domain (`mail.com` matches `gmail.com`) or every domain (`""`), and the command ships to consumer repositories.
- **[SE-17] A caller's home picks the dashboard state of that home**: Supersedes HLD Module Contracts item 5 ("else under the real home") and Task 03, Decisions for `tasks_server.py:250-276` ("keeps its signature") and `model_discovery.py:137-146` ("with `_pc.get_real_home(None)`"), and its Impact Analysis ("are unchanged"). The state folder is the value of `D3NEXUS_QUOTA_STATE_DIR` when set and not empty, else the folder under the home that the caller passed, else under the real home: the order of `dashboard_state_dir()`, whose `REAL_HOME` the model scan sets to the home it serves. `_find_quota_dashboard_html` and `_load_cached_quota_profiles_map` take a keyword-only `real_home`, `_quota_dashboard_html_path` and `read_cached_quota_profiles` an optional one, and `discover_agy_pool_candidates`, `add_agy_pool_profile`, `TasksServer._models_state_fingerprint`, `choose_default_agy_profile` and `discover_available_models` pass on the home they hold. Before, a call for another home annotated and seeded that home's pool and chose its scan profile from the quota data of the process's own home, and the models cache watched that page. A call without a home, and every test under the variable, reads as before.

---
id: "task_03_dashboard_state_outside_the_repository"
status: "done"
priority: "high"
assignee: null
epic: "account_exposure_hardening"
dueDate: null
created: "2026-12-24T02:10:00+07:00"
modified: "2026-12-24T00:52:53Z"
completedAt: "2026-12-24T00:52:53Z"
labels: ["feature", "security", "architecture"]
order: "a03"
review_tier: "full"
---

# Task 03: Dashboard State Outside the Repository

Epic: [account_exposure_hardening](../../epic/account_exposure_hardening/account_exposure_hardening.md)

## Requirement Analysis

Stop the quota dashboard from writing account data into a tracked file (Unit 2 of the spec):

1. **Template**: the tracked page keeps its markup and scripts and holds an empty data block.
2. **State under the home folder**: the cache `profiles.json` and the rendered page live in `<REAL_HOME>/.d3nexus/quota_dashboard/` (folder mode `700`, files mode `600`), or in the folder of `D3NEXUS_QUOTA_STATE_DIR` (`[SE-08]`).
3. **No write to the repository or to a plugin copy**: the two blocks that copy the page to plugin paths and the candidate paths that name a profile home are deleted.
4. **The other readers follow**: the tasks dashboard server, the model discovery script and the session refresh script read the rendered page (`[SE-03]`).
5. **No exemption left**: the page leaves `ALWAYS_EXEMPT`, so a change to it shows in a clean-tree check like any other file.

## Files

Allowed files:
- `scripts/agy_quota.py`
- `skills/check-quota/resources/dashboard/quota_dashboard.html`
- `scripts/_bookkeeping_paths.py`
- `skills/check-quota/SKILL.md`
- `skills/cross-model-review/SKILL.md`
- `skills/check-tasks/resources/scripts/tasks_server.py`
- `scripts/model_discovery.py`
- `skills/refresh-session/resources/scripts/refresh_session.py`
- `tests/conftest.py` (amend) — the autouse fixture of Task 01 also sets `D3NEXUS_QUOTA_STATE_DIR`, so that an older suite that imports the quota script without a temporary home cannot read or write the state of the host
- `skills/refresh-session/resources/scripts/test_refresh_session.py` (amend) — runs under `unittest` without `tests/conftest.py`; the module setup of Task 01 (`L1-L40`) also sets `D3NEXUS_QUOTA_STATE_DIR` to a temporary folder for its tests and restores it afterwards
- `tests/test_bookkeeping_paths.py` (amend) — `L25`, `L80` and `test_review_status_ignores_sibling_epic_and_dashboard_but_not_active_epic` (`L95-L108`) expect the page to be exempt; with this task a modified page counts as a change
- `tests/test_vlh_review_dirty_check_integration.py` (amend) — `L218-L222` expects the page to be exempt
- `tests/test_cqra_quota_ui.py` (amend) — the seeding helper at `L584-L592` matches a multi-line data block; it replaces the one line of the template instead
- `tests/test_check_quota_dynamic_provider_tiers.py` (amend) — the seeding at `L1959-L1966` has the same form
- `tests/test_rsdh_quota_modal_stack.py` (amend) — `test_free_tier_disabled_and_multi_schedule_ui` takes a committed entry as its base (`L1467`); it takes the base from a fixture entry that it injects
- `tests/test_kiro_quota.py` (amend) — `L186` reads the markup of the page through `get_dashboard_html_path()`; it uses `dashboard_template_path()`. Section `"17"` of `scripts/verify.sh` runs the file under `unittest` without `tests/conftest.py`, so its module sets `D3NEXUS_QUOTA_STATE_DIR` to a temporary folder for its tests
- `tests/test_aeh_dashboard_state_integration.py` (new)

Read-only context:
- `.devtool/epic/account_exposure_hardening/account_exposure_hardening.md`
- `.devtool/epic/account_exposure_hardening/bdd_scenarios.md`
- `.devtool/epic/account_exposure_hardening/2026-12-24-account-exposure-hardening-design.md`
- `scripts/release.sh`
- `tests/test_cqra_quota_discovery.py`
- `tests/test_tdp_pool_quota_sync.py`
- `tests/test_tpdr_e2e_acceptance_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `get_dashboard_html_path()` keeps its name and now returns the rendered page; the cache file is beside whatever path that function returns. Four older suites replace the function with a page under `tmp_path`, and they keep working (`[SE-04]`, `LCD-2`).
- While no cache file exists, the loader reads the data block of that page with the parser the script has today. A suite that seeds a page is read the same way as before.
- The data line is replaced by a literal string replacement, never by a pattern replacement, so no text of the data is read as a pattern.
- The block that this task removes from the tracked page holds account addresses. Replace it with a short script and do not print the removed lines. The worker never prints, logs or returns the keychain password, an account address or the name of a host profile folder: not in command output, not in the JSON summary, not in a commit message. A command that could show one is run with its output discarded or reduced to counts and `path:line`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/agy_quota.py`: `get_dashboard_html_path` (`L2334-L2344`), `CACHED_PROFILES_DATA` and `CACHED_HTML_MTIME` (`L2371-L2372`), `load_cached_profiles` (`L4470-L4536`), `_peek_cached_profile` (`L4542-L4573`), `update_cached_profile` (`L4610-L4645`), the page route of the web handler (`L5933-L5946`), the help text and the `--web` branch of `main` (`L6612-L6643`).
  - `skills/check-quota/resources/dashboard/quota_dashboard.html`: the data block (`L869-L5825`).
  - `scripts/_bookkeeping_paths.py`: `ALWAYS_EXEMPT` (`L17-L20`).
  - `skills/check-tasks/resources/scripts/tasks_server.py`: `_find_quota_dashboard_html` (`L250-L276`); its callers `_load_cached_quota_profiles_map` (`L279-L308`) and the fingerprint at `L3317` are unchanged.
  - `scripts/model_discovery.py`: `_quota_dashboard_html_path` (`L137-L146`).
  - `skills/refresh-session/resources/scripts/refresh_session.py`: `_default_dashboard_html_candidates` (`L519-L527`), the list `_DASHBOARD_HTML_CANDIDATES` (`L535`) and its reader `_get_cached_profile_argon_mode` (`L1332-L1350`).
  - `skills/check-quota/SKILL.md`: the first invocation step (`L21-L26`). `skills/cross-model-review/SKILL.md`: the sentence about bookkeeping paths (`L60`).
- **Downstream Callers**: `tests/test_agy_quota.py`, `tests/test_cqra_quota_discovery.py`, `tests/test_tdp_pool_quota_sync.py`, `tests/test_kiro_quota.py`, `tests/test_claude_quota.py`, `tests/test_check_quota_dynamic_provider_tiers.py`, `tests/test_cqra_quota_ui.py`, `tests/test_rsdh_quota_modal_stack.py`, `tests/test_runtime_sync_and_dashboard_hardening.py`, `tests/test_cqra_refresh_session_argon.py`, `tests/test_tdp_model_discovery_and_bindings.py`, `tests/test_tdp_pool_crud_api.py`, `tests/test_tasks_dashboard_pool_persona_e2e.py`, `tests/test_bookkeeping_paths.py`, `tests/test_vlh_review_dirty_check_integration.py`, `skills/refresh-session/resources/scripts/test_refresh_session.py`; `skills/dev-implementation/resources/scripts/run_external_review.py` and `skills/quality_check/resources/scripts/verify_polyglot_registry.py` read `ALWAYS_EXEMPT`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: AEH-HP-03, AEH-EC-03, AEH-ST-03, AEH-AR-03, AEH-FR-03

```gherkin
Scenario: [AEH-HP-03] [Tier C - Integration] a cache update writes the cache and the rendered page under the home folder and leaves the template alone
Given the temporary home is set as "agy_quota.REAL_HOME", the folder ".d3nexus/quota_dashboard" does not exist, and a file exists at the plugin copy path ".gemini/config/plugins/d3nexus/skills/check-quota/resources/dashboard/quota_dashboard.html" of the temporary home with the content "untouched"
When "agy_quota.update_cached_profile('prof_a', {'email': 'user@example.com', 'status': 'ACTIVE'})" runs
Then ".d3nexus/quota_dashboard/profiles.json" parses to a mapping whose key "prof_a" holds the email "user@example.com", ".d3nexus/quota_dashboard/quota_dashboard.html" contains the text "user@example.com", both files have mode 600, the folder ".d3nexus/quota_dashboard" has mode 700, the bytes of the tracked template "skills/check-quota/resources/dashboard/quota_dashboard.html" are equal before and after the call, the plugin copy still holds "untouched", "model_discovery.read_cached_quota_profiles()" and "tasks_server._load_cached_quota_profiles_map()" each return a mapping whose key "prof_a" holds the email "user@example.com", and with "refresh_session.REAL_HOME_DIR" set to the temporary home "refresh_session._default_dashboard_html_candidates()" returns the one path of the rendered page and "refresh_session._get_cached_profile_argon_mode('prof_a')" returns "none"

Scenario: [AEH-EC-03] [Tier C - Integration] the state folder follows the override variable, and data that looks like markup or like a pattern is rendered unchanged
Given "D3NEXUS_QUOTA_STATE_DIR" is set to a folder under the test's temporary directory outside the temporary home, the temporary home is set as "agy_quota.REAL_HOME", and a profile entry whose "note" value is the text made of a closing script tag, a backslash followed by "g<1>", a backslash followed by "1" and a dollar sign followed by "1"
When "agy_quota.update_cached_profile('prof_a', <entry>)" runs
Then "profiles.json" and "quota_dashboard.html" exist in the folder of the variable, the temporary home holds no ".d3nexus/quota_dashboard", the closing script tag occurs in the rendered page as often as in the template, and the text between "const PROFILES_DATA = " and the first following line that is ";" or ends with "};" parses as JSON to a mapping whose key "prof_a" equals the entry

Scenario: [AEH-ST-03] [Tier C - Integration] the served page follows the template and the cache without a rendered file
Given the temporary home is set as "agy_quota.REAL_HOME", "agy_quota.update_cached_profile('prof_a', {'email': 'user@example.com'})" has run, the rendered file is then deleted, and "agy_quota.dashboard_template_path" is replaced by a function that returns a copy of the template with the comment "<!-- v2 -->" added before the closing body tag
When "agy_quota.render_dashboard_html(agy_quota.load_cached_profiles())" runs
Then the result contains "<!-- v2 -->" and "user@example.com", the modification time of ".d3nexus/quota_dashboard/profiles.json" is unchanged by the call, and the rendered file is still absent

Scenario: [AEH-AR-03] [Tier C - Integration] the tracked page is an empty template, the clean-tree exemption is gone and the skill embeds the page in the home folder
Given the files "skills/check-quota/resources/dashboard/quota_dashboard.html", "scripts/_bookkeeping_paths.py", "scripts/agy_quota.py" and "skills/check-quota/SKILL.md" of the repository
When their text is read and "_bookkeeping_paths.ALWAYS_EXEMPT" is imported
Then the page contains the line "const PROFILES_DATA = {};" exactly once and no token of the form local part, "@", domain; "ALWAYS_EXEMPT" equals the one-element tuple (".devtool/state",); "scripts/agy_quota.py" contains neither "sync_copies" nor "antigravity/brain"; and the skill contains ".d3nexus/quota_dashboard/quota_dashboard.html" and "--render-dashboard" and contains neither "<skill_dir>/resources/dashboard/quota_dashboard.html" nor "file://~"

Scenario: [AEH-FR-03] [Tier C - Integration] a broken template, a broken cache and an unwritable state folder are reported and never touch the tracked page
Given the temporary home is set as "agy_quota.REAL_HOME" and three cases: "agy_quota.dashboard_template_path" returns a copy of the template without the line "const PROFILES_DATA = {};"; ".d3nexus/quota_dashboard/profiles.json" holds the text "{not json"; the folder ".d3nexus/quota_dashboard" has mode 500
When "agy_quota.render_dashboard_html({})" runs in the first case, "agy_quota.load_cached_profiles()" in the second and "agy_quota.update_cached_profile('prof_a', {'email': 'user@example.com'})" in the third
Then the first call raises "RuntimeError" with a message that contains "PROFILES_DATA" and the path of the copy, the second returns a mapping without the key "prof_a", the third returns without an exception and stderr holds a line that starts with "warning: quota dashboard state not written", and the bytes of the tracked template are equal before and after the three calls
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_dashboard_state_integration.py::test_aeh_hp_03_cache_update_writes_state_under_home_and_leaves_template` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_aeh_dashboard_state_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_agy_quota.py tests/test_cqra_quota_discovery.py tests/test_tdp_pool_quota_sync.py tests/test_kiro_quota.py tests/test_claude_quota.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_check_quota_dynamic_provider_tiers.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_cqra_quota_ui.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rsdh_quota_modal_stack.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_runtime_sync_and_dashboard_hardening.py` | exit 0; contains "passed" | — |
| V8 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_bookkeeping_paths.py tests/test_vlh_review_dirty_check_integration.py tests/test_cqra_refresh_session_argon.py tests/test_tdp_model_discovery_and_bindings.py tests/test_tdp_pool_crud_api.py tests/test_tasks_dashboard_pool_persona_e2e.py tests/test_lte_skill_mass.py` | exit 0; contains "passed" | — |
| V9 | REGRESSION | `python3 -m unittest skills/refresh-session/resources/scripts/test_refresh_session.py && env -u D3NEXUS_QUOTA_STATE_DIR python3 -m unittest tests/test_agy_quota.py && env -u D3NEXUS_QUOTA_STATE_DIR python3 -m unittest tests/test_kiro_quota.py` | exit 0 | — |
| V10 | TIER-B | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/check-quota/SKILL.md skills/cross-model-review/SKILL.md && ruff check scripts/agy_quota.py scripts/_bookkeeping_paths.py skills/check-tasks/resources/scripts/tasks_server.py scripts/model_discovery.py skills/refresh-session/resources/scripts/refresh_session.py tests/conftest.py skills/refresh-session/resources/scripts/test_refresh_session.py tests/test_bookkeeping_paths.py tests/test_vlh_review_dirty_check_integration.py tests/test_cqra_quota_ui.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_rsdh_quota_modal_stack.py tests/test_kiro_quota.py tests/test_aeh_dashboard_state_integration.py && ruff format --check scripts/_bookkeeping_paths.py skills/check-tasks/resources/scripts/tasks_server.py scripts/model_discovery.py tests/conftest.py tests/test_bookkeeping_paths.py tests/test_vlh_review_dirty_check_integration.py tests/test_cqra_quota_ui.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_rsdh_quota_modal_stack.py tests/test_kiro_quota.py tests/test_aeh_dashboard_state_integration.py && mypy scripts/agy_quota.py scripts/_bookkeeping_paths.py skills/check-tasks/resources/scripts/tasks_server.py scripts/model_discovery.py skills/refresh-session/resources/scripts/refresh_session.py tests/conftest.py skills/refresh-session/resources/scripts/test_refresh_session.py tests/test_bookkeeping_paths.py tests/test_vlh_review_dirty_check_integration.py tests/test_cqra_quota_ui.py tests/test_check_quota_dynamic_provider_tiers.py tests/test_rsdh_quota_modal_stack.py tests/test_kiro_quota.py tests/test_aeh_dashboard_state_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V11 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/aeh-task-03.xml tests/test_aeh_dashboard_state_integration.py` | exit 0; results build/test-results/aeh-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/check-quota/resources/dashboard/quota_dashboard.html:869-5825`)**: the lines from `    const PROFILES_DATA = {` to the first following line that is exactly `};` become the single line `    const PROFILES_DATA = {};`. No other line of the page changes. Afterwards the text `const PROFILES_DATA = {};` occurs exactly once in the page.
- **Source (`scripts/agy_quota.py:2334-2344`)**: the four candidate paths are deleted. New functions, all computed at call time:
  - `dashboard_template_path() -> Path`: `Path(__file__).resolve().parent.parent / "skills" / "check-quota" / "resources" / "dashboard" / "quota_dashboard.html"`.
  - `dashboard_state_dir() -> Path`: `Path(os.environ["D3NEXUS_QUOTA_STATE_DIR"])` when the variable is set and not empty, else `Path(REAL_HOME) / ".d3nexus" / "quota_dashboard"`, where `REAL_HOME` is the module global.
  - `get_dashboard_html_path() -> Path`: `dashboard_state_dir() / "quota_dashboard.html"`.
  - `dashboard_cache_path() -> Path`: `get_dashboard_html_path().with_name("profiles.json")`.
- **New contract (`render_dashboard_html(profiles: dict) -> str`)**: reads `dashboard_template_path()`. When the text `const PROFILES_DATA = {};` does not occur exactly once, it raises `RuntimeError(f"PROFILES_DATA line not found exactly once in {path}")`. Otherwise it returns the template with that text replaced, through `str.replace`, by `"const PROFILES_DATA = " + payload + ";"`, where `payload` is `json.dumps(profiles, indent=2, ensure_ascii=False)` with each `</` written as `<\/`.
- **New contract (`_write_dashboard_state(profiles: dict) -> None`)**: takes its three targets from one place: `html_path = get_dashboard_html_path()`, `cache_path = dashboard_cache_path()` and `folder = html_path.parent`, so a suite that replaces `get_dashboard_html_path` moves all three. It creates a missing folder with `os.makedirs(folder, mode=0o700, exist_ok=True)` and does not change the mode of an existing one. It writes `profiles.json` (the same `json.dumps` call, without the `</` change) and then the rendered page, each to a temporary file in the same folder that it creates with `os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)` and moves into place with `os.replace`. An `OSError` writes `warning: quota dashboard state not written: <error>` to stderr; a `RuntimeError` of the render writes `warning: quota dashboard page not rendered: <message>` after the cache was written. The function never raises and never writes the template.
- **New contract (`read_dashboard_cache() -> dict`)**: returns the mapping of `dashboard_cache_path()` when that file holds a JSON object. Otherwise it returns the data block of the page at `get_dashboard_html_path()`, found with the marker `const PROFILES_DATA =` and the end marker of a line that starts with `};` (the code of `L4486-L4496`), when that parses to a mapping, and `{}` in every other case. It writes nothing and prints nothing.
- **Source (`scripts/agy_quota.py:4470-4536`, `:4542-4573`)**: `load_cached_profiles` and `_peek_cached_profile` take the modification time from `dashboard_cache_path()` when that is a file, else from `get_dashboard_html_path()`, and their data from `read_dashboard_cache()`. The in-memory shortcut, the three provider entries and the rule that drops a key that is neither a provider nor a valid profile stay. When the loader dropped a key it calls `_write_dashboard_state`; it writes in no other case. Both `sync_copies` lists are deleted.
- **Source (`scripts/agy_quota.py:4610-4645`)**: `update_cached_profile` keeps its first four statements and then calls `_write_dashboard_state(CACHED_PROFILES_DATA)` and sets `CACHED_HTML_MTIME` to the modification time of the cache file when that file exists.
- **Source (`scripts/agy_quota.py:5933-5946`)**: the page route sends `render_dashboard_html(CACHED_PROFILES_DATA or read_dashboard_cache())` encoded as UTF-8, and `send_error(404, "Dashboard HTML not found")` when the render raises `OSError` or `RuntimeError`.
- **Source (`scripts/agy_quota.py:6612-6643`)**: a new branch for the target `--render-dashboard` calls `_write_dashboard_state(read_dashboard_cache())`, prints the absolute path of `get_dashboard_html_path()` as its only stdout line and returns; it makes no network call and runs no `agy` or `security` command. The help text gains one line for it. The `--static` and `--file` branch makes the same write before it opens the page.
- **Source (`scripts/_bookkeeping_paths.py:17-20`)**: `ALWAYS_EXEMPT: tuple[str, ...] = (".devtool/state",)`.
- **Source (`skills/check-tasks/resources/scripts/tasks_server.py:250-276`)**: `_find_quota_dashboard_html` keeps its signature and returns `<state folder>/quota_dashboard.html` when that is a file, else `None`. The state folder is the value of `D3NEXUS_QUOTA_STATE_DIR` when set and not empty, else `Path(get_real_home()) / ".d3nexus" / "quota_dashboard"`.
- **Source (`scripts/model_discovery.py:137-146`)**: `_quota_dashboard_html_path` follows the same rule with `_pc.get_real_home(None)`.
- **Source (`skills/refresh-session/resources/scripts/refresh_session.py:519-527`)**: `_default_dashboard_html_candidates` returns a list with the one path of the same rule, with `REAL_HOME_DIR` as the home.
- **Source (`skills/refresh-session/resources/scripts/refresh_session.py:535`, `:1336`)**: the module-level list was computed once at import, so a variable that is set later was ignored. `_DASHBOARD_HTML_CANDIDATES` becomes `None` with the annotation `list[Path] | None`, and `_get_cached_profile_argon_mode` iterates `_DASHBOARD_HTML_CANDIDATES` when it is not `None` and `_default_dashboard_html_candidates()` otherwise. The two suites that set the name to a list (`tests/test_cqra_refresh_session_argon.py:284`, `skills/refresh-session/resources/scripts/test_refresh_session.py:533`) keep working.
- **New contract (`skills/refresh-session/resources/scripts/test_refresh_session.py`, `tests/test_kiro_quota.py`)**: `setUpModule` creates a folder with `tempfile.mkdtemp()`, stores the previous value of `D3NEXUS_QUOTA_STATE_DIR` and sets the variable to the folder; `tearDownModule` restores the variable and removes the folder. In `test_refresh_session.py` the two statements join the pair that Task 01 wrote. `tests/test_agy_quota.py` needs no change in this task: its module points `agy_quota.REAL_HOME` at a temporary folder since Task 01, and the state folder follows that attribute.
- **Source (`skills/check-quota/SKILL.md:21-26`)**: step 1 tells the assistant to run `check-quota --render-dashboard`, which prints the absolute path of the rendered page (`<home>/.d3nexus/quota_dashboard/quota_dashboard.html`), and to embed `file://` followed by that printed path. The text `<skill_dir>/resources/dashboard/quota_dashboard.html` and a `file://` path that starts with `~` do not occur in the file.
- **Source (`skills/cross-model-review/SKILL.md:60`)**: the sentence no longer names `quota_dashboard.html` among the bookkeeping paths; the rest of the sentence is unchanged.
- **New contract (`tests/conftest.py`)**: the fixture `_aeh_host_state_isolation` also sets `D3NEXUS_QUOTA_STATE_DIR` to a path under `tmp_path_factory.getbasetemp()` that is unique for the test. The fixture does not create the folder.
- **Source (`tests/test_bookkeeping_paths.py:25`, `:80`, `:95-108`; `tests/test_vlh_review_dirty_check_integration.py:218-222`)**: the cases that expect the page to be exempt expect it to count as a change. The cases for `.devtool/state` are unchanged.
- **New contract (seeding in `tests/test_cqra_quota_ui.py`, `tests/test_check_quota_dynamic_provider_tiers.py`, `tests/test_rsdh_quota_modal_stack.py`)**: a test that needs entries in a page writes a copy of the template in which the text `const PROFILES_DATA = {};` is replaced by its fixture mapping, after it asserted that the text occurs once. Fixture entries use addresses on `example.com`. No assertion about the behaviour of the page changes.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_aeh_hp_0N_...`) and in its docstring (`[AEH-HP-0N]`), and each scenario id is on exactly one test function. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path` with `monkeypatch`, and replaces `subprocess.run` by a recording function wherever a `security` or `agy` command could run. No test reads `~/.d3nexus/` of the host, runs the real `security` binary against a keychain, or prints a value of the host. No test file holds a text that rule E2 of Task 05 flags: a password of a test is held in a name that does not end with `kc_pass` or `keychain_pass` (for example `SECRET`), and a command list in an assertion names that variable after `-p` or `-o`, never a string literal. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.test`). A fixture of `tests/test_aeh_dashboard_state_integration.py` sets `agy_quota.REAL_HOME` to the temporary home, removes `D3NEXUS_QUOTA_STATE_DIR` unless the scenario sets it, resets `agy_quota.CACHED_PROFILES_DATA` to `{}` and `agy_quota.CACHED_HTML_MTIME` to `0.0`, and replaces `fetch_claude_quota`, `fetch_codex_quota`, `fetch_kiro_quota` (each returns `{}`), `is_valid_antigravity_profile` (returns `True`) and `_sync_pool_quota_cache` (does nothing). `AEH-FR-03` uses a separate temporary home for each of its three cases and restores the mode of the folder afterwards. `AEH-AR-03` reads the four files as text.

## Definition of Done

- [x] The tracked page is a template with one empty data line and no address, and no code path writes it (V2) — V2 exit 0, 5 passed; page data line count 1, address tokens 0
- [x] A cache update writes `profiles.json` and the rendered page with mode `600` into a folder with mode `700` under the home folder or under `D3NEXUS_QUOTA_STATE_DIR`, and never a plugin copy (V2) — V2 exit 0, 5 passed
- [x] The served page and `check-quota --render-dashboard` come from the template and the cache; a broken template, a broken cache and an unwritable folder are reported without an exception (V2) — V2 exit 0, 5 passed
- [x] The three other readers return the same data from the rendered page, and the session refresh script honours a state folder that is set after its import (V2, V8, V9) — V2 exit 0, 5 passed; V8 exit 0, 87 passed; V9 exit 0 (48 + 32 + 12 tests OK)
- [x] `ALWAYS_EXEMPT` holds `.devtool/state` only, and the two skills describe the new place (V2, V8) — V2 exit 0, 5 passed; V8 exit 0, 87 passed
- [x] The quota and dashboard suites pass; test edits are limited to seeding and to the exemption cases (V3, V4, V5, V6, V7, V8, V9) — V3-V9 exit 0 in verify rerun (11 passed, 0 failed)
- [x] The document check passes; `ruff check` and `mypy` pass on every Allowed Python file, and `ruff format --check` on the files that passed it before this task (V10) — V10 exit 0 (doc check 0 findings, ruff check, ruff format --check, mypy clean)
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/aeh-task-03.xml` (V11) — V11 exit 0, 5 passed, build/test-results/aeh-task-03.xml written

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/account_exposure_hardening/task_01_keychain_secret_and_unlock_call_sites.md)

## References & Rollback

- Reference HLD: [account_exposure_hardening.md](../../epic/account_exposure_hardening/account_exposure_hardening.md)
- Reference BDD: [bdd_scenarios.md](../../epic/account_exposure_hardening/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch. The revert brings the tracked cache and its entry in `ALWAYS_EXEMPT` back; the state under the home folder can stay.

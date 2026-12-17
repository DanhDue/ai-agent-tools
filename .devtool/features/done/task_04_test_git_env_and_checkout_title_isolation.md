---
id: "task_04_test_git_env_and_checkout_title_isolation"
status: "done"
priority: "high"
assignee: null
epic: "kit_foundation_hygiene_and_memory"
dueDate: null
created: "2026-12-17T04:36:00+07:00"
modified: "2026-12-17T00:10:53Z"
completedAt: "2026-12-17T00:10:53Z"
labels: ["architecture", "security", "contract"]
order: "a04"
review_tier: "full"
---

# Task 04: Add Global Test Git-Env Isolation and Checkout Window-Title Invariance

Epic: [kit_foundation_hygiene_and_memory](../../epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md)

## Requirement Analysis

Running pytest or `unittest` inside environments that export `GIT_DIR` or `GIT_WORK_TREE` (such as Git hooks or `git rebase --exec`) can overwrite the parent repository's `.git/config` whenever a test fixture executes `git config user.name` without stripping ambient Git pointers (`tests/conftest.py` is currently absent and `tests/test_lifecycle_runner.py` `_git()` inherits `os.environ` verbatim). In addition, `tests/test_token_throttling_acceptance.py` (`L1091-L1110`) runs `resume_context.py --compact` against `REPO_ROOT` without `--no-sync-title`, dirtying `.vscode/settings.json` on the active checkout (`Obs 2198`). Add session-scoped `GIT_*` stripping in `tests/conftest.py` (without setting `D3NEXUS_NO_SYNC_TITLE=1` globally), harden `tests/test_lifecycle_runner.py` `_git()`, and isolate `tests/test_token_throttling_acceptance.py` with `--no-sync-title` and SHA-256 invariance verification.

## Files

Allowed files:
- `tests/conftest.py` (new)
- `tests/test_lifecycle_runner.py` (amend) — KFHM-AR-03 strips ambient GIT_* repo-pointer env vars in _git() helper
- `tests/test_token_throttling_acceptance.py` (amend) — KFHM-EC-06 passes --no-sync-title and asserts .vscode/settings.json SHA-256 invariance
- `tests/test_kfhm_git_env_isolation_integration.py` (new)

Read-only context:
- `.devtool/epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md`
- `.devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md`
- `scripts/resume_context.py`
- `tests/test_fpg_checkpoint_and_briefs.py`
- `tests/test_phase3_watchdog_se12_and_c7.py`
- `tests/test_runtime_sync_and_dashboard_hardening.py`
- `tests/test_gfhs_vscode_settings_guard.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Clearing the 8 ambient `GIT_*` environment variables once at pytest session startup (and restoring them at session teardown) protects all 93+ `git config`-calling test modules while still allowing individual tests to call `monkeypatch.setenv("GIT_DIR", ...)` when explicitly testing Git environment handling.
- Omitting `D3NEXUS_NO_SYNC_TITLE=1` from `tests/conftest.py` preserves direct `sync_window_title()` unit tests across `test_fpg_checkpoint_and_briefs.py`, `test_phase3_watchdog_se12_and_c7.py`, `test_runtime_sync_and_dashboard_hardening.py`, and `test_gfhs_vscode_settings_guard.py`.
- `V1 RED` targets `test_kfhm_ec_06_token_throttling_compact_preserves_vscode_settings_sha256`, which both asserts `--no-sync-title` in `tests/test_token_throttling_acceptance.py` and executes `test_token_throttling_acceptance.py`'s `--compact` subprocess against `scripts/resume_context.py` (failing before `task_04` and failing under `d3nexus prove-tests` when `scripts/resume_context.py` is reverted to `main`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `tests/conftest.py` (`new`): `_AMBIENT_GIT_VARS` and `@pytest.fixture(scope="session", autouse=True) def _strip_ambient_git_env()`.
  - `tests/test_lifecycle_runner.py` (`1947` lines): `_git` (`L923-L937`) and `_init_git_repo` (`L939-L944`).
  - `tests/test_token_throttling_acceptance.py` (`1228` lines): `test_tto_fr_04_quantitative_byte_caps_and_fail_loud` section `# 4. resume_context.py --compact` (`L1036`, `L1091-L1110`).
- **Downstream Callers**: `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_runtime_sync_and_dashboard_hardening.py`, `tests/test_gfhs_vscode_settings_guard.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% coverage across `tests/conftest.py`, `_clean_git_env` in `tests/test_lifecycle_runner.py`, and the amended compact block in `tests/test_token_throttling_acceptance.py`.

### BDD SCENARIOS

Covers: KFHM-HP-06, KFHM-EC-06, KFHM-AR-03, KFHM-FR-03

```gherkin
Scenario: [KFHM-HP-06] [Tier C - Integration] Pytest session conftest strips ambient GIT_* variables without disabling direct sync_window_title unit tests
Given an isolated temporary repository without ".vscode/settings.json" and ambient environment variables "GIT_DIR" and "GIT_WORK_TREE" exported before launching pytest
When pytest executes a test inside that session checking "os.environ" and invoking "resume_context.sync_window_title(temp_repo, epic_slug='title_probe')"
Then none of the 8 ambient Git repository-pointer variables ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX") exist in "os.environ" during test execution
And "D3NEXUS_NO_SYNC_TITLE" is not set by "tests/conftest.py", allowing "sync_window_title" to write "window.title" inside "<temp_repo>/.vscode/settings.json"

Scenario: [KFHM-EC-06] [Tier C - Integration] Token-throttling compact acceptance check passes --no-sync-title and preserves .vscode/settings.json SHA-256 invariance
Given the repository's "tests/test_token_throttling_acceptance.py::test_tto_fr_04_quantitative_byte_caps_and_fail_loud" acceptance test exercising "scripts/resume_context.py --compact"
When pytest executes "tests/test_token_throttling_acceptance.py::test_tto_fr_04_quantitative_byte_caps_and_fail_loud" while ".vscode/settings.json" exists in the checkout
Then the test passes with exit code 0 and the SHA-256 digest of ".vscode/settings.json" after the test equals its SHA-256 digest before the test

Scenario: [KFHM-AR-03] [Tier C - Integration] Subprocess pytest and test_lifecycle_runner._init_git_repo under hostile GIT_DIR and GIT_WORK_TREE never mutate sentinel .git/config
Given a sentinel git repository at "<tmp>/sentinel_repo" configured with "user.name" equal to "Sentinel Owner" and raw ".git/config" bytes B0, plus an empty directory "<tmp>/child"
When a child pytest process and a direct "python3 -c 'from pathlib import Path; import tests.test_lifecycle_runner as m; d = Path(\"<tmp>/child\"); d.mkdir(parents=True, exist_ok=True); m._init_git_repo(d)'" subprocess run from the repo root with "GIT_DIR=<tmp>/sentinel_repo/.git" and "GIT_WORK_TREE=<tmp>/sentinel_repo" in their inherited environment
Then both child processes exit with code 0 and "<tmp>/sentinel_repo/.git/config" bytes equal B0 verbatim with "user.name" still equal to "Sentinel Owner"

Scenario: [KFHM-FR-03] [Tier C - Integration] Session-scoped conftest Git-env cleanup allows explicit in-test monkeypatch.setenv(GIT_DIR) overrides and restores original environment on teardown
Given a child pytest run invoked with "GIT_NAMESPACE=outer_ns" in its startup environment executing two tests where test 1 uses "monkeypatch.setenv('GIT_DIR', '<custom_git_dir>')" and test 2 inspects "os.environ.get('GIT_DIR')"
Then test 1 observes "os.environ['GIT_DIR'] == '<custom_git_dir>'", test 2 observes "'GIT_DIR' not in os.environ", and the session teardown hook restores "GIT_NAMESPACE" to "outer_ns" cleanly without error
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_git_env_isolation_integration.py::test_kfhm_ec_06_token_throttling_compact_preserves_vscode_settings_sha256` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_git_env_isolation_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_token_throttling_acceptance.py tests/test_fpg_checkpoint_and_briefs.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_gfhs_vscode_settings_guard.py tests/test_runtime_sync_and_dashboard_hardening.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/conftest.py tests/test_lifecycle_runner.py tests/test_token_throttling_acceptance.py tests/test_kfhm_git_env_isolation_integration.py && ruff format --check tests/conftest.py tests/test_kfhm_git_env_isolation_integration.py && mypy tests/conftest.py tests/test_lifecycle_runner.py tests/test_token_throttling_acceptance.py tests/test_kfhm_git_env_isolation_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/kfhm-task-04.xml tests/test_kfhm_git_env_isolation_integration.py` | exit 0; results build/test-results/kfhm-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract — `tests/conftest.py`**:
  - Define `_AMBIENT_GIT_VARS: tuple[str, ...] = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX")`.
  - Define `@pytest.fixture(scope="session", autouse=True) def _strip_ambient_git_env() -> Iterator[None]:` saving `{k: os.environ[k] for k in _AMBIENT_GIT_VARS if k in os.environ}`, popping each key from `os.environ`, yielding, and restoring the saved keys (removing any remaining keys in `_AMBIENT_GIT_VARS` that were not originally set) in `finally:`. Do **not** set `D3NEXUS_NO_SYNC_TITLE` in `tests/conftest.py`.
- **Source (`tests/test_lifecycle_runner.py`, `L923-L944`) — `_clean_git_env()` in `_git()`**:
  - Add `_AMBIENT_GIT_VARS` (same 8 keys) and `_clean_git_env() -> dict[str, str]` returning `{k: v for k, v in os.environ.items() if k not in _AMBIENT_GIT_VARS} | {"GIT_CONFIG_GLOBAL": "/dev/null"}`, passing `env=_clean_git_env()` to `subprocess.run` in `_git()` (`L925`).
- **Source (`tests/test_token_throttling_acceptance.py`, `test_tto_fr_04_quantitative_byte_caps_and_fail_loud`, `L1036`, `L1091-L1110`, `Obs 2198`)**:
  - Record `settings_path = REPO_ROOT / ".vscode" / "settings.json"` and `before_digest = hashlib.sha256(settings_path.read_bytes()).hexdigest() if settings_path.is_file() else None` before running `RESUME_SCRIPT`.
  - Pass `"--no-sync-title"` in `compact_proc` argv and `env={**os.environ, "D3NEXUS_NO_SYNC_TITLE": "1"}` to `subprocess.run`.
  - Assert `(hashlib.sha256(settings_path.read_bytes()).hexdigest() if settings_path.is_file() else None) == before_digest` after `compact_proc` completes.
  - In `test_kfhm_ec_06_token_throttling_compact_preserves_vscode_settings_sha256`, assert `"--no-sync-title"` appears in `tests/test_token_throttling_acceptance.py` and run `pytest -q tests/test_token_throttling_acceptance.py::test_tto_fr_04_quantitative_byte_caps_and_fail_loud`, asserting exit `0` and identical `.vscode/settings.json` SHA-256 digest before and after.
- **Direct helper invocation (`KFHM-AR-03`)**: Pre-create `<tmp>/child` (or invoke `python3 -c "from pathlib import Path; import tests.test_lifecycle_runner as m; d = Path('<tmp>/child'); d.mkdir(parents=True, exist_ok=True); m._init_git_repo(d)"`) from `REPO_ROOT` with `GIT_DIR=<sentinel>/.git` and `GIT_WORK_TREE=<sentinel>` in `env` to prove `_init_git_repo` is safe even outside pytest's `conftest.py`.

## Definition of Done

- [x] `tests/conftest.py` strips all 8 ambient `GIT_*` repo-pointer variables at pytest session scope without disabling direct `sync_window_title()` unit tests and restores them on teardown (V2) — exit 0, 4 passed
- [x] `tests/test_lifecycle_runner.py` `_git()` strips ambient `GIT_*` variables and sets `GIT_CONFIG_GLOBAL=/dev/null`, protecting sentinel `.git/config` files under direct Python helper invocations (V2) — exit 0, 4 passed
- [x] `tests/test_token_throttling_acceptance.py` passes `--no-sync-title` and `D3NEXUS_NO_SYNC_TITLE=1` and asserts `.vscode/settings.json` SHA-256 invariance (V2, V3) — exit 0, 4 passed (V2), 61 passed (V3)
- [x] Existing acceptance and window-title guard regression suites pass cleanly (V3) — exit 0, 61 passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, 0 issues across 4 files
- [x] Assigned BDD scenarios pass with a fresh JUnit XML report at `build/test-results/kfhm-task-04.xml` (V5) — exit 0, 4 passed, 4/4 BDD covered

## Dependencies & Blockers

- Blocked by [Task 03](../../epic/kit_foundation_hygiene_and_memory/task_03_context_memory_and_worktree_ledger_hardening.md).

## References & Rollback

- Reference HLD: [kit_foundation_hygiene_and_memory.md](../../epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md)
- Rollback: Delete `tests/conftest.py` and `tests/test_kfhm_git_env_isolation_integration.py`; revert `tests/test_lifecycle_runner.py` and `tests/test_token_throttling_acceptance.py`.

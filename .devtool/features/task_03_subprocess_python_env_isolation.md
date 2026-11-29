---
id: "task_03_subprocess_python_env_isolation"
status: "todo"
priority: "high"
assignee: null
epic: "apfs_worktree_storage_optimization"
dueDate: null
created: "2026-11-29T14:00:00+07:00"
modified: "2026-11-29T07:00:00Z"
completedAt: null
labels: ["architecture", "contract", "isolation", "worktree"]
order: "a03"
review_tier: "full"
---

# Task 03: Subprocess Python Environment Isolation in Runners

Epic: [apfs_worktree_storage_optimization](../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)

## Requirement Analysis

Make every kit subprocess runner apply `_worktree_storage.build_isolated_python_env()` for the working tree it runs in, so pool slots, epic worktrees, and native subagent checkouts import their own `src/` and never sync or mutate a shared `.venv`: `run_task_checks.py` verification rows, every capability of a Python provider in `verify_polyglot_registry.py` (including `python3 scripts/...` wrappers, not only `uv run`), and both `agy_dispatch.py` launch paths. Existing callers that pass no root keep byte-identical results, and every runner falls back to its legacy environment when the engine cannot be loaded (spec §6.2; defects 2 and 5).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `scripts/agy_dispatch.py`
- `tests/test_awso_subprocess_env_isolation.py` (new)

Read-only context:
- `.devtool/epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md`
- `.devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md`
- `scripts/_worktree_storage.py` (new)
- `scripts/persona_config.py`
- `skills/dev-implementation/resources/scripts/test_run_task_checks.py`
- `tests/test_polyglot_gate4.py`
- `tests/test_fpg_agy_dispatch.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Injection happens at the three places that spawn child processes, so prose such as "run with `UV_NO_SYNC=1 PYTHONPATH=...`" no longer has to be followed by hand.
- New parameters are keyword-only with legacy defaults, which keeps the exact-value assertions in `tests/test_polyglot_gate4.py` and `test_run_task_checks.py` valid.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_task_checks.py` (565 lines): `KIT_ROOT` and `kit_env` (`L65-L74`); `run_command` (`L261-L278`); add `_load_worktree_storage()`.
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (2392 lines): `_load_state_envelope` (`L76-L86`, pattern to mirror); `_build_capability_env` (`L1323-L1336`); `_run_capability_subprocess` (`L1339-L1440`, call at `L1406`); `execute_provider` (`L1692-L1900`, `skill` at `L1707`, call site `L1882-L1893`); add `_load_worktree_storage()`.
  - `scripts/agy_dispatch.py` (795 lines): `_load_module_by_path` (`L29-L56`); `_dispatch_direct_non_pool` (`L387-L457`, env at `L402-L405`); `_run_single_attempt` (`L460-L630`, env at `L500-L504`); add `_load_worktree_storage()` and `_isolate_launch_env()`.
  - `tests/test_awso_subprocess_env_isolation.py` (new): Tier C1 tests for the five covered scenarios.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `tests/test_polyglot_gate4.py`, `tests/test_ohk_python_env_and_doc_refusal.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_web_quality_provider.py`, `tests/test_fpg_agy_dispatch.py`, `tests/test_fpg_dispatch_and_quota.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (loads `agy_dispatch` and `verify_polyglot_registry`).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% of the changed lines across the three runners.

### BDD SCENARIOS

Covers: AWSO-HP-06, AWSO-HP-07, AWSO-EC-06, AWSO-AR-03, AWSO-FR-03

```gherkin
Scenario: [AWSO-HP-06] [Tier C - Integration] run_task_checks runs verification rows with slot-first Python isolation and the kit bin first on PATH
Given a pool slot with a "src/" directory and a ".venv" symlink to an epic-worktree venv containing an executable "bin/python"
When run_task_checks.run_command("printf '%s|%s|%s' \"$UV_NO_SYNC\" \"$PYTHONPATH\" \"$PATH\"", slot_root, 30) runs
Then the exit code is 0 and the output split on "|" yields UV_NO_SYNC "1", a PYTHONPATH whose first entry is "<slot>/src", and a PATH whose first entry is "<KIT_ROOT>/bin" and whose second entry is "<resolved venv>/bin"

Scenario: [AWSO-HP-07] [Tier C - Integration] verify_polyglot_registry isolates python3 wrapper capabilities of a Python provider, not only uv run
Given a pool slot with a symlinked ".venv" and "src/", and a registry whose provider skill is "d3nexus:python-quality-check" with a "pr" profile capability "lint" equal to ["python3", "scripts/print_env.py"], where the script writes UV_NO_SYNC and the first PYTHONPATH entry to "build/env.json"
When "verify_polyglot_registry.py .agents/quality/check_quality.json --profile pr --execute" runs with the slot as working directory
Then the provider status is "PASS" and "build/env.json" records UV_NO_SYNC "1" and a first PYTHONPATH entry of "<slot>/src"

Scenario: [AWSO-EC-06] [Tier C - Integration] Environment injection stays backward compatible for legacy callers and non-Python providers
Given base_env {"A": "1"} and a pool slot with a symlinked ".venv" and "src/"
When _build_capability_env(["python3", "-m", "pytest"], base_env), _build_capability_env(["uv", "run", "pytest"], base_env), _build_capability_env(["npx", "--no-install", "eslint", "."], base_env, root=slot, python_provider=False), and kit_env() with no argument run
Then they return None, {"A": "1", "UV_NO_SYNC": "1"}, None, and a dict with D3NEXUS_KIT and a kit-bin-first PATH but no UV_PROJECT_ENVIRONMENT key respectively
And _build_capability_env(["uv", "run", "pytest"], {"A": "1", "UV_NO_SYNC": "0"}, root=slot, python_provider=True) keeps UV_NO_SYNC "0" and sets the first PYTHONPATH entry to "<slot>/src"

Scenario: [AWSO-AR-03] [Tier C - Integration] agy_dispatch injects isolation on both launch paths without mutating os.environ
Given a pool slot with a symlinked ".venv" and "src/" used as cwd, and a fake launcher that captures its env argument
When agy_dispatch launches once through the direct non-pool path and once through the pool attempt path with launch mode "direct"
Then both captured envs carry UV_NO_SYNC "1" and a first PYTHONPATH entry of "<slot>/src"
And os.environ is byte-identical before and after both launches

Scenario: [AWSO-FR-03] [Tier C - Integration] Runners fall back to legacy environments when the storage engine cannot be loaded
Given the "_load_worktree_storage" loaders of run_task_checks, verify_polyglot_registry, and agy_dispatch patched to return None, and a pool slot with a symlinked ".venv"
When kit_env(slot), _build_capability_env(["uv", "run", "pytest"], {"A": "1"}, root=slot, python_provider=True), and the agy direct non-pool launch env run
Then kit_env carries D3NEXUS_KIT and a kit-bin-first PATH without a PYTHONPATH change, the capability env equals {"A": "1", "UV_NO_SYNC": "1"}, the agy env has no UV_PROJECT_ENVIRONMENT key, and no exception is raised
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_subprocess_env_isolation.py::test_awso_hp_06_run_task_checks_slot_first_isolation` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_subprocess_env_isolation.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest skills/dev-implementation/resources/scripts/test_run_task_checks.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_polyglot_gate4.py tests/test_ohk_python_env_and_doc_refusal.py tests/test_gfhs_fast_path_and_runner.py tests/test_web_quality_provider.py tests/test_fpg_agy_dispatch.py tests/test_fpg_dispatch_and_quota.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-implementation/resources/scripts/run_task_checks.py skills/quality_check/resources/scripts/verify_polyglot_registry.py scripts/agy_dispatch.py tests/test_awso_subprocess_env_isolation.py && ruff format --check skills/dev-implementation/resources/scripts/run_task_checks.py skills/quality_check/resources/scripts/verify_polyglot_registry.py scripts/agy_dispatch.py tests/test_awso_subprocess_env_isolation.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-implementation/resources/scripts/run_task_checks.py scripts/agy_dispatch.py tests/test_awso_subprocess_env_isolation.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_subprocess_env_isolation.py --junitxml=build/test-results/awso_task_03.xml` | exit 0; results build/test-results/awso_task_03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`run_task_checks.py` `L65-L74`, `L261-L278`)**: `KIT_ROOT = Path(__file__).resolve().parents[4]`; `kit_env()` copies `os.environ`, sets `D3NEXUS_KIT`, and prepends `KIT_ROOT / "bin"` to `os.environ["PATH"]`; `run_command(command, root, timeout)` runs `["bash", "-o", "pipefail", "-c", command]` with `cwd=root` and `env=kit_env()`. `test_TCAE_AR_01_concurrent_env_isolation` requires `kit_env()["PATH"]` to start with `f"{KIT_ROOT / 'bin'}{os.pathsep}"` and `os.environ` to stay unchanged.
- **Source (`verify_polyglot_registry.py` `L1323-L1336`, `L1406`, `L1707`, `L1882-L1893`)**: `_build_capability_env(substituted_cmd, base_env=None)` returns a copy with `setdefault("UV_NO_SYNC", "1")` only for `uv run` and `None` otherwise; `_run_capability_subprocess` calls it with only `substituted_cmd`; `execute_provider` holds `root` and `skill = provider_item.get("skill", "")`. `tests/test_polyglot_gate4.py::test_build_capability_env_uv_no_sync` pins `{"A": "1", "UV_NO_SYNC": "1"}`, the explicit `"0"` override, and `None` for `["uv", "sync"]` and `["python3", "-m", "pytest"]`.
- **Source (`agy_dispatch.py` `L29-L56`, `L402-L405`, `L500-L504`)**: `_load_module_by_path(name, path)` raises `RuntimeError` for a missing file; the direct path builds `base_env = dict(os.environ)`, applies `extra_env`, then `_pc.build_dispatch_env(argv, base_env)` (which only adjusts `HOME` for Kiro); the pool attempt path builds `launch_env = dict(os.environ)`, applies `extra_env`, and sets `REAL_HOME` for `ag_run`. Both pass `env=` to `launcher(argv, cwd=..., env=..., ...)` when a launcher is injected.
- **New contract — shared loader**: each of the three files defines `_load_worktree_storage() -> Any | None` that returns `sys.modules["_worktree_storage"]` when present, else loads `<kit>/scripts/_worktree_storage.py` (`KIT_ROOT / "scripts"` in the two skill scripts, `_SCRIPTS_DIR` in `agy_dispatch.py` via `_load_module_by_path`) under the module name `_worktree_storage`, and returns `None` on a missing file or `ImportError` / `OSError` / `SyntaxError` / `RuntimeError`. Tests patch this function to simulate an unavailable engine.
- **New contract — `run_task_checks.py`**: `kit_env(root: Path | None = None) -> dict[str, str]`: `env = dict(os.environ)`; when `root is not None` and the engine loads, `env = ws.build_isolated_python_env(root, env)`; then set `D3NEXUS_KIT` and prepend `KIT_ROOT / "bin"` to `env.get("PATH", "")` (not `os.environ`), so the kit `bin/` is first and an injected venv `bin/` is second. `run_command` passes `env=kit_env(root)`.
- **New contract — `verify_polyglot_registry.py`**: `_build_capability_env(substituted_cmd: list[str], base_env: Mapping[str, str] | None = None, *, root: Path | None = None, python_provider: bool = False) -> dict[str, str] | None`. When `root is not None and python_provider`: copy `base_env` (or `os.environ`), apply `ws.build_isolated_python_env(root, env)` when the engine loads, then `setdefault("UV_NO_SYNC", "1")` if the command is `uv run`, and return the dict. Otherwise keep the legacy body unchanged. `_run_capability_subprocess(..., python_provider: bool = False)` calls `_build_capability_env(substituted_cmd, root=root, python_provider=python_provider)`; `execute_provider` passes `python_provider=(skill == "d3nexus:python-quality-check")`. The `D3NEXUS_HEAVY_SLOT_HELD_DIR` handling after the call is unchanged.
- **New contract — `agy_dispatch.py`**: `_isolate_launch_env(cwd_path: Path, env: dict[str, str]) -> dict[str, str]` returns `env` unchanged when the engine is `None`, else `ws.build_isolated_python_env(cwd_path, env)`. The direct path applies it to `base_env` after `extra_env` and before `_pc.build_dispatch_env`; the pool attempt path applies it to `launch_env` after `extra_env` and before setting `REAL_HOME`.
- **New contract — tests**: each test docstring starts with its bracketed scenario ID; the slot fixture is a real `git worktree add` checkout whose `.venv` symlinks to an epic-worktree venv holding `bin/python` (a symlink to `sys.executable`); expected paths are compared after `.resolve()`; `UV_PROJECT_ENVIRONMENT`, `VIRTUAL_ENV`, `UV_NO_SYNC`, and `PYTHONPATH` are removed from the test process environment with `monkeypatch.delenv(..., raising=False)` before each scenario; HP-07 runs the CLI as a subprocess with `cwd` set to the slot and a committed `.agents/quality/check_quality.json` + `python-quality.json` in the fixture repository.

## Definition of Done

- [ ] `run_task_checks.run_command` rows, Python-provider capabilities in `verify_polyglot_registry.py`, and both `agy_dispatch.py` launch paths receive `build_isolated_python_env` isolation (V2, V5)
- [ ] Legacy calls without `root` return byte-identical results and an unavailable engine falls back cleanly (V2, V3)
- [ ] All five assigned scenarios pass with JUnit XML at `build/test-results/awso_task_03.xml` (V2, V5)
- [ ] Runner, Gate 4, and dispatch regression suites pass (V3)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed Python files (V4)

## Dependencies & Blockers

- Blocked by [Task 01](../epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md) (`build_isolated_python_env` must exist).

## References & Rollback

- Reference HLD: [apfs_worktree_storage_optimization.md](../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)
- Rollback: revert the three runner files and delete `tests/test_awso_subprocess_env_isolation.py`.

---
id: "task_03_subprocess_python_env_isolation"
status: "done"
priority: "high"
assignee: null
epic: "apfs_worktree_storage_optimization"
dueDate: null
created: "2026-11-29T14:00:00+07:00"
modified: "2026-11-29T11:47:52Z"
completedAt: "2026-11-29T11:47:52Z"
labels: ["architecture", "contract", "isolation", "worktree"]
order: "a03"
review_tier: "full"
---

# Task 03: Subproject-Aware Python Environment Isolation in Runners

Epic: [apfs_worktree_storage_optimization](../../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)

## Requirement Analysis

Make every kit subprocess runner apply `_worktree_storage.build_isolated_python_env()` for the working tree and Python project it runs in, so pool slots, epic worktrees, and native subagent checkouts import their own source, never sync or mutate a shared `.venv`, and cannot import parent-only modules: `run_task_checks.py` verification rows, every capability of a Python provider in `verify_polyglot_registry.py` (including `uv --directory <dir> run ...` and `python3 scripts/...` wrappers), and both `agy_dispatch.py` launch paths. Each runner selects the project from the command itself (`uv --directory/--project`), else the single Python project of the tree; when that is ambiguous it strips any inherited injection and protects shared venvs with `UV_NO_SYNC=1` instead of guessing. Existing callers that pass no root keep their results (now also recognising `uv --directory <dir> run` as a `uv run`), and every runner falls back to its legacy environment when the engine cannot be loaded (spec §6.2; observations `#2041`, `#2043`; Principal Review round 1 findings 6, 7, 9, round 2 finding 4, round 3 finding 2; `[SE-25]`, `[SE-28]`).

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
- `scripts/_isolation_site/sitecustomize.py` (new)
- `scripts/persona_config.py`
- `skills/dev-implementation/resources/scripts/test_run_task_checks.py`
- `tests/test_polyglot_gate4.py`
- `tests/test_fpg_agy_dispatch.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Injection happens where child processes are spawned, so "run with `UV_NO_SYNC=1 PYTHONPATH=...`" no longer has to be followed by hand.
- Project selection is explicit when the command says so (`uv --directory/--project`, parsed per verification row) and conservative otherwise: a row or wrapper in a monorepo with several Python subprojects only gets `UV_NO_SYNC=1` with any inherited injection stripped, never a guessed or inherited `UV_PROJECT_ENVIRONMENT` that would redirect another subproject's `uv` calls.
- New parameters are keyword-only with legacy defaults, keeping the exact-value assertions in `tests/test_polyglot_gate4.py` and `test_run_task_checks.py`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_task_checks.py` (565 lines): `KIT_ROOT` and `kit_env` (`L65-L74`); `run_command` (`L261-L278`); add `_load_worktree_storage()`.
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (2392 lines): `_load_state_envelope` (`L76-L86`, pattern to mirror); `_build_capability_env` (`L1323-L1336`); `_run_capability_subprocess` (`L1339-L1440`, call at `L1406`); `execute_provider` (`L1692-L1900`, `skill` at `L1707`, call site `L1882-L1893`); add `_load_worktree_storage()` and `_is_uv_run()`.
  - `scripts/agy_dispatch.py` (795 lines): `_load_module_by_path` (`L29-L56`); `_dispatch_direct_non_pool` (`L387-L457`, env at `L402-L405`); `_run_single_attempt` (`L460-L630`, env at `L500-L504`); add `_load_worktree_storage()` and `_isolate_launch_env()`.
  - `tests/test_awso_subprocess_env_isolation.py` (new): Tier C1 tests for the seven covered scenarios.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `tests/test_polyglot_gate4.py`, `tests/test_ohk_python_env_and_doc_refusal.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_web_quality_provider.py`, `tests/test_fpg_agy_dispatch.py`, `tests/test_fpg_dispatch_and_quota.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (loads `agy_dispatch` and `verify_polyglot_registry`).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% of the changed lines across the three runners.

### BDD SCENARIOS

Covers: AWSO-HP-06, AWSO-HP-07, AWSO-HP-13, AWSO-EC-06, AWSO-EC-12, AWSO-AR-03, AWSO-FR-03

```gherkin
Scenario: [AWSO-HP-06] [Tier C - Integration] run_task_checks runs verification rows with slot-first Python isolation and the kit bin first on PATH
Given a pool slot with a "src/" directory, a root pyproject.toml, and a ".venv" symlink to an epic-worktree venv containing an executable "bin/python"
When run_task_checks.run_command("printf '%s|%s|%s' \"$UV_NO_SYNC\" \"$PYTHONPATH\" \"$PATH\"", slot_root, 30) runs
Then the exit code is 0 and the output split on "|" yields UV_NO_SYNC "1", a PYTHONPATH whose first entry is "<slot>/src", and a PATH whose first entry is "<KIT_ROOT>/bin" and whose second entry is "<resolved venv>/bin"

Scenario: [AWSO-HP-07] [Tier C - Integration] verify_polyglot_registry isolates python3 wrapper capabilities of a Python provider, not only uv run
Given a pool slot with a symlinked ".venv", "src/", and a root pyproject.toml, and a registry whose provider skill is "d3nexus:python-quality-check" with a "pr" profile capability "lint" equal to ["python3", "scripts/print_env.py"], where the script writes UV_NO_SYNC and the first PYTHONPATH entry to "build/env.json"
When "verify_polyglot_registry.py .agents/quality/check_quality.json --profile pr --execute" runs with the slot as working directory
Then the provider status is "PASS" and "build/env.json" records UV_NO_SYNC "1" and a first PYTHONPATH entry of "<slot>/src"

Scenario: [AWSO-HP-13] [Tier C - Integration] Runners isolate uv --directory subprojects and default to the single Python subproject of a polyglot monorepo
Given a pool slot shaped like D3Nexus — root "Cargo.toml" and no root "pyproject.toml", "apps/align-worker" with pyproject.toml, uv.lock, "src/", and a ".venv" symlink to an epic-worktree venv, and ".agents/quality/python-quality.json" whose bootstrap is [["uv", "--directory", "apps/align-worker", "sync"]]
When _build_capability_env(["uv", "--directory", "apps/align-worker", "run", "pytest"], {"A": "1"}, root=slot, python_provider=True), the same call without root, and run_task_checks.run_command("printf '%s' \"$PYTHONPATH\"", slot_root, 30) run
Then the first returns UV_NO_SYNC "1", UV_PROJECT_ENVIRONMENT equal to the resolved "apps/align-worker" epic venv, and a first PYTHONPATH entry of "<slot>/apps/align-worker/src"
And the second returns {"A": "1", "UV_NO_SYNC": "1"}
And the run_command output starts with "<slot>/apps/align-worker/src"

Scenario: [AWSO-EC-06] [Tier C - Integration] Environment injection stays backward compatible for legacy callers and non-Python providers and stays conservative for ambiguous monorepos
Given base_env {"A": "1"} and a pool slot with a root pyproject.toml, a symlinked ".venv", and "src/"
When _build_capability_env(["python3", "-m", "pytest"], base_env), _build_capability_env(["uv", "run", "pytest"], base_env), _build_capability_env(["uv", "--directory", "apps/x", "run", "pytest"], base_env), _build_capability_env(["npx", "--no-install", "eslint", "."], base_env, root=slot, python_provider=False), and kit_env() with no argument run
Then they return None, {"A": "1", "UV_NO_SYNC": "1"}, {"A": "1", "UV_NO_SYNC": "1"}, None, and a dict with D3NEXUS_KIT and a kit-bin-first PATH but no UV_PROJECT_ENVIRONMENT key respectively
And _build_capability_env(["uv", "run", "pytest"], {"A": "1", "UV_NO_SYNC": "0"}, root=slot, python_provider=True) forces UV_NO_SYNC "1" and sets the first PYTHONPATH entry to "<slot>/src"
And in a slot with two Python subprojects and no root pyproject.toml, _build_capability_env(["python3", "scripts/x.py"], {"A": "1"}, root=slot, python_provider=True) returns {"A": "1", "UV_NO_SYNC": "1"}

Scenario: [AWSO-EC-12] [Tier C - Integration] run_task_checks takes the project from each row's uv command in a multi-subproject monorepo, including operators without spaces and a literal cd, and strips inherited isolation when the project is ambiguous
Given a pool slot with no root pyproject.toml and two Python subprojects "apps/a" and "apps/b", each holding pyproject.toml, uv.lock, "src/", and a ".venv" symlink to its own epic-worktree venv with an executable "bin/python", and a test process environment set to build_isolated_python_env(slot, {"PATH": <PATH>}, project_subdir="apps/a")
When run_task_checks.run_command runs, in the slot with timeout 30, the command "printf '%s|%s|%s' \"$UV_NO_SYNC\" \"$UV_PROJECT_ENVIRONMENT\" \"$PYTHONPATH\"" followed by (a) "; true || uv --directory apps/b run pytest", (b) "; true || uv --directory apps/a run pytest; true || uv --directory apps/b run pytest", (c) ";false&&uv --directory apps/a run pytest;true||uv --directory apps/b run pytest", and (d) "; cd apps/b&&true||uv run pytest"
Then (a) and (d) print UV_NO_SYNC "1", UV_PROJECT_ENVIRONMENT equal to the resolved "apps/b" epic venv, and a PYTHONPATH whose first entry is "<slot>/apps/b/src"
And (b) and (c) print UV_NO_SYNC "1", an empty UV_PROJECT_ENVIRONMENT, and a PYTHONPATH containing neither "<slot>/apps/a/src" nor the isolation shim directory, and run_task_checks writes one stderr line containing "python isolation not applied" for each of them
And the agy_dispatch direct non-pool launch env with the slot as cwd carries UV_NO_SYNC "1" and no UV_PROJECT_ENVIRONMENT or D3NEXUS_EDITABLE_REMAP key

Scenario: [AWSO-AR-03] [Tier C - Integration] agy_dispatch injects isolation on both launch paths without mutating os.environ
Given a pool slot with a root pyproject.toml, a symlinked ".venv", and "src/" used as cwd, and a fake launcher that captures its env argument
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
- **Source (`verify_polyglot_registry.py` `L1323-L1336`, `L1406`, `L1707`, `L1882-L1893`)**: `_build_capability_env(substituted_cmd, base_env=None)` returns a copy with `setdefault("UV_NO_SYNC", "1")` only when `Path(cmd[0]).name == "uv" and cmd[1] == "run"`, else `None`; `_run_capability_subprocess` passes only `substituted_cmd`; `execute_provider` holds `root` and `skill`. `tests/test_polyglot_gate4.py::test_build_capability_env_uv_no_sync` pins `{"A": "1", "UV_NO_SYNC": "1"}`, the explicit `"0"` override, and `None` for `["uv", "sync"]` and `["python3", "-m", "pytest"]`.
- **Source (`agy_dispatch.py` `L29-L56`, `L402-L405`, `L500-L504`)**: `_load_module_by_path(name, path)` raises `RuntimeError` for a missing file; the direct path builds `base_env = dict(os.environ)`, applies `extra_env`, then `_pc.build_dispatch_env(argv, base_env)` (only adjusts `HOME` for Kiro); the pool attempt path builds `launch_env = dict(os.environ)`, applies `extra_env`, and sets `REAL_HOME` for `ag_run`. Both hand `env=` to an injected `launcher(argv, cwd=..., env=..., ...)`.
- **Source (`scripts/_worktree_storage.py`, Task 01)**: `build_isolated_python_env(worktree_root, base_env=None, *, project_subdir=None)` (with `project_subdir=None` it uses `default_python_project(root)` and returns the env unchanged when that is `None`), `parse_uv_command(argv) -> UvCommand(subcommand, project_subdir)`, `uv_projects_in_shell(command) -> tuple[str, ...] | None` (splits shell operators even without spaces, follows literal relative `cd`, and returns `None` when a `uv` start directory cannot be known), and `build_command_python_env(worktree_root, base_env=None, *, command_projects=()) -> tuple[dict[str, str], str]` (maps each directory to its nearest `pyproject.toml` ancestor; `None` counts as ambiguous) with outcomes `"explicit"`, `"auto"`, `"none"`, and `"ambiguous"` (the last strips inherited injection and sets only `UV_NO_SYNC`).
- **New contract — shared loader**: each of the three files defines `_load_worktree_storage() -> Any | None` returning `sys.modules["_worktree_storage"]` when present, else loading `<kit>/scripts/_worktree_storage.py` (`KIT_ROOT / "scripts"` in the two skill scripts, `_SCRIPTS_DIR` via `_load_module_by_path` in `agy_dispatch.py`) under the module name `_worktree_storage`, and returning `None` on a missing file or `ImportError` / `OSError` / `SyntaxError` / `RuntimeError`. Tests patch this function to simulate an unavailable engine.
- **New contract — `run_task_checks.py`** (`[SE-25]`): `kit_env(root: Path | None = None, command: str | None = None) -> dict[str, str]`: `env = dict(os.environ)`; when `root is not None` and the engine loads, `env, outcome = ws.build_command_python_env(root, env, command_projects=ws.uv_projects_in_shell(command) if command else ())`, and outcome `"ambiguous"` writes one stderr line `run_task_checks: python isolation not applied (ambiguous project); name it with uv --directory <dir>`; then set `D3NEXUS_KIT` and prepend `KIT_ROOT / "bin"` to `env.get("PATH", "")`, so the kit `bin/` is first and an injected venv `bin/` second. `run_command(command, root, timeout)` passes `env=kit_env(root, command)`.
- **New contract — `verify_polyglot_registry.py`**:
  - `_is_uv_run(cmd: list[str]) -> bool`: uses `ws.parse_uv_command(cmd).subcommand == "run"` when the engine loads, else the legacy positional rule (`Path(cmd[0]).name == "uv" and cmd[1] == "run"`).
  - `_build_capability_env(substituted_cmd: list[str], base_env: Mapping[str, str] | None = None, *, root: Path | None = None, python_provider: bool = False) -> dict[str, str] | None`. When `root is not None and python_provider`: `env = dict(base_env or os.environ)`; when the engine loads, `projects = (ws.parse_uv_command(substituted_cmd).project_subdir,)` when `Path(substituted_cmd[0]).name == "uv"`, else `()`, and `env = ws.build_command_python_env(root, env, command_projects=projects)[0]`; then `env.setdefault("UV_NO_SYNC", "1")` for every Python-provider capability (spec §6.2; a value the engine forced is already present); return `env`. Otherwise: return a copy with `setdefault("UV_NO_SYNC", "1")` when `_is_uv_run(substituted_cmd)`, else `None`.
  - `_run_capability_subprocess(..., python_provider: bool = False)` calls `_build_capability_env(substituted_cmd, root=root, python_provider=python_provider)`; `execute_provider` passes `python_provider=(skill == "d3nexus:python-quality-check")`. The `D3NEXUS_HEAVY_SLOT_HELD_DIR` handling stays.
- **New contract — `agy_dispatch.py`**: `_isolate_launch_env(cwd_path: Path, env: dict[str, str]) -> dict[str, str]` returns `env` unchanged when the engine is `None`, else `ws.build_command_python_env(cwd_path, env)[0]` (auto project; an ambiguous monorepo gets the stripped `UV_NO_SYNC`-only fallback). The direct path applies it to `base_env` after `extra_env` and before `_pc.build_dispatch_env`; the pool attempt path applies it to `launch_env` after `extra_env` and before setting `REAL_HOME`.
- **New contract — tests**: each docstring starts with its bracketed scenario ID; slots are real `git worktree add` checkouts whose `.venv` (or `apps/align-worker/.venv`) symlinks to an epic-worktree venv holding `bin/python` (a symlink to `sys.executable`); expected paths are compared after `.resolve()`; `UV_PROJECT_ENVIRONMENT`, `VIRTUAL_ENV`, `UV_NO_SYNC`, `PYTHONPATH`, `D3NEXUS_EDITABLE_REMAP`, `D3NEXUS_PYISO_PYTHONPATH`, `D3NEXUS_PYISO_PATH`, and `D3NEXUS_PYISO_VENV` are removed from the test process with `monkeypatch.delenv(..., raising=False)` (EC-12 then sets the injected keys with `monkeypatch.setenv`); HP-07 runs the CLI as a subprocess with `cwd` set to the slot and a committed `.agents/quality/check_quality.json` + `python-quality.json`.

## Definition of Done

- [x] `run_task_checks.run_command` rows, Python-provider capabilities in `verify_polyglot_registry.py` (including `uv --directory` subprojects), and both `agy_dispatch.py` launch paths receive engine isolation (V2, V5) — exit 0, 24 passed
- [x] Legacy calls without `root` keep their results, recognise `uv --directory <dir> run`, and an unavailable engine falls back cleanly (V2, V3) — exit 0, 24 passed + 53 unittest + 80 pytest passed
- [x] Verification rows naming one `uv --directory/--project` subproject get that subproject's isolation, and ambiguous rows get only `UV_NO_SYNC=1` with inherited injection stripped (V2, V5) — exit 0, 24 passed
- [x] All seven assigned scenarios pass with JUnit XML at `build/test-results/awso_task_03.xml` (V2, V5) — exit 0, 7/7 scenarios in JUnit XML
- [x] Runner, Gate 4, and dispatch regression suites pass (V3) — exit 0, 53 unittest + 80 pytest passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed Python files (V4) — exit 0, ruff + format + mypy 10 source files clean

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md) (`build_isolated_python_env` and `parse_uv_command` must exist).

## References & Rollback

- Reference HLD: [apfs_worktree_storage_optimization.md](../../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)
- Rollback: revert the three runner files and delete `tests/test_awso_subprocess_env_isolation.py`.

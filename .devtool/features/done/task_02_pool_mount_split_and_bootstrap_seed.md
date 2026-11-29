---
id: "task_02_pool_mount_split_and_bootstrap_seed"
status: "done"
priority: "high"
assignee: null
epic: "apfs_worktree_storage_optimization"
dueDate: null
created: "2026-11-29T14:00:00+07:00"
modified: "2026-11-29T11:50:10Z"
completedAt: "2026-11-29T11:50:10Z"
labels: ["architecture", "concurrency", "contract", "storage", "worktree"]
order: "a02"
review_tier: "full"
---

# Task 02: Pool Mount Split, `pool_mounts` Schema Parity, and Subproject-Aware Bootstrap

Epic: [apfs_worktree_storage_optimization](../../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)

## Requirement Analysis

Move mutable build and codegen trees (`.astro`, `apps/*/.astro`, `target`, `.gradle`, `android/.gradle`, `packages/*/android/.gradle`, `packages/*/android/local.properties`, `.build`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`) to per-slot CoW clones and keep symlinks only for package stores (`node_modules`, `apps/*/node_modules`, `Pods`, `.venv`, `apps/*/.venv`); route `_copy_cow_tree` through `_worktree_storage.clone_apfs_tree_safe`; give `pool_mounts` one entry schema (`path`, `mode`, boolean `optional`) across `_provider_manifest_common.py`, `check-quality.schema.json`, and the registry; and make `bootstrap_worktree.sh` strip any isolation environment a parent agent injected, call `bootstrap-seed`, verify seeded subprojects with `uv … sync … --check`, bootstrap Python and Web subprojects of monorepos without root manifests, honour `.fvmrc` and Dart Pub Workspaces, and stop with exit `3` on a disk BLOCK. Update the four existing assertions that pinned the old symlink set, and switch the `setup_quality_check` scaffolder and polyglot template — which write `target`, `.gradle`, and `.build` as explicit `symlink` entries into every new `check_quality.json`, overriding the new defaults — to `cow_copy` (spec §5.3, §6.1; observations `#2042`–`#2044`; Principal Review round 1 finding 4, round 2 finding 3; `[SE-10]`, `[SE-13]`–`[SE-15]`, `[SE-17]`, `[SE-24]`, `[SE-29]`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`
- `skills/quality_check/resources/scripts/_provider_manifest_common.py`
- `skills/quality_check/resources/schemas/check-quality.schema.json`
- `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`
- `tests/test_stack_lifecycle_registry.py`
- `tests/test_plq_worker_pool_polyglot.py`
- `tests/test_plq_end_to_end_acceptance.py`
- `tests/test_awso_pool_mounts_and_bootstrap.py` (new)
- `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py`
- `skills/setup_quality_check/resources/templates/polyglot-check-quality.template.json`
- `tests/test_plq_quality_contracts_and_scaffolder.py`

Read-only context:
- `.devtool/epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md`
- `.devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md`
- `scripts/_worktree_storage.py` (new)
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/quality_check/resources/scripts/validate_quality_contract.py`
- `skills/dev-implementation/resources/scripts/test_bootstrap_worktree_validation.sh`
- `tests/test_ohk_python_env_and_doc_refusal.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Each slot clones its mutable trees once in `init_slots`; `sync_slot` already excludes every active mount from `git clean`, so incremental build and codegen state survives across waves without cross-slot lock races or `astro sync` overwrites.
- `uv … sync … --check` keeps the spec's "skip redundant sync" goal while guaranteeing that the selected extras and groups are really installed; when the check fails the incremental sync on the seeded venv is still cheap.
- Every bootstrap change is guarded: without `$KIT_ROOT/scripts/_worktree_storage.py` the script behaves exactly as before.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (2314 lines): `DEFAULT_SYMLINK_MOUNTS` / `DEFAULT_COW_COPY_MOUNTS` (`L44-L65`); `_remove_path` and `_copy_cow_tree` (`L1852-L1876`); `_load_pool_mounts_with_errors` (`L1914-L1975`); add `POOL_MOUNT_ENTRY_KEYS` and `_load_worktree_storage()`.
  - `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` (231 lines): `_strip_isolation_env` call after `WORKTREE_NAME` (`L36`); seed block after the `.env` loop (`L56-L61`); Python block (`L63-L147`); Web block (`L156-L166`); `secureFiles` copy (`L190-L192`); `melos bootstrap` (`L226-L227`).
  - `skills/quality_check/resources/scripts/_provider_manifest_common.py` (415 lines): `validate_pool_mounts` (`L83-L140`).
  - `skills/quality_check/resources/schemas/check-quality.schema.json`: `pool_mounts` item (`L60-L82`).
  - `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`: `.astro` assertion (`L60-L70`).
  - `tests/test_stack_lifecycle_registry.py` (1414 lines): `test_pool_workspace_strategy_symlink_cow_copy_and_tracked_xcconfig_protection` (`L697-L800`, edit `L758-L773`).
  - `tests/test_plq_worker_pool_polyglot.py` (912 lines): `test_plq_hp_05_worker_pool_symlink_and_cow_mounts` (`L262-L364`, edit `L264-L275`, `L334-L338`).
  - `tests/test_plq_end_to_end_acceptance.py` (1007 lines): slot assertions (`L724-L732`, edit `L726`).
  - `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py`: `_STACK_POOL_MOUNTS` (`L74-L99`).
  - `skills/setup_quality_check/resources/templates/polyglot-check-quality.template.json`: `pool_mounts` (`L17-L26`).
  - `tests/test_plq_quality_contracts_and_scaffolder.py`: scaffolded mount assertions (`L245-L250`; the `target` assertion is on line 249).
  - `tests/test_awso_pool_mounts_and_bootstrap.py` (new): Tier C1 tests for the nine covered scenarios.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`CACHE_DIR_CANDIDATES`, `link_shared_caches`, `_get_excluded_mounts`), `skills/quality_check/resources/scripts/validate_quality_contract.py` (`L90`), `skills/quality_check/resources/scripts/test_validate_quality_contract.py`, `tests/test_plq_quality_contracts_and_scaffolder.py`, `tests/test_ohk_python_env_and_doc_refusal.py`, `tests/test_ohk_worktree_and_pool.py`, `tests/test_trc_worker_pool_triage.py`, `skills/dev-implementation/resources/scripts/test_bootstrap_worktree_validation.sh`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% of the changed lines in `_stack_lifecycle_registry.py` and `_provider_manifest_common.py`.

### BDD SCENARIOS

Covers: AWSO-HP-04, AWSO-HP-05, AWSO-HP-12, AWSO-EC-05, AWSO-EC-11, AWSO-ST-02, AWSO-AR-02, AWSO-AR-06, AWSO-FR-02

```gherkin
Scenario: [AWSO-HP-04] [Tier C - Integration] Pool slots CoW-clone mutable build and codegen trees and keep symlinks only for package stores
Given an epic worktree with gitignored "target/debug/app.bin", ".gradle/8.5/fileHashes/fileHashes.bin", "android/.gradle/8.5/x.bin", ".build/debug/out.o", ".astro/types.d.ts", "apps/web/.astro/data-store.json", ".pytest_cache/v/cache/lastfailed", ".mypy_cache/3.12/x.json", ".ruff_cache/0.6/y", "packages/plugin/android/local.properties", "node_modules/pkg/index.js", "apps/web/node_modules/pkg/index.js", a ".venv" directory, and an "apps/worker/.venv" directory
When "manage_worker_pool.py init <epic> --pool-size 1" runs and then "manage_worker_pool.py sync <epic> --slot 1 --task task_02 --status working" runs
Then in "<epic>-slot-1" the paths "target", ".gradle", "android/.gradle", ".build", ".astro", "apps/web/.astro", ".pytest_cache", ".mypy_cache", ".ruff_cache", and "packages/plugin/android/local.properties" are real non-symlink entries whose files are byte-identical to the epic worktree, while "node_modules", "apps/web/node_modules", ".venv", and "apps/worker/.venv" are symlinks resolving into the epic worktree
And writing "slot" to "<epic>-slot-1/target/debug/app.bin" leaves "<epic_wt>/target/debug/app.bin" unchanged
And a second "sync ... --status working" keeps "<epic>-slot-1/target/debug/app.bin" reading "slot" and "git status --porcelain" in the slot prints nothing

Scenario: [AWSO-HP-05] [Tier C - Integration] bootstrap_worktree.sh strips inherited isolation and replaces redundant uv sync with a verified check after a CoW seed while still running custom bootstrap commands
Given a main checkout and a linked worktree with identical uv.lock and pyproject installation sections, a healthy "<repo_root>/.venv", and ".agents/quality/python-quality.json" whose "bootstrap" is [["uv", "sync", "--all-extras"], ["python3", "-c", "open('custom.marker','w').write('ok')"]], with a recording fake "uv" first on PATH that exits 0 when its argv contains "--check" and records UV_PROJECT_ENVIRONMENT, VIRTUAL_ENV, UV_NO_SYNC, D3NEXUS_EDITABLE_REMAP, and PYTHONPATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0", D3NEXUS_DISK_WARN_GB "0", and a parent-injected environment carrying UV_PROJECT_ENVIRONMENT, VIRTUAL_ENV, and D3NEXUS_PYISO_VENV "<repo_root>/.venv", UV_NO_SYNC "1", D3NEXUS_EDITABLE_REMAP "<repo_root>=<other>", PYTHONPATH "<repo_root>/src:<shim_dir>:/extra", and D3NEXUS_PYISO_PYTHONPATH "<repo_root>/src:<shim_dir>"
Then it exits 0, "<worktree>/.venv/bin/python" exists, the fake uv recorded exactly one invocation with argv ["sync", "--all-extras", "--check"], and "<worktree>/custom.marker" reads "ok"
And that invocation saw no UV_PROJECT_ENVIRONMENT, VIRTUAL_ENV, UV_NO_SYNC, or D3NEXUS_EDITABLE_REMAP and a PYTHONPATH of exactly "/extra"

Scenario: [AWSO-HP-12] [Tier C - Integration] Flutter worktrees honour .fvmrc and Dart Pub Workspaces and seed .dart_tool from a matching pubspec.lock
Given a main checkout shaped like nexus — ".fvmrc" pinning "3.47.0", a root "pubspec.yaml" with "workspace:" members "packages/core" and "packages/plugin", a committed "pubspec.lock", gitignored "secureFiles/dev.json" and ".dart_tool/package_config.json", no "melos.yaml", and a committed stub ".agents/skills/copy_secure_configurations/resources/scripts/copy_secure_files.sh" — and a linked worktree with an identical "pubspec.lock", with recording fakes "fvm", "flutter", and "melos" first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0", and again for a second linked worktree whose branch also commits a "melos.yaml"
Then the first run exits 0, "<worktree>/.dart_tool/package_config.json" matches the main checkout's file, the fake fvm recorded exactly ["flutter", "pub", "get"], and the fake flutter and melos recorded nothing
And the second run exits 0 and the fake fvm recorded exactly ["dart", "run", "melos", "bootstrap"]

Scenario: [AWSO-EC-05] [Tier C - Integration] materialize_mounts replaces legacy target and .astro symlinks, skips absent caches, and never mounts tracked paths
Given a slot created under the previous defaults where "target" and ".astro" are symlinks into the epic worktree, an epic worktree with gitignored "target/debug/app.bin" and ".astro/types.d.ts" and no ".pytest_cache", and a repository that tracks ".build/manifest.json"
When PoolWorkspaceStrategy.materialize_mounts(epic_wt, slot) runs
Then the slot "target" and ".astro" are real directories whose files match the epic worktree, and materialized["cow_copy"] contains "target" and ".astro" but neither ".pytest_cache" nor ".build"
And the slot ".build/manifest.json" is the unchanged tracked checkout file and not a symlink

Scenario: [AWSO-EC-11] [Tier C - Integration] bootstrap_worktree.sh bootstraps a polyglot monorepo without root Python or Web manifests
Given the AWSO-EC-09 main checkout and a linked worktree with identical lockfiles, with recording fakes "uv" (exit 0 when its argv contains "--check"), "npm", and "cargo" first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then it exits 0, the fake uv recorded exactly one invocation with argv ["--directory", "apps/align-worker", "sync", "--check"], the fake npm recorded exactly ["--prefix", "apps/learning-web", "install"], and the fake cargo recorded ["check", "--workspace"]

Scenario: [AWSO-ST-02] [Tier C - Integration] Changed lockfiles fall back to a normal uv sync, a failed check triggers the real sync, and Rust target is seeded before cargo check
Given a linked worktree whose uv.lock differs from the main checkout's (which has a healthy ".venv"), a pyproject with optional dependencies and a "dev" dependency group, a Cargo.toml, and a gitignored "<repo_root>/target/debug/app.bin", with recording fake "uv" and fake "cargo" (which records whether "target/debug/app.bin" exists when invoked) first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then it exits 0, the fake uv recorded exactly one invocation with argv ["sync", "--all-extras", "--group", "dev"], and "<worktree>/.venv" does not exist
And the fake cargo recorded argv ["check", "--workspace"] with "target_seeded" true
When a second worktree has an identical uv.lock and the fake uv exits 1 whenever its argv contains "--check"
Then the fake uv recorded ["sync", "--all-extras", "--group", "dev", "--check"] followed by ["sync", "--all-extras", "--group", "dev"]

Scenario: [AWSO-AR-02] [Tier C - Integration] PoolWorkspaceStrategy delegates cloning to the engine and never symlinks a heavy cow_copy mount it could not clone
Given "skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py" and a gitignored epic "target" holding a 65 MiB sparse file, with a fake failing "cp" first on PATH
When its mount constants and source text are inspected and materialize_mounts(epic_wt, slot) runs
Then DEFAULT_SYMLINK_MOUNTS equals ("node_modules", "apps/*/node_modules", "Pods", ".venv", "apps/*/.venv") and DEFAULT_COW_COPY_MOUNTS ends with (".astro", "apps/*/.astro", "target", ".gradle", "android/.gradle", "packages/*/android/.gradle", "packages/*/android/local.properties", ".build", ".pytest_cache", ".mypy_cache", ".ruff_cache")
And the source contains neither the cp argument '"-R"' nor "symlinks=False"
And the slot has no "target" entry at all and materialized["symlink"] does not contain "target"

Scenario: [AWSO-AR-06] [Tier C - Integration] pool_mounts accepts an optional boolean consistently across the registry validator, the JSON Schema, and PoolWorkspaceStrategy
Given a check_quality.json carrying the exact lyrics-sync "pool_mounts" block [{"path": ".venv", "mode": "symlink", "optional": true}, {"path": ".pytest_cache", "mode": "cow_copy", "optional": true}, {"path": ".mypy_cache", "mode": "cow_copy", "optional": true}, {"path": ".ruff_cache", "mode": "cow_copy", "optional": true}]
When validate_quality_contract.py validates the registry, the JSON Schema "pool_mounts" item properties are read, and PoolWorkspaceStrategy.from_repo(...) loads it
Then the registry validates with 0 findings, PoolWorkspaceStrategy reports validation_errors == (), no resolved rule path equals "work" or "out", and the allowed entry keys of _provider_manifest_common.py, _stack_lifecycle_registry.py, and check-quality.schema.json are all exactly {"path", "mode", "optional"}
And an entry {"path": "x", "mode": "symlink", "optional": "yes"} yields the finding "invalid_pool_mount_optional" from the validator and a validation error from PoolWorkspaceStrategy, while an entry with "extra": 1 still yields "unknown_field"

Scenario: [AWSO-FR-02] [Tier C - Integration] bootstrap_worktree.sh halts on a disk BLOCK and falls back to legacy sync when the engine is absent
Given a linked Python worktree with matching dependency fingerprints and a recording fake "uv" first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs (a) with D3NEXUS_DISK_MIN_GB "1000000", and (b) from a copied kit layout whose "scripts/_worktree_storage.py" is absent, with D3NEXUS_DISK_MIN_GB "0"
Then (a) exits 3, the fake uv recorded 0 invocations, and stderr contains "d3nexus worktree-gc"
And (b) exits 0 and the fake uv recorded exactly one invocation whose first argv token is "sync"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_pool_mounts_and_bootstrap.py::test_awso_hp_04_slots_cow_clone_mutable_build_trees` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_pool_mounts_and_bootstrap.py tests/test_stack_lifecycle_registry.py tests/test_plq_worker_pool_polyglot.py tests/test_plq_end_to_end_acceptance.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest skills/quality_check/resources/scripts/test_validate_quality_contract.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_plq_quality_contracts_and_scaffolder.py tests/test_ohk_python_env_and_doc_refusal.py tests/test_ohk_worktree_and_pool.py tests/test_trc_worker_pool_triage.py && bash skills/dev-implementation/resources/scripts/test_bootstrap_worktree_validation.sh` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py skills/quality_check/resources/scripts/_provider_manifest_common.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_stack_lifecycle_registry.py tests/test_plq_worker_pool_polyglot.py tests/test_plq_end_to_end_acceptance.py tests/test_awso_pool_mounts_and_bootstrap.py && ruff format --check skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py tests/test_plq_quality_contracts_and_scaffolder.py skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py skills/quality_check/resources/scripts/_provider_manifest_common.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_stack_lifecycle_registry.py tests/test_plq_worker_pool_polyglot.py tests/test_plq_end_to_end_acceptance.py tests/test_awso_pool_mounts_and_bootstrap.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py tests/test_plq_quality_contracts_and_scaffolder.py skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py skills/quality_check/resources/scripts/_provider_manifest_common.py skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_stack_lifecycle_registry.py tests/test_plq_worker_pool_polyglot.py tests/test_plq_end_to_end_acceptance.py tests/test_awso_pool_mounts_and_bootstrap.py --ignore-missing-imports --follow-imports=silent && python3 -m json.tool skills/quality_check/resources/schemas/check-quality.schema.json && python3 -m json.tool skills/setup_quality_check/resources/templates/polyglot-check-quality.template.json && bash -n skills/dev-implementation/resources/scripts/bootstrap_worktree.sh && shellcheck skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_pool_mounts_and_bootstrap.py --junitxml=build/test-results/awso_task_02.xml` | exit 0; results build/test-results/awso_task_02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`_stack_lifecycle_registry.py` `L44-L65`, `L1852-L1876`, `L1914-L1975`, `L2011-L2055`)**: `DEFAULT_SYMLINK_MOUNTS = ("target", "node_modules", ".astro", ".venv", ".gradle", ".build", "Pods")`; `_copy_cow_tree` runs `["cp", "-c", "-R", ...]` with an unbounded `shutil.copytree(..., symlinks=False)` fallback and is the only caller of `_remove_path`; `_load_pool_mounts_with_errors` reads `optional = bool(item.get("optional", True))` and ignores unknown keys; `materialize_mounts` unlinks a legacy symlink at a `cow_copy` destination, skips existing destinations, requires `_is_untracked_and_gitignored`, and records a mount only when `dst.exists() and not dst.is_symlink()` afterwards.
- **Source (`_provider_manifest_common.py` `L83-L140`, `check-quality.schema.json` `L60-L82`)**: `allowed_entry_keys = {"path", "mode"}` emits `unknown_field` for anything else; the schema item has `"additionalProperties": false` with only `path` and `mode`. `tests/test_plq_quality_contracts_and_scaffolder.py` (`L793-L806`) requires `"extra"` to stay `unknown_field`.
- **Source (`bootstrap_worktree.sh`)**: `KIT_ROOT` (`L34`); `REPO_ROOT` (`L26`); the Python block runs only for a root `pyproject.toml` / `requirements.txt` (`L65`); the manifest runner (`L68-L101`) exits `0` after running `"bootstrap"`, `1` without the key, `2` on failure; the default `uv`/`poetry`/`pip` chain (`L103-L145`); the Web block installs only at the root (`L156-L166`); the mobile path copies `secureFiles/` with `cp -R` (`L190-L192`) and ends with an unconditional `melos bootstrap` (`L226-L227`).
- **New contract — registry**:
  - `DEFAULT_SYMLINK_MOUNTS: tuple[str, ...] = ("node_modules", "apps/*/node_modules", "Pods", ".venv", "apps/*/.venv")`.
  - `DEFAULT_COW_COPY_MOUNTS: tuple[str, ...]` = the ten existing entries in their current order, then `".astro", "apps/*/.astro", "target", ".gradle", "android/.gradle", "packages/*/android/.gradle", "packages/*/android/local.properties", ".build", ".pytest_cache", ".mypy_cache", ".ruff_cache"`.
  - `POOL_MOUNT_ENTRY_KEYS: frozenset[str] = frozenset({"path", "mode", "optional"})`. In `_load_pool_mounts_with_errors`, an unknown key appends `f"check_quality.json:pool_mounts[{idx}] unknown field {key!r}"` and the entry is still applied; a present non-`bool` `optional` appends `f"check_quality.json:pool_mounts[{idx}] optional must be a boolean"` and the entry is skipped.
  - `_load_worktree_storage() -> Any | None`: `sys.modules["_worktree_storage"]` when present, else loads `Path(__file__).resolve().parents[4] / "scripts" / "_worktree_storage.py"` with `importlib.util.spec_from_file_location("_worktree_storage", path)` and registers it; `None` on a missing file or `ImportError` / `OSError` / `SyntaxError`.
  - `_copy_cow_tree(src, dst) -> None`: engine `None` → one stderr line `f"_stack_lifecycle_registry: _worktree_storage.py unavailable; skipped cow_copy {src}"` and return; else `ws.clone_apfs_tree_safe(src, dst)` with the default 64 MiB fallback. Delete `_remove_path`. The file then contains neither the cp argument `"-R"` nor `symlinks=False`.
- **New contract — validator and schema**: `_provider_manifest_common.py` defines `POOL_MOUNT_ENTRY_KEYS = frozenset({"path", "mode", "optional"})` and uses it as the allowed key set; a present non-`bool` `optional` adds finding code `invalid_pool_mount_optional` (field `pool_mounts[{idx}].optional`). The schema item gains `"optional": {"type": "boolean"}` and keeps `"additionalProperties": false` and `"required": ["path", "mode"]`. The format message strings mentioning `{path, mode}` become `{path, mode, optional}`.
- **New contract — `bootstrap_worktree.sh`**:
  - Right after `WORKTREE_NAME` is set (`L36`, before step 0), a shell function `_strip_isolation_env` removes what a parent agent may have injected (`[SE-24]`): each `:`-separated entry listed in `D3NEXUS_PYISO_PYTHONPATH` is removed from `PYTHONPATH`, and each entry in `D3NEXUS_PYISO_PATH` from `PATH` (exact matches; an emptied `PYTHONPATH` is unset); then `UV_PROJECT_ENVIRONMENT`, `VIRTUAL_ENV`, `UV_NO_SYNC`, `D3NEXUS_EDITABLE_REMAP`, `D3NEXUS_PYISO_PYTHONPATH`, `D3NEXUS_PYISO_PATH`, and `D3NEXUS_PYISO_VENV` are unset unconditionally. Every later command — `bootstrap-seed`, the manifest runner, `uv`, `pip`, `npm`, `fvm` — therefore inherits the cleaned environment, and `uv` targets the new worktree's own `<project>/.venv`.
  - After the `.env` loop: `PYTHON_VENV_SEEDED=0`, `PYTHON_SEEDED_PROJECTS=""`, `NODE_SUBPROJECTS=""`, `STORAGE_ENGINE="$KIT_ROOT/scripts/_worktree_storage.py"`. When that file exists run `SEED_OUTPUT="$(python3 "$STORAGE_ENGINE" bootstrap-seed --repo-root "$REPO_ROOT" --worktree "$WORKTREE_ABS")" || SEED_STATUS=$?`; exit status `3` → `echo "Worktree bootstrap halted: low disk space (see d3nexus worktree-gc above)." >&2; exit 3`; any other non-zero → warn and continue without seeding; on success read `PYTHON_VENV_SEEDED`, `PYTHON_SEEDED_PROJECTS`, and `NODE_SUBPROJECTS` from their `KEY=VALUE` lines with `sed -n 's/^KEY=//p'` (never `eval`). Export `PYTHON_SEEDED_PROJECTS` and `STORAGE_ENGINE_DIR="$KIT_ROOT/scripts"`.
  - The Python block runs when a root `pyproject.toml` or `requirements.txt` exists **or** `.agents/quality/python-quality.json` parses and has a `"bootstrap"` key.
  - The embedded manifest runner imports `parse_uv_command` from `$STORAGE_ENGINE_DIR` when possible. For each command whose parsed `subcommand == "sync"` and whose `project_subdir` is in the comma list `PYTHON_SEEDED_PROJECTS`, it first runs the command with `"--check"` appended; exit `0` → print `Verified CoW-seeded .venv (skipped sync): <cmd>`; non-zero → run the original command. Other commands run unchanged. Without the engine it behaves as before.
  - The default chain runs only when a root `pyproject.toml` / `requirements.txt` exists and no manifest bootstrap ran. When `.` is in `PYTHON_SEEDED_PROJECTS`, it first runs `uv sync "${UV_SYNC_ARGS[@]}" --check` and skips the sync on exit `0`.
  - The Web block installs for each target in order: `.` when a root `package.json` exists and no `pubspec.yaml`, then each non-`.` entry of `NODE_SUBPROJECTS`. With `pnpm` on PATH and `<target>/pnpm-lock.yaml` → `pnpm install` for `.`, else `pnpm --dir <target> install`; otherwise with `npm` → `npm install` for `.`, else `npm --prefix <target> install`; commands run from `$WORKTREE_PATH`. `BOOTSTRAPPED=1` when any target ran.
  - The `secureFiles/` `mkdir -p` + `cp -R` runs only when `"$WORKTREE_PATH/secureFiles"` does not exist.
  - The final Flutter step replaces the unconditional `melos bootstrap`: `USE_FVM=1` when `.fvmrc` exists and `fvm` is on PATH (when `.fvmrc` exists without `fvm`, warn on stderr and use the PATH tools); with `melos.yaml` → `fvm dart run melos bootstrap` or `melos bootstrap`; without it → `fvm flutter pub get` or `flutter pub get`.
- **Source (Stage 3 BLOCKED report on Task 02, 2026-11-29)**: `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py` `_STACK_POOL_MOUNTS` (`L74-L99`) writes `{"path": ".gradle", "mode": "symlink"}` (android), `{"path": ".build", "mode": "symlink"}` (ios), and `{"path": "target", "mode": "symlink"}` (rust) into scaffolded manifests; `skills/setup_quality_check/resources/templates/polyglot-check-quality.template.json` (`L17-L26`) pins `target` as `symlink`; `tests/test_plq_end_to_end_acceptance.py` scaffolds its repository with that script (`L454`), so the explicit entry overrides the new default and `L726` sees a `target` symlink; `tests/test_plq_quality_contracts_and_scaffolder.py` `L249` asserts `mount_map.get("target") == "symlink"`. All three files pass `ruff check`, `ruff format --check`, and `mypy` on the epic branch.
- **New contract — scaffolder (`[SE-29]`)**: in `_STACK_POOL_MOUNTS`, the android `.gradle`, ios `.build`, and rust `target` entries change `"mode"` from `"symlink"` to `"cow_copy"` (same paths and order; `Pods`, `node_modules`, and `.venv` stay `"symlink"`); the template's `target` entry becomes `"cow_copy"` and its `node_modules` entry stays `"symlink"`; `tests/test_plq_quality_contracts_and_scaffolder.py` `L249` becomes `assert mount_map.get("target") == "cow_copy"`. Nothing else in these files changes.
- **New contract — superseded assertions (`[SE-10]`)**:
  - `test_manage_worker_pool.py` `L66`: `assertNotIn(".astro", CACHE_DIR_CANDIDATES)` and `assertIn("node_modules", CACHE_DIR_CANDIDATES)`.
  - `tests/test_stack_lifecycle_registry.py`: the fake `subprocess.run` matches `cmd[:3] == ["cp", "-c", "-a"]`; assert `"target" in materialized["cow_copy"]`, `(slot_wt / "target").is_dir()`, and `not (slot_wt / "target").is_symlink()`; every other assertion stays.
  - `tests/test_plq_worker_pool_polyglot.py`: `set(manage_worker_pool.CACHE_DIR_CANDIDATES) == {"node_modules", "apps/*/node_modules", "Pods", ".venv", "apps/*/.venv"}`; in the slot `node_modules` stays a symlink while `target` is a non-symlink directory whose `debug/artifact.bin` reads `"bin"`.
  - `tests/test_plq_end_to_end_acceptance.py` `L726`: `(slot1 / "target").is_dir()`, `not (slot1 / "target").is_symlink()`, and `(slot1 / "target" / "debug" / "marker").read_text(encoding="utf-8") == "rust-cache\n"`; the `.venv` symlink assertion stays.
- **New contract — tests**: each docstring starts with its bracketed scenario ID; fixtures use `tmp_path`, `GIT_CONFIG_GLOBAL=/dev/null`, explicit `D3NEXUS_DISK_MIN_GB` / `D3NEXUS_DISK_WARN_GB`; fakes (`uv`, `npm`, `cargo`, `fvm`, `flutter`, `melos`) are executables in a `tmp_path` bin directory prepended to `PATH` that append argv as JSON lines to a record file (`uv` exits `0` or `1` for `--check` as each scenario states and, in HP-05, also records the five environment variables that scenario names; `cargo` also records whether `target/debug/app.bin` exists in its cwd); the 65 MiB file is sparse (`os.truncate`); FR-02(b) copies `bootstrap_worktree.sh` into `tmp_path/kit/skills/dev-implementation/resources/scripts/` without `tmp_path/kit/scripts/_worktree_storage.py`; AR-06 runs `validate_quality_contract.py registry <path>` as a subprocess.

## Definition of Done

- [x] Pool slots CoW-clone the eleven mutable trees and symlink only the five package stores; `_copy_cow_tree` delegates to the engine and `_remove_path` is gone (V2, V5) — exit 0, 42 passed (V2), 13 passed (V5)
- [x] `pool_mounts` uses the same `{"path", "mode", "optional"}` key set in the validator, schema, and registry, with boolean-only `optional` (V2, V3, V5) — exit 0, 24 unittest + 43 pytest + 13 Tier C passed
- [x] `bootstrap_worktree.sh` strips inherited isolation variables, seeds via `bootstrap-seed`, verifies seeded subprojects with `--check`, bootstraps monorepo subprojects and FVM / Pub Workspace projects, halts with exit 3 on BLOCK, and keeps legacy behaviour without the engine (V2, V3, V5) — exit 0, 42 GREEN + bootstrap validation + 13 Tier C passed
- [x] The four superseded assertions and the scaffolder `cow_copy` pins are updated and all nine assigned scenarios pass with JUnit XML at `build/test-results/awso_task_02.xml` (V2, V5) — exit 0, 42 passed (V2), 9/9 scenarios in JUnit XML (V5)
- [x] Validator, pool, bootstrap, and worker-pool regression suites pass (V3) — exit 0, 24 unittest + 43 pytest + shell validation passed
- [x] `ruff`, `mypy`, schema JSON parsing, `bash -n`, and `shellcheck` pass across all Allowed files (V4) — exit 0, ruff + format + mypy + json.tool + bash -n + shellcheck clean

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md) (`scripts/_worktree_storage.py` must exist).

## References & Rollback

- Reference HLD: [apfs_worktree_storage_optimization.md](../../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)
- Rollback: revert the four production files and the four updated test files; delete `tests/test_awso_pool_mounts_and_bootstrap.py`. A repository can also pin the old behaviour per mount with `"pool_mounts": [{"path": "target", "mode": "symlink"}]`.

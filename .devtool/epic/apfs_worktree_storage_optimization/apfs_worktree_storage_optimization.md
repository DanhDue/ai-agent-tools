# APFS Worktree Storage Optimization and Environment Isolation High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and CLI Interfaces](#module-contracts-and-cli-interfaces)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Consumer Repository Rollout](#consumer-repository-rollout)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `apfs_worktree_storage_optimization`
- **Status**: In Progress
- **PIC**: `danhdue`
- **Target release**: Next `d3nexus` plugin release
- **Platform**: Python 3 stdlib CLI tooling, Bash, JSON Schema, and Markdown skills (`ai-agent-tools`, Workstream A); consumer layouts of `D3Nexus` (Rust + Astro + `uv` subproject), `nexus` (Flutter FVM + Dart Pub Workspace), and `lyrics-sync` (Python media pipeline) are covered by kit-side fixtures
- **Depends on epic**: none
- **Source Spec**: [APFS Worktree Storage Optimization and Environment Isolation Design](2026-11-29-apfs-worktree-storage-optimization-design.md) (copied from `lyrics-sync/docs/superpowers/specs/`; Gate 1 approved 2026-11-29 at `lyrics-sync` commit `9358a4c1`; the copy's `Status` line records that approval and its five `lyrics-sync`-relative links became repo-qualified code spans, with no other change)
- **Role 1.0 revision inputs (2026-11-29)**: observations `#2041`–`#2044` in `skill-observations/observation-log/` (`[SE-13]`–`[SE-16]`) and the instruction to keep `D3Nexus`, `nexus`, and `lyrics-sync` in sync ([Consumer Repository Rollout](#consumer-repository-rollout)).

## Background

A workstation audit on a 482 GiB APFS volume and a source audit of `ai-agent-tools` at `b3672430` found storage, concurrency, and isolation defects in multi-worktree agent runs, confirmed against the three consumer repositories:

1. **Unconditional fresh sync in epic worktree bootstrap**: `bootstrap_worktree.sh` (`L63-L147`) runs the `python-quality.json` `"bootstrap"` commands or a default `uv sync` before any reuse logic, runs `cargo check --workspace` (`L149-L154`) and `npm`/`pnpm install` (`L156-L166`) cold, copies `secureFiles/` with `cp -R` (`L190-L192`), and hardcodes `melos bootstrap` (`L226-L227`). It also only looks at root manifests, so `D3Nexus` (root `Cargo.toml`, Python in `apps/align-worker`, Web in `apps/learning-web`) never runs its `uv --directory apps/align-worker sync` bootstrap, and `nexus` (`.fvmrc` Flutter 3.47.0, Dart Pub Workspace, no `melos.yaml`) cannot bootstrap at all (`#2043`, `#2044`).
2. **Broken subprocess isolation on shared `.venv`**: slots symlink `.venv` and inherit the parent's editable `.pth`; `run_task_checks.py::kit_env()` (`L68-L74`), `verify_polyglot_registry.py::_build_capability_env()` (`L1323-L1336`, which matches only `cmd[1] == "run"` and so misses `uv --directory <dir> run`), and `agy_dispatch.py` (`L402-L405`, `L500-L504`) inject no isolation (`#2041`, `#2043`). Even with a slot-first `PYTHONPATH`, modules present only in the parent stay importable through the shared editable path entries (Principal Review round 1).
3. **Unsafe flags and a gigabyte fallback trap in `_copy_cow_tree`** (`_stack_lifecycle_registry.py` `L1859-L1876`): `cp -c -R` without `-a`, then an unbounded `shutil.copytree(..., symlinks=False)` fallback.
4. **Build and codegen lock contention on symlinked mutable trees**: `DEFAULT_SYMLINK_MOUNTS` (`L44-L52`) shares `target`, `.gradle`, `.build`, and `.astro` (201 MB of `astro sync` output in `D3Nexus/apps/learning-web/.astro`) between concurrent slots; Flutter plugin `packages/*/android/.gradle` and `local.properties` are not mounted at all (`#2043`, `#2044`).
5. **Schema drift**: `_stack_lifecycle_registry.py` reads `pool_mounts[].optional`, while `_provider_manifest_common.py::validate_pool_mounts` (`L96`) and `check-quality.schema.json` reject it, so the `lyrics-sync` Workstream B manifest fails Gate 4 registry validation (`#2042`).
6. **Ghosts, IDE noise, and bridge symlinks**: merged slots stay `preserved_dirty` because of `.vscode/settings.json` title edits (`cleanup_slots_report` `L1971-L2093`); unregistered `.worktrees/*` ghosts accumulate (`lyrics-sync`: `.devtool/` or `.metadata_never_index` only; `D3Nexus`: regenerated `apps/learning-web/.astro` and `node_modules` files only); and `resume_context.py` (`L1598-L1602`) and `check_tasks.py` (`L896-L901`, `L1137-L1140`) call `is_dir()` on `.worktrees/*`, which follows `nexus/.worktrees/D3Nexus -> ../../D3Nexus` into the live hub (`#2044`). No disk pre-flight guard or safe cache collector exists.

## Goals and Non-Goals

### Goals

- One stdlib-only leaf engine, `scripts/_worktree_storage.py`, plus a stdlib-only isolation shim, `scripts/_isolation_site/sitecustomize.py`, owning safe cloning, writer-lock handling, Spotlight suppression, monorepo subproject discovery, lockfile-gated seeding, `.venv` seeding and relinking, subprocess environment isolation, ghost detection, verified IDE-noise restoration, and the two-tier disk guard.
- Seed epic worktrees from `REPO_ROOT` by CoW: each Python subproject's `.venv` when its installation fingerprint matches (then verify with `uv … sync --check`), each Web subproject's `node_modules` and the Flutter root `.dart_tool` when their lockfiles match, plus `target`, `.gradle`, and `secureFiles`.
- Per-slot CoW clones for mutable build and codegen trees (`.astro`, `apps/*/.astro`, `target`, `.gradle`, `android/.gradle`, `packages/*/android/.gradle`, `packages/*/android/local.properties`, `.build`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`); symlinks only for package stores (`node_modules`, `apps/*/node_modules`, `Pods`, `.venv`, `apps/*/.venv`).
- Deterministic Python isolation in `run_task_checks.py`, `verify_polyglot_registry.py` (every Python-provider capability, including `uv --directory <dir> run` and `python3 scripts/...` wrappers), and `agy_dispatch.py`, with parent-only modules unimportable from a slot.
- One `pool_mounts` entry schema (`path`, `mode`, optional boolean `optional`) shared by the registry validator, the JSON Schema, and `PoolWorkspaceStrategy`.
- `d3nexus worktree-gc` (dry-run by default; `--apply`, `--prune-caches`, `--all-repos`, `--json`) with a `BRIDGE_SYMLINK_PROTECTED` bucket checked first; symlink-first scans in `resume_context.py` and `check_tasks.py`; ghost sweeps and verified IDE-noise restoration in the pool; a WARN (`< 15 GiB`) / BLOCK (`< 5 GiB`) disk guard in bootstrap, pool init, and the lifecycle runner.

### Non-Goals

- A content-addressable seed vault under `.git/d3nexus-seeds/` (rejected in the spec under YAGNI).
- Deleting uncommitted source, unmerged branches, or epic (non-slot) branches; traversing or deleting anything behind a `.worktrees/*` symlink.
- Changing any `D3Nexus` / `lyrics-sync` / `nexus` wire contract or runtime pipeline behaviour.
- Committing into `D3Nexus`, `nexus`, or `lyrics-sync` from this epic (Rule 7); their configuration changes are listed in [Consumer Repository Rollout](#consumer-repository-rollout) and run from sessions rooted in those repositories.
- `integrate_branch.py` changes (`[SE-05]`) and root-causing which writer recreates `.devtool/` inside removed worktrees (follow-up).

## Architecture and Technical Design

### Module Topology

```mermaid
flowchart TD
    subgraph Engine["Task 01: scripts/_worktree_storage.py + scripts/_isolation_site/sitecustomize.py (stdlib leaves)"]
        CLONE["clone_apfs_tree_safe<br/>shared marker locks + post-clone recheck<br/>scrub_ephemeral_locks"]
        SEED["discover_subprojects / dependency_fingerprint<br/>seed_python_venv + relink_venv_paths<br/>seed_build_caches (lockfile-gated)"]
        ENV["build_isolated_python_env(project_subdir)<br/>parse_uv_command<br/>sitecustomize remap shim"]
        HOUSE["check_disk_budget / ensure_worktrees_spotlight_noindex<br/>find_ghost_worktrees / sweep_ghost_worktrees<br/>restore_ide_title_noise (strict JSON)"]
        CLI["CLI: bootstrap-seed"]
    end

    BOOT["Task 02: bootstrap_worktree.sh<br/>subprojects, uv sync --check, fvm / pub workspace"] -->|"bootstrap-seed (KEY=VALUE, exit 3 on BLOCK)"| CLI
    REG["Task 02: _stack_lifecycle_registry.py<br/>mount split + POOL_MOUNT_ENTRY_KEYS"] -->|"_copy_cow_tree delegates"| CLONE
    VAL["Task 02: _provider_manifest_common.py + check-quality.schema.json<br/>optional boolean"]
    RUN["Task 03: run_task_checks.py / verify_polyglot_registry.py / agy_dispatch.py"] -->|"_load_worktree_storage()"| ENV
    POOL["Task 04: manage_worker_pool.py<br/>init_slots / cleanup_slots_report"] --> HOUSE
    LR["Task 04: lifecycle_runner.py<br/>_check_disk_budget_stop"] --> HOUSE
    GC["Task 04: scripts/worktree_gc.py<br/>5 buckets, symlink-first, revalidate under pool lock"] --> HOUSE
    SCAN["Task 05: resume_context.py / check_tasks.py<br/>symlink-first .worktrees scans"]
    POOL --> REG
```

### Bootstrap and Environment Isolation Flow

```mermaid
flowchart LR
    subgraph EpicWT["Epic worktree bootstrap (bootstrap_worktree.sh)"]
        D["check_disk_budget"] -->|"BLOCK"| X["exit 3 + remediation"]
        D -->|"OK or WARN"| P["discover_subprojects (manifests, pool_mounts, root files)"]
        P --> F["per Python subproject: fingerprint match, real source .venv, relocatable path?"]
        F -->|"yes"| C["clone .venv (max_fallback_bytes=0), relink .pth / finder / direct_url / launchers"]
        C --> K["uv … sync --check; real sync only if the check fails"]
        F -->|"no"| U["normal uv … sync"]
        P --> L["node_modules / .dart_tool when lockfiles match; target, .gradle, secureFiles"]
        L --> I["npm/pnpm install per subproject; fvm flutter pub get or melos bootstrap"]
    end

    subgraph Runners["Runners (slots, epic worktrees, native subagents)"]
        E["build_isolated_python_env(root, project_subdir)"]
        E -->|".venv symlink or absent in linked worktree"| E1["UV_NO_SYNC=1 forced, UV_PROJECT_ENVIRONMENT, VIRTUAL_ENV,<br/>PYTHONPATH=project/src + shim dir, D3NEXUS_EDITABLE_REMAP"]
        E -->|".venv real directory"| E3["local venv selected, caller UV_NO_SYNC kept,<br/>previous injection stripped"]
    end
```

## Feature Maintenance Map

| Capability | Canonical Entry Point | Paired Verification Suite |
| :--- | :--- | :--- |
| Clone, locks, disk budget, subproject discovery, fingerprints, `.venv` seed and relink, lockfile-gated cache seeding, `build_isolated_python_env`, `parse_uv_command`, import-isolation shim, ghost detection, verified IDE-noise restore, `bootstrap-seed` | `scripts/_worktree_storage.py`, `scripts/_isolation_site/sitecustomize.py` | `tests/test_awso_storage_engine.py` |
| Pool mount split and engine delegation; `pool_mounts` schema parity; subproject-aware, FVM-aware bootstrap | `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`, `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`, `skills/quality_check/resources/scripts/_provider_manifest_common.py`, `skills/quality_check/resources/schemas/check-quality.schema.json` | `tests/test_awso_pool_mounts_and_bootstrap.py`, `tests/test_stack_lifecycle_registry.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_plq_end_to_end_acceptance.py`, `tests/test_plq_quality_contracts_and_scaffolder.py` |
| Subprocess environment isolation | `skills/dev-implementation/resources/scripts/run_task_checks.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `scripts/agy_dispatch.py` | `tests/test_awso_subprocess_env_isolation.py`, `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `tests/test_polyglot_gate4.py`, `tests/test_fpg_agy_dispatch.py` |
| `d3nexus worktree-gc`, pool ghost sweep and IDE-noise restore, disk guard in pool init and lifecycle runner | `scripts/worktree_gc.py`, `bin/d3nexus`, `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_rsdh_orchestration.py`, `tests/test_fpg_runner_personas.py` |
| Symlink-first `.worktrees` scans, `low_disk_space` checkpoint CLI, skill guidance, `verify.sh` §29, end-to-end acceptance | `scripts/resume_context.py`, `skills/check-tasks/resources/scripts/check_tasks.py`, four skill docs, `scripts/verify.sh` | `tests/test_awso_end_to_end_acceptance.py`, `scripts/test_resume_context.py`, `tests/test_check_tasks_harvester.py`, `tests/test_ohk_docs_and_acceptance.py` |

## Module Contracts and CLI Interfaces

The full signatures, constants, and algorithms live in each task's `## Decisions Already Made`; this section fixes the cross-task interfaces.

1. **Engine** (Task 01): `CloneResult(status, method, detail)` with statuses `cloned`, `copied_fallback`, `skipped_locked`, `skipped_unsupported_fs`, `skipped_missing`, `skipped_exists`, `skipped_mismatch`; `clone_apfs_tree_safe(src, dst, *, max_fallback_bytes=64 MiB, lock_wait_polls=4, lock_poll_interval=0.5)`; `check_disk_budget(path, *, env=None, disk_usage=shutil.disk_usage) -> DiskBudget`; `DiskBudgetError`; `ensure_worktrees_spotlight_noindex(dir) -> bool`; `discover_subprojects(root) -> Subprojects(python, node)`; `default_python_project(root) -> str | None`; `parse_uv_command(argv) -> UvCommand(subcommand, project_subdir)`; `build_isolated_python_env(worktree_root, base_env=None, *, project_subdir=None) -> dict[str, str]`; `strip_isolation_env(env) -> dict[str, str]`; `uv_projects_in_shell(command) -> tuple[str, ...] | None`; `build_command_python_env(worktree_root, base_env=None, *, command_projects=()) -> tuple[dict[str, str], str]` (outcomes `explicit`, `auto`, `none`, `ambiguous`); `RECLAIMABLE_CACHE_DIRS`; `ghost_reason(path) -> str | None`; `find_ghost_worktrees(repo_root)`; `sweep_ghost_worktrees(repo_root) -> list[str]`; `restore_ide_title_noise(worktree) -> bool`; CLI `bootstrap-seed --repo-root --worktree` printing `DISK_STATUS`, `PYTHON_SUBPROJECTS`, `NODE_SUBPROJECTS`, `PYTHON_SEEDED_PROJECTS`, `PYTHON_VENV_SEEDED`, `SEEDED_PATHS` (exit `0`, `3` on BLOCK, `2` on usage); CLI `exec --worktree PATH [--project DIR] -- CMD` for hand-run commands. The shim reads `D3NEXUS_EDITABLE_REMAP` (`os.pathsep`-joined `<foreign_root>=<root>` pairs) and maps each path by its longest matching prefix, the destination root mapping to itself (`remap_path`).
2. **Pool mounts** (Task 02): `DEFAULT_SYMLINK_MOUNTS = ("node_modules", "apps/*/node_modules", "Pods", ".venv", "apps/*/.venv")`; `DEFAULT_COW_COPY_MOUNTS` = the ten existing entries then `(".astro", "apps/*/.astro", "target", ".gradle", "android/.gradle", "packages/*/android/.gradle", "packages/*/android/local.properties", ".build", ".pytest_cache", ".mypy_cache", ".ruff_cache")`; `POOL_MOUNT_ENTRY_KEYS = frozenset({"path", "mode", "optional"})` in both the registry and `_provider_manifest_common.py`, with `"optional": {"type": "boolean"}` in the schema; `_copy_cow_tree` delegates to the engine.
3. **Bootstrap** (Task 02): first strips inherited isolation variables (`UV_PROJECT_ENVIRONMENT`, `VIRTUAL_ENV`, `UV_NO_SYNC`, `D3NEXUS_EDITABLE_REMAP`, `D3NEXUS_PYISO_*`); runs `bootstrap-seed`; replaces a seeded subproject's `uv … sync …` with `uv … sync … --check` and runs the real command only when the check fails; runs Python when a root manifest exists or `python-quality.json` declares `"bootstrap"`; installs Web per `NODE_SUBPROJECTS`; uses `fvm` when `.fvmrc` exists and `melos bootstrap` only when `melos.yaml` exists, else `flutter pub get`.
4. **Runners** (Task 03): `kit_env(root=None, command=None)`, which takes the project from the row's `uv --directory/--project` tokens; `_build_capability_env(cmd, base_env=None, *, root=None, python_provider=False)` with legacy results when `root is None` (now also recognising `uv --directory <dir> run`); each runner owns `_load_worktree_storage()`.
5. **GC, pool, runner** (Task 04): buckets `BRIDGE_SYMLINK_PROTECTED`, `GHOST_UNREGISTERED`, `MERGED_CLEAN`, `INACTIVE_UNMERGED`, `DIRTY_PROTECTED`; every mutation re-classifies its entry under the pool state lock; `init_slots` guard/sweep and `initializing` slot entries published under that lock before `git worktree add`; `init` exit `3`; `cleanup_slots_report` evaluates and removes each slot under that lock without `--force` unless `discard_unmerged`, and returns `"ghosts_removed"`; `LifecycleRunner._check_disk_budget_stop` plus a `DiskBudgetError` catch around `init_slots`.
6. **Scanners** (Task 05): `.worktrees/*` loops in `resume_context.py::scan_active_tasks`, `check_tasks.py::_collect_matching_worktrees_with_branches`, and `check_tasks.py::resolve_active_epic` skip `entry.is_symlink()` before any other check; `CHECKPOINT_EVENTS` gains `low_disk_space`.

## Impact Analysis

`check_code_impact.py --base-ref main` reported **🟢 CLEAN** (zero unmerged commits against `main`). Downstream callers: `tests/test_stack_lifecycle_registry.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_plq_end_to_end_acceptance.py`, `tests/test_plq_quality_contracts_and_scaffolder.py`, `tests/test_ohk_python_env_and_doc_refusal.py`, `tests/test_ohk_worktree_and_pool.py`, `tests/test_polyglot_gate4.py`, `tests/test_rsdh_orchestration.py`, `tests/test_lifecycle_runner.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_fpg_agy_dispatch.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_fpg_runner_personas.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_check_tasks_harvester.py`, `tests/test_check_tasks_cli.py`, `scripts/test_resume_context.py`, `skills/quality_check/resources/scripts/test_validate_quality_contract.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, and `skills/dev-implementation/resources/scripts/test_run_task_checks.py`.

- **Assertions this epic supersedes (`[SE-10]`)**: `tests/test_stack_lifecycle_registry.py` (`L758-L773`), `tests/test_plq_worker_pool_polyglot.py` (`L264-L275`, `L334-L338`), `tests/test_plq_end_to_end_acceptance.py` (`L726`).
- **Pinned contracts to keep**: `tests/test_polyglot_gate4.py::test_build_capability_env_uv_no_sync` (`L579-L599`); `test_run_task_checks.py::test_TCAE_AR_01_concurrent_env_isolation` (`L728-L746`); `tests/test_rsdh_orchestration.py` (`L889-L936`, fail-closed slot cleanup); `tests/test_ohk_docs_and_acceptance.py` (`L236-L247`); `tests/test_plq_quality_contracts_and_scaffolder.py` (`L793-L806`, `"extra"` stays `unknown_field`); `tests/test_fpg_checkpoint_and_briefs.py` (`L368-L400`, existing checkpoint events).
- **Formatting-only diffs (`[SE-21]`)**: `scripts/resume_context.py` (250 lines) and `skills/check-tasks/resources/scripts/check_tasks.py` (26 lines) are not `ruff format`-clean on `main`; Task 05 formats them because the TIER-B format rule covers every Allowed `.py` file.
- **Bounded-read anchors (files > 200 lines)**:
  - `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (2314): mount constants (`L44-L65`), `_load_pool_mounts_with_errors` (`L1914-L1975`), `_copy_cow_tree` (`L1852-L1876`), `materialize_mounts` (`L2011-L2055`).
  - `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` (231): Python (`L63-L147`), Rust (`L149-L154`), Web (`L156-L166`), mobile (`L168-L231`).
  - `skills/quality_check/resources/scripts/_provider_manifest_common.py` (415): `validate_pool_mounts` (`L83-L140`).
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (2533): imports (`L29-L43`), `init_slots` (`L752-L818`), `cleanup_slots_report` (`L1971-L2093`), CLI `init` (`L2370-L2382`).
  - `skills/dev-implementation/resources/scripts/run_task_checks.py` (565): `KIT_ROOT` and `kit_env` (`L65-L74`), `run_command` (`L261-L278`).
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (2392): `_load_state_envelope` (`L76-L86`), `_build_capability_env` (`L1323-L1336`), `_run_capability_subprocess` (`L1339-L1440`), `execute_provider` (`L1692-L1900`).
  - `scripts/agy_dispatch.py` (795): `_load_module_by_path` (`L29-L56`), `_dispatch_direct_non_pool` (`L387-L457`), `_run_single_attempt` (`L460-L630`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (4481): kit loaders (`L49-L130`), `_halt_with_decision` (`L880-L910`), `step_implementation` pool block (`L2897-L2967`).
  - `scripts/resume_context.py` (3472): `CHECKPOINT_EVENTS` (`L49-L57`), `scan_active_tasks` (`L1529-L1636`, loop `L1598-L1602`).
  - `skills/check-tasks/resources/scripts/check_tasks.py` (6497): `_collect_matching_worktrees_with_branches` (`L866-L920`, loop `L896-L901`), `resolve_active_epic` (`L1117-L1309`, loop `L1137-L1140`).
  - `skills/dev-implementation/SKILL.md` (347 lines, 4290 words of a 4500 cap): `L135-L138`; `skills/subagent-driven-development/SKILL.md` (538): `L120-L130`; `scripts/verify.sh` (582): `SUITES` (`L362-L509`).

## Shared Contract Impact

None — self-contained feature inside `ai-agent-tools` (no `shared-contracts/` here). `nexus/.worktrees/D3Nexus` is the bridge symlink that `shared-contracts` resolution relies on; this epic only guarantees that kit scanners never traverse or delete it. No wire endpoint, DTO, header, or pipeline state changes.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/apfs-worktree-storage-optimization.xml tests/test_awso_storage_engine.py tests/test_awso_pool_mounts_and_bootstrap.py tests/test_awso_subprocess_env_isolation.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_awso_end_to_end_acceptance.py -> build/test-results/apfs-worktree-storage-optimization.xml

| Boundary | Real collaborators exercised | Stubbed collaborators | Owning task |
| :--- | :--- | :--- | :--- |
| Engine ↔ filesystem | APFS `cp -c -a`, `fcntl.flock`, FIFOs, sockets, sparse files, `python -m venv` interpreters | `cp` (failure and mid-clone writer cases), `disk_usage` | Task 01 |
| Engine CLI ↔ git and manifests | `git rev-parse`, `git check-ignore`, `git worktree list`, consumer-shaped `*-quality.json` | none | Task 01 |
| Bootstrap ↔ engine | `bash bootstrap_worktree.sh`, `bootstrap-seed` | `uv`, `npm`, `cargo`, `fvm`, `flutter`, `melos` (recording fakes) | Task 02 |
| Pool ↔ registry ↔ engine; validator ↔ schema | `manage_worker_pool.py` CLI, `git worktree add`, `validate_quality_contract.py` | `cp` (heavy-mount refusal) | Task 02 |
| Runners ↔ engine ↔ shim | `run_task_checks.run_command`, `verify_polyglot_registry.py --execute`, `agy_dispatch` env builders | agy launcher (env capture) | Task 03 |
| GC / pool / runner ↔ git | `git worktree remove/prune`, `git branch -D`, heartbeats, `LifecycleRunner` | env disk thresholds | Task 04 |
| Scanners ↔ bridge symlinks; full chain | `resume_context.py`, `check_tasks.py`, all of the above | `uv`, `cargo` | Task 05 |

## Verification Environment

- **Data isolation**: every test builds repositories, worktrees, heartbeats, venvs, and consumer-shaped layouts under pytest `tmp_path`, runs git with `GIT_CONFIG_GLOBAL=/dev/null` and a fixed author identity, and sets `D3NEXUS_DISK_MIN_GB` / `D3NEXUS_DISK_WARN_GB` explicitly (or injects `disk_usage`).
- **Forbidden live stores**: the real `ai-agent-tools`, `D3Nexus`, `nexus`, and `lyrics-sync` checkouts and their `.worktrees/`, `~/.gemini/config/plugins/d3nexus`, `~/.cache/uv`, `~/.pub-cache`, `~/.d3nexus/locks/`, and live `agy` / `uv` / `npm` / `cargo` / `fvm` / `flutter` / `melos` executables (recording fakes on `PATH`).
- **Host**: macOS APFS (Darwin). Clone scenarios need Darwin; the non-Darwin branch is proven by patching `sys.platform` (`AWSO-EC-01`). Functional venvs come from `python -m venv --without-pip` on the host interpreter.
- **Required `Needs` variables**: none — every scenario is hermetic Tier C1; there is no Tier C2.

## Comprehensive BDD Scenario Coverage

All 43 scenarios — Happy Path (`AWSO-HP-01..13`), Edge Cases (`AWSO-EC-01..12`), State Transitions (`AWSO-ST-01..07`), Architecture and Isolation (`AWSO-AR-01..07`), and Fault Resilience (`AWSO-FR-01..04`) — are specified in [bdd_scenarios.md](bdd_scenarios.md). Each ID sits on exactly one task's `Covers:` line, and each test docstring starts with its bracketed ID so JUnit reports carry it. Consumer-shaped scenarios: `D3Nexus` (`AWSO-EC-08`, `AWSO-EC-09`, `AWSO-EC-11`, `AWSO-HP-13`), `nexus` (`AWSO-HP-12`, `AWSO-AR-04`, `AWSO-AR-07`), `lyrics-sync` (`AWSO-AR-06`).

## Consumer Repository Rollout

Rule 7 keeps these changes out of this epic's commits. Each row is executed after the kit release, from a session rooted in that repository, through its own lifecycle (plan or epic). The kit-side scenario column names the fixture that proves the kit already supports the layout.

| Repository | Stack | Configuration change after the kit release | Cleanup command | Kit-side proof |
| :--- | :--- | :--- | :--- | :--- |
| `lyrics-sync` | Python media pipeline | Workstream B plan `docs/superpowers/plans/2026-11-29-lyrics-sync-apfs-pool-mounts.md` as written: `pool_mounts` with `"optional": true` (valid only after this release, `[SE-13]`), `work/` and `out/` never mounted, coverage subprocess isolation | `d3nexus worktree-gc --repo-root . --apply --prune-caches` (removes the `epic`, `lexical_translation_export`, `pass1_grounding_taxonomy_fixes` ghosts) | `AWSO-AR-06`, `AWSO-EC-08` |
| `D3Nexus` | Rust + Astro/TypeScript + `uv` subproject | `.agents/quality/check_quality.json` `pool_mounts`: change `target` and `apps/learning-web/.astro` from `symlink` to `cow_copy` (or delete both entries to inherit the new defaults); keep `apps/learning-web/node_modules` and `apps/align-worker/.venv` as `symlink`; no change to `python-quality.json` (`uv --directory` is parsed by the kit) (`[SE-22]`) | `d3nexus worktree-gc --repo-root . --apply` (removes the `design-system-remediation` and `fsrs_flashcard_modern_dark_studio` regenerable-cache ghosts) | `AWSO-EC-09`, `AWSO-EC-11`, `AWSO-HP-13`, `AWSO-EC-08` |
| `nexus` | Flutter FVM 3.47.0 + Dart Pub Workspace + native plugins | None required: the new defaults cover `.dart_tool`, `packages/*/.dart_tool`, `android/.gradle`, `packages/*/android/.gradle`, and `packages/*/android/local.properties`; confirm `d3nexus worktree-gc --repo-root .` reports `.worktrees/D3Nexus` as `BRIDGE_SYMLINK_PROTECTED` | none | `AWSO-HP-12`, `AWSO-AR-04`, `AWSO-AR-07` |

Order: merge and release this epic → Role 1.0 syncs installed plugin copies (Rule 9) → `lyrics-sync` Workstream B (its `optional` keys depend on this release) → `D3Nexus` → `nexus` verification.

## Rollout Strategy and Mitigation

- **Order inside the kit**: Task 01 lands the engine and shim; Tasks 02, 03, and 04 touch disjoint files in parallel; Task 05 fixes the scanners, syncs skills, registers `verify.sh` §29, and runs acceptance.
- **Backward compatibility**: repositories without `"pool_mounts"` inherit the new defaults; an explicit `{"path": "<p>", "mode": "symlink"}` entry restores the old behaviour per mount. Legacy calls of `kit_env()` and `_build_capability_env()` without `root` keep their results. The shim is a no-op unless `D3NEXUS_EDITABLE_REMAP` is set, and it chains to any other `sitecustomize` on `sys.path`.
- **Escape hatches**: `D3NEXUS_DISK_MIN_GB=0` and `D3NEXUS_DISK_WARN_GB=0` disable the disk guard; deleting a seeded `.venv` and re-running `bootstrap_worktree.sh` forces a fresh sync.
- **Rollback**: revert the epic merge commit on `main`; seeded trees are ordinary directories and keep working.

## Kanban Tasks Breakdown

- **Wave 1**:
  - [Task 01](task_01_worktree_storage_engine.md) — Build `scripts/_worktree_storage.py`, the isolation shim, and the `bootstrap-seed` CLI (`Covers: AWSO-HP-01, AWSO-HP-02, AWSO-HP-03, AWSO-HP-11, AWSO-EC-01, AWSO-EC-02, AWSO-EC-03, AWSO-EC-04, AWSO-EC-09, AWSO-EC-10, AWSO-ST-01, AWSO-ST-05, AWSO-AR-01, AWSO-FR-01`; `review_tier: "full"`).
- **Wave 2 (parallel, disjoint files; each blocked by Task 01)**:
  - [Task 02](task_02_pool_mount_split_and_bootstrap_seed.md) — Split pool mounts, align the `optional` key across validator/schema/registry, delegate `_copy_cow_tree`, and make `bootstrap_worktree.sh` subproject-, check-, and FVM-aware (`Covers: AWSO-HP-04, AWSO-HP-05, AWSO-HP-12, AWSO-EC-05, AWSO-EC-11, AWSO-ST-02, AWSO-AR-02, AWSO-AR-06, AWSO-FR-02`; `review_tier: "full"`).
  - [Task 03](task_03_subprocess_python_env_isolation.md) — Inject subproject-aware isolation into `run_task_checks.py`, `verify_polyglot_registry.py`, and `agy_dispatch.py` (`Covers: AWSO-HP-06, AWSO-HP-07, AWSO-HP-13, AWSO-EC-06, AWSO-EC-12, AWSO-AR-03, AWSO-FR-03`; `review_tier: "full"`).
  - [Task 04](task_04_worktree_gc_pool_sweep_and_disk_guard.md) — Ship `d3nexus worktree-gc` with the bridge bucket and revalidation, add pool ghost sweep, verified IDE-noise restore, and the disk guard (`Covers: AWSO-HP-08, AWSO-HP-09, AWSO-EC-07, AWSO-EC-08, AWSO-ST-03, AWSO-ST-04, AWSO-ST-06, AWSO-ST-07, AWSO-AR-04, AWSO-FR-04`; `review_tier: "full"`).
- **Wave 3 (blocked by Tasks 02, 03, and 04)**:
  - [Task 05](task_05_skill_docs_verify_registry_and_acceptance.md) — Symlink-first scans in `resume_context.py` and `check_tasks.py`, `low_disk_space` CLI event, skill docs, `verify.sh` §29, and end-to-end acceptance (`Covers: AWSO-HP-10, AWSO-AR-05, AWSO-AR-07`; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Live-heartbeat definition**: a registered worktree is `DIRTY_PROTECTED` / `live_heartbeat` when any `.devtool/state/*.heartbeat.json` in the repository root has a `slots` entry with status `working` or `review` whose `path` resolves to it, or when the heartbeat whose stem equals the worktree name minus any `-slot-<N>` suffix (`-` and `_` equal) has an `updated_at` within 6 hours. Heartbeat `stage` text is never parsed.
- **[SE-02] Lock marker paths**: Cargo writes `target/<profile>/.cargo-lock`; Gradle lock files sit one or two levels below `.gradle/`; SwiftPM also holds `.build/.lock`.
- **[SE-03] Sockets and FIFOs**: measured on this host, BSD `cp -c -a` skips Unix sockets with exit 0 and recreates FIFOs; the post-clone scrub removes FIFOs and sockets within depth 3.
- **[SE-04] `--reflink=always` off Darwin**: `auto` silently byte-copies on filesystems without reflink and would bypass the 64 MiB rule.
- **[SE-05] `integrate_branch.py` is not a sweep site**: a land-time sweep runs before the post-land writes that create ghosts; the file is also unformatted on `main` (372-line diff).
- **[SE-06] `low_disk_space` checkpoint**: `lifecycle_runner.py` writes it through `_state_envelope`; Task 05 also adds it to `resume_context.py` `CHECKPOINT_EVENTS` so manual-mode Orchestrators can record it (now possible because `[SE-16]` brings `resume_context.py` into scope).
- **[SE-07] Installation fingerprint**: one rule for seeding and for the absent-`.venv` linked-worktree state — `uv.lock` bytes plus `build-system`, `project` without its descriptive keys (`description`, `readme`, `authors`, `maintainers`, `keywords`, `classifiers`, `urls`, `license`, `license-files`), `dependency-groups`, and `tool.uv` (Principal Review round 1).
- **[SE-08] Relink coverage and boundaries**: every `site-packages/*.pth`, `__editable__*finder.py` (setuptools names it `__editable___<name>_<version>_finder.py`), `*.dist-info/direct_url.json` `file://` URLs, and the first three lines of `#!` launchers in `bin/` (covering `#!/bin/sh` + `'''exec'` trampolines); `REPO_ROOT` matches only at path boundaries; symlinked or out-of-venv targets are never written; paths with whitespace or a shebang longer than 127 bytes are not seeded (Principal Review round 1).
- **[SE-09] Ghost sweep precedes slot creation**: `init_slots` sweeps ghosts before `git worktree add`, so a ghost occupying a slot path no longer makes it skip worktree creation.
- **[SE-10] Superseded symlink assertions**: the registry and PLQ tests that pin `target`, `.gradle`, `.build`, or `.astro` as symlinks are updated in Task 02.
- **[SE-11] Consumer work stays in consumer repositories**: Rule 7; see [Consumer Repository Rollout](#consumer-repository-rollout).
- **[SE-12] WARN text lists cache paths without sizes**: the pre-flight guard names up to 10 existing `.worktrees/*/<cache>` directories without walking them; `worktree-gc` reports sizes.
- **[SE-13] `pool_mounts[].optional` (Role 1.0, `#2042`)**: one key set `{"path", "mode", "optional"}` across `_provider_manifest_common.py`, `check-quality.schema.json`, and `_stack_lifecycle_registry.py`; `optional` must be a boolean.
- **[SE-14] Mount lists (Role 1.0, `#2043`, `#2044`)**: `.astro` and `apps/*/.astro` move from symlink to `cow_copy` (codegen output written by `astro sync`/`check`/`build`); `android/.gradle`, `packages/*/android/.gradle`, and `packages/*/android/local.properties` join `cow_copy`; `apps/*/node_modules` and `apps/*/.venv` join the symlink defaults.
- **[SE-15] Monorepo subprojects and Flutter (Role 1.0, `#2041`, `#2043`, `#2044`)**: subprojects come from `uv --directory/--project`, `npm --prefix`, `pnpm --dir/-C`, and `yarn --cwd` tokens in the quality manifests plus `pool_mounts` paths ending in `.venv` or `node_modules`; `node_modules` and `.dart_tool` are seeded only when lockfiles match byte for byte, and installs still run; Flutter uses `fvm` when `.fvmrc` exists and `melos bootstrap` only when `melos.yaml` exists, else `flutter pub get`.
- **[SE-16] Bridge symlinks and regenerable ghosts (Role 1.0, `#2044`)**: `worktree_gc.py`, `resume_context.py`, and `check_tasks.py` check `is_symlink()` before anything else on `.worktrees/*`; `worktree-gc` reports such entries as `BRIDGE_SYMLINK_PROTECTED`. The observation's "nested empty" `D3Nexus` ghosts were measured to hold regenerated `.astro` and `node_modules` files, so ghosts made only of regenerable cache trees get reason `regenerable_cache_only`.
- **[SE-17] Verified skip instead of blind skip (Principal Review round 1)**: a seeded subproject's `uv … sync …` command becomes `uv … sync … --check`; the real command runs only when the check fails, so missing extras or groups are always installed.
- **[SE-18] Explicit venv selection (Principal Review round 1)**: the real-directory state selects the local venv and source root; shared states force `UV_NO_SYNC=1`; previous injections are stripped through `D3NEXUS_PYISO_PYTHONPATH` / `D3NEXUS_PYISO_PATH`.
- **[SE-19] Import-isolation shim (Principal Review round 1)**: to deliver the spec's "100% import isolation" while keeping the spec's O(1) `.venv` symlinks, shared-venv environments prepend `scripts/_isolation_site` and set `D3NEXUS_EDITABLE_REMAP`; the shim remaps editable `sys.path` entries and setuptools finder mappings that point into other checkouts of the same repository.
- **[SE-20] Race safety (Principal Review round 1)**: marker files are held with shared `flock` for the whole clone, a marker that appears mid-clone or cannot be opened discards the clone, and `worktree-gc` re-classifies each entry under the pool state lock immediately before mutating it and removes worktrees without `--force`.
- **[SE-21] Formatting-only diffs**: Task 05 runs `ruff format` on `scripts/resume_context.py` and `check_tasks.py` in a behaviour-free commit (precedent: `gate4_fast_path_and_host_semaphore` `[SE-02]`). `check_tasks.py` also carries 12 pre-existing type-only mypy errors (a `discard` override signature and two reused variable names); the same commit fixes them with renames and annotations only, because the TIER-B type-check rule covers every Allowed Python file.
- **[SE-22] Consumer overrides win over kit defaults**: `D3Nexus` pins `target` and `apps/learning-web/.astro` as `symlink` in its own `pool_mounts`; it keeps cross-slot contention until its rollout row is applied.
- **[SE-23] Destination-first remap and materialised pointers (Principal Review round 2)**: pool slots live under `<main>/.worktrees/`, so the main checkout is an ancestor of every slot; the shim therefore maps each path by its longest matching prefix, with the destination root mapping to itself, instead of matching foreign roots alone. Seeding replaces a symlinked `.pth`, finder, `direct_url.json`, or launcher inside the cloned venv with a relinked regular file (the link target is never written), because real-directory venvs run without the shim (AWSO-EC-10(c) changed accordingly).
- **[SE-24] Clean bootstrap environment (Principal Review round 2)**: an agent dispatched with an isolated environment carries `UV_PROJECT_ENVIRONMENT` and `VIRTUAL_ENV` of a shared venv; `bootstrap_worktree.sh` strips the injected `PYTHONPATH` / `PATH` entries and unsets the isolation variables before any command, so `uv` checks and syncs the new worktree's own venv.
- **[SE-25] Per-command project selection (Principal Review round 2)**: `run_task_checks.py` reads `uv --directory/--project` from each verification row, and `verify_polyglot_registry.py` from each capability; when no single project can be determined in a multi-subproject tree, the runners and `agy_dispatch.py` strip any inherited injection (including `UV_PROJECT_ENVIRONMENT` recorded in `D3NEXUS_PYISO_VENV`) and set only `UV_NO_SYNC=1` (forced when a subproject `.venv` is a symlink), and `run_task_checks.py` says so on stderr.
- **[SE-26] Pool serialization with worktree-gc (Principal Review round 2)**: `init_slots` publishes `initializing` slot entries under the pool state lock before `git worktree add` (which runs unlocked because consumer `post-checkout` hooks may take that lock), `worktree-gc` treats `initializing` as live, `cleanup_slots_report` evaluates and removes each slot under the lock and drops `--force` unless `discard_unmerged`, and `LifecycleRunner` also halts on a `DiskBudgetError` raised inside `init_slots`. `restore_ide_title_noise` disables hooks so it is safe under the lock.
- **[SE-27] Manual launcher (Principal Review round 2)**: `UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"` loads no shim and cannot block parent-only modules, so the skills name `_worktree_storage.py exec --worktree <path> -- <cmd>` for commands run outside the kit runners and keep the pinned literal only with that warning.
- **[SE-28] Fallback locking and shell tokenisation (Principal Review round 3)**: the bounded fallback copy now also runs while the shared marker locks are held, and the marker re-check follows whichever copy ran. `uv_projects_in_shell` splits `&&`, `||`, `;`, `|`, `&`, parentheses, and backticks even without spaces, follows a literal relative `cd`, and reports an unknown start directory (handled as ambiguous) for `pushd`, `popd`, or any other `cd` form; each start directory maps to its nearest `pyproject.toml` ancestor, as `uv` does. Role 1.0 accepted these fixes without a fourth review round (cap of three).
- **[SE-29] Scaffolder pins follow the new defaults (Stage 3 ruling, 2026-11-29)**: Task 02's worker reported BLOCKED because `setup_quality_check`'s `scaffold_quality_manifest.py` and polyglot template write `target`, `.gradle`, and `.build` as explicit `symlink` entries, which override the new kit defaults in every newly scaffolded repository (the likely origin of `[SE-22]`). Task 02 now also switches those entries to `cow_copy` and updates the one scaffolder assertion that pinned `target` as `symlink`.
- **[SE-30] Cross-model review round 1 fixes (Stage 3, 2026-11-29)**: lock probing, the post-copy marker re-check, and `scrub_ephemeral_locks` ignore any match reached through a symlinked path component, so a cloned symlink can never lead to an unlink outside the clone; `worktree-gc` checks a live heartbeat before classifying an unregistered directory as a ghost, and `sweep_ghost_worktrees` skips directories claimed by a live heartbeat slot except the caller's own reclaimable slot paths (`init_slots`); an absolute `uv --directory/--project` path inside the worktree resolves to its relative subproject while one outside it, or an unsafe value, is ambiguous (in `uv_projects_in_shell`, the `exec` CLI, and `verify_polyglot_registry.py`); and a `cd`, `pushd`, or `popd` that is backgrounded, piped, or inside parentheses no longer changes the directory attributed to later `uv` commands.

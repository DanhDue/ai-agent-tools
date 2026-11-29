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
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `apfs_worktree_storage_optimization`
- **Status**: Stage 2 — Awaiting Gate 2
- **PIC**: `danhdue`
- **Target release**: Next `d3nexus` plugin release
- **Platform**: Python 3 stdlib CLI tooling, Bash, and Markdown skills (`ai-agent-tools`, Workstream A only)
- **Depends on epic**: none
- **Source Spec**: [APFS Worktree Storage Optimization and Environment Isolation Design](2026-11-29-apfs-worktree-storage-optimization-design.md) (copied from `lyrics-sync/docs/superpowers/specs/`; Gate 1 approved 2026-11-29 at `lyrics-sync` commit `9358a4c1`; the copy's `Status` line records that approval and its five `lyrics-sync`-relative links became repo-qualified code spans, with no other change)
- **Companion plan (out of this epic)**: Workstream B lives in `lyrics-sync/docs/superpowers/plans/2026-11-29-lyrics-sync-apfs-pool-mounts.md` and is committed only from a `lyrics-sync` session (`[SE-11]`).

## Background

A workstation audit on a 482 GiB APFS volume and a source audit of `ai-agent-tools` at `b3672430` found six storage, concurrency, and isolation defects in multi-worktree agent runs:

1. **Unconditional fresh sync in epic worktree bootstrap**: `bootstrap_worktree.sh` (`L63-L147`) runs the `python-quality.json` `"bootstrap"` commands or a default `uv sync` before any reuse logic, and runs `cargo check --workspace` (`L149-L154`) and `cp -R secureFiles/` (`L190-L192`) without seeding from `REPO_ROOT`. With a cold `~/.cache/uv`, each epic worktree materialises up to 2.1 GiB of `.venv` (64,791 entries) or 3.3 GiB of Rust `target/`.
2. **Broken subprocess isolation on symlinked `.venv`**: `PoolWorkspaceStrategy` symlinks `.venv` into slots, inheriting the parent's editable `.pth` that points at `REPO_ROOT/src`. `run_task_checks.py::kit_env()` (`L68-L74`) injects neither `UV_NO_SYNC` nor `PYTHONPATH`; `verify_polyglot_registry.py::_build_capability_env()` (`L1323-L1336`) injects `UV_NO_SYNC=1` only for `uv run`, never for `python3 scripts/...` wrappers, and never `PYTHONPATH`; `agy_dispatch.py` (`L402-L405`, `L500-L504`) injects nothing. Slots therefore import the parent's `src/` or mutate the shared `.venv`.
3. **Unsafe flags and a gigabyte fallback trap in `_copy_cow_tree`**: `_stack_lifecycle_registry.py` (`L1859-L1876`) runs `cp -c -R` without `-a`, losing `mtime`, and on any failure falls back to `shutil.copytree(..., symlinks=False)` — a full physical deep copy that dereferences symlinks.
4. **Build lock contention on symlinked mutable trees**: `DEFAULT_SYMLINK_MOUNTS` (`L44-L52`) shares `target`, `.gradle`, and `.build` between concurrent slots, causing `.cargo-lock` stalls, Gradle lock timeouts, SwiftPM `build.db` lock errors, and cross-slot artefact overwrites.
5. **Unlinked native subagent workspaces**: Antigravity `invoke_subagent` worktrees bypass `bootstrap_worktree.sh` and the pool, so `uv run` materialises duplicate 425 MiB–2.1 GiB `.venv` trees.
6. **Ghost worktrees and IDE-dirtied slots**: `.vscode/settings.json` title syncs leave merged slots `preserved_dirty` in `cleanup_slots_report` (`L1971-L2093`), and post-removal `.devtool/` writes leave unregistered ghost directories under `.worktrees/*` (verified in `lyrics-sync`: `epic`, `lexical_translation_export`, `pass1_grounding_taxonomy_fixes`). No disk pre-flight guard or safe cache collector exists.

## Goals and Non-Goals

### Goals

- Add one stdlib-only leaf engine, `scripts/_worktree_storage.py`, owning safe APFS cloning, writer-lock probing, Spotlight suppression, Python `.venv` seeding and relinking, subprocess environment isolation, ghost detection, IDE-noise restoration, and the two-tier disk guard.
- Seed epic worktrees from `REPO_ROOT` by CoW (`.venv` when the dependency fingerprint matches; `target`, `.gradle`, `.dart_tool`, `secureFiles` when gitignored and present) so `bootstrap_worktree.sh` skips redundant `uv sync` runs.
- Split pool mounts: CoW-clone mutable build and tool caches (`target`, `.gradle`, `.build`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`) per slot; keep symlinks only for package stores (`node_modules`, `.astro`, `Pods`, `.venv`).
- Inject deterministic `UV_NO_SYNC`, `UV_PROJECT_ENVIRONMENT`, `VIRTUAL_ENV`, worktree-first `PYTHONPATH`, and `PATH` in `run_task_checks.py`, `verify_polyglot_registry.py` (every Python-provider capability), and `agy_dispatch.py`.
- Ship `d3nexus worktree-gc` (dry-run by default; `--apply`, `--prune-caches`, `--all-repos`, `--json`), auto-sweep ghosts in `init_slots` and `cleanup_slots_report`, restore IDE title noise on merged slots, and enforce a WARN (`< 15 GiB`) / BLOCK (`< 5 GiB`) disk guard in bootstrap, pool init, and the lifecycle runner.

### Non-Goals

- A content-addressable seed vault under `.git/d3nexus-seeds/` (rejected in the spec under YAGNI).
- Deleting uncommitted source, unmerged branches, or epic (non-slot) branches; `worktree-gc` removes only ghost and merged-clean worktrees plus merged `-slot-<N>` branches.
- Changing any `D3Nexus` / `lyrics-sync` wire contract or runtime pipeline behaviour.
- Workstream B (`lyrics-sync` `pool_mounts`, `run_python_coverage.py`, ghost cleanup) and syncing installed plugin copies — both happen outside this repository's git tree (`[SE-11]`).
- Root-causing which writer recreates `.devtool/` inside removed worktrees; this epic sweeps ghosts, it does not stop the writer (follow-up).

## Architecture and Technical Design

### Module Topology

```mermaid
flowchart TD
    subgraph Engine["Task 01: scripts/_worktree_storage.py (stdlib leaf, zero kit imports)"]
        CLONE["clone_apfs_tree_safe<br/>probe_active_writer_lock<br/>scrub_ephemeral_locks"]
        SEED["dependency_fingerprint<br/>seed_python_venv + relink_venv_paths<br/>seed_build_caches"]
        ENV["build_isolated_python_env"]
        HOUSE["check_disk_budget<br/>ensure_worktrees_spotlight_noindex<br/>find_ghost_worktrees / sweep_ghost_worktrees<br/>restore_ide_title_noise"]
        CLI["CLI: bootstrap-seed"]
    end

    BOOT["Task 02: bootstrap_worktree.sh"] -->|"bootstrap-seed (KEY=VALUE, exit 3 on BLOCK)"| CLI
    REG["Task 02: _stack_lifecycle_registry.py<br/>PoolWorkspaceStrategy mount split"] -->|"_copy_cow_tree delegates"| CLONE
    RUN["Task 03: run_task_checks.py kit_env(root)<br/>verify_polyglot_registry.py _build_capability_env<br/>agy_dispatch.py launch envs"] -->|"_load_worktree_storage()"| ENV
    POOL["Task 04: manage_worker_pool.py<br/>init_slots / cleanup_slots_report"] --> HOUSE
    LR["Task 04: lifecycle_runner.py<br/>_check_disk_budget_stop"] --> HOUSE
    GC["Task 04: scripts/worktree_gc.py<br/>bin/d3nexus worktree-gc"] --> HOUSE
    POOL --> REG
```

### Bootstrap and Environment Isolation Flow

```mermaid
flowchart LR
    subgraph EpicWT["Epic worktree bootstrap (bootstrap_worktree.sh)"]
        D["check_disk_budget"] -->|"BLOCK"| X["exit 3 + remediation"]
        D -->|"OK or WARN"| F["dependency_fingerprint(worktree) == dependency_fingerprint(REPO_ROOT)?"]
        F -->|"yes and REPO_ROOT/.venv/bin/python executable"| C["clone .venv (max_fallback_bytes=0)<br/>relink .pth, finder, shebangs"]
        C --> S["PYTHON_VENV_SEEDED=1: drop uv sync commands"]
        F -->|"no"| U["PYTHON_VENV_SEEDED=0: normal uv sync"]
        D --> B["seed target, .gradle, .dart_tool, secureFiles when gitignored"]
    end

    subgraph Runners["Runners (slots, epic worktrees, native subagents)"]
        E["build_isolated_python_env(root)"]
        E -->|".venv symlink"| E1["UV_NO_SYNC, UV_PROJECT_ENVIRONMENT, VIRTUAL_ENV,<br/>PYTHONPATH=root/src, PATH=venv/bin"]
        E -->|".venv absent in linked worktree with matching fingerprint"| E2["same, pointing at REPO_ROOT/.venv"]
        E -->|".venv real directory"| E3["UV_NO_SYNC=1 only"]
    end
```

## Feature Maintenance Map

| Capability | Canonical Entry Point | Paired Verification Suite |
| :--- | :--- | :--- |
| Safe APFS clone, lock probe/scrub, Spotlight suppression, disk budget, dependency fingerprint, `.venv` seed and relink, cache seeding, `build_isolated_python_env`, ghost detection, IDE-noise restore, `bootstrap-seed` CLI | `scripts/_worktree_storage.py` | `tests/test_awso_storage_engine.py` |
| Pool mount split and engine delegation; epic-worktree seeding and `uv sync` filtering | `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`, `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` | `tests/test_awso_pool_mounts_and_bootstrap.py`, `tests/test_stack_lifecycle_registry.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_plq_end_to_end_acceptance.py`, `tests/test_ohk_python_env_and_doc_refusal.py` |
| Subprocess environment isolation | `skills/dev-implementation/resources/scripts/run_task_checks.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `scripts/agy_dispatch.py` | `tests/test_awso_subprocess_env_isolation.py`, `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `tests/test_polyglot_gate4.py`, `tests/test_fpg_agy_dispatch.py` |
| `d3nexus worktree-gc`, pool ghost sweep and IDE-noise restore, disk guard in pool init and lifecycle runner | `scripts/worktree_gc.py`, `bin/d3nexus`, `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_rsdh_orchestration.py`, `tests/test_fpg_runner_personas.py` |
| Skill guidance, `verify.sh` §29, end-to-end acceptance | `skills/dev-implementation/SKILL.md`, `skills/using-git-worktrees/SKILL.md`, `skills/subagent-driven-development/SKILL.md`, `skills/python-quality-check/SKILL.md`, `scripts/verify.sh` | `tests/test_awso_end_to_end_acceptance.py`, `tests/test_ohk_docs_and_acceptance.py`, `scripts/test_lifecycle_document_contract.py` |

## Module Contracts and CLI Interfaces

1. **`scripts/_worktree_storage.py`** (Task 01; imports only Python stdlib — `argparse`, `dataclasses`, `fcntl`, `hashlib`, `json`, `os`, `re`, `shutil`, `stat`, `subprocess`, `sys`, `time`, `tomllib`, `pathlib`, `typing`, `collections.abc`):
   - `CloneResult(status, method, detail="")` frozen dataclass; `status` in `{"cloned", "copied_fallback", "skipped_locked", "skipped_unsupported_fs", "skipped_missing", "skipped_exists", "skipped_mismatch"}`, `method` in `{"cp_clone", "reflink", "copytree", "copy2", "none"}`.
   - `clone_apfs_tree_safe(src, dst, *, max_fallback_bytes=64 MiB, lock_wait_polls=4, lock_poll_interval=0.5) -> CloneResult`: missing `src` → `skipped_missing`; existing `dst` → `skipped_exists`; active writer lock after the polls → `skipped_locked`; then `cp -c -a` on Darwin or `cp --reflink=always -a` elsewhere (`[SE-04]`), invoked by bare name so PATH stubs work; success → scrub and `cloned`; failure → remove partial `dst`, then copy only when logical size `<= max_fallback_bytes` (`copytree(symlinks=True, ignore_dangling_symlinks=True)` or `copy2(follow_symlinks=False)`), else `skipped_unsupported_fs`.
   - `ACTIVE_LOCK_MARKERS = {"target": ("*/.cargo-lock",), ".venv": (".lock",), ".gradle": ("*/*.lock", "*/*/*.lock"), ".build": (".lock", "*.db-wal")}` keyed by `src.name` (`[SE-02]`); a marker is active when a read-only non-blocking `fcntl.flock(LOCK_EX)` raises `BlockingIOError` (this also detects POSIX `lockf` holders on macOS), and any `*.db-wal` file counts as active.
   - `scrub_ephemeral_locks(dst, marker_key) -> list[str]`: unlinks the marker files of `marker_key` plus every FIFO or socket within depth 3 of `dst` (`[SE-03]`).
   - `ensure_worktrees_spotlight_noindex(worktrees_dir) -> bool`: creates `worktrees_dir` and `.metadata_never_index` with `O_CREAT | O_EXCL`; `True` only when newly created.
   - `DiskBudget(status, free_bytes, free_gb, warn_gb, min_gb, message)`, `DiskBudgetError(RuntimeError)` carrying `.budget`, and `check_disk_budget(path, *, env=None, disk_usage=shutil.disk_usage) -> DiskBudget` with `D3NEXUS_DISK_WARN_GB` (default `15.0`) and `D3NEXUS_DISK_MIN_GB` (default `5.0`); strict `<` comparisons; unparsable or negative values fall back to defaults; `0` disables a tier.
   - `dependency_fingerprint(root) -> str | None`: SHA-256 over `uv.lock` bytes plus canonical JSON of `project.dependencies`, `project.optional-dependencies`, `dependency-groups`, and `tool.uv`; `None` without `uv.lock` or `pyproject.toml`, or on a parse error (`[SE-07]`).
   - `seed_python_venv(repo_root, worktree) -> CloneResult` and `relink_venv_paths(venv, old_root, new_root) -> list[str]`: boundary-safe rewrite of `site-packages/*.pth`, `site-packages/__editable__*finder.py`, and the first line of `#!` text files in `bin/` (`[SE-08]`).
   - `SEED_CACHE_DIRS = ("target", ".gradle", ".dart_tool", "secureFiles")` and `seed_build_caches(repo_root, worktree) -> dict[str, CloneResult]` for gitignored, untracked, present-in-`repo_root`, absent-in-worktree entries.
   - `build_isolated_python_env(worktree_root, base_env=None) -> dict[str, str]`: the three-state table of spec §6.2, never mutating `os.environ`.
   - `GHOST_METADATA_NAMES = frozenset({".devtool", ".DS_Store", ".metadata_never_index"})`, `is_ghost_worktree_dir(path)`, `list_registered_worktrees(repo_root)`, `find_ghost_worktrees(repo_root)`, `sweep_ghost_worktrees(repo_root) -> list[str]`, and `restore_ide_title_noise(worktree) -> bool`.
   - CLI `bootstrap-seed --repo-root PATH --worktree PATH`: prints `DISK_STATUS=<OK|WARN|BLOCK>`, `PYTHON_VENV_SEEDED=<0|1>`, and `SEEDED_PATHS=<comma list>` on stdout; exit `0`, `3` on BLOCK, `2` on usage errors.
2. **`PoolWorkspaceStrategy`** (Task 02): `DEFAULT_SYMLINK_MOUNTS = ("node_modules", ".astro", "Pods", ".venv")`; `DEFAULT_COW_COPY_MOUNTS` = the ten existing entries followed by `("target", ".gradle", ".build", ".pytest_cache", ".mypy_cache", ".ruff_cache")`; `_copy_cow_tree(src, dst) -> None` delegates to `clone_apfs_tree_safe` through a lazy `_load_worktree_storage()`; a `skipped_*` result leaves no destination behind.
3. **`bootstrap_worktree.sh`** (Task 02): after the `.env` copy block, runs `python3 "$KIT_ROOT/scripts/_worktree_storage.py" bootstrap-seed --repo-root "$REPO_ROOT" --worktree "$WORKTREE_ABS"` when that file exists; exit `3` propagates; `PYTHON_VENV_SEEDED=1` removes `["uv", "sync", ...]` entries from the manifest `"bootstrap"` list and skips the default `uv sync`; the `secureFiles/` `cp -R` runs only when seeding left `$WORKTREE_PATH/secureFiles` absent.
4. **Runners** (Task 03): `kit_env(root: Path | None = None)` applies isolation before prepending the kit `bin/`; `_build_capability_env(substituted_cmd, base_env=None, *, root=None, python_provider=False)` keeps its legacy result when `root is None`; `_run_capability_subprocess(..., python_provider=False)` is fed `skill == "d3nexus:python-quality-check"` from `execute_provider`; both `agy_dispatch.py` launch envs pass through `build_isolated_python_env(cwd_path, env)`. Each runner owns a cached `_load_worktree_storage() -> ModuleType | None`.
5. **`scripts/worktree_gc.py`** (Task 04; imports stdlib plus `_worktree_storage`): buckets `GHOST_UNREGISTERED`, `MERGED_CLEAN`, `INACTIVE_UNMERGED`, `DIRTY_PROTECTED`; reasons `metadata_only`, `merged_clean`, `merged_ide_title_noise`, `unmerged_commits`, `uncommitted_changes`, `unexpected_files`, `live_heartbeat`, `symlink`; `PRUNABLE_CACHE_DIRS = (".venv", "target", ".gradle", ".build", "build", ".dart_tool", ".pytest_cache", ".mypy_cache", ".ruff_cache")`; `LIVE_HEARTBEAT_WINDOW_SEC = 21600` (`[SE-01]`); CLI flags `--repo-root`, `--all-repos`, `--workspace-root`, `--base`, `--dry-run`, `--apply`, `--prune-caches`, `--json`; `bin/d3nexus` maps `"worktree-gc"` to `scripts/worktree_gc.py`.
6. **Pool and runner guards** (Task 04): `init_slots` raises `DiskBudgetError` on BLOCK, prints WARN to stderr, ensures `.metadata_never_index`, and sweeps ghosts before creating slots; the `init` CLI maps `DiskBudgetError` to exit `3`; `cleanup_slots_report` restores IDE title noise on merged slots and returns an additive `"ghosts_removed"` list; `LifecycleRunner._check_disk_budget_stop(*, wave=None, context="") -> bool` halts with `halt_reason="LOW_DISK_SPACE"`, `checkpoint_event="low_disk_space"`, `decision_kind="blocker"` (`[SE-06]`).

## Impact Analysis

`check_code_impact.py --base-ref main` reported **🟢 CLEAN** (zero unmerged commits against `main`). Downstream callers found: `tests/test_stack_lifecycle_registry.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_plq_end_to_end_acceptance.py`, `tests/test_ohk_python_env_and_doc_refusal.py`, `tests/test_ohk_worktree_and_pool.py`, `tests/test_polyglot_gate4.py`, `tests/test_rsdh_orchestration.py`, `tests/test_lifecycle_runner.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_fpg_agy_dispatch.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_fpg_runner_personas.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, and `skills/dev-implementation/resources/scripts/check_epic_readiness.py`.

- **Existing assertions this epic supersedes (`[SE-10]`)**: `tests/test_stack_lifecycle_registry.py` (`L758-L773` — `cp -c -R` monkeypatch and `target` symlink), `tests/test_plq_worker_pool_polyglot.py` (`L264-L275`, `L334-L338`), and `tests/test_plq_end_to_end_acceptance.py` (`L726`).
- **Pinned contracts this epic must keep**: `tests/test_polyglot_gate4.py::test_build_capability_env_uv_no_sync` (`L579-L599`, exact legacy dicts), `test_run_task_checks.py::test_TCAE_AR_01_concurrent_env_isolation` (`L728-L746`, kit `bin/` first on `PATH`), `tests/test_rsdh_orchestration.py` (`L889-L936`, fail-closed slot cleanup when `git status` errors), and `tests/test_ohk_docs_and_acceptance.py` (`L236-L247`, the literal `UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"` in three skills).
- **Bounded-read anchors (files > 200 lines)**:
  - `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (2314 lines): mount constants (`L44-L65`), `_copy_cow_tree` (`L1859-L1876`), `PoolWorkspaceStrategy.materialize_mounts` (`L2011-L2055`).
  - `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` (231 lines): Python block (`L63-L147`), Rust block (`L149-L154`), `secureFiles` copy (`L180-L192`).
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (2533 lines): imports (`L29-L43`), `init_slots` (`L752-L818`), `cleanup_slots_report` (`L1971-L2093`), CLI `init` (`L2370-L2382`).
  - `skills/dev-implementation/resources/scripts/run_task_checks.py` (565 lines): `KIT_ROOT` and `kit_env` (`L65-L74`), `run_command` (`L261-L278`).
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (2392 lines): `_load_state_envelope` (`L76-L86`), `_build_capability_env` (`L1323-L1336`), `_run_capability_subprocess` (`L1339-L1440`), `execute_provider` call site (`L1872-L1893`).
  - `scripts/agy_dispatch.py` (795 lines): `_load_module_by_path` (`L29-L56`), `_dispatch_direct_non_pool` (`L387-L457`), `_run_single_attempt` (`L460-L630`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (4481 lines): kit module loaders (`L49-L130`), `_halt_with_decision` (`L880-L910`), `step_implementation` pool block (`L2897-L2967`).
  - `skills/dev-implementation/SKILL.md` (347 lines, 4290 words of a 4500 cap): Phase 1 bootstrap and pool bullets (`L135-L138`).
  - `skills/subagent-driven-development/SKILL.md` (538 lines): `## Setup` (`L120-L130`).
  - `scripts/verify.sh` (582 lines): `SUITES` (`L362-L509`).

## Shared Contract Impact

None — self-contained feature inside `ai-agent-tools` (no `shared-contracts/` directory or symlink exists in this repository). The spec's `sync_contracts.py check` of `lyrics-sync` reported `IN_SYNC` at `contract_version 3.1.0`; no wire endpoint, DTO, header, or pipeline state changes.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/apfs-worktree-storage-optimization.xml tests/test_awso_storage_engine.py tests/test_awso_pool_mounts_and_bootstrap.py tests/test_awso_subprocess_env_isolation.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_awso_end_to_end_acceptance.py -> build/test-results/apfs-worktree-storage-optimization.xml

| Boundary | Real collaborators exercised | Stubbed collaborators | Owning task |
| :--- | :--- | :--- | :--- |
| Engine ↔ filesystem | APFS `cp -c -a`, `fcntl.flock`, FIFOs, Unix sockets, sparse files | `cp` (failure cases only), `disk_usage` | Task 01 |
| Engine CLI ↔ git | `git rev-parse`, `git check-ignore`, `git worktree list` | none | Task 01 |
| Bootstrap script ↔ engine | `bash bootstrap_worktree.sh`, `bootstrap-seed` subprocess | `uv`, `cargo` (recording fakes) | Task 02 |
| Pool ↔ registry ↔ engine | `manage_worker_pool.py` CLI, `git worktree add`, `git clean -e` | `cp` (heavy-mount refusal only) | Task 02 |
| Runners ↔ engine | `run_task_checks.run_command`, `verify_polyglot_registry.py --execute`, `agy_dispatch` env builders | agy launcher (env capture) | Task 03 |
| GC / pool / runner ↔ git | `git worktree remove/prune`, `git branch -D`, `git merge-base --is-ancestor`, heartbeat JSON, `LifecycleRunner` | `disk_usage` via env thresholds | Task 04 |
| Full chain | all of the above | `uv`, `cargo` | Task 05 |

## Verification Environment

- **Data isolation**: every test builds its repositories, worktrees, heartbeats, and venv fixtures under pytest `tmp_path`, runs git with `GIT_CONFIG_GLOBAL=/dev/null` and a fixed author identity, and sets `D3NEXUS_DISK_MIN_GB` / `D3NEXUS_DISK_WARN_GB` explicitly (or injects `disk_usage`) so results never depend on the host's free space.
- **Forbidden live stores**: real `.worktrees/` of any checkout (including `lyrics-sync`), `~/.gemini/config/plugins/d3nexus`, `~/.cache/uv`, `~/.d3nexus/locks/`, and live `agy` / `uv` / `cargo` executables (replaced by recording fakes on `PATH`).
- **Host**: macOS APFS (Darwin). APFS clone scenarios (`AWSO-HP-01`, `AWSO-ST-01`, `AWSO-HP-04`, `AWSO-HP-10`) need a Darwin host; the non-Darwin branch is proven by patching `sys.platform` (`AWSO-EC-01`).
- **Required `Needs` variables**: none — every scenario is hermetic Tier C1 (`< 15s` per suite); there is no Tier C2.

## Comprehensive BDD Scenario Coverage

All 31 scenarios — Happy Path (`AWSO-HP-01..10`), Edge Cases (`AWSO-EC-01..08`), State Transitions (`AWSO-ST-01..04`), Architecture and Isolation (`AWSO-AR-01..05`), and Fault Resilience (`AWSO-FR-01..04`) — are specified in [bdd_scenarios.md](bdd_scenarios.md). Each ID sits on exactly one task's `Covers:` line, and each test docstring starts with its bracketed ID so JUnit reports carry it.

## Rollout Strategy and Mitigation

- **Order**: Task 01 lands the engine; Tasks 02, 03, and 04 touch disjoint files and run in parallel; Task 05 syncs skills, registers `verify.sh` §29, and runs acceptance.
- **Backward compatibility**: repositories without `check_quality.json` `"pool_mounts"` inherit the new defaults automatically; an explicit `{"path": "target", "mode": "symlink"}` entry restores the old behaviour per repository. Legacy callers of `kit_env()` and `_build_capability_env()` without `root` get byte-identical results.
- **Escape hatches**: `D3NEXUS_DISK_MIN_GB=0` and `D3NEXUS_DISK_WARN_GB=0` disable the disk guard; deleting `<worktree>/.venv` and re-running `bootstrap_worktree.sh` forces a fresh `uv sync`.
- **Post-merge release steps (Role 1.0)**: release the plugin, then sync installed copies under `~/.gemini/config/plugins/d3nexus` outside any agent shell (Rule 9). Workstream B in `lyrics-sync` then runs `d3nexus worktree-gc --repo-root . --apply --prune-caches`.
- **Rollback**: revert the epic merge commit on `main`; seeded `.venv` trees are ordinary directories and keep working.

## Kanban Tasks Breakdown

- **Wave 1**:
  - [Task 01](task_01_worktree_storage_engine.md) — Build the stdlib leaf engine `scripts/_worktree_storage.py` and its `bootstrap-seed` CLI (`Covers: AWSO-HP-01, AWSO-HP-02, AWSO-HP-03, AWSO-EC-01, AWSO-EC-02, AWSO-EC-03, AWSO-EC-04, AWSO-ST-01, AWSO-AR-01, AWSO-FR-01`; `review_tier: "full"`).
- **Wave 2 (parallel, disjoint files; each blocked by Task 01)**:
  - [Task 02](task_02_pool_mount_split_and_bootstrap_seed.md) — Split pool mounts, delegate `_copy_cow_tree` to the engine, wire `bootstrap-seed` into `bootstrap_worktree.sh`, and update the three superseded assertions (`Covers: AWSO-HP-04, AWSO-HP-05, AWSO-EC-05, AWSO-ST-02, AWSO-AR-02, AWSO-FR-02`; `review_tier: "full"`).
  - [Task 03](task_03_subprocess_python_env_isolation.md) — Inject `build_isolated_python_env` into `run_task_checks.py`, `verify_polyglot_registry.py`, and `agy_dispatch.py` with legacy-compatible signatures (`Covers: AWSO-HP-06, AWSO-HP-07, AWSO-EC-06, AWSO-AR-03, AWSO-FR-03`; `review_tier: "full"`).
  - [Task 04](task_04_worktree_gc_pool_sweep_and_disk_guard.md) — Ship `scripts/worktree_gc.py` and `d3nexus worktree-gc`, add ghost sweep, IDE-noise restore, and the disk guard to `manage_worker_pool.py`, and halt `lifecycle_runner.py` on BLOCK (`Covers: AWSO-HP-08, AWSO-HP-09, AWSO-EC-07, AWSO-EC-08, AWSO-ST-03, AWSO-ST-04, AWSO-AR-04, AWSO-FR-04`; `review_tier: "full"`).
- **Wave 3 (blocked by Tasks 02, 03, and 04)**:
  - [Task 05](task_05_skill_docs_verify_registry_and_acceptance.md) — Update the four skills, register `verify.sh` §29, and run the end-to-end acceptance chain (`Covers: AWSO-HP-10, AWSO-AR-05`; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Live-heartbeat definition**: the spec does not define "active pool heartbeat". A registered worktree is `DIRTY_PROTECTED` with reason `live_heartbeat` when any `.devtool/state/*.heartbeat.json` in the repository root has a `slots` entry with status `working` or `review` whose `path` resolves to it, or when the heartbeat whose file stem equals the worktree name with any `-slot-<N>` suffix removed (`-` and `_` treated as equal) has an `updated_at` within `LIVE_HEARTBEAT_WINDOW_SEC` (6 hours). Heartbeat `stage` text is free-form and is never parsed.
- **[SE-02] Lock marker paths**: Cargo writes `.cargo-lock` inside the profile directory (`target/debug/.cargo-lock`), not `target/.cargo-lock`; Gradle lock files sit one or two levels below `.gradle/`; SwiftPM also holds `.build/.lock`. `ACTIVE_LOCK_MARKERS` uses these measured locations.
- **[SE-03] Sockets and FIFOs**: measured on this host, BSD `cp -c -a` skips Unix sockets with `"is a socket (not copied)"` and exit 0, and recreates FIFOs. A socket therefore never triggers the fallback; the post-clone scrub removes FIFOs and any socket within depth 3.
- **[SE-04] `--reflink=always` instead of `--reflink=auto` off Darwin**: `auto` silently performs a full byte copy on filesystems without reflink support, which would bypass the bounded fallback. `always` fails fast, so the 64 MiB rule applies.
- **[SE-05] `integrate_branch.py` dropped from the auto-sweep sites**: a land-time sweep runs before the post-land archival writes that create ghosts, so it would miss them; ghosts are swept by `init_slots`, `cleanup_slots_report`, and `worktree-gc`. The file is also unformatted on `main` (a 372-line `ruff format` diff) that the TIER-B format rule would pull into this epic.
- **[SE-06] `low_disk_space` checkpoint without a CLI whitelist change**: `lifecycle_runner.py` writes checkpoints through `_state_envelope.update_epic_checkpoint`, which accepts any event name, so the runner records `low_disk_space` without touching `scripts/resume_context.py` (unformatted on `main`, a 250-line diff). Adding the event to `resume_context.py` `CHECKPOINT_EVENTS` is a follow-up; in manual mode the Orchestrator relies on `manage_worker_pool.py init` exit `3` and records `--pending-decision ... --decision-kind blocker`.
- **[SE-07] One dependency-match rule**: both `bootstrap-seed` and the absent-`.venv` linked-worktree state use `dependency_fingerprint()` (lockfile plus pyproject dependency sections), where the spec compared only `uv.lock` for the latter. Both roots need a `uv.lock`.
- **[SE-08] Editable file names and path boundaries**: setuptools names its finder `__editable___<name>_<version>_finder.py`, so the glob is `__editable__*finder.py`, not `__editable__*.finder.py`. Rewriting covers every `site-packages/*.pth` (hatchling `_editable_impl_*.pth` and others) and matches `REPO_ROOT` (as given and resolved) only at a path boundary, so `<repo_root>-sibling/...` and `/private<repo_root>` substrings stay untouched.
- **[SE-09] Ghost sweep precedes slot creation**: `init_slots` sweeps ghosts before `git worktree add`, so a ghost occupying a slot path no longer makes `init_slots` skip worktree creation.
- **[SE-10] Superseded symlink assertions**: `PLQ-HP-05` and the registry and PLQ acceptance assertions that `target`, `.gradle`, and `.build` are symlinks are replaced by CoW-directory assertions in Task 02.
- **[SE-11] Workstream B stays in `lyrics-sync`**: Rule 7 forbids committing outside the active git tree, so this epic implements Workstream A only.
- **[SE-12] WARN text lists cache paths without sizes**: the pre-flight guard names up to 10 existing `.worktrees/*/<cache>` directories without walking them, keeping the check cheap; `worktree-gc` reports sizes.

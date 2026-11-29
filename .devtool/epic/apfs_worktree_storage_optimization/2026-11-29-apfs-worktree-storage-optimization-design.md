# APFS Worktree Storage Optimization and Environment Isolation Design

- **Date**: `2026-11-29`
- **PIC**: `danhdue`
- **Epic Slug**: `apfs_worktree_storage_optimization`
- **Target Repositories**: `ai-agent-tools` (`d3nexus` core kit — Workstream A) and `lyrics-sync` (reference consumer config and cleanup — Workstream B)
- **Status**: Approved (Gate 1)

## Table of Contents

- [1. Context and Problem Statement](#1-context-and-problem-statement)
- [2. Goals and Non-Goals](#2-goals-and-non-goals)
- [3. Shared Contract Warnings](#3-shared-contract-warnings)
- [4. Architecture Overview and Module Boundaries](#4-architecture-overview-and-module-boundaries)
- [5. Safe APFS Cloning and Pool Workspace Strategy](#5-safe-apfs-cloning-and-pool-workspace-strategy)
- [6. Hybrid Python Virtualenv Isolation and Bootstrap Flow](#6-hybrid-python-virtualenv-isolation-and-bootstrap-flow)
- [7. Worktree Garbage Collection and Disk Budget Guard](#7-worktree-garbage-collection-and-disk-budget-guard)
- [8. Dependencies Risks and Multi-Repo Rollout Topology](#8-dependencies-risks-and-multi-repo-rollout-topology)
- [9. Verification and Testing Strategy](#9-verification-and-testing-strategy)

## 1. Context and Problem Statement

An empirical workstation audit (`lyrics-sync/docs/reports/2026-11-29-dev-implementation-apfs-storage-review-and-solution.md`) on macOS Apple File System (`APFS`, `/System/Volumes/Data`, `482 GiB` capacity) together with a direct source-code audit of `d3nexus` (`ai-agent-tools` @ `b3672430`) and `lyrics-sync` (`develop` @ `eedc3f18`) identified six concrete storage, concurrency, and isolation defects across multi-worktree agent workflows:

1. **Unconditional Fresh Sync in Main Epic Worktree Bootstrap**: `bootstrap_worktree.sh` executes `.agents/quality/python-quality.json` `"bootstrap"` commands (`["uv", "sync", "--all-extras", "--group", "dev"]` in `lyrics-sync/.agents/quality/python-quality.json`) unconditionally before reaching any fallback logic, and runs `cargo check --workspace`, `pnpm/npm install`, and plain `cp -R secureFiles/` without APFS Copy-on-Write (`CoW`) seeding from `REPO_ROOT`. When `~/.cache/uv` is cold (`20 KiB` measured after cache cleanup), every new epic worktree re-downloads and materializes up to `2.1 GiB` (`64,791` entries) for Python or `3.3 GiB` (`13,264` entries) for Rust `target/`.
2. **Broken Subprocess Environment Isolation on Symlinked Python `.venv`**: `PoolWorkspaceStrategy` symlinks `.venv` into `slot-1` and `slot-2` by default, inheriting `REPO_ROOT`'s hardcoded `_editable_impl_*.pth` pointing to `REPO_ROOT/src`. Contrary to prose guidance in `dev-implementation/SKILL.md`, `run_task_checks.py` (`kit_env()`) injects neither `UV_NO_SYNC=1` nor `PYTHONPATH`, while `verify_polyglot_registry.py` (`_build_capability_env()`) injects `UV_NO_SYNC=1` only when `substituted_cmd[0] == "uv"` (missing wrapper scripts such as `lyrics-sync/scripts/run_python_coverage.py`) and never injects `PYTHONPATH`. Consequently, worker slots either silently import `REPO_ROOT/src` instead of slot edits or mutate the shared parent `.venv` (stripping `--all-extras` and overwriting `.pth`).
3. **Unsafe `cp -c -R` Flags and Multi-Gigabyte Fallback Trap in `_copy_cow_tree`**: `_stack_lifecycle_registry.py` invokes `cp -c -R` without `-a` (`-RpP`), losing file `mtime` metadata required by incremental build systems (`Cargo`, `Gradle`, `Dart`). Worse, if `cp -c` fails on a single Unix domain socket or dangling symlink inside a build cache, `_copy_cow_tree` deletes `dst` and falls back to `shutil.copytree(..., symlinks=False)`, triggering a full physical non-CoW deep copy and dereferencing symlinks across gigabytes of build artifacts.
4. **Parallel Build Lock Contention on Symlinked Mutable Build Trees**: `DEFAULT_SYMLINK_MOUNTS` symlinks mutable build directories (`target`, `.gradle`, `.build`) across concurrent `slot-1` and `slot-2` workers, causing `.cargo-lock` stalls, Gradle `executionHistory.lock` timeouts, SwiftPM `build.db` SQLite lock errors, and cross-slot artifact overwrites.
5. **Unlinked Native Subagent Workspaces**: Antigravity `invoke_subagent` calls with `Workspace="share"` or `"branch"` bypass `bootstrap_worktree.sh` and `PoolWorkspaceStrategy`, causing `uv run` inside linked worktrees to materialize duplicate `425 MiB` to `2.1 GiB` `.venv` directories.
6. **Ghost Worktrees and IDE-Dirtied Slot Retention**: `resume_context.py` (`sync_window_title()`) mutates tracked `.vscode/settings.json` inside slot worktrees, causing `cleanup_slots_report` (`git status --porcelain`) to classify merged slots as `preserved_dirty` indefinitely. Post-removal `.devtool/` writes also leave unregistered ghost directories under `.worktrees/*` (`epic`, `lexical_translation_export`, `pass1_grounding_taxonomy_fixes`), misleading context harvesters, while no disk-budget pre-flight guard or safe cache garbage collector exists.

## 2. Goals and Non-Goals

### Goals

- Eliminate physical data-block duplication and network re-downloads when bootstrapping macOS APFS epic worktrees and worker pool slots across Python, Rust, Flutter, Android, iOS, and Web repositories.
- Guarantee 100% Python import isolation (`$WORKTREE_ROOT/src`) and shared-`.venv` immutability across Main Epic Worktrees, 2-slot worker pools, wrapper quality scripts, and native subagent checkouts.
- Eliminate parallel build lock contention across `slot-1` and `slot-2` by moving mutable build trees (`target`, `.gradle`, `.build`, lint/test caches) to safe APFS CoW clones on Darwin while keeping immutable/high-inode package stores (`node_modules`, `.astro`, `Pods`, slot `.venv`) on `O(1)` symlinks.
- Provide automatic cleanup of harmless ghost directories and `.vscode/settings.json` slot noise, an explicit `d3nexus worktree-gc` CLI (`--dry-run` default, `--prune-caches`, `--apply`), Spotlight indexing suppression (`.metadata_never_index`), and a two-tier pre-flight disk-space guard (`< 15 GiB` warn, `< 5 GiB` block).
- Align `lyrics-sync` `lyrics-sync/.agents/quality/check_quality.json` `"pool_mounts"` so heavy media scratch trees (`work/`, `out/`) remain unmounted while Python lint/test caches warm cleanly per slot.

### Non-Goals

- Building a content-addressable seed vault under `.git/d3nexus-seeds/` for historical lockfile versions (rejected under YAGNI; cloning directly from `REPO_ROOT` with lock-contention guards covers the active workflow).
- Automatically deleting uncommitted user source code or unmerged feature branches without explicit operator flags.
- Altering any `D3Nexus` <-> `lyrics-sync` HTTP/SSE wire contracts or runtime pipeline behavior.

## 3. Shared Contract Warnings

Read-only preflight verification via `sync_contracts.py check` on `2026-11-29` confirmed:

- **`lyrics-sync` (Satellite)**: Status `IN_SYNC` against Hub `D3Nexus` (`contract_version: 3.1.0`, `snapshot_id: sha256:2097382bea1780c64a374dae0e66435141bd0952b1f0508c4d8740241de70878`), zero `MISSING_IN_CODE` items, and zero active contract drift warnings.
- **`ai-agent-tools` (Developer Tooling Kit)**: Does not host a `shared-contracts/` directory or symlink.

No wire endpoints, DTO fields, headers, or pipeline states are touched by this design.

## 4. Architecture Overview and Module Boundaries

To avoid duplicating filesystem, lockfile, and Python environment logic across Bash and four separate Python runners — and to keep `manage_worker_pool.py` (`2,533` lines) focused on pool state orchestration — all storage, cloning, environment resolution, and disk-budget primitives live in a single zero-dependency Python standard-library leaf module: `scripts/_worktree_storage.py`, paired with a dedicated CLI script `scripts/worktree_gc.py` exposed as `d3nexus worktree-gc`.

```mermaid
flowchart TD
    subgraph Kit["ai-agent-tools (d3nexus Core Kit)"]
        WS["scripts/_worktree_storage.py<br/>(Stdlib Leaf Engine: APFS CoW, Lock Check, .venv Relink, Env Injection, Disk Guard)"]
        GC["scripts/worktree_gc.py<br/>(CLI: d3nexus worktree-gc)"]
        BOOT["bootstrap_worktree.sh<br/>(Thin Platform Bootstrap Wrapper)"]
        REG["_stack_lifecycle_registry.py<br/>(PoolWorkspaceStrategy Mount Rules)"]
        POOL["manage_worker_pool.py<br/>(init_slots, sync_slot, cleanup_slots_report)"]
        RUN["run_task_checks.py & verify_polyglot_registry.py & agy_dispatch.py<br/>(Subprocess Env Injection)"]
    end

    subgraph Repo["lyrics-sync (Reference Consumer Repo)"]
        CQ[".agents/quality/check_quality.json<br/>(Explicit pool_mounts)"]
        WT[".worktrees/*<br/>(.metadata_never_index + Clean Worktrees)"]
    end

    BOOT -->|"bootstrap-seed CLI"| WS
    REG -->|"clone_apfs_tree_safe"| WS
    POOL -->|"check_disk_budget & sweep_ghost_worktrees"| WS
    RUN -->|"build_isolated_python_env"| WS
    GC --> WS
    CQ --> REG
    POOL --> WT
    GC --> WT
```

### Component Responsibilities

| Unit | Location | Responsibility | Dependencies |
| :--- | :--- | :--- | :--- |
| `_worktree_storage.py` | `ai-agent-tools/scripts/_worktree_storage.py` | Safe APFS `cp -c -a` cloning, active build-lock probing, `.metadata_never_index` creation, Python `.venv` CoW relinking, `build_isolated_python_env()`, ghost-directory detection, and `check_disk_budget()`. | Python 3 stdlib only (`os`, `sys`, `stat`, `shutil`, `subprocess`, `hashlib`, `pathlib`, `json`, `tomllib`). Zero internal `d3nexus` imports. |
| `worktree_gc.py` | `ai-agent-tools/scripts/worktree_gc.py` (+ `bin/d3nexus` `"worktree-gc"`) | Multi-repo `.worktrees/*` scanner and safe reclaimer (`--dry-run` default, `--prune-caches`, `--apply`, `--all-repos`, `--json`). | `scripts/_worktree_storage.py` + `git` CLI. |
| `PoolWorkspaceStrategy` | `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` | Resolves platform-aware `cow_copy` vs `symlink` mounts and delegates tree cloning to `_worktree_storage.clone_apfs_tree_safe()`. | `scripts/_worktree_storage.py`. |
| `bootstrap_worktree.sh` | `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` | Calls `_worktree_storage.py bootstrap-seed` prior to manifest `"bootstrap"` execution so CoW-seeded environments skip redundant full syncs. | `scripts/_worktree_storage.py`. |
| Subprocess Runners | `run_task_checks.py`, `verify_polyglot_registry.py`, `agy_dispatch.py` | Inject deterministic `UV_NO_SYNC`, `UV_PROJECT_ENVIRONMENT`, `VIRTUAL_ENV`, and worktree-first `PYTHONPATH` for Python commands. | `scripts/_worktree_storage.py`. |
| Consumer Manifest | `lyrics-sync/.agents/quality/check_quality.json` | Declares repo-specific `"pool_mounts"` keeping `work/` and `out/` out of slots while CoW-cloning `.pytest_cache`, `.mypy_cache`, and `.ruff_cache`. | Consumed by `PoolWorkspaceStrategy`. |

## 5. Safe APFS Cloning and Pool Workspace Strategy

### 5.1 `clone_apfs_tree_safe` Contract

`clone_apfs_tree_safe(src: Path, dst: Path, *, max_fallback_bytes: int = 64 * 1024 * 1024) -> CloneResult` enforces five invariants:

1. **Same-Device Pre-Check**: Verifies `src.exists()` and `os.stat(src).st_dev == os.stat(dst.parent).st_dev` before attempting `clonefile`-backed copy on `sys.platform == "darwin"`.
2. **Active Writer Lock Probe**: Checks known lock markers inside `src` before cloning (`target/.cargo-lock`, `.venv/.lock`, `.gradle/**/*.lock`, `.build/build.db-wal`). If an exclusive `flock` or active writer lock is detected, waits up to `2.0s` (`4 x 500ms` polls); if still locked, returns `CloneResult(status="skipped_locked")` so the caller skips cache pre-seeding cleanly rather than cloning a half-written tree.
3. **Archive-Preserving CoW Copy**: Executes `["cp", "-c", "-a", str(src), str(dst)]` (`-a` equals `-RpP` on macOS BSD `cp`), preserving modification timestamps (`mtime`), permissions, and internal symbolic links without dereferencing them.
4. **Post-Clone Ephemeral Lock and Socket Scrub**: Walks top-level known lock/socket locations in `dst` (`*.lock`, Unix domain sockets `stat.S_ISSOCK`, FIFOs `stat.S_ISFIFO`) and removes them so the cloned build cache starts unlocked in the new worktree or slot.
5. **Bounded Non-CoW Fallback**: If `cp -c -a` fails (non-Darwin host, non-APFS filesystem, or cross-device mount), removes any partial `dst` and checks logical size:
   - If `src` size `<= max_fallback_bytes` (`64 MiB`, covering `secureFiles/`, `.xcconfig`, `local.properties`), falls back to `shutil.copytree(src, dst, symlinks=True, ignore_dangling_symlinks=True)`.
   - If `src` size `> max_fallback_bytes` (`target/`, `.venv/`, `.gradle/`, `.build/`), **refuses** physical byte-copy fallback, logs a structured warning, and returns `CloneResult(status="skipped_unsupported_fs")` so native build tools run normally without silently duplicating gigabytes.

### 5.2 Spotlight Indexing Suppression

Whenever `.worktrees/` is created or touched (`bootstrap_worktree.sh`, `init_slots`, `worktree_gc.py`), `ensure_worktrees_spotlight_noindex(repo_root / ".worktrees")` atomically creates `.worktrees/.metadata_never_index` so macOS Spotlight (`mds_stores`) never indexes tens of thousands of cloned `.venv` or `target` inodes.

### 5.3 `PoolWorkspaceStrategy` Mount Split

`PoolWorkspaceStrategy` separates **mutable concurrent build trees** from **read-only package stores**:

- **`DEFAULT_SYMLINK_MOUNTS` (all platforms — `O(1)` symlink, `0` new inodes)**:
  - `node_modules`, `.astro`, `Pods`, `.venv`
- **`DEFAULT_COW_COPY_MOUNTS` (Darwin APFS `cow_copy`; skipped if absent or git-tracked)**:
  - Existing mobile/config mounts: `.dart_tool`, `packages/*/.dart_tool`, `features/*/.dart_tool`, `bricks/*/hooks/.dart_tool`, `secureFiles`, `local.properties`, `android/local.properties`, `*.xcconfig`, `ios/Flutter/*.xcconfig`, `macos/Flutter/*.xcconfig`
  - Newly promoted mutable build & tool caches: `target`, `.gradle`, `.build`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`
  - On non-Darwin hosts (`sys.platform != "darwin"`), `_worktree_storage` probes `cp --reflink=auto -a` when supported (Btrfs/XFS) and otherwise skips heavy (> `64 MiB`) optional build-cache mounts rather than symlinking concurrent mutable build directories across parallel slots.

Because `manage_worker_pool.py` (`sync_slot`) passes `-e /<rel>` to `git clean -fd` for every active mount returned by `PoolWorkspaceStrategy.get_excluded_relpaths()`, each slot clones `target` / `.gradle` / `.build` **once** during `init_slots` and reuses incremental changes across waves without cross-slot lock races.

## 6. Hybrid Python Virtualenv Isolation and Bootstrap Flow

```mermaid
flowchart LR
    subgraph MainWT["Layer 2: Main Epic Worktree (bootstrap_worktree.sh)"]
        L1["Compare SHA-256 of uv.lock + pyproject deps vs REPO_ROOT"]
        L1 -->|"Match & REPO_ROOT/.venv healthy"| L2["cp -c -a REPO_ROOT/.venv -> WORKTREE/.venv"]
        L2 --> L3["Rewrite _editable_impl_*.pth, __editable__*.finder.py & .venv/bin/* shebangs"]
        L3 --> L4["Skip redundant 'uv sync' in python-quality.json bootstrap"]
        L1 -->|"Lockfile changed or no parent .venv"| L5["Run standard uv sync / manifest bootstrap"]
    end

    subgraph Slots["Layer 1 & 3: Worker Slots & Native Subagents"]
        S1["build_isolated_python_env(worktree_root)"]
        S1 -->|"Symlinked .venv (slot-1, slot-2)"| S2["UV_NO_SYNC=1 + UV_PROJECT_ENVIRONMENT + PYTHONPATH=slot/src"]
        S1 -->|"Missing .venv in linked worktree (native subagent)"| S3["Match uv.lock -> UV_PROJECT_ENVIRONMENT=REPO_ROOT/.venv + UV_NO_SYNC=1 + PYTHONPATH"]
        S1 -->|"Real CoW .venv (Main Epic Worktree)"| S4["UV_NO_SYNC=1 on test/lint runs; native .pth already isolated"]
    end
```

### 6.1 Main Epic Worktree Bootstrap (`bootstrap-seed`)

`bootstrap_worktree.sh` runs `python3 "$KIT_ROOT/scripts/_worktree_storage.py" bootstrap-seed --repo-root "$REPO_ROOT" --worktree "$WORKTREE_ABS"` **before** evaluating `.agents/quality/python-quality.json`:

1. **Disk Budget Check**: Calls `check_disk_budget(repo_root)` first; aborts with exit code `3` if free disk space is below the hard floor (`< 5 GiB`).
2. **Python CoW Seed + Editable Relink**:
   - Computes a canonical dependency fingerprint from `uv.lock` plus the dependency sections of `pyproject.toml` (`project.dependencies`, `project.optional-dependencies`, `dependency-groups`, `tool.uv`).
   - If the fingerprint matches `REPO_ROOT` byte-for-byte and `$REPO_ROOT/.venv/bin/python` is executable:
     1. Clones `$REPO_ROOT/.venv` to `$WORKTREE_ABS/.venv` via `clone_apfs_tree_safe(..., max_fallback_bytes=0)` (strict CoW/reflink only — never falls back to physical `2.1 GiB` byte copy).
     2. Rewrites exact occurrences of `$REPO_ROOT` to `$WORKTREE_ABS` inside:
        - `$WORKTREE_ABS/.venv/lib/python*/site-packages/_editable_impl_*.pth`
        - `$WORKTREE_ABS/.venv/lib/python*/site-packages/__editable__*.finder.py`
        - First-line `#!.../bin/python*` shebang headers across text entrypoints in `$WORKTREE_ABS/.venv/bin/*`.
     3. Emits `PYTHON_VENV_SEEDED=1` to `bootstrap_worktree.sh`.
   - When `PYTHON_VENV_SEEDED=1`, the `python-quality.json` `"bootstrap"` runner filters out pure `["uv", "sync", ...]` commands while still executing any custom non-`uv sync` setup commands declared by the repository. If `uv.lock` or dependencies changed relative to `REPO_ROOT` (or CoW is unavailable), `PYTHON_VENV_SEEDED=0` and normal `uv sync` runs unchanged.
3. **Rust, Mobile, and Secrets Pre-Seed**:
   - Seeds `$REPO_ROOT/target` -> `$WORKTREE_ABS/target` via `clone_apfs_tree_safe` before `cargo check --workspace` so ~90% external registry artifacts remain warm.
   - Seeds `$REPO_ROOT/secureFiles` -> `$WORKTREE_ABS/secureFiles` via `clone_apfs_tree_safe` (replacing plain `cp -R`) and pre-seeds gitignored `.gradle` / `.dart_tool` directories when present.

### 6.2 Subprocess Runner Environment Injection (`build_isolated_python_env`)

`build_isolated_python_env(worktree_root: Path, base_env: Mapping[str, str] | None = None) -> dict[str, str]` inspects `worktree_root` and injects deterministic isolation variables across `run_task_checks.py` (`kit_env()`), `verify_polyglot_registry.py` (`_build_capability_env()` for **all** `python-core` / Python capabilities, including `python3 scripts/...` wrappers), and `agy_dispatch.py`:

| `worktree_root/.venv` State | Condition | Injected Environment Variables |
| :--- | :--- | :--- |
| **Symlink** (`slot-1`, `slot-2`) | Target `.venv` exists | `UV_NO_SYNC=1`, `UV_PROJECT_ENVIRONMENT=<resolved_venv>`, `VIRTUAL_ENV=<resolved_venv>`, `PYTHONPATH="<worktree_root>/src[:<existing>]"` (when `src/` exists; else `<worktree_root>`), `PATH="<resolved_venv>/bin:<existing>"` |
| **Absent** in a linked git worktree (`invoke_subagent` `Workspace="share"\|"branch"`) | `uv.lock` matches `REPO_ROOT/uv.lock` and `REPO_ROOT/.venv` exists | `UV_NO_SYNC=1`, `UV_PROJECT_ENVIRONMENT="<repo_root>/.venv"`, `VIRTUAL_ENV="<repo_root>/.venv"`, `PYTHONPATH="<worktree_root>/src[:<existing>]"`, `PATH="<repo_root>/.venv/bin:<existing>"` |
| **Real directory** (Main Epic Worktree or `REPO_ROOT`) | `.venv/bin/python` exists | `UV_NO_SYNC=1` (preserving `--all-extras` during `uv run` test/lint calls; `.pth` already resolves natively to `<worktree_root>/src`) |

### 6.3 `lyrics-sync` Consumer Configuration

Update `lyrics-sync/.agents/quality/check_quality.json` in `lyrics-sync` to declare explicit `"pool_mounts"`:

```json
{
  "pool_mounts": [
    { "path": ".venv", "mode": "symlink", "optional": true },
    { "path": ".pytest_cache", "mode": "cow_copy", "optional": true },
    { "path": ".mypy_cache", "mode": "cow_copy", "optional": true },
    { "path": ".ruff_cache", "mode": "cow_copy", "optional": true }
  ]
}
```

`work/` (`1.8 GiB`) and `out/` (`3.9 GiB`) are intentionally excluded so slots never mount or scan multi-gigabyte media outputs.

## 7. Worktree Garbage Collection and Disk Budget Guard

### 7.1 Four-Bucket Classification in `worktree_gc.py` (`d3nexus worktree-gc`)

`worktree_gc.py` inspects `.worktrees/*` against `git worktree list --porcelain`, branch ancestry (`git merge-base --is-ancestor`), `.devtool/state/*.heartbeat.json` liveness, and `git status --porcelain`:

1. **`GHOST_UNREGISTERED`**: Directory under `.worktrees/` absent from `git worktree list` whose contents consist solely of non-source metadata (`.devtool/`, `.DS_Store`, `.metadata_never_index`, empty subdirectories).
2. **`MERGED_CLEAN`**: Registered worktree (or `-slot-*` worktree) with no active pool heartbeat whose branch is an ancestor of the repository integration branch (`develop` or `main`) and whose working tree is either clean or contains **only** ephemeral IDE title-sync noise (`M .vscode/settings.json`).
3. **`INACTIVE_UNMERGED`**: Registered worktree with no active pool heartbeat and unmerged commits (for example, Option 2 PR branches or paused epics such as `subtitle-dialogue-model-finetune`), with zero uncommitted tracked/untracked source edits outside gitignored caches.
4. **`DIRTY_PROTECTED`**: Worktree with uncommitted source/test modifications, an unregistered directory containing unexpected user files, or a slot with a live active heartbeat. **Never auto-deleted.**

### 7.2 Lifecycle Auto-Sweep vs Explicit CLI Modes

- **Automatic Lifecycle Sweep (`init_slots`, `cleanup_slots_report`, `integrate_branch.py`)**:
  - Automatically removes `GHOST_UNREGISTERED` directories so `resume_context.py` never reports phantom worktrees.
  - In `cleanup_slots_report`, if a merged `-slot-*` worktree is dirty **solely** due to `M .vscode/settings.json`, restores `.vscode/settings.json` (`git checkout -- .vscode/settings.json`) before running `git worktree remove --force`.
- **CLI Modes (`d3nexus worktree-gc`)**:
  - `d3nexus worktree-gc [--repo-root <path> | --all-repos]` (default `--dry-run`): Prints the 4-bucket table, logical sizes, and real APFS volume `Avail` space (`shutil.disk_usage`), making zero filesystem mutations.
  - `d3nexus worktree-gc --prune-caches [--all-repos]`: Deletes regenerable heavy caches (`.venv`, `target`, `.gradle`, `.build`, `build`, `.dart_tool`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`) inside `INACTIVE_UNMERGED` worktrees while leaving git branches, commits, and source files completely intact; reports real pre/post `shutil.disk_usage` free-space delta.
  - `d3nexus worktree-gc --apply [--all-repos]`: Removes `GHOST_UNREGISTERED` and `MERGED_CLEAN` worktrees (plus merged `-slot-*` branches) and runs `git worktree prune`. Can be combined with `--prune-caches`.

### 7.3 Two-Tier Disk-Space Pre-Flight Guard

`check_disk_budget(path: Path)` reads `shutil.disk_usage(path).free` against `D3NEXUS_DISK_WARN_GB` (default `15.0`) and `D3NEXUS_DISK_MIN_GB` (default `5.0`):

- **`free_gb < 15.0` (`WARN`)**: Prints a structured warning listing top reclaimable `.worktrees/*` caches and recommends `d3nexus worktree-gc --all-repos --prune-caches`.
- **`free_gb < 5.0` (`BLOCK`)**: Refuses to bootstrap new worktrees or initialize worker waves; in `lifecycle_runner.py`, records checkpoint `low_disk_space` and `--pending-decision` with exact remediation commands (`d3nexus worktree-gc --all-repos --apply --prune-caches` and `d3nexus clean-cache`) before halting cleanly.

## 8. Dependencies Risks and Multi-Repo Rollout Topology

- **Multi-Repo Git Boundary Compliance (`CRITICAL_RULES.md` Rule 7)**:
  - **Workstream A (`ai-agent-tools`)**: Implements `scripts/_worktree_storage.py`, `scripts/worktree_gc.py`, `bin/d3nexus`, `bootstrap_worktree.sh`, `_stack_lifecycle_registry.py`, `manage_worker_pool.py`, `lifecycle_runner.py`, `run_task_checks.py`, `verify_polyglot_registry.py`, and `agy_dispatch.py`, followed by syncing installed plugin copies under `~/.gemini/config/plugins/d3nexus`.
  - **Workstream B (`lyrics-sync`)**: Updates `.agents/quality/check_quality.json` with `"pool_mounts"` and runs `d3nexus worktree-gc --repo-root . --apply --prune-caches` to clean existing ghost directories (`epic`, `lexical_translation_export`, `pass1_grounding_taxonomy_fixes`) and inactive `.venv` caches (`subtitle-dialogue-model-finetune/.venv`).
  - Commits in each repository must be executed strictly from an active session rooted in that repository.
- **APFS Measurement Caveat**: Because `du -sh` counts shared APFS extents per clone, all GC reports and verification benchmarks must record `shutil.disk_usage(path).free` (`df -k`) deltas alongside logical directory sizes.
- **Cross-Platform Safety**: On Linux CI/containers where `cp -c` does not exist, `_worktree_storage.py` falls back cleanly (`cp --reflink=auto -a` when supported, or native `uv sync` / `cargo` build without broken flags).

## 9. Verification and Testing Strategy

1. **Unit Tests (`ai-agent-tools/scripts/test_worktree_storage.py` & `test_worktree_gc.py`)**:
   - Verify `clone_apfs_tree_safe` preserves `mtime` and relative/internal symlinks on Darwin APFS, strips `.lock` and Unix socket files in `dst`, skips locked sources (`skipped_locked`), and refuses physical `shutil.copytree` fallback when `src > 64 MiB`.
   - Verify `.metadata_never_index` creation under `.worktrees/`.
   - Verify Python `.venv` CoW relinking rewrites `_editable_impl_*.pth`, `__editable__*.finder.py`, and `.venv/bin/*` shebangs without touching binary wheels, and skips `["uv", "sync", ...]` in `python-quality.json` `"bootstrap"` iff lockfile + dependency sections match `REPO_ROOT`.
   - Verify `build_isolated_python_env` across all three states (symlinked `.venv`, missing `.venv` in linked worktree, real CoW `.venv`) and confirm `verify_polyglot_registry.py` injects `UV_NO_SYNC=1` + `PYTHONPATH` even when capabilities invoke `python3 scripts/...` wrappers.
   - Verify `worktree_gc.py` 4-bucket classification, `M .vscode/settings.json` slot-noise cleanup on merged slots, preservation of genuinely dirty files (`DIRTY_PROTECTED`), `--prune-caches` source preservation, and `check_disk_budget` `WARN`/`BLOCK` thresholds.
2. **Kit Regression Gate (`ai-agent-tools`)**:
   - Execute `bash scripts/verify.sh` and `pytest` across `skills/dev-implementation` and `skills/quality_check` suites (`0` regressions).
3. **Consumer Verification (`lyrics-sync`)**:
   - Validate `.agents/quality/check_quality.json` schema and `PoolWorkspaceStrategy.from_repo(...)` mount resolution (`validation_errors == ()`), run `@quality_check` (`--profile pr` / `--profile epic`), and verify ghost `.worktrees/*` removal via `d3nexus worktree-gc --dry-run`.

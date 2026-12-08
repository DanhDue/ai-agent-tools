# Release Notes: d3nexus v1.44.0

- **Release Date:** December 8, 2026
- **Version:** `1.44.0`
- **Git Tag:** `v1.44.0`, `d3nexus--v1.44.0`

---

## Executive Summary

`v1.44.0` ships **Dart Worktree Pool Codegen, Cache Relinking, IDE Clean-Tree Guard & Xcode DerivedData GC Hardening (`dart_worktree_pool_codegen_and_deriveddata_hardening`, `ca5523c5`)** across `scripts/_worktree_storage.py`, `scripts/_bookkeeping_paths.py`, `bootstrap_worktree.sh`, `manage_worker_pool.py`, `scripts/agy_dispatch.py`, `verify_polyglot_registry.py`, and `scripts/worktree_gc.py`. Flutter/Dart epic worktrees and 2-slot worker pools now CoW-seed, relink, and timestamp-normalize `.dart_tool` caches without redundant `pub get` / `melos bootstrap` runs, bidirectionally synchronize gitignored Dart codegen outputs across multi-wave slot resets and merges, keep git-tracked `.vscode/settings.json` clean across bootstrap and Gate 4 provider/receipt checks, eliminate headless PTY pager hangs, and automatically reclaim orphaned Darwin Xcode `DerivedData/Runner-*` directories plus multi-clone APFS CoW caches — closing observations `#2109`, `#2220`, `#2229`, `#2230`, `#2333`, and `#2334`.

---

## 1. Dart `.dart_tool` Atomic Relinking, `+1s` Pub Mtime Parity, Polyglot `warm-base` & Hub Bridges (`scripts/_worktree_storage.py`, `bootstrap_worktree.sh`)

- **Idempotent atomic `.dart_tool` metadata relinking & subpackage seeding (`#2230`)**:
  - `relink_dart_tool_paths(dst_dart_tool, src_root, dst_root)` strips dead `.dart_tool/flutter_build/` trees and rewrites `file://<src>` / `<src>` parent paths to `<dst_root_resolved>` across `native_assets.yaml` and UTF-8 `hooks_runner/**` files (`< 2 MiB`, skipping binary suffixes, symlinks, and NUL-byte payloads) via same-directory temp-file + `os.replace` so hardlink-fallback source inodes are never mutated, with dual unresolved/resolved negative lookahead for nested `.worktrees/<slot>` idempotency.
  - `seed_build_caches()` automatically discovers and CoW-clones untracked gitignored subpackage `<pkg>/.dart_tool` trees when root `pubspec.lock` matches.
- **`flutter_tools` `pub.dart:332` `+1s` timestamp floor & `DART_TOOL_SEEDED=1` fast-path (`#2230`)**:
  - `_cmd_bootstrap_seed` mirrors tracked source mtimes whenever `.dart_tool` is seeded, calls `normalize_dart_pub_mtimes()` to stamp clean `pubspec.lock` and `.dart_tool/package_config.json` files to `>= max(mtime(pubspec.yaml)) + 1s`, and emits `DART_TOOL_SEEDED=1` only when every `_dart_package_dirs(repo_root)` package with `package_config.json` in `repo_root` was seeded.
  - `bootstrap_worktree.sh` skips redundant `melos bootstrap` / `flutter pub get` when `DART_TOOL_SEEDED=1` (while keeping `melos bootstrap` active when `melos.yaml` declares `postbootstrap:` or `bootstrap.hooks`).
- **Stale `.dill` scrubbing, polyglot `maybe_trigger_warm_base`, & `.worktrees/<hub>` bridges (`#2230`)**:
  - `scrub_stale_dart_build_artifacts()` cleans superseded root `build/*.cache.dill.track.dill` files and prunes old `.dart_tool/flutter_build/*` hash folders during `warm-base --stack dart`; `maybe_trigger_warm_base()` independently spawns detached `warm-base` refreshes for lagging `"rust"` and `"dart"` stacks; and `ensure_worktree_hub_bridges()` auto-materializes `.worktrees/<hub> -> ../../<hub>` bridges for tracked `../<hub>/...` symlinks (`shared-contracts`).

---

## 2. 2-Slot Worker Pool Dart Codegen Seeding & Multi-Wave Merge Propagation (`manage_worker_pool.py`, `scripts/_worktree_storage.py`)

- **Slot `init` & `sync` gitignored codegen refresh (`#2109`)**:
  - `link_shared_caches(main_wt, slot_wt)` relinks freshly materialized `.dart_tool` mounts, mirrors source mtimes, stamps `+1s` pub mtimes, and runs `seed_codegen_outputs(main_wt, slot_wt, replace_existing=True)` so stale or deleted gitignored generated Dart outputs (`*.g.dart`, `*.freezed.dart`, `*.gr.dart`, `*.config.dart`, `*.mocks.dart`, `*.gen.dart`, `**/generated/**`) surviving `git clean -fd` are purged and refreshed before every task run.
- **`merge_slot` codegen propagation & 3-way collision regeneration (`#2230`)**:
  - `sync_merged_slot_codegen()` propagates touched-package generated files from `slot_wt` back to `main_wt` after single-slot merges, and on 3-way same-package merge collisions evicts partial package outputs in `main_wt` and executes manifest `capabilities.codegen` (surfacing `CODEGEN_MERGE_SYNC=<status>:<rc>` and heartbeat `[codegen_rc=<rc>]` diagnostics if regeneration fails).

---

## 3. Path-Scoped 8-Key `restore_ide_title_noise` & Headless PTY Pager Guards (`_worktree_storage.py`, `_bookkeeping_paths.py`, `bootstrap_worktree.sh`, `verify_polyglot_registry.py`, `agy_dispatch.py`)

- **Path-scoped `.vscode/settings.json` restoration & 8-key parity (`#2229`, `#2320`)**:
  - `restore_ide_title_noise()` (`_worktree_storage.py restore-ide-title`) scopes status checks strictly to `git status --porcelain -- .vscode/settings.json` and aligns `MANAGED_VSCODE_COLOR_KEYS` across all 8 managed `titleBar.*` / `statusBar.*` keys with `_bookkeeping_paths.py` and `verify_polyglot_registry.py`.
  - `bootstrap_worktree.sh` avoids copying parent `.vscode/settings.json` or running `--sync-title` when `.vscode/settings.json` is git-tracked in `HEAD` (and restores title noise on exit); `verify_polyglot_registry.py` restores title noise before `verify_polyglot_execution`, `mark_gate4_complete_on_receipt`, and `rebind_gate4_receipt_if_code_unchanged`.
- **Headless PTY non-interactive pager & Flutter analytics defaults (`#2333`, `#2334`)**:
  - Pins `PAGER=cat`, `GIT_PAGER=cat`, `NEXTEST_PAGER=cat`, `MANPAGER=cat`, `SYSTEMD_PAGER=cat`, and `FLUTTER_SUPPRESS_ANALYTICS=true` when unset/blank across `build_flutter_cache_env()`, `build_toolchain_env()`, and `agy_dispatch.py` (`_isolate_launch_env`, direct/wave launches, and `_run_single_attempt`, honoring `D3NEXUS_PAGER_GUARD=0`), and documents `--no-pager` for headless `cargo nextest list` / `show-config` in `worker-execution-rules.md`.

---

## 4. Orphaned Darwin Xcode `DerivedData` Reaper & Multi-Clone `worktree-gc --prune-cache-dir` (`scripts/worktree_gc.py`, `manage_worker_pool.py`, `skills/using-git-worktrees/SKILL.md`)

- **Fault-tolerant Darwin `DerivedData` reaper (`#2220`)**:
  - `reap_orphaned_xcode_derived_data()` (`D3NEXUS_DERIVED_DATA_GC=0` opt-out, `D3NEXUS_XCODE_DERIVED_DATA_DIR` override) inspects `DerivedData/*/info.plist` (`WorkspacePath`) and reaps only entries targeting deleted `<repo_root>/.worktrees/<wt_name>` paths during `manage_worker_pool.py cleanup` and `d3nexus worktree-gc --apply --prune-caches` (reporting `would_remove` in `--dry-run`) while preserving active checkouts, bridge symlinks, sibling repos, and `ModuleCache.noindex`.
- **Multi-clone APFS CoW `--prune-cache-dir <name>` (`#2220`)**:
  - Prunes validated `REGENERABLE_CACHE_NAMES` directories across `repo_root` plus `INACTIVE_UNMERGED`, `MERGED_CLEAN`, and clean-tracked `idle` pool slots so shared APFS CoW extents actually return physical free blocks, enforcing `probe_active_writer_lock()` across both `_prune_caches_unlocked` and `prune_named_cache_dirs` and reporting `reclaimed_bytes`, `orphaned_derived_data`, and `named_cache_actions`.

---

## Verifications & Quality Gates Passed

- `bash scripts/verify.sh --full`: **198 active test suites PASS** (`PASS — safe to publish`), including Section 45 (`45` unit, subprocess, multi-slot pool, and `worktree-gc` acceptance tests covering `16/16` `DWPC-*` BDD scenarios).
- `@quality_check` (`--profile epic`, `--mark-gate4-complete`, `--rebind-if-code-unchanged`): **GATE_VERDICT: PASS** (`gate4_complete: true` on `epic/dart_worktree_pool_codegen_and_deriveddata_hardening` prior to Stage 4 archival and merge).

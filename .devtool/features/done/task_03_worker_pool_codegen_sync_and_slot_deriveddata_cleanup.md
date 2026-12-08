---
id: "task_03_worker_pool_codegen_sync_and_slot_deriveddata_cleanup"
status: "done"
priority: "high"
assignee: null
epic: "dart_worktree_pool_codegen_and_deriveddata_hardening"
dueDate: null
created: "2026-12-08T19:15:00+07:00"
modified: "2026-12-08T13:32:37Z"
completedAt: "2026-12-08T13:32:37Z"
labels: ["worker_pool", "flutter", "codegen", "concurrency"]
order: "b02"
review_tier: "full"
---

# Task 03: Wire Worker Pool Dart Codegen Seeding, Multi-Wave Merge Propagation, Hub Bridges, and Slot DerivedData Cleanup

Epic: [dart_worktree_pool_codegen_and_deriveddata_hardening](../../epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md)

## Requirement Analysis

Extend `skills/dev-implementation/resources/scripts/manage_worker_pool.py` so worker slots automatically relink CoW-mounted `.dart_tool` trees, normalize `pub.dart:332` timestamps, and seed gitignored Dart codegen outputs on both `init_slots` and `sync_slot` (`#2109`); materialize `.worktrees/<hub>` relative bridges on `init_slots`; propagate touched-package generated code back from `slot_wt` to `main_wt` on `merge_slot` while evicting and regenerating 3-way same-package merge collisions (`#2230`); and use path-scoped `restore_ide_title_noise` plus Darwin `reap_orphaned_xcode_derived_data` during `cleanup_slots_report` (`#2220`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `tests/test_dwpc_worker_pool_codegen_and_cleanup.py` (new)

Read-only context:
- `.devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md`
- `.devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/bdd_scenarios.md`
- `scripts/_worktree_storage.py`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`
- `tests/test_plq_worker_pool_polyglot.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Placing `relink_dart_tool_paths`, `normalize_dart_pub_mtimes`, and `seed_codegen_outputs` directly inside `link_shared_caches(main_wt, slot_wt)` guarantees symmetry across `init_slots` and post-`git clean -fd` `sync_slot` resets without duplicating cache materialization code.
- Propagating gitignored generated outputs inside `merge_slot` under `_devtool_memory_lock(repo_root)` before the merged slot is reset ensures Wave `N+1` slots and read-only Phase 4 `gate4-verifier` runs never inherit stale pre-wave generated code.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`L165-L178`, `L895-L966`, `L1730-L1804`, `L2340-L2438`): update `link_shared_caches`, `init_slots`, `merge_slot`, and `cleanup_slots_report`.
  - `tests/test_dwpc_worker_pool_codegen_and_cleanup.py` (new): multi-slot git worktree integration tests covering `DWPC-HP-04`, `DWPC-ST-02`, and `DWPC-ST-03` plus `cleanup_slots_report` `derived_data_removed` reporting.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_v142_pool_and_rust_cache.py`, `tests/test_ohk_worktree_and_pool.py`.
- **Cross-Platform Bridges**: None (`_worktree_storage` module API).
- **Target Coverage Threshold**: >= 90% across modified `manage_worker_pool.py` functions; 100% on 3-way merge collision eviction/regen and `cleanup_slots_report` paths.

### BDD SCENARIOS

Covers: DWPC-HP-04, DWPC-ST-02, DWPC-ST-03

```gherkin
Scenario: [DWPC-HP-04] [Tier C - Integration] Worker pool init_slots and sync_slot seed gitignored Dart generated files after git clean -fd
Given an epic worktree ".worktrees/epic_pool" for a Dart workspace with gitignored generated outputs "lib/di/injection.config.dart", "packages/core/lib/user.freezed.dart", "packages/core/lib/user.g.dart", and "features/auth/lib/generated/translations.g.dart"
When "manage_worker_pool.py init" creates "slot-1" and "slot-2", and after an untracked scratch file and deleted generated file are introduced in "slot-1", "manage_worker_pool.py sync --slot 1 --status working" resets "slot-1"
Then "slot-1" and "slot-2" both contain byte-identical copies of "lib/di/injection.config.dart", "packages/core/lib/user.freezed.dart", "packages/core/lib/user.g.dart", and "features/auth/lib/generated/translations.g.dart"
And "<slot-1>/.dart_tool/native_assets.yaml" points to "<slot-1_resolved>/.dart_tool" and "<slot-1>/pubspec.lock" has st_mtime_ns at least 1000000000 ns newer than every tracked "pubspec.yaml" in "slot-1"

Scenario: [DWPC-ST-02] [Tier C - Integration] merge_slot propagates single-slot Dart codegen outputs to main_wt and purges obsolete generated files for Wave N+1
Given an epic worktree "main_wt" with stale "packages/net/lib/api.g.dart" ("// v1") and "packages/net/lib/obsolete.g.dart"
And worker "slot-1" modifies "packages/net/lib/api.dart", deletes "obsolete.g.dart", writes updated gitignored "packages/net/lib/api.g.dart" ("// v2"), commits tracked changes, and merges via "manage_worker_pool.py merge --slot 1"
When "manage_worker_pool.py sync --slot 2 --status working" subsequently prepares "slot-2" for Wave 2
Then "main_wt/packages/net/lib/api.g.dart" and "slot-2/packages/net/lib/api.g.dart" both contain "// v2"
And neither "main_wt/packages/net/lib/obsolete.g.dart" nor "slot-2/packages/net/lib/obsolete.g.dart" exists

Scenario: [DWPC-ST-03] [Tier C - Integration] merge_slot detects 3-way same-package Dart merge collisions, evicts stale package outputs, and runs manifest codegen
Given an epic worktree "main_wt" declaring capabilities.codegen in ".agents/quality/flutter-quality.json" as a script that writes "lib/di/injection.config.dart" combining all tracked "lib/di/*.dart" services
And "slot-1" adds "lib/di/service_a.dart" (merging first as fast-forward into "main_wt" with "service_a" in "injection.config.dart") while parallel "slot-2" branched from the pre-Wave-1 base adds "lib/di/service_b.dart" in the same root Dart package
When "manage_worker_pool.py merge --slot 2" performs a 3-way "--no-ff" merge into "main_wt"
Then "sync_merged_slot_codegen" classifies root package "" as a collided package, evicts the partial "lib/di/injection.config.dart", executes capabilities.codegen in "main_wt", and produces "main_wt/lib/di/injection.config.dart" containing both "service_a" and "service_b"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dwpc_worker_pool_codegen_and_cleanup.py::test_dwpc_hp_04_pool_init_and_sync_seed_gitignored_dart_codegen_and_relink_dart_tool` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dwpc_worker_pool_codegen_and_cleanup.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_plq_worker_pool_polyglot.py tests/test_v142_pool_and_rust_cache.py tests/test_ohk_worktree_and_pool.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py && ruff format --check skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py && mypy skills/dev-implementation/resources/scripts/manage_worker_pool.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dwpc_task_03.xml tests/test_dwpc_worker_pool_codegen_and_cleanup.py` | exit 0; results build/test-results/dwpc_task_03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`manage_worker_pool.py` `L165-L178`, `L902-L905`, `L1749-L1803`, `L2340-L2438`)**:
  - `link_shared_caches(main_wt: Path, slot_wt: Path) -> list[str]` currently materializes `PoolWorkspaceStrategy.materialize_mounts(main_wt, slot_wt)`, runs `_ws.mirror_source_mtimes(main_wt, slot_wt)` when `cow_mounts` is non-empty, and prunes duplicate Rust test binaries for `target` mounts.
  - `cleanup_slots_report` (`L2357-L2366`) currently gates `_ws.restore_ide_title_noise(wt_path)` on whole-tree `status_lines == [" M .vscode/settings.json"]` and returns `{"ok", "removed", "preserved_dirty", "preserved_unmerged", "ghosts_removed"}`.
- **New contract**:
  - In `link_shared_caches(main_wt, slot_wt)`:
    - Before calling `PoolWorkspaceStrategy.materialize_mounts(main_wt, slot_wt)`, record `preexisting_dart_tools = {(f"{pkg}/.dart_tool" if pkg else ".dart_tool") for pkg in _ws._dart_package_dirs(main_wt) if (slot_wt / (f"{pkg}/.dart_tool" if pkg else ".dart_tool")).exists()}` so only mounts freshly copied/cloned during this call are relinked.
    - For every `rel` in `cow_mounts`: keep `prune_duplicate_rust_test_binaries` for `target`, and when `(rel == ".dart_tool" or rel.endswith("/.dart_tool")) and rel not in preexisting_dart_tools`, call `_ws.relink_dart_tool_paths(slot_wt / rel, main_wt, slot_wt)`.
    - When `os.environ.get("D3NEXUS_MTIME_MIRROR") != "0"`: call `_ws.mirror_source_mtimes(main_wt, slot_wt)` if `cow_mounts` is non-empty, and always call `_ws.normalize_dart_pub_mtimes(slot_wt)` when `(slot_wt / "pubspec.yaml").is_file()`.
    - When `os.environ.get("D3NEXUS_CODEGEN_SEED") != "0"`: call `_ws.seed_codegen_outputs(main_wt, slot_wt, replace_existing=True)` so stale or deleted gitignored generated files surviving `git clean -fd` are purged and replaced with `main_wt`'s current generated outputs.
  - In `init_slots` (`L902`): call `_ws.ensure_worktree_hub_bridges(repo_root)` alongside `_ws.ensure_worktrees_spotlight_noindex(repo_root / ".worktrees")`.
  - In `merge_slot` (`L1750-L1780`):
    - Record `pre_merge_head = _ws._git_stdout(main_wt, "rev-parse", "HEAD")` and `merge_base_sha = _ws._git_stdout(main_wt, "merge-base", "HEAD", slot_branch)` before `git merge`.
    - After `git merge` succeeds, resolve `post_merge_head = _ws._git_stdout(main_wt, "rev-parse", "HEAD")` and `slot_path = get_slot_path(repo_root, epic_dir, slot)`; if `pre_merge_head` and `post_merge_head` and `slot_path.is_dir()`, invoke `sync_res = _ws.sync_merged_slot_codegen(slot_path, main_wt, pre_merge_head=pre_merge_head, merge_base_sha=merge_base_sha, post_merge_head=post_merge_head)`. When `sync_res.codegen_ran and sync_res.codegen_rc != 0`, print `f"CODEGEN_MERGE_SYNC={sync_res.status}:{sync_res.codegen_rc}"` to `sys.stderr` and append `f" [codegen_rc={sync_res.codegen_rc}]"` to the heartbeat `last_event` recorded for the merge.
  - In `cleanup_slots_report` (`L2357-L2437`):
    - Whenever `dirty and not unmerged and status_ok and wt_path is not None`: call `_ws.restore_ide_title_noise(wt_path)` first, and if it returns `True`, re-run `git status --porcelain` in `wt_path` to recompute `status_lines` and `dirty`.
    - Under `with _pool_state_lock(repo_root):` (`L2412-L2420`, after `sweep_ghost_worktrees`), call `reaped_dd = _ws.reap_orphaned_xcode_derived_data(repo_root, dry_run=False)` and include `"derived_data_removed": [entry.name for entry in reaped_dd if entry.removed]` in the returned report dict (preserving all 5 existing report keys).

## Definition of Done

- [x] `manage_worker_pool.py` wires `.dart_tool` relinking, `+1s` pub mtimes, and `seed_codegen_outputs` in `link_shared_caches`, hub bridges in `init_slots`, `sync_merged_slot_codegen` in `merge_slot`, and path-scoped title restore + `DerivedData` reaping in `cleanup_slots_report` (V2, V5) — verified: 9/9 passed (V2, V5)
- [x] All 3 assigned scenarios (`DWPC-HP-04`, `DWPC-ST-02`, `DWPC-ST-03`) pass in `tests/test_dwpc_worker_pool_codegen_and_cleanup.py` with JUnit XML written to `build/test-results/dwpc_task_03.xml` (V2, V5) — verified: 9/9 passed, JUnit XML written to `build/test-results/dwpc_task_03.xml`
- [x] Existing `test_manage_worker_pool.py` and polyglot pool regression suites pass without regressions (V3) — verified: 29/29 passed (V3)
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all `Allowed files` with exit 0 (V4) — verified: exit 0 across 2 files (V4)

## Dependencies & Blockers

- Blocked by [Task 01](task_01_dart_storage_relink_mtime_and_warm_base.md) (Wave 2 parallel with Task 02).

## References & Rollback

- Reference HLD: [dart_worktree_pool_codegen_and_deriveddata_hardening.md](../../epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md)
- Rollback: Revert changes to `skills/dev-implementation/resources/scripts/manage_worker_pool.py` and delete `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`.

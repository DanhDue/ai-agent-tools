# BDD Scenarios: Dart Worktree Pool Codegen, Cache Relinking, IDE Clean-Tree Guard, and Xcode DerivedData GC Hardening

- **Epic**: `dart_worktree_pool_codegen_and_deriveddata_hardening`
- **Prefix**: `DWPC`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition and Multi-Wave Lifecycle Scenarios (ST)](#3-state-transition-and-multi-wave-lifecycle-scenarios-st)
- [4. Architecture, Concurrency, and Isolation Scenarios (AR)](#4-architecture-concurrency-and-isolation-scenarios-ar)
- [5. Fault Resilience and Safety Floor Scenarios (FR)](#5-fault-resilience-and-safety-floor-scenarios-fr)

---

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [DWPC-HP-01] [Tier C - Integration] Dart bootstrap-seed relinks .dart_tool paths, scrubs flutter_build, mirrors mtimes, and stamps +1s pub timestamps
Given a primary Dart repository on branch "develop" with matching "pubspec.lock", ".dart_tool/package_config.json", ".dart_tool/native_assets.yaml" referencing "<repo_root>/.dart_tool/lib/libsqlite3.dylib", ".dart_tool/hooks_runner/sqlite3/hook.json" referencing "file://<repo_root>/.dart_tool/lib/libsqlite3.dylib", and a 2-file ".dart_tool/flutter_build/dead_hash/app.dill" directory
And a linked epic worktree ".worktrees/epic_alpha" whose tracked "pubspec.yaml" and "packages/core/pubspec.yaml" have checkout mtimes newer than "<repo_root>/pubspec.lock"
When "_worktree_storage.py bootstrap-seed --repo-root <repo_root> --worktree <repo_root>/.worktrees/epic_alpha" executes with "D3NEXUS_WARM_BASE=0"
Then the command exits with code 0 and stdout contains "MTIME_MIRROR_STATUS=mirrored" and "DART_TOOL_SEEDED=1"
And "<worktree>/.dart_tool/flutter_build" does not exist while "<repo_root>/.dart_tool/flutter_build/dead_hash/app.dill" remains intact
And "<worktree>/.dart_tool/native_assets.yaml" and "<worktree>/.dart_tool/hooks_runner/sqlite3/hook.json" contain "<worktree_resolved>/.dart_tool/lib/libsqlite3.dylib" and zero occurrences of "<repo_root>/.dart_tool"
And both "<worktree>/pubspec.lock" and "<worktree>/.dart_tool/package_config.json" have st_mtime_ns greater than or equal to max(st_mtime_ns("pubspec.yaml"), st_mtime_ns("packages/core/pubspec.yaml")) + 1000000000

Scenario: [DWPC-HP-02] [Tier C - Integration] Polyglot maybe_trigger_warm_base spawns detached warm-base for lagging Dart and Rust stacks and scrubs stale root .track.dill artifacts
Given a polyglot repository on branch "develop" containing both "Cargo.toml" and "pubspec.yaml" plus ".agents/quality/flutter-quality.json" declaring capabilities.codegen as ["./scripts/genCodegen.sh"]
And root "build/old1.cache.dill.track.dill", "build/test_cache/build/active.cache.dill.track.dill", and two hash directories under ".dart_tool/flutter_build/" ("older_hash" and "newest_hash") exist
When "maybe_trigger_warm_base" runs with a lagging ".dart_tool/.d3nexus-codegen-warm.json" and fresh "target/.d3nexus-warm.json"
Then "maybe_trigger_warm_base" returns "spawned" and invokes the spawn callback strictly once with "--stack" "dart" and "--branch" "develop"
And when "warm_base(repo_root, stack='dart')" completes with exit code 0, "build/old1.cache.dill.track.dill" and ".dart_tool/flutter_build/older_hash" are deleted while "build/test_cache/build/active.cache.dill.track.dill", ".dart_tool/flutter_build/newest_hash", and ".dart_tool/.d3nexus-codegen-warm.json" matching HEAD SHA are preserved

Scenario: [DWPC-HP-03] [Tier C - Integration] bootstrap_worktree.sh skips redundant pub bootstrap on seeded .dart_tool, creates .worktrees/<hub> bridge symlink, and exits with clean git status
Given a satellite Flutter repository at "<workspace>/nexus" with a git-tracked top-level symlink "shared-contracts -> ../D3Nexus/shared-contracts/nexus" where "<workspace>/D3Nexus/shared-contracts/nexus/api_contract.md" exists on disk
And "<workspace>/nexus" has a git-tracked ".vscode/settings.json", a valid "secureFiles/" directory, a warm ".dart_tool/package_config.json", and no existing ".worktrees/D3Nexus" bridge symlink
When "bootstrap_worktree.sh <workspace>/nexus/.worktrees/epic_dart" runs with a spy "fvm" binary on PATH that fails with exit 99 if "pub get" or "melos bootstrap" is invoked
Then "bootstrap_worktree.sh" exits with code 0 without invoking "fvm flutter pub get" or "fvm dart run melos bootstrap"
And "<workspace>/nexus/.worktrees/D3Nexus" is created as a relative symlink targeting "../../D3Nexus" so "<workspace>/nexus/.worktrees/epic_dart/shared-contracts/api_contract.md" resolves as a readable file
And "git -C <workspace>/nexus/.worktrees/epic_dart status --porcelain" outputs an empty string

Scenario: [DWPC-HP-04] [Tier C - Integration] Worker pool init_slots and sync_slot seed gitignored Dart generated files after git clean -fd
Given an epic worktree ".worktrees/epic_pool" for a Dart workspace with gitignored generated outputs "lib/di/injection.config.dart", "packages/core/lib/user.freezed.dart", "packages/core/lib/user.g.dart", and "features/auth/lib/generated/translations.g.dart"
When "manage_worker_pool.py init" creates "slot-1" and "slot-2", and after an untracked scratch file and deleted generated file are introduced in "slot-1", "manage_worker_pool.py sync --slot 1 --status working" resets "slot-1"
Then "slot-1" and "slot-2" both contain byte-identical copies of "lib/di/injection.config.dart", "packages/core/lib/user.freezed.dart", "packages/core/lib/user.g.dart", and "features/auth/lib/generated/translations.g.dart"
And "<slot-1>/.dart_tool/native_assets.yaml" points to "<slot-1_resolved>/.dart_tool" and "<slot-1>/pubspec.lock" has st_mtime_ns at least 1000000000 ns newer than every tracked "pubspec.yaml" in "slot-1"
```

---

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [DWPC-EC-01] [Tier A - Unit] relink_dart_tool_paths skips binary .dill/.dylib files, preserves source inodes under hardlink fallback, and is idempotent when dst_root is nested under src_root
Given a source ".dart_tool" directory at "<src_root>/.dart_tool" containing a binary kernel ".dart_tool/build/entrypoint/build.dart.dill" with embedded NUL bytes and parent path bytes, a shared library ".dart_tool/lib/libsqlite3.dylib", and a hardlinked text file ".dart_tool/native_assets.yaml" referencing "<src_root>/.dart_tool/lib/libsqlite3.dylib"
When "relink_dart_tool_paths(dst_dart_tool, src_root, dst_root)" executes twice consecutively on a hardlinked destination tree nested at "<src_root>/.worktrees/epic-slot-1/.dart_tool"
Then "dst_dart_tool/native_assets.yaml" has a distinct inode from "src_dart_tool/native_assets.yaml" and rewrites the path to "<dst_root_resolved>/.dart_tool/lib/libsqlite3.dylib" without doubling ".worktrees/epic-slot-1", while "src_dart_tool/native_assets.yaml" retains "<src_root>/.dart_tool/lib/libsqlite3.dylib"
And "dst_dart_tool/build/entrypoint/build.dart.dill" and "dst_dart_tool/lib/libsqlite3.dylib" remain byte-for-byte identical to their source files

Scenario: [DWPC-EC-02] [Tier A - Unit] Path-scoped restore_ide_title_noise restores managed title and 8 bar colors despite untracked files while rejecting substantive or staged .vscode edits
Given a git worktree with tracked ".vscode/settings.json" containing '{"editor.tabSize": 2, "workbench.colorCustomizations": {"editor.background": "#000000"}}'
And an untracked file "scratch_debug.log" plus a modified tracked file "README.md" exist in the same worktree
When ".vscode/settings.json" has unstaged modifications adding only "window.title" and all 8 managed titleBar/statusBar keys ("titleBar.activeBackground", "titleBar.inactiveBackground", "titleBar.activeForeground", "titleBar.inactiveForeground", "statusBar.background", "statusBar.inactiveBackground", "statusBar.foreground", "statusBar.inactiveForeground") under "workbench.colorCustomizations"
Then "restore_ide_title_noise(worktree)" returns True, restores ".vscode/settings.json" to HEAD, and leaves "scratch_debug.log" and "README.md" untouched
And when ".vscode/settings.json" instead modifies "editor.tabSize" to 4, adds a custom "terminal.background" color key, or is staged in the git index ("M  .vscode/settings.json"), "restore_ide_title_noise(worktree)" returns False and leaves ".vscode/settings.json" unmodified

Scenario: [DWPC-EC-03] [Tier C - Integration] Headless dispatch and toolchain environments pin non-interactive pagers and FLUTTER_SUPPRESS_ANALYTICS while honoring caller overrides
Given a clean base environment without "PAGER", "GIT_PAGER", "NEXTEST_PAGER", "MANPAGER", "SYSTEMD_PAGER", or "FLUTTER_SUPPRESS_ANALYTICS"
When "build_flutter_cache_env", "build_toolchain_env", and "agy_dispatch._isolate_launch_env" build child environments, and a second call supplies explicit 'PAGER="less -R"' and 'FLUTTER_SUPPRESS_ANALYTICS="false"'
Then the default child environments set "PAGER=cat", "GIT_PAGER=cat", "NEXTEST_PAGER=cat", "MANPAGER=cat", "SYSTEMD_PAGER=cat", and "FLUTTER_SUPPRESS_ANALYTICS=true"
And the second call preserves 'PAGER="less -R"' and 'FLUTTER_SUPPRESS_ANALYTICS="false"' without overwriting explicit caller values
And "skills/dev-implementation/references/worker-execution-rules.md" documents "--no-pager" / "PAGER=cat" for headless "cargo nextest list" and "show-config" commands

Scenario: [DWPC-EC-04] [Tier C - Integration] worktree-gc --prune-cache-dir rejects non-regenerable or traversal paths and preserves active working/review slots
Given a repository with primary checkout caches "target/" and "secureFiles/", an idle slot worktree ".worktrees/epic_b-slot-1" (whose "epic_b" heartbeat updated_at is older than LIVE_HEARTBEAT_WINDOW_SEC and slot status is "idle") with "target/", an inactive unmerged worktree ".worktrees/epic_old" with "target/", and a live "working" slot ".worktrees/epic_a-slot-2" (active "epic_a" heartbeat) with "target/"
When "worktree_gc.main(['--repo-root', <repo>, '--prune-caches', '--prune-cache-dir', 'secureFiles'])" or "'--prune-cache-dir', '../outside'" runs
Then the CLI exits with code 2 without deleting "secureFiles/" or any directory
And when "worktree_gc.main(['--repo-root', <repo>, '--prune-caches', '--prune-cache-dir', 'target', '--json'])" executes
Then "<repo>/target", ".worktrees/epic_b-slot-1/target", and ".worktrees/epic_old/target" are removed, ".worktrees/epic_a-slot-2/target" and "<repo>/secureFiles" remain intact, and the JSON output reports "reclaimed_bytes" >= 0 and "named_cache_actions" for each pruned checkout
```

---

## 3. State Transition and Multi-Wave Lifecycle Scenarios (ST)

```gherkin
Scenario: [DWPC-ST-01] [Tier C - Integration] verify_polyglot_registry restores IDE title noise before provider capabilities and Gate 4 receipt certification
Given a repository with a passing quality provider whose capability script fails with exit 2 if "git status --porcelain -- .vscode/settings.json" is non-empty (simulating "contract_diff")
And ".vscode/settings.json" in the repository has an unstaged "window.title" modification alongside an untracked "build/logs/run.log" file
When "verify_providers" executes for profile "epic", followed by "mark_gate4_complete_on_receipt" and "rebind_gate4_receipt_if_code_unchanged" after a metadata-only commit and second "window.title" mutation
Then "verify_providers" restores ".vscode/settings.json" before running the provider capability and returns aggregated status "PASS"
And "mark_gate4_complete_on_receipt" restores ".vscode/settings.json" and returns status "PASS" with "gate4_complete" equal to True, and "rebind_gate4_receipt_if_code_unchanged" restores ".vscode/settings.json" and returns status "PASS" with "rebound" equal to True and "gate4_complete" equal to True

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

---

## 4. Architecture, Concurrency, and Isolation Scenarios (AR)

```gherkin
Scenario: [DWPC-AR-01] [Tier A - Unit] ensure_worktree_hub_bridges is idempotent, ignores in-repo symlinks, and never clobbers existing directories or files
Given a repository "<ws>/sat_repo" with tracked symlinks "shared-contracts -> ../HubRepo/shared-contracts/sat", "internal-link -> docs/readme.md", and "missing-hub -> ../GhostHub/contracts" where "<ws>/HubRepo" exists on disk and "<ws>/GhostHub" does not
And "<ws>/sat_repo/.worktrees/existing_dir" already exists as a real directory
When "ensure_worktree_hub_bridges(<ws>/sat_repo)" runs twice consecutively
Then "<ws>/sat_repo/.worktrees/HubRepo" is a relative symlink pointing to "../../HubRepo"
And neither ".worktrees/GhostHub" nor ".worktrees/docs" is created, and ".worktrees/existing_dir" remains an untouched directory

Scenario: [DWPC-AR-02] [Tier C - Integration] agy_dispatch headless launch environment passes non-interactive pager vars through subprocess execution
Given a mock headless agent executable invoked via "agy_dispatch" single-attempt dispatch in a temporary git worktree
When the dispatched executable dumps its live process environment variables to an output artifact
Then the captured environment contains "D3NEXUS_HEADLESS=1", "PAGER=cat", "GIT_PAGER=cat", "NEXTEST_PAGER=cat", "MANPAGER=cat", "SYSTEMD_PAGER=cat", and "FLUTTER_SUPPRESS_ANALYTICS=true"

Scenario: [DWPC-AR-03] [Tier C - Integration] Darwin Xcode DerivedData reaper removes only orphaned .worktrees/* entries for the target repo while preserving active checkouts, sibling repos, and ModuleCache
Given a synthetic Darwin "DerivedData" directory containing:
  1. "Runner-root" with binary info.plist WorkspacePath "<repo_a>/ios/Runner.xcworkspace" (active root checkout)
  2. "Runner-livewt" with XML info.plist WorkspacePath "<repo_a>/.worktrees/live_epic/ios/Runner.xcworkspace" (existing directory)
  3. "Runner-bridge" with binary info.plist WorkspacePath "<repo_a>/.worktrees/D3Nexus/ios/Runner.xcworkspace" (existing bridge symlink)
  4. "Runner-deadslot" with binary info.plist WorkspacePath "<repo_a>/.worktrees/old_epic-slot-1/ios/Runner.xcworkspace" (deleted worktree)
  5. "Runner-otherrepo" with binary info.plist WorkspacePath "<repo_b>/.worktrees/deleted_other/ios/Runner.xcworkspace" (sibling repository)
  6. "ModuleCache.noindex" without info.plist and "SymlinkedRunner" as a symlink
When "worktree_gc.main(['--repo-root', <repo_a>, '--dry-run', '--json'])" runs, followed by "worktree_gc.main(['--repo-root', <repo_a>, '--apply', '--prune-caches', '--json'])" (with platform="darwin" and derived_data_root=<dd_dir>)
Then the dry-run JSON lists solely "Runner-deadslot" under "orphaned_derived_data" with action "would_remove" and leaves "Runner-deadslot" on disk
And the "--apply --prune-caches" run deletes "Runner-deadslot" while preserving "Runner-root", "Runner-livewt", "Runner-bridge", "Runner-otherrepo", "ModuleCache.noindex", and "SymlinkedRunner"
```

---

## 5. Fault Resilience and Safety Floor Scenarios (FR)

```gherkin
Scenario: [DWPC-FR-01] [Tier A - Unit] Corrupt info.plist files, non-Darwin platforms, and dirty pubspec.lock files degrade safely without data loss
Given a "DerivedData" directory containing a corrupt non-plist "Runner-corrupt/info.plist" and an orphaned "Runner-dead/info.plist"
And a Dart worktree whose "pubspec.lock" has uncommitted local edits relative to HEAD
When "reap_orphaned_xcode_derived_data" runs with platform="linux" (and default derived_data_root=None), then with platform="darwin" and derived_data_root=<dd_dir>
And "normalize_dart_pub_mtimes" runs on the dirty-"pubspec.lock" worktree
Then the Linux call returns an empty list, the Darwin call skips "Runner-corrupt" without raising an exception while reaping "Runner-dead", and "normalize_dart_pub_mtimes" leaves the modified "pubspec.lock" mtime unchanged while still normalizing ".dart_tool/package_config.json"

Scenario: [DWPC-FR-02] [Tier C - Integration] worktree-gc --apply --prune-caches reaps DerivedData of MERGED_CLEAN worktrees removed in the same GC transaction and honors active writer locks
Given a repository with a registered "MERGED_CLEAN" worktree ".worktrees/merged_epic" whose iOS build created "DerivedData/Runner-merged" pointing to "<repo>/.worktrees/merged_epic/ios/Runner.xcworkspace"
And an "INACTIVE_UNMERGED" worktree ".worktrees/paused_epic" containing "target/debug/.cargo-lock" held by an active writer lock
When "worktree_gc.main(['--repo-root', <repo>, '--apply', '--prune-caches', '--prune-cache-dir', 'target', '--json'])" executes (with platform="darwin" and derived_data_root=<dd_dir>)
Then ".worktrees/merged_epic" is removed first by "apply_removals" and "DerivedData/Runner-merged" is reaped in the same invocation
And ".worktrees/paused_epic/target" is skipped due to the active writer lock without raising an unhandled error
```

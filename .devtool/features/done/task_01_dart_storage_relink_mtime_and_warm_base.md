---
id: "task_01_dart_storage_relink_mtime_and_warm_base"
status: "done"
priority: "high"
assignee: null
epic: "dart_worktree_pool_codegen_and_deriveddata_hardening"
dueDate: null
created: "2026-12-08T19:15:00+07:00"
modified: "2026-12-08T13:14:24Z"
completedAt: "2026-12-08T13:14:24Z"
labels: ["architecture", "storage", "flutter", "worktree"]
order: "a01"
review_tier: "full"
---

# Task 01: Implement Dart .dart_tool Relinking, Pub Mtime Parity, Polyglot Warm-Base, Codegen Merge Sync, Path-Scoped IDE Restore, and DerivedData Reaper Engine

Epic: [dart_worktree_pool_codegen_and_deriveddata_hardening](../../epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md)

## Requirement Analysis

Implement the core worktree storage, Dart cache hygiene, clean-tree IDE restoration, non-interactive pager environment defaults, and Darwin Xcode `DerivedData` reaper primitives in `scripts/_worktree_storage.py` and `scripts/_bookkeeping_paths.py` so epic worktrees, 2-slot worker pools, headless toolchains, and garbage-collection commands share one atomic, stdlib-only engine resolving observations `#2109`, `#2220`, `#2229`, `#2230`, `#2333`, and `#2334`.

## Files

Allowed files:
- `scripts/_worktree_storage.py`
- `scripts/_bookkeeping_paths.py`
- `tests/test_dwpc_dart_storage_and_bootstrap.py` (new)

Read-only context:
- `.devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md`
- `.devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/bdd_scenarios.md`
- `tests/test_rwc_dart_warm.py`
- `tests/test_rwc_codegen_seed.py`
- `tests/test_rwc_rust_warm_cache.py`
- `tests/test_rwc_flutter_cache_env.py`
- `tests/test_bookkeeping_paths.py`
- `tests/test_awso_storage_engine.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check` (Python 3.9+ stdlib only, zero external dependencies, strict `ruff` and `mypy` compliance).
- Writing relinked `.dart_tool` metadata exclusively through same-directory temporary files + `os.replace` prevents mutating shared inodes on filesystems where cache cloning falls back to hardlinks, while skipping binary suffixes and NUL-containing files prevents `.dill` / `.dylib` corruption.
- Satisfying `flutter_tools` `pub.dart:332` requires `mtime(pubspec.yaml) < mtime(pubspec.lock)` and `< mtime(.dart_tool/package_config.json)`; stamping `+1s` (`1_000_000_000` ns) onto clean `pubspec.lock` and `package_config.json` files eliminates implicit `flutter pub get` stalls across fresh worktrees and worker slots.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/_worktree_storage.py` (`L74-L196`, `L806-L865`, `L1155-L1374`, `L1454-L1493`, `L1701-L1838`, `L1844-L1986`, `L2085-L2240`, `L3050-L3283`): add `MANAGED_VSCODE_COLOR_KEYS` (8 keys), `relink_dart_tool_paths`, `scrub_stale_dart_build_artifacts`, `normalize_dart_pub_mtimes`, `seed_codegen_outputs(..., *, replace_existing: bool = False)`, `CodegenMergeSyncResult` & `sync_merged_slot_codegen`, `ensure_worktree_hub_bridges`, `NON_INTERACTIVE_PAGER_DEFAULTS` & `apply_non_interactive_cli_defaults`, `_tree_size_no_follow`, `DerivedDataReclaimEntry` & `reap_orphaned_xcode_derived_data`, path-scoped `restore_ide_title_noise` + `restore-ide-title` CLI subcommand, `_cmd_bootstrap_seed` `.dart_tool` mtime mirroring & all-package `DART_TOOL_SEEDED` output, polyglot `maybe_trigger_warm_base` (`[SE-01]`), and `check_disk_budget` CoW multi-clone note (`[SE-02]`).
  - `scripts/_bookkeeping_paths.py` (`L38-L63`): align `_json_without_title` / `is_title_only_settings_change` with the 8 managed `workbench.colorCustomizations` bar-color keys so `restore_ide_title_noise`, `_bookkeeping_paths`, and `verify_polyglot_registry.py` share identical JSON equivalence semantics.
  - `tests/test_dwpc_dart_storage_and_bootstrap.py` (new): parametrized unit and Tier C1 subcutaneous git-worktree integration tests covering `DWPC-HP-01`, `DWPC-HP-02`, `DWPC-EC-01`, `DWPC-EC-02`, `DWPC-AR-01`, and `DWPC-FR-01`.
- **Downstream Callers**: `tests/test_rwc_dart_warm.py`, `tests/test_rwc_codegen_seed.py`, `tests/test_rwc_rust_warm_cache.py`, `tests/test_rwc_flutter_cache_env.py`, `tests/test_bookkeeping_paths.py`, `tests/test_awso_storage_engine.py`.
- **Cross-Platform Bridges**: None (stdlib `plistlib`, `os.utime`, `fcntl`, `subprocess`).
- **Target Coverage Threshold**: >= 90% line/branch coverage across all added `_worktree_storage.py` and `_bookkeeping_paths.py` functions; 100% on `DerivedData` safety guards and `.vscode/settings.json` fail-closed paths.

### BDD SCENARIOS

Covers: DWPC-HP-01, DWPC-HP-02, DWPC-EC-01, DWPC-EC-02, DWPC-AR-01, DWPC-FR-01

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

Scenario: [DWPC-AR-01] [Tier A - Unit] ensure_worktree_hub_bridges is idempotent, ignores in-repo symlinks, and never clobbers existing directories or files
Given a repository "<ws>/sat_repo" with tracked symlinks "shared-contracts -> ../HubRepo/shared-contracts/sat", "internal-link -> docs/readme.md", and "missing-hub -> ../GhostHub/contracts" where "<ws>/HubRepo" exists on disk and "<ws>/GhostHub" does not
And "<ws>/sat_repo/.worktrees/existing_dir" already exists as a real directory
When "ensure_worktree_hub_bridges(<ws>/sat_repo)" runs twice consecutively
Then "<ws>/sat_repo/.worktrees/HubRepo" is a relative symlink pointing to "../../HubRepo"
And neither ".worktrees/GhostHub" nor ".worktrees/docs" is created, and ".worktrees/existing_dir" remains an untouched directory

Scenario: [DWPC-FR-01] [Tier A - Unit] Corrupt info.plist files, non-Darwin platforms, and dirty pubspec.lock files degrade safely without data loss
Given a "DerivedData" directory containing a corrupt non-plist "Runner-corrupt/info.plist" and an orphaned "Runner-dead/info.plist"
And a Dart worktree whose "pubspec.lock" has uncommitted local edits relative to HEAD
When "reap_orphaned_xcode_derived_data" runs with platform="linux" (and default derived_data_root=None), then with platform="darwin" and derived_data_root=<dd_dir>
And "normalize_dart_pub_mtimes" runs on the dirty-"pubspec.lock" worktree
Then the Linux call returns an empty list, the Darwin call skips "Runner-corrupt" without raising an exception while reaping "Runner-dead", and "normalize_dart_pub_mtimes" leaves the modified "pubspec.lock" mtime unchanged while still normalizing ".dart_tool/package_config.json"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dwpc_dart_storage_and_bootstrap.py::test_dwpc_hp_01_dart_bootstrap_seed_relinks_scrubs_and_normalizes_pub_mtimes` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dwpc_dart_storage_and_bootstrap.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rwc_dart_warm.py tests/test_rwc_codegen_seed.py tests/test_rwc_rust_warm_cache.py tests/test_rwc_flutter_cache_env.py tests/test_bookkeeping_paths.py tests/test_awso_storage_engine.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/_worktree_storage.py scripts/_bookkeeping_paths.py tests/test_dwpc_dart_storage_and_bootstrap.py && ruff format --check scripts/_worktree_storage.py scripts/_bookkeeping_paths.py tests/test_dwpc_dart_storage_and_bootstrap.py && mypy scripts/_worktree_storage.py scripts/_bookkeeping_paths.py tests/test_dwpc_dart_storage_and_bootstrap.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dwpc_task_01.xml tests/test_dwpc_dart_storage_and_bootstrap.py` | exit 0; results build/test-results/dwpc_task_01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/_worktree_storage.py` `L188-L192`, `L806-L865`, `L1155-L1374`, `L1454-L1493`, `L1701-L1838`, `L1844-L1986`, `L2085-L2240`, `L3050-L3283`; `scripts/_bookkeeping_paths.py` `L38-L63`)**:
  - `_atomic_replace_venv_file(target: Path, content: bytes) -> bool` (`_worktree_storage.py:1155-L1173`) already performs atomic same-directory temp-file write + mode preservation + `os.replace`; reuse or generalize this helper for `relink_dart_tool_paths` (checking `_parent_inside_venv(target, dart_tool_resolved)` containment).
  - `tests/test_rwc_codegen_seed.py:188` asserts `seed_codegen_outputs(repo_root, worktree)` does not overwrite pre-existing files by default (`replace_existing: bool = False` default must be preserved).
  - `tests/test_rwc_rust_warm_cache.py:257-265` asserts `maybe_trigger_warm_base(repo) == "not_rust"` when neither `Cargo.toml` nor a Dart codegen manifest exists, and `L300` asserts `status == "spawned"` (`[SE-01]`).
  - `tests/test_awso_storage_engine.py:676-684` asserts exact substrings `"d3nexus worktree-gc --all-repos --prune-caches"`, `"reclaimable caches:"`, `"d3nexus worktree-gc --all-repos --apply --prune-caches"`, and `"d3nexus clean-cache"` in `check_disk_budget` messages (`[SE-02]`).
- **New contract**:
  - `MANAGED_VSCODE_COLOR_KEYS: frozenset[str] = frozenset({"titleBar.activeBackground", "titleBar.inactiveBackground", "statusBar.background", "statusBar.inactiveBackground", "titleBar.activeForeground", "titleBar.inactiveForeground", "statusBar.foreground", "statusBar.inactiveForeground"})` (matching the 8 keys in `verify_polyglot_registry._IDE_TITLE_COLOR_KEYS`). In both `_worktree_storage.py` (`restore_ide_title_noise`) and `_bookkeeping_paths.py` (`_json_without_title`), strip `"window.title"` and remove only `MANAGED_VSCODE_COLOR_KEYS` from `"workbench.colorCustomizations"` (popping `"workbench.colorCustomizations"` iff empty; if `"workbench.colorCustomizations"` is not a `dict`, keep it as-is so non-dict drift is caught).
  - `restore_ide_title_noise(worktree: Path) -> bool`: run `_run_git(worktree, "status", "--porcelain", "--", ".vscode/settings.json")` and require `lines == [" M .vscode/settings.json"]` before comparing stripped `HEAD:.vscode/settings.json` vs working-tree bytes. Add CLI subcommand `restore-ide-title --worktree <path>` in `_build_parser()` exiting `0` (printing `RESTORED=1` when restored or `RESTORED=0` when untouched/no-op).
  - `relink_dart_tool_paths(dst_dart_tool: Path, src_root: Path, dst_root: Path) -> list[str]`:
    - If `not dst_dart_tool.is_dir()` or `dst_dart_tool.is_symlink()`, return `[]`.
    - Remove `dst_dart_tool / "flutter_build"` (`shutil.rmtree` if dir, `unlink` if file/symlink) and record `"flutter_build"` in modified list.
    - Build boundary regex matching `file://<old>` and `<old>` forms (`old_forms = sorted({str(src_root).rstrip("/"), str(src_root.resolve()).rstrip("/")}, key=len, reverse=True)` and `dst_forms = sorted({str(dst_root).rstrip("/"), str(dst_root.resolve()).rstrip("/")}, key=len, reverse=True)`); when `old in dst_forms` skip rewriting, and for every `df in dst_forms` where `df.startswith(old + "/")` attach a negative lookahead `(?!{re.escape(df[len(old):])}(?=/|$|[\"\'\s:;,)\]]))` to that `<old>` branch so re-running `relink_dart_tool_paths` on nested worktrees (`<src_root>/.worktrees/<slot>`, including symlinked `src_root` paths such as `/tmp/...` -> `/private/tmp/...`, tested in `DWPC-EC-01`) is strictly idempotent and never doubles `.worktrees/<slot>`. Rewrite matches to `file://<dst_resolved>` / `<dst_resolved>` across `dst_dart_tool / "native_assets.yaml"` and regular non-symlink files `< 2 * 1024 * 1024` bytes under `dst_dart_tool / "hooks_runner"` whose suffix is not in `{".dill", ".dylib", ".so", ".a", ".o", ".dll", ".exe", ".jar", ".zip", ".png", ".otf", ".ttf"}` and whose raw bytes contain no `b"\x00"` and decode strictly as UTF-8.
    - Invoke `relink_dart_tool_paths(worktree / rel, repo_root, worktree)` in `seed_build_caches` whenever a `.dart_tool` candidate is cloned/copied (`res.status in ("cloned", "copied_fallback")`). Also discover and seed subpackage `<pkg>/.dart_tool` directories in `seed_build_caches` when root `pubspec.lock` matches and `<repo_root>/<pkg>/.dart_tool` is untracked and gitignored.
  - `seed_codegen_outputs(repo_root: Path, worktree: Path, *, replace_existing: bool = False) -> CodegenSeedResult`: keep `replace_existing=False` as default; when `replace_existing=True`, delete pre-existing gitignored codegen outputs in `worktree` for every non-stale package before copying fresh outputs from `repo_root` so stale or deleted generated files never persist across `sync_slot` resets.
  - `scrub_stale_dart_build_artifacts(checkout_root: Path, *, keep_newest_flutter_build: bool = False) -> list[str]`: delete `checkout_root / "build" / "*.cache.dill.track.dill"` regular files (leaving `build/test_cache/` untouched) and prune subdirectories of `checkout_root / ".dart_tool" / "flutter_build"` (retaining only the single directory with maximum `st_mtime_ns` when `keep_newest_flutter_build=True`, else `0`). Call `scrub_stale_dart_build_artifacts(repo_root, keep_newest_flutter_build=True)` inside `_warm_locked` when `stack == "dart"` before writing the warm stamp.
  - `normalize_dart_pub_mtimes(worktree: Path) -> int`: when `(worktree / "pubspec.yaml").is_file()`, compute `max_yaml_ns` across existing non-symlink `<pkg>/pubspec.yaml` files (`_dart_package_dirs(worktree)`); set `target_ns = max_yaml_ns + 1_000_000_000`. Stamp `worktree / "pubspec.lock"` iff it exists, is not a symlink, is not in `(_git_dirty_paths(worktree) or set())`, and its `st_mtime_ns < target_ns`; stamp every existing non-symlink `<pkg>/.dart_tool/package_config.json` whose `st_mtime_ns < target_ns`. Return count of restamped files.
  - In `_cmd_bootstrap_seed`: trigger `mirror_source_mtimes` when `any(p == "target" or p.endswith("/target") or p == ".dart_tool" or p.endswith("/.dart_tool") for p in seeded_paths)` and `D3NEXUS_MTIME_MIRROR != "0"`; call `ensure_worktree_hub_bridges(repo_root)` when `worktree.parent == (repo_root / ".worktrees").resolve()`; call `normalize_dart_pub_mtimes(worktree)`; and print `DART_TOOL_SEEDED=1` iff `".dart_tool" in seeded_paths`, `(worktree / ".dart_tool" / "package_config.json").is_file()`, and every `pkg` in `_dart_package_dirs(repo_root)` that has `(repo_root / pkg / ".dart_tool" / "package_config.json").is_file()` also had `(f"{pkg}/.dart_tool" if pkg else ".dart_tool") in seeded_paths` and `(worktree / pkg / ".dart_tool" / "package_config.json").is_file()`, else print `DART_TOOL_SEEDED=0` when `(worktree / "pubspec.yaml").is_file()`.
  - `maybe_trigger_warm_base`: collect `eligible: list[str] = []` (`"rust"` if `(repo_root / "Cargo.toml").is_file()`; `"dart"` if `(repo_root / "pubspec.yaml").is_file()` and `_manifest_codegen_steps(repo_root) is not None`). Return `"not_rust"` if `not eligible`; check `HEAD` branch == `branch` (`"skipped_branch"` otherwise); spawn detached `warm-base --stack <stack>` for each stack in `eligible` whose `read_warm_stamp(repo_root, stack)` is `None` or `!= head_sha`; return `"fresh"` if none lagged, `"spawn_failed"` if all lagging spawns raised `OSError`, else `"spawned"`.
  - `@dataclass(frozen=True) class CodegenMergeSyncResult`: `status: str`, `propagated_packages: tuple[str, ...] = ()`, `collided_packages: tuple[str, ...] = ()`, `copied_files: int = 0`, `removed_files: int = 0`, `codegen_ran: bool = False`, `codegen_rc: int = 0`. `sync_merged_slot_codegen` diffs `pre_merge_head..post_merge_head` (and `merge_base_sha..pre_merge_head` when `merge_base_sha` is provided and `!= pre_merge_head`), propagates single-slot touched packages from `slot_wt` to `main_wt` (deleting old gitignored codegen outputs in `main_wt` for those packages first), and for collided packages deletes stale outputs in `main_wt` and runs `_manifest_codegen_steps(main_wt)` when `run_codegen_on_collision=True`.
  - `ensure_worktree_hub_bridges(repo_root: Path) -> list[str]`: inspect `git -C repo_root ls-files -s -z` entries with mode `"120000"`; for any symlink whose `os.readlink(repo_root / rel)` resolves outside `repo_root` via `../<hub>/...` (relative to `repo_root`, i.e., `depth = rel.count("/")`, target starts with `"../" * (depth + 1)` followed by single valid segment `<hub>`), if `(repo_root.parent / hub).is_dir()` and not `os.path.lexists(repo_root / ".worktrees" / hub)`, create `(repo_root / ".worktrees")` and `os.symlink(f"../../{hub}", repo_root / ".worktrees" / hub)`.
  - `NON_INTERACTIVE_PAGER_DEFAULTS = (("PAGER", "cat"), ("GIT_PAGER", "cat"), ("NEXTEST_PAGER", "cat"), ("MANPAGER", "cat"), ("SYSTEMD_PAGER", "cat"))`; `apply_non_interactive_cli_defaults` fills unset/blank keys unless `D3NEXUS_PAGER_GUARD == "0"`. `build_flutter_cache_env` sets `FLUTTER_SUPPRESS_ANALYTICS = "true"` when unset/blank and calls `apply_non_interactive_cli_defaults`.
  - Add new helper `_tree_size_no_follow(root: Path) -> int` summing regular-file `st_size` via `os.walk(root, followlinks=False)` (ignoring `OSError` and skipping symlinks, modeled on `worktree_gc._logical_tree_bytes`). `@dataclass(frozen=True) class DerivedDataReclaimEntry`: `name: str`, `path: str`, `workspace_path: str`, `logical_bytes: int`, `action: str`, `removed: bool`. `reap_orphaned_xcode_derived_data` returns `[]` immediately when `os.environ.get("D3NEXUS_DERIVED_DATA_GC") == "0"`, resolves `derived_data_root` from `Path(os.environ["D3NEXUS_XCODE_DERIVED_DATA_DIR"]).expanduser()` when `derived_data_root is None` and `D3NEXUS_XCODE_DERIVED_DATA_DIR` is non-empty (else `Path.home() / "Library/Developer/Xcode/DerivedData"` when `platform == "darwin"`), scans `dd_root` non-symlink dirs for `info.plist` / `Info.plist`, parses `WorkspacePath` via `plistlib.load`, matches strictly under `(repo_root.resolve() / ".worktrees" / <wt_name>)` where `not os.path.lexists(worktrees_root / wt_name)`, computes `_tree_size_no_follow`, and deletes via `shutil.rmtree` when `dry_run=False`.

## Definition of Done

- [x] `scripts/_worktree_storage.py` and `scripts/_bookkeeping_paths.py` implement `relink_dart_tool_paths`, `scrub_stale_dart_build_artifacts`, `normalize_dart_pub_mtimes`, `sync_merged_slot_codegen`, `ensure_worktree_hub_bridges`, path-scoped `restore_ide_title_noise` (`restore-ide-title` CLI), `NON_INTERACTIVE_PAGER_DEFAULTS` + `FLUTTER_SUPPRESS_ANALYTICS`, polyglot `maybe_trigger_warm_base`, and `reap_orphaned_xcode_derived_data` (V2, V5) — exit 0, 15 passed
- [x] All 6 assigned scenarios (`DWPC-HP-01`, `DWPC-HP-02`, `DWPC-EC-01`, `DWPC-EC-02`, `DWPC-AR-01`, `DWPC-FR-01`) pass in `tests/test_dwpc_dart_storage_and_bootstrap.py` with JUnit XML written to `build/test-results/dwpc_task_01.xml` (V2, V5) — exit 0, 15 passed (fresh JUnit XML)
- [x] Existing Dart warm, codegen seed, Rust warm, Flutter cache env, bookkeeping paths, and AWSO storage engine regression suites pass with zero regressions (V3) — exit 0, 128 passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all `Allowed files` with exit 0 (V4) — exit 0, 0 issues across 3 files

## Dependencies & Blockers

- None (Wave 1 foundational storage task).

## References & Rollback

- Reference HLD: [dart_worktree_pool_codegen_and_deriveddata_hardening.md](../../epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md)
- Rollback: Revert changes to `scripts/_worktree_storage.py` and `scripts/_bookkeeping_paths.py`, and delete `tests/test_dwpc_dart_storage_and_bootstrap.py`.

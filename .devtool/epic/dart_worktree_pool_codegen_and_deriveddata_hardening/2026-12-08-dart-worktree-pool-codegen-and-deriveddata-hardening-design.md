# Design Specification: Dart Worktree Pool Codegen, Cache Relinking, IDE Clean-Tree Guard, and Xcode DerivedData GC Hardening

- **Epic**: `dart_worktree_pool_codegen_and_deriveddata_hardening`
- **Date**: 2026-12-08
- **Status**: Approved (Gate 1)
- **PIC**: `hoangcongtam690`
- **Repository**: `ai-agent-tools` (`d3nexus` plugin)
- **Observations Resolved**: `#2109`, `#2220`, `#2229`, `#2230`, `#2333`, `#2334` (companion hardening to archived `#2320`)

## Table of Contents

- [1. Overview and Problem Statement](#1-overview-and-problem-statement)
- [2. Goals and Non-Goals](#2-goals-and-non-goals)
- [3. Architectural Alternatives Evaluated](#3-architectural-alternatives-evaluated)
- [4. System Architecture and Data Flow](#4-system-architecture-and-data-flow)
- [5. Subsystem Specifications](#5-subsystem-specifications)
- [6. Shared Contract Warnings](#6-shared-contract-warnings)
- [7. Error Handling, Concurrency, and Safety Invariants](#7-error-handling-concurrency-and-safety-invariants)
- [8. Verification Strategy and Observation Backlog Closure](#8-verification-strategy-and-observation-backlog-closure)
- [9. Dependencies, Assumptions, and Risks](#9-dependencies-assumptions-and-risks)

---

## 1. Overview and Problem Statement

Forensic auditing of `/dev-lifecycle` multi-wave execution across 23-package Flutter/Dart monorepos (`nexus` diagnostic Spike Report `/Users/danhdueexoictif/AllProjects/nexus/docs/reports/2026-12-08-nexus-flutter-build-latency-disk-and-worktree-cache-audit.md`) and live `ai-agent-tools` source inspection confirmed five plugin-level cache, clean-tree, and host-storage defects during worktree bootstrap, 2-slot worker pool execution, headless subagent dispatch, and Gate 4 verification:

1. **Unseeded and Unpropagated Gitignored Dart Codegen Across Worker Slots and Waves (`#2109`, `#2230`)**:
   - In [manage_worker_pool.py](../../../skills/dev-implementation/resources/scripts/manage_worker_pool.py), `git worktree add` omits gitignored generated Dart files (`*.g.dart`, `*.freezed.dart`, `*.gr.dart`, `*.config.dart`, `*.mocks.dart`, `*.gen.dart`, and `**/generated/**`) on `init_slots`, while `sync_slot` runs `git clean -fd` (without `-x`, leaving stale and obsolete gitignored generated files from prior waves untouched) and `link_shared_caches` never invokes `_worktree_storage.seed_codegen_outputs(main_wt, slot_wt, replace_existing=True)`. First-wave `task-implementer` subagents therefore fail RED checks on missing generated code (`#2109`), and later-wave slots retain outdated generated code across resets.
   - Conversely, when a worker slot edits `@injectable` or `@freezed` inputs and regenerates code inside `slot-N`, `merge_slot` runs `git merge` into the epic worktree (`main_wt`) without propagating or invalidating gitignored generated outputs in `main_wt`. Because `main_wt` and Wave `N+1` slots subsequently share `HEAD`, `seed_codegen_outputs(main_wt, slot_wt)` sees zero `committed` diff between `main_wt` and `slot-M`, seeding stale pre-wave generated files into subsequent waves and leaving read-only Phase 4 `gate4-verifier` to fail compilation on stale `injection.config.dart` (`#2230`).
2. **Dart `.dart_tool` Mtime Inversion, Hardcoded Native Asset Paths, Stale `warm-base`, and Missing Hub Bridges (`#2230`)**:
   - In [_worktree_storage.py](../../../scripts/_worktree_storage.py), `_cmd_bootstrap_seed` triggers `mirror_source_mtimes` only when `"target" in seeded_paths`, skipping `--stack dart`. Furthermore, alphabetical git checkout writes `pubspec.lock` before `pubspec.yaml`, violating `flutter_tools` `pub.dart:332` (`pubspecYaml.lastModifiedSync().isBefore(pubLockFile.lastModifiedSync())` and `isBefore(packageConfigFile)`) and forcing implicit `flutter pub get` stalls across `15.1%` (`96 / 635`) of measured task test rows.
   - CoW-cloning `.dart_tool` copies hardcoded parent checkout paths in `.dart_tool/native_assets.yaml` and `.dart_tool/hooks_runner/**` metadata plus `474.12 MiB` of dead parent-URI-baked `.dart_tool/flutter_build/` snapshots.
   - `maybe_trigger_warm_base` checks `Cargo.toml` exclusively, leaving `.dart_tool/.d3nexus-codegen-warm.json` unrefreshed on Dart/Flutter repositories.
   - [bootstrap_worktree.sh](../../../skills/dev-implementation/resources/scripts/bootstrap_worktree.sh) does not automatically create `.worktrees/<hub> -> ../../<hub>` bridge symlinks when tracked top-level `../<hub>/...` symlinks (such as `shared-contracts`) exist, breaking satellite contract resolution on fresh checkouts.
3. **Whole-Tree `restore_ide_title_noise` False Negatives and Bootstrap `.vscode/settings.json` Dirtiness (`#2320`, `#2229`)**:
   - `restore_ide_title_noise` in [_worktree_storage.py](../../../scripts/_worktree_storage.py) runs whole-tree `git status --porcelain` and checks `lines != [" M .vscode/settings.json"]`, returning `False` whenever any untracked file or sibling modification exists.
   - [verify_polyglot_registry.py](../../../skills/quality_check/resources/scripts/verify_polyglot_registry.py) does not invoke `restore_ide_title_noise` prior to running provider capabilities (such as `contract_diff`) or clean-tree receipt checks (`--mark-gate4-complete`, `--rebind-if-code-unchanged`), and [bootstrap_worktree.sh](../../../skills/dev-implementation/resources/scripts/bootstrap_worktree.sh) leaves tracked `.vscode/settings.json` modified if title sync touches a worktree (`#2229`).
4. **Headless PTY Subagent Pager Hangs and Flutter Analytics Prompts (`#2333`, `#2334`)**:
   - Headless subagent dispatches via [agy_dispatch.py](../../../scripts/agy_dispatch.py) allocate pseudo-terminals (`isatty(stdout) == true`), causing `cargo nextest list`, `cargo nextest show-config`, `git`, and CLI help subcommands to spawn interactive `less -FRX` and hang indefinitely at `0.0%` CPU unless `PAGER=cat`, `GIT_PAGER=cat`, `NEXTEST_PAGER=cat`, `MANPAGER=cat`, and `SYSTEMD_PAGER=cat` (plus `FLUTTER_SUPPRESS_ANALYTICS=true` for Flutter toolchains) are pinned in the process environment.
5. **Orphaned Darwin Xcode `DerivedData` Leak and Multi-Clone CoW Cache Block Retention (`#2220`)**:
   - Every iOS simulator build inside `.worktrees/<epic>` or `.worktrees/<epic>-slot-{1,2}` creates a `~383 MiB` `~/Library/Developer/Xcode/DerivedData/Runner-<hash>` directory keyed by the worktree's `ios/Runner.xcworkspace` path (`4.756 GiB` leaked across 13 deleted worktrees in `nexus`). Neither [worktree_gc.py](../../../scripts/worktree_gc.py) nor `manage_worker_pool.py cleanup` reaps orphaned `DerivedData` entries.
   - Deleting a CoW-cloned build cache in `repo_root` alone fails to release APFS physical extents while idle pool or inactive worktrees retain cloned references (`#2220`), requiring coordinated named-cache pruning across `repo_root` and idle/inactive worktrees with before/after free-space measurement.

---

## 2. Goals and Non-Goals

### Goals

- Seed gitignored Dart generated files (`*.g.dart`, `*.freezed.dart`, `*.gr.dart`, `*.config.dart`, `*.mocks.dart`, `*.gen.dart`, `**/generated/**`) into pool slots during both `init_slots` and `sync_slot`, and propagate/invalidate generated files back into `main_wt` on `merge_slot` so multi-wave slots and read-only `gate4-verifier` always compile cleanly (`#2109`, `#2230`).
- Achieve zero redundant `pub get` stalls and zero cross-worktree native-asset path leaks on `--stack dart` by mirroring source mtimes for `.dart_tool` seeds, normalizing `pubspec.lock` and `package_config.json` mtimes `>= max(mtime(pubspec.yaml)) + 1s`, relinking `.dart_tool` metadata paths atomically, scrubbing `.dart_tool/flutter_build/` and superseded root `.track.dill` artifacts, and auto-triggering detached `warm-base --stack dart` (`#2230`).
- Automatically materialize `.worktrees/<hub> -> ../../<hub>` relative bridge symlinks during worktree and pool bootstrap whenever tracked top-level `../<hub>/...` symlinks exist.
- Make `restore_ide_title_noise` path-scoped (`git status --porcelain -- .vscode/settings.json`), preserve non-managed `.vscode/settings.json` keys, guarantee clean-tree exit from `bootstrap_worktree.sh`, and run `restore_ide_title_noise` before `verify_polyglot_registry.py` provider execution and Gate 4 receipt checks (`#2229`, `#2320`).
- Inject non-interactive pager and Flutter analytics suppression environment defaults across `build_flutter_cache_env`, `build_toolchain_env`, and `agy_dispatch.py` headless subagent launches, and codify `--no-pager` guidance in [worker-execution-rules.md](../../../skills/dev-implementation/references/worker-execution-rules.md) (`#2333`, `#2334`).
- Reap orphaned `.worktrees/*` Xcode `DerivedData` trees on Darwin during `manage_worker_pool.py cleanup` and `d3nexus worktree-gc --apply --prune-caches` (reporting candidates in `--dry-run`), and add `d3nexus worktree-gc --prune-cache-dir <name>` across `repo_root` plus idle/inactive worktrees with volume free-space delta reporting (`#2220`).

### Non-Goals

- Modifying repository-local `nexus` manifests (`flutter-quality.json`, `check_quality.json`, `build.yaml`, or `run_flutter_tests.py`), which already landed separately on `nexus/develop` under Rule 7 repository isolation.
- Introducing background file-watcher daemons or a global content-addressed AST cache store outside standard git worktrees.
- Deleting Xcode `DerivedData` entries belonging to the primary repository checkout, active `.worktrees/*` directories, unrelated repositories, or shared `ModuleCache.noindex` / `SymbolCache.noindex` directories.

---

## 3. Architectural Alternatives Evaluated

| Criterion | Approach A (Selected): Lifecycle-Integrated CoW Seeding, Bidirectional Codegen Sync, and Scoped GC | Approach B: Ephemeral On-Demand Regeneration and Per-Worktree `-derivedDataPath` | Approach C: Global Content-Addressed Dart Codegen and `.dill` CAS Store |
|---|---|---|---|
| **Mechanism** | Extend `_worktree_storage.py`, `manage_worker_pool.py`, `bootstrap_worktree.sh`, `verify_polyglot_registry.py`, `worktree_gc.py`, and `agy_dispatch.py` in place with atomic `.dart_tool` relinking, `+1s` pub mtime normalization, `slot <-> main_wt` codegen sync, path-scoped `.vscode` restoration, Darwin `info.plist` reaper, and multi-clone `--prune-cache-dir`. | Skip `merge_slot` codegen propagation; rerun `capabilities.codegen` before every wave/Gate 4 and override Xcode `-derivedDataPath` inside `.worktrees/<wt>/build/`. | Hash package AST closures into `~/.cache/d3nexus/dart/cas/<sha256>/` and `clonefile` generated outputs + `.track.dill` across arbitrary branches. |
| **Wave & Gate 4 Latency** | Near-zero (`O(changed_packages)` file copy; regenerates only on 3-way same-package merge collision). | High (`+30–106s` `build_runner` pass per wave and before Gate 4). | Near-zero on CAS hit, high cold bookkeeping overhead. |
| **Xcode `DerivedData` Coverage** | Reclaims `DerivedData` from all `flutter build ios`, `xcodebuild`, and IDE builds via `info.plist` `WorkspacePath`. | Misses standard `flutter build ios` and Xcode IDE runs that use default `~/Library/Developer/Xcode/DerivedData`. | Requires separate `DerivedData` GC anyway. |
| **Complexity & Maintenance** | Low — reuses existing `clone_apfs_tree_safe`, `fcntl.flock` locks, and `REGENERABLE_CACHE_NAMES`. | Medium — requires wrapper flags across every iOS invocation. | High — duplicates `build_runner` `asset_graph.json` hashing and adds CAS eviction state. |

**Decision**: Adopt **Approach A**. It resolves every empirical bottleneck and all six open observations using existing atomic primitives without adding daemons or cross-repo flag coupling.

---

## 4. System Architecture and Data Flow

```mermaid
flowchart TD
    DEV["Primary Checkout (develop): Warm .dart_tool + generated code"] -->|"bootstrap-seed: CoW clone + relink_dart_tool_paths + mirror_source_mtimes + normalize_dart_pub_mtimes + seed_codegen_outputs + ensure_worktree_hub_bridges"| EPIC["Epic Worktree (.worktrees/epic): Clean git status (.vscode guard)"]
    DEV -.->|"maybe_trigger_warm_base (detached rust + dart)"| WARM["warm-base --stack dart: codegen + scrub flutter_build & stale root .track.dill"]
    EPIC -->|"manage_worker_pool init / sync: materialize_mounts + relink_dart_tool_paths + normalize_dart_pub_mtimes + seed_codegen_outputs"| SLOTS["Worker Slots (.worktrees/epic-slot-1..2): Headless PAGER/NEXTEST_PAGER=cat"]
    SLOTS -->|"merge_slot: sync_merged_slot_codegen (single-slot copy; 3-way collision evict + regen)"| EPIC
    EPIC -->|"verify_polyglot_registry: path-scoped restore_ide_title_noise -> capabilities -> Gate 4 receipt"| GATE4["Gate 4 Certification (Clean Tree)"]
    SLOTS -->|"cleanup_slots & worktree-gc --apply --prune-caches / --prune-cache-dir"| GC["Reap Orphaned Darwin Xcode DerivedData + Multi-Clone CoW Caches"]
```

---

## 5. Subsystem Specifications

### 5.1 Dart `.dart_tool` Relocation, Mtime Parity, Artifact Scrubbing, and Polyglot Auto `warm-base`

Implemented in [scripts/_worktree_storage.py](../../../scripts/_worktree_storage.py) and [bootstrap_worktree.sh](../../../skills/dev-implementation/resources/scripts/bootstrap_worktree.sh):

1. **`relink_dart_tool_paths(dst_dart_tool: Path, src_root: Path, dst_root: Path) -> list[str]`**:
   - Modeled on `relink_venv_paths` (`_worktree_storage.py:1175`):
     - First removes `dst_dart_tool / "flutter_build"` if present (eliminating `~474 MiB` of dead `app.dill` bundles containing hardcoded parent checkout `file:///` URIs).
     - Builds a boundary-aware regex matching `str(src_root)`, `str(src_root.resolve())`, and their `file://` URI forms (longest-first), using a negative lookahead for `dst_root`'s relative suffix whenever `src_root` is an ancestor path prefix of `dst_root` (e.g. `<repo_root>` -> `<repo_root>/.worktrees/<slot>`) so repeated invocations are strictly idempotent.
     - Scans `dst_dart_tool / "native_assets.yaml"` and regular non-symlink files `< 2 MiB` under `dst_dart_tool / "hooks_runner"` whose suffix is not binary (`.dill`, `.dylib`, `.so`, `.a`, `.o`, `.dll`, `.exe`, `.jar`, `.zip`) and whose raw bytes contain no `\x00` byte and decode cleanly as UTF-8.
     - Rewrites matching `src_root` prefixes to `str(dst_root.resolve())` via atomic temp-file creation in the same directory + permission copy + `os.replace` so CoW/hardlinked source inodes in `src_root` are never mutated in place.
     - Returns sorted POSIX paths (relative to `dst_dart_tool`) of modified/scrubbed entries.
   - Invoked automatically:
     - Inside `seed_build_caches(repo_root, worktree)` whenever `".dart_tool"` (or subpackage `<pkg>/.dart_tool`) is cloned into `worktree`.
     - Inside `manage_worker_pool.py:link_shared_caches(main_wt, slot_wt)` for every materialized `cow_copy` mount equal to `".dart_tool"` or ending with `"/.dart_tool"`.
2. **Stale `.dill` Scrubbing (`scrub_stale_dart_build_artifacts(checkout_root: Path) -> list[str]`)**:
   - Removes superseded root `build/*.cache.dill.track.dill` files (modern `flutter test` writes active incremental test kernels under `build/test_cache/`) and prunes `.dart_tool/flutter_build/*` directories (retaining at most the single newest hash directory in `repo_root` during `warm-base --stack dart`, and `0` in cloned worktrees/slots).
   - Executed at the end of `_warm_locked` when `stack == "dart"` so future CoW clones from `repo_root` stay lean.
3. **Mtime Mirroring and `pub.dart:332` Normalization (`normalize_dart_pub_mtimes(worktree: Path) -> int`)**:
   - In `_cmd_bootstrap_seed` (`_worktree_storage.py:3148`), broaden the mtime-mirror trigger from `if "target" in seeded_paths` to:
     ```python
     if any(
         p == "target" or p.endswith("/target") or p == ".dart_tool" or p.endswith("/.dart_tool")
         for p in seeded_paths
     ) and os.environ.get("D3NEXUS_MTIME_MIRROR") != "0":
     ```
   - Add `normalize_dart_pub_mtimes(worktree: Path) -> int`:
     - If `(worktree / "pubspec.yaml").is_file()` is false, return `0`.
     - Collect `st_mtime_ns` across all tracked `pubspec.yaml` files in `worktree` (`_dart_package_dirs(worktree)`).
     - Set `floor_ns = max(max_pubspec_yaml_ns + 1_000_000_000, current_mtime_ns)` (`>= +1s` strictly after every workspace `pubspec.yaml`) via `os.utime(..., follow_symlinks=False)` on `worktree / "pubspec.lock"` (ONLY when `pubspec.lock` is clean relative to `HEAD`, so genuinely modified lockfiles keep natural timestamps) and on every existing non-symlink `.dart_tool/package_config.json` (root and workspace subpackages).
   - Call `normalize_dart_pub_mtimes` at the end of `_cmd_bootstrap_seed` (emitting `DART_TOOL_SEEDED=1` only when every `_dart_package_dirs(repo_root)` package having `.dart_tool/package_config.json` in `repo_root` now has `.dart_tool/package_config.json` in `worktree` and `pubspec.lock` matched `repo_root`) and inside `manage_worker_pool.py:link_shared_caches`.
   - In [bootstrap_worktree.sh](../../../skills/dev-implementation/resources/scripts/bootstrap_worktree.sh) (`lines 447–463`), skip running cold `melos bootstrap` / `flutter pub get` when `DART_TOOL_SEEDED=1` and `$WORKTREE_PATH/.dart_tool/package_config.json` is present, unless `melos.yaml` declares bootstrap lifecycle hooks (`postbootstrap` or `command.bootstrap.hooks`).
4. **Polyglot `maybe_trigger_warm_base(repo_root: Path, ...)`**:
   - Evaluate candidate stacks independently instead of returning `"not_rust"` when `Cargo.toml` is absent:
     - `"rust"` is eligible when `(repo_root / "Cargo.toml").is_file()`.
     - `"dart"` is eligible when `(repo_root / "pubspec.yaml").is_file()` and `_manifest_codegen_steps(repo_root) is not None`.
   - When `repo_root` is on `branch` (`D3NEXUS_WARM_BRANCH` or `"develop"`), check `read_warm_stamp(repo_root, stack)` for each eligible stack and spawn detached `warm-base --repo-root <repo_root> --stack <stack> --branch <branch>` for any stack whose stamp is missing or differs from `HEAD` (`WARM_BASE_TRIGGER=spawned:<stacks>` or `fresh` / `not_applicable` / `skipped_branch` / `disabled`, preserving backward-compatible status prefixes for callers).

### 5.2 Worker Pool Codegen Seeding, Multi-Wave `merge_slot` Sync, and `.worktrees/<hub>` Bridges

Implemented in [manage_worker_pool.py](../../../skills/dev-implementation/resources/scripts/manage_worker_pool.py), [scripts/_worktree_storage.py](../../../scripts/_worktree_storage.py), and [bootstrap_worktree.sh](../../../skills/dev-implementation/resources/scripts/bootstrap_worktree.sh):

1. **Worker Slot Codegen Seeding (`#2109`)**:
   - Extend `seed_codegen_outputs(repo_root: Path, worktree: Path, *, replace_existing: bool = False) -> CodegenSeedResult` in `_worktree_storage.py` so `replace_existing=True` purges pre-existing gitignored codegen outputs in `worktree` for each non-stale package before copying fresh outputs from `repo_root` (preserving `replace_existing=False` as default for existing callers).
   - In `manage_worker_pool.py:link_shared_caches(main_wt: Path, slot_wt: Path)`:
     - After `PoolWorkspaceStrategy.materialize_mounts(main_wt, slot_wt)`, run `relink_dart_tool_paths` on newly materialized `.dart_tool` mounts, `mirror_source_mtimes(main_wt, slot_wt)` (when `cow_mounts` is non-empty and `D3NEXUS_MTIME_MIRROR != "0"`), `normalize_dart_pub_mtimes(slot_wt)`, and:
       ```python
       if os.environ.get("D3NEXUS_CODEGEN_SEED") != "0":
           _ws.seed_codegen_outputs(main_wt, slot_wt, replace_existing=True)
       ```
     - Because both `init_slots` (`line 963`) and `sync_slot` (`line 1053`, after `git reset --hard` and `git clean -fd`) call `link_shared_caches`, worker slots always start with fresh, exact gitignored generated files and zero stale prior-wave leftovers.
2. **Multi-Wave Slot-to-Epic Codegen Propagation (`#2230`)**:
   - Add `sync_merged_slot_codegen(slot_wt: Path, main_wt: Path, *, pre_merge_head: str, merge_base_sha: str | None, post_merge_head: str, run_codegen_on_collision: bool = True) -> CodegenMergeSyncResult` in `_worktree_storage.py`:
     - No-op (`status="not_dart"`) when `(main_wt / "pubspec.yaml").is_file()` is false or `slot_wt` does not exist.
     - Compute `slot_changed` = tracked paths changed between `pre_merge_head..post_merge_head` (`git diff --name-only -z pre_merge_head post_merge_head`), mapped to `_codegen_stale_packages(slot_changed, packages)`.
     - If `merge_base_sha` differs from `pre_merge_head` (a non-fast-forward 3-way merge where another slot landed between `merge_base_sha` and `pre_merge_head`), also compute `other_changed` = `_codegen_stale_packages(diff(merge_base_sha..pre_merge_head), packages)`. Packages in `slot_stale & other_stale` (or all packages if `pubspec.lock` changed on both sides) are `collided_packages`; packages in `slot_stale - collided_packages` are `propagated_packages`.
     - For each `pkg` in `propagated_packages`: delete existing gitignored codegen outputs (`_is_codegen_output(rel)`) owned by `pkg` in `main_wt` (preventing orphaned generated files from deleted/renamed classes), then copy all gitignored codegen outputs owned by `pkg` from `slot_wt` into `main_wt` via `shutil.copy2` (preserving mtimes).
     - For `collided_packages`: delete existing gitignored codegen outputs owned by `collided_packages` in `main_wt`; if `collided_packages` is non-empty and `run_codegen_on_collision` is true, execute `_manifest_codegen_steps(main_wt)` under `build_toolchain_env` so `main_wt` is immediately brought back to a compiling baseline before Wave `N+1` or Phase 4 `gate4-verifier`.
   - Wire `sync_merged_slot_codegen` into `manage_worker_pool.py:merge_slot` immediately after `git merge` succeeds (while `_devtool_memory_lock` is held and before the slot is reset in the next wave).
3. **Automatic `.worktrees/<hub>` Relative Bridge Symlinks**:
   - Add `ensure_worktree_hub_bridges(repo_root: Path) -> list[str]` in `_worktree_storage.py`:
     - Inspect git-tracked top-level symlinks in `repo_root` (`git -C repo_root ls-files -s -z`, mode `120000` at top level or any tracked path whose `os.readlink` traverses out of `repo_root` via `../<hub>/...`).
     - Extract each single-segment `<hub>` directory name (`<hub>` not in `{"", ".", "..", ".worktrees"}`) where `(repo_root.parent / hub).is_dir()` exists on disk.
     - Ensure `(repo_root / ".worktrees").mkdir(parents=True, exist_ok=True)` and, if `(repo_root / ".worktrees" / hub)` does not exist (`not lexists`), create relative symlink `os.symlink(f"../../{hub}", repo_root / ".worktrees" / hub)`.
     - Never overwrite an existing directory, file, or symlink.
   - Invoke `ensure_worktree_hub_bridges(repo_root)` inside `_cmd_bootstrap_seed` (when `worktree.parent == (repo_root / ".worktrees").resolve()`), inside `manage_worker_pool.py:init_slots`, and as a shell fallback in `bootstrap_worktree.sh` when `_worktree_storage.py` is absent.

### 5.3 Path-Scoped `restore_ide_title_noise`, Clean Bootstrap, and Headless PTY Guards

Implemented in [scripts/_worktree_storage.py](../../../scripts/_worktree_storage.py), [scripts/_bookkeeping_paths.py](../../../scripts/_bookkeeping_paths.py), [bootstrap_worktree.sh](../../../skills/dev-implementation/resources/scripts/bootstrap_worktree.sh), [manage_worker_pool.py](../../../skills/dev-implementation/resources/scripts/manage_worker_pool.py), [verify_polyglot_registry.py](../../../skills/quality_check/resources/scripts/verify_polyglot_registry.py), [scripts/agy_dispatch.py](../../../scripts/agy_dispatch.py), and [worker-execution-rules.md](../../../skills/dev-implementation/references/worker-execution-rules.md):

1. **Path-Scoped `restore_ide_title_noise(worktree: Path) -> bool` (`#2320`, `#2229`)**:
   - Replace whole-tree `_run_git(worktree, "status", "--porcelain")` with path-scoped:
     ```python
     status_proc = _run_git(worktree, "status", "--porcelain", "--", ".vscode/settings.json")
     ```
     Accept only `lines == [" M .vscode/settings.json"]` (unstaged working-tree modification; staged `"M  "` or `"MM "` changes are left untouched).
   - Align managed-key stripping across `_worktree_storage.py`, `_bookkeeping_paths.py`, and `verify_polyglot_registry.py`: strip top-level `"window.title"` and ONLY the 8 `resume_context.py`-managed bar-color keys (`titleBar.activeBackground`, `titleBar.inactiveBackground`, `titleBar.activeForeground`, `titleBar.inactiveForeground`, `statusBar.background`, `statusBar.inactiveBackground`, `statusBar.foreground`, `statusBar.inactiveForeground`) from `"workbench.colorCustomizations"` (removing `"workbench.colorCustomizations"` only if it becomes empty), so any developer edit to another `workbench.colorCustomizations` key or editor setting prevents restoration.
   - Update `manage_worker_pool.py:cleanup_slots_report` (`line 2357`) to attempt `_ws.restore_ide_title_noise(wt_path)` before checking whether `git status --porcelain` still reports dirty files, instead of gating on whole-tree `status_lines == [" M .vscode/settings.json"]`.
   - Update [bootstrap_worktree.sh](../../../skills/dev-implementation/resources/scripts/bootstrap_worktree.sh):
     - Guard lines `130–144` so `$REPO_ROOT/.vscode/settings.json` is neither copied nor mutated by `--sync-title` when `.vscode/settings.json` is tracked in `HEAD`.
     - Invoke `python3 "$STORAGE_ENGINE" restore-ide-title --worktree "$WORKTREE_ABS"` (a thin CLI subcommand wrapping `restore_ide_title_noise`) before `bootstrap_worktree.sh` exits so fresh worktrees always start with a clean `git status` (`#2229`).
   - Update [verify_polyglot_registry.py](../../../skills/quality_check/resources/scripts/verify_polyglot_registry.py):
     - Invoke `restore_ide_title_noise(repo_root)` at the start of `verify_providers` (when `execute` is true and `repo_root` is provided, so `contract_diff` / `sync_contracts.py diff-check` runs against a clean `.vscode/settings.json`), at the start of `mark_gate4_complete_on_receipt`, and at the start of `rebind_gate4_receipt_if_code_unchanged`.
2. **Headless PTY Pager and Flutter Analytics Environment Guards (`#2333`, `#2334`)**:
   - Define `NON_INTERACTIVE_PAGER_DEFAULTS` in `_worktree_storage.py`:
     ```python
     NON_INTERACTIVE_PAGER_DEFAULTS: tuple[tuple[str, str], ...] = (
         ("PAGER", "cat"),
         ("GIT_PAGER", "cat"),
         ("NEXTEST_PAGER", "cat"),
         ("MANPAGER", "cat"),
         ("SYSTEMD_PAGER", "cat"),
     )
     ```
   - Add `apply_non_interactive_cli_defaults(env: Mapping[str, str]) -> dict[str, str]` which fills any unset/blank key in `NON_INTERACTIVE_PAGER_DEFAULTS` (respecting explicit caller overrides and `D3NEXUS_PAGER_GUARD=0` opt-out).
   - In `build_flutter_cache_env(env)`: fill unset/blank `FLUTTER_SUPPRESS_ANALYTICS="true"` and apply `apply_non_interactive_cli_defaults` so `build_toolchain_env` inherits both pager and Flutter analytics guards automatically.
   - In [scripts/agy_dispatch.py](../../../scripts/agy_dispatch.py) (both `_run_single_attempt` and wave/direct headless launch paths, even if `_worktree_storage` import falls back): ensure `PAGER=cat`, `GIT_PAGER=cat`, `NEXTEST_PAGER=cat`, `MANPAGER=cat`, `SYSTEMD_PAGER=cat`, and `FLUTTER_SUPPRESS_ANALYTICS=true` are set via `.setdefault` alongside `D3NEXUS_HEADLESS="1"`.
   - Document `--no-pager` / `PAGER=cat` rule for `cargo nextest list` / `show-config` in [worker-execution-rules.md](../../../skills/dev-implementation/references/worker-execution-rules.md).

### 5.4 Darwin Xcode `DerivedData` Reaper and Multi-Clone `worktree-gc --prune-cache-dir`

Implemented in [scripts/worktree_gc.py](../../../scripts/worktree_gc.py), [scripts/_worktree_storage.py](../../../scripts/_worktree_storage.py), [manage_worker_pool.py](../../../skills/dev-implementation/resources/scripts/manage_worker_pool.py), and [skills/using-git-worktrees/SKILL.md](../../../skills/using-git-worktrees/SKILL.md):

1. **Orphaned Worktree Xcode `DerivedData` Reaper (`#2220`)**:
   - Add `reap_orphaned_xcode_derived_data(repo_root: Path, *, dry_run: bool = True, derived_data_root: Path | None = None, platform: str = sys.platform) -> list[DerivedDataReclaimEntry]` in `_worktree_storage.py`:
     - Return `[]` immediately when `platform != "darwin"` and `derived_data_root is None`.
     - Resolve `dd_root = derived_data_root or (_warm_real_home(os.environ) / "Library/Developer/Xcode/DerivedData")`; return `[]` if `not dd_root.is_dir()`.
     - Compute `worktrees_root = (repo_root.resolve() / ".worktrees")`.
     - Iterate sorted immediate children `cand` of `dd_root`:
       - Skip if `cand.is_symlink()` or `not cand.is_dir()`.
       - Read `info_plist = cand / "info.plist"` (case-insensitive fallback `Info.plist`); skip if missing, symlink, or invalid plist (`plistlib.load`).
       - Extract `ws_raw = plist_data.get("WorkspacePath")`; skip unless `isinstance(ws_raw, str)` and non-empty.
       - Normalize `ws_path = Path(os.path.abspath(ws_raw))`. Check whether `ws_path` is strictly inside `worktrees_root` (`ws_path.parts[:len(wt_parts) + 1] == (*wt_parts, wt_name)` for a non-empty `wt_name`).
       - Let `owner_wt = worktrees_root / wt_name`. Skip if `owner_wt.exists()` or `owner_wt.is_symlink()` (active worktree or bridge symlink!).
       - When `owner_wt` does **not** exist on disk, `cand` is an **orphaned worktree `DerivedData` tree** belonging to `repo_root`. Measure `logical_bytes`, record `would_remove` in `dry_run` mode, or `shutil.rmtree(cand)` when `dry_run=False`.
   - Wire into `manage_worker_pool.py:cleanup_slots_report`: after slot removal and `sweep_ghost_worktrees`, run `reap_orphaned_xcode_derived_data(repo_root, dry_run=False)` under `_pool_state_lock(repo_root)` and expose `"derived_data_removed": [e.name for e in reaped if e.removed]` in the report dict.
   - Wire into `scripts/worktree_gc.py`:
     - Always classify orphaned `DerivedData` entries in `dry-run` reports (`orphaned_derived_data` array in `--json` + human-readable lines in text report).
     - Delete orphaned `DerivedData` entries when `--apply` and `--prune-caches` are passed (running *after* `apply_removals` so `DerivedData` for worktrees removed in that same `worktree-gc --apply --prune-caches` pass are immediately reaped too!).
2. **Multi-Clone CoW Cache Subdirectory Pruning (`worktree-gc --prune-cache-dir <name>`, `#2220`)**:
   - Add repeatable `--prune-cache-dir <NAME>` CLI option to `worktree_gc.py`:
     - Validate every `<NAME>` against `_worktree_storage.REGENERABLE_CACHE_NAMES` (rejecting unknown names, path separators, `..`, or `secureFiles` with exit code `2`).
     - Enumerate safe target checkouts for `repo_root`: `repo_root` itself plus every `.worktrees/*` checkout classified as `INACTIVE_UNMERGED`, `MERGED_CLEAN`, or an `idle` pool slot (never `BRIDGE_SYMLINK_PROTECTED`, never `DIRTY_PROTECTED` with a live heartbeat or `working`/`review`/`initializing` slot status).
     - Before deleting `<checkout>/<NAME>` (when `not is_dry_run`), re-verify under `_state_lock` that `git -C <checkout> ls-files -- <NAME>` is empty and `_worktree_storage` detects no active writer lock in `ACTIVE_LOCK_MARKERS`.
     - Measure `free_bytes_before` and `free_bytes_after` around the whole repo pass and include `"reclaimed_bytes": max(0, free_after - free_before)` and `"named_cache_actions"` in both `--json` and text output.
   - Update `check_disk_budget` (`_worktree_storage.py:832–845`) and [skills/using-git-worktrees/SKILL.md](../../../skills/using-git-worktrees/SKILL.md) to note that APFS CoW-cloned caches hold shared disk extents until removed across both primary and idle pool checkouts via `d3nexus worktree-gc --prune-caches [--prune-cache-dir <dir>]`.

---

## 6. Shared Contract Warnings

`ai-agent-tools` does not contain a `shared-contracts/` directory or symlink (`NO_SHARED_CONTRACTS_IN_KIT`), and no wire routes, database schemas, or Hub/Satellite REST/SSE contracts are modified by this epic. All implementation and test touchpoints reside strictly inside `/Users/danhdueexoictif/AllProjects/ai-agent-tools` in compliance with `CRITICAL_RULES.md` Rule 7.

---

## 7. Error Handling, Concurrency, and Safety Invariants

1. **Locking and TOCTOU Revalidation**:
   - All slot mutations and post-cleanup `DerivedData` sweeps in `manage_worker_pool.py` execute under `_pool_state_lock(repo_root)`, while `merge_slot` codegen propagation runs inside `_devtool_memory_lock(repo_root)` before slot reset.
   - All destructive `worktree_gc.py` operations (`--apply`, `--prune-caches`, `--prune-cache-dir`, and `DerivedData` deletion) acquire `_state_envelope._state_lock((repo / ".devtool").resolve())` and re-check target non-existence / idle status immediately prior to `shutil.rmtree`.
2. **Symlink & Traversal Immunity**:
   - `ensure_worktree_hub_bridges` never overwrites existing entries; `worktree_gc.py` classifies `.worktrees/<hub>` symlinks first as `BRIDGE_SYMLINK_PROTECTED` and never follows symlinks during size scans or deletions.
   - `reap_orphaned_xcode_derived_data` skips symlinked `DerivedData` children and requires `WorkspacePath` to parse as a strict descendant of `<repo_root>/.worktrees/<deleted_wt>`.
3. **CoW Source Inode Isolation**:
   - `relink_dart_tool_paths` writes exclusively via temp-file + `os.replace` and skips binary/NUL-containing files, guaranteeing zero corruption of `.dill`/`.dylib` artifacts and zero mutation of `repo_root` files even on filesystems using hardlink fallbacks.
4. **Fail-Open Seeding vs Fail-Closed Clean-Tree Gates**:
   - Cache seeding, mtime normalization, and detached `warm-base` triggers degrade gracefully with structured status fields on unexpected I/O errors, whereas `restore_ide_title_noise` fails closed (refusing `git checkout -- .vscode/settings.json` whenever any non-title/non-bar-color JSON key differs or staged index changes exist).

---

## 8. Verification Strategy and Observation Backlog Closure

1. **Automated Unit & Integration Tests (`pytest`)**:
   - `tests/test_dwpc_dart_storage_and_bootstrap.py`:
     - `relink_dart_tool_paths`: rewrites `native_assets.yaml` and `hooks_runner` UTF-8 metadata atomically and idempotently (even when `dst_root` is nested inside `src_root`), removes `flutter_build/`, leaves binary `.dill`/`.dylib` untouched, and does not mutate hardlinked source files.
     - `_cmd_bootstrap_seed` & `normalize_dart_pub_mtimes`: mirrors tracked source mtimes when `.dart_tool` is seeded, emits `DART_TOOL_SEEDED=1` only when all workspace packages' `package_config.json` files are seeded, and stamps `pubspec.lock` + `.dart_tool/package_config.json` `>= max(mtime(pubspec.yaml)) + 1s`.
     - `maybe_trigger_warm_base` & `warm_base --stack dart`: spawns detached warm runs for pure-Dart, pure-Rust, and polyglot (`Cargo.toml` + `pubspec.yaml`) repos and scrubs stale root `build/*.cache.dill.track.dill` + old `flutter_build/` hashes.
     - `ensure_worktree_hub_bridges`: auto-creates `.worktrees/<hub> -> ../../<hub>` from tracked `../<hub>/...` symlinks without clobbering existing paths.
     - `restore_ide_title_noise`: restores unstaged title/8-key-bar-color-only `.vscode/settings.json` even when untracked files or other modified files exist, while refusing restoration on staged or substantive `.vscode/settings.json` edits.
   - `tests/test_dwpc_clean_tree_and_headless_env.py`:
     - `bootstrap_worktree.sh`, `build_flutter_cache_env`, & `agy_dispatch.py`: skips redundant pub bootstrap on seeded `.dart_tool` (unless `melos.yaml` defines bootstrap hooks), exits with clean `git status`, and injects `PAGER=cat`, `GIT_PAGER=cat`, `NEXTEST_PAGER=cat`, `MANPAGER=cat`, `SYSTEMD_PAGER=cat`, and `FLUTTER_SUPPRESS_ANALYTICS=true` while honoring explicit caller overrides.
     - `verify_polyglot_registry.py`: restores title-only `.vscode/settings.json` before provider execution, `mark_gate4_complete_on_receipt`, and `rebind_gate4_receipt_if_code_unchanged`.
   - `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`:
     - `init_slots` & `sync_slot`: verifies gitignored `*.g.dart`, `*.config.dart`, and `lib/generated/` are seeded and refreshed (`replace_existing=True`) across slot resets.
     - `merge_slot`: verifies single-slot touched package generated outputs propagate to `main_wt` (removing deleted class outputs), and 3-way same-package merge collisions evict stale files and trigger configured `codegen`.
   - `tests/test_dwpc_worktree_gc_and_acceptance.py`:
     - Hermetic `DerivedData` fixture with binary/XML `info.plist` files covering active root checkout, active `.worktrees/<live>`, deleted `.worktrees/<gone>`, deleted `-slot-1`, and shared `ModuleCache.noindex` (passes on both Darwin and Linux via `derived_data_root` + `platform="darwin"`).
     - `worktree-gc --prune-cache-dir`: prunes named regenerable cache across `repo_root` + idle/inactive worktrees, honors `probe_active_writer_lock`, protects active `working`/`review` slots and non-regenerable paths (`secureFiles`), and reports free-space delta.
2. **Release & Quality Gate Verification**:
   - Full `scripts/verify.sh`, `@doc_quality_check` on updated Markdown/skill docs, and `@quality_check --profile epic` at Gate 4.
3. **Stage 4 Observation Backlog Closure**:
   - At Stage 4 (`resume_context.py --complete`), close open observations `--close-obs 2109,2220,2229,2230,2333,2334` (`#2320` is already archived in `skill-observations/observation-log/archive/`).

---

## 9. Dependencies, Assumptions, and Risks

- **Dependencies**: Python 3.9+ stdlib (`plistlib`, `fcntl`, `os.utime`, `shutil`, `pathlib`) — zero new third-party dependencies.
- **Assumptions**:
  - Flutter/Dart projects using `--stack dart` warm-base declare `capabilities.codegen` in `.agents/quality/flutter-quality.json` (projects without `flutter-quality.json` gracefully skip `warm-base --stack dart` while still receiving `.dart_tool` relinking, mtime parity, and `seed_codegen_outputs`).
  - Xcode writes `WorkspacePath` inside `<DerivedData>/<Project>-<hash>/info.plist` on macOS (verified live against `~/Library/Developer/Xcode/DerivedData/Runner-*/info.plist`).
- **Risks and Mitigations**:
  - *3-way merge codegen latency*: If two parallel slots modify the same Dart package in one wave, running `capabilities.codegen` during `merge_slot` adds one codegen pass; mitigated by `dev-designer` file-disjoint wave scheduling (which normally assigns disjoint packages per wave) and scoped `build.yaml` `generate_for` globs.
  - *Linux / non-APFS filesystems*: `clone_apfs_tree_safe` skips fallback copies `> 64 MiB`; scrubbing `474 MiB` `.dart_tool/flutter_build/` during `warm-base --stack dart` shrinks `.dart_tool` toward the fallback threshold and avoids dead disk multiplication on all platforms.

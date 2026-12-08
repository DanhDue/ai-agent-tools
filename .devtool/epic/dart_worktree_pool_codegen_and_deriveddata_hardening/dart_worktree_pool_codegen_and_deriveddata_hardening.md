# Dart Worktree Pool Codegen, Cache Relinking, IDE Clean-Tree Guard, and Xcode DerivedData GC Hardening High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `dart_worktree_pool_codegen_and_deriveddata_hardening`
- **Status**: Packaged (2026-12-08)
- **PIC**: `hoangcongtam690`
- **Target release**: Next `d3nexus` plugin release (`v1.44.0`)
- **Platform**: Python 3.9+ stdlib CLI, Bash worktree bootstrap, and polyglot quality/pool orchestrator (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Dart Worktree Pool Codegen and DerivedData Hardening Design](2026-12-08-dart-worktree-pool-codegen-and-deriveddata-hardening-design.md)

## Background

Empirical auditing of `/dev-lifecycle` across 23-package Flutter/Dart workspaces (`/Users/danhdueexoictif/AllProjects/nexus/docs/reports/2026-12-08-nexus-flutter-build-latency-disk-and-worktree-cache-audit.md`) and live inspection of `ai-agent-tools` exposed five plugin-level defects that degrade multi-wave worker-pool execution, Gate 4 verification, headless PTY subagents, and host APFS disk capacity:

1. **Missing Worker-Slot Dart Codegen Seeding and Multi-Wave Merge Drift (`#2109`, `#2230`)**: `git worktree add` omits gitignored `*.g.dart`, `*.freezed.dart`, `*.gr.dart`, `*.config.dart`, `*.mocks.dart`, `*.gen.dart`, and `**/generated/**` on `init_slots`, while `manage_worker_pool.py` (`sync_slot`) executes `git clean -fd` (without `-x`, leaving stale and obsolete gitignored generated files from prior waves in place) and `link_shared_caches` omits `_worktree_storage.seed_codegen_outputs(main_wt, slot_wt, replace_existing=True)`. Furthermore, `merge_slot` merges tracked Dart inputs from `slot_wt` into `main_wt` without propagating or invalidating gitignored generated outputs in `main_wt`, causing subsequent waves and read-only Phase 4 `gate4-verifier` runs in `main_wt` to compile against stale generated code.
2. **Dart `.dart_tool` Mtime Inversion, Hardcoded Native Asset Paths, Unrefreshed `warm-base`, and Missing `.worktrees/<hub>` Bridges (`#2230`)**: `_cmd_bootstrap_seed` gates `mirror_source_mtimes` on `"target" in seeded_paths` (skipping `.dart_tool`), while alphabetical git checkout writes `pubspec.lock` before `pubspec.yaml`, triggering implicit `flutter pub get` (`pub.dart:332`) in `15.1%` of task test runs. CoW-cloned `.dart_tool` directories also retain parent checkout paths in `native_assets.yaml` and `hooks_runner/` metadata plus `474 MiB` of dead `flutter_build/` snapshots; `maybe_trigger_warm_base` checks `Cargo.toml` only; and `bootstrap_worktree.sh` lacks automatic `.worktrees/<hub> -> ../../<hub>` bridge creation for tracked `../<hub>/...` symlinks.
3. **Whole-Tree `restore_ide_title_noise` False Negatives and Dirty Bootstrap `.vscode/settings.json` (`#2320`, `#2229`)**: `restore_ide_title_noise` checks whole-tree `git status --porcelain` (`lines != [" M .vscode/settings.json"]`), aborting whenever any untracked or sibling dirty file exists, and is not called before `verify_polyglot_registry.py` provider steps (`contract_diff`) or receipt checks, nor at `bootstrap_worktree.sh` exit.
4. **Headless PTY Subagent Pager Hangs (`#2333`, `#2334`)**: PTY-backed headless subagent dispatches (`agy_dispatch.py`) satisfy `isatty(stdout)`, causing `cargo nextest list`, `cargo nextest show-config`, and `git` commands to block indefinitely on `less -FRX` when `PAGER=cat`, `GIT_PAGER=cat`, `NEXTEST_PAGER=cat`, `MANPAGER=cat`, `SYSTEMD_PAGER=cat`, and `FLUTTER_SUPPRESS_ANALYTICS=true` are absent.
5. **Orphaned Darwin Xcode `DerivedData` Leak and Multi-Clone CoW Cache Retention (`#2220`)**: Deleted `.worktrees/*` iOS builds leave `~383 MiB` `~/Library/Developer/Xcode/DerivedData/Runner-<hash>` directories behind (`4.756 GiB` measured), and deleting a CoW-cloned cache in `repo_root` alone fails to free APFS blocks while idle pool or inactive worktrees still hold cloned copies.

## Goals and Non-Goals

### Goals

- Seed gitignored Dart codegen outputs into worker slots on both `init_slots` and `sync_slot`, propagate fresh slot codegen outputs back to `main_wt` on single-slot package merges in `merge_slot`, and evict + regenerate via manifest `capabilities.codegen` on 3-way same-package merge collisions (`#2109`, `#2230`).
- Mirror tracked source mtimes whenever `.dart_tool` is seeded, normalize `pubspec.lock` and `.dart_tool/package_config.json` mtimes to `>= max(mtime(pubspec.yaml)) + 1s`, atomically relink `.dart_tool` UTF-8 metadata paths (`native_assets.yaml`, `hooks_runner/**`), scrub `.dart_tool/flutter_build/` and superseded root `build/*.cache.dill.track.dill` files, skip redundant `melos bootstrap` / `flutter pub get` when `DART_TOOL_SEEDED=1`, auto-create `.worktrees/<hub> -> ../../<hub>` bridge symlinks, and extend `maybe_trigger_warm_base` to `--stack dart` (`#2230`).
- Scope `restore_ide_title_noise` to `git status --porcelain -- .vscode/settings.json` with exact 8-key managed bar-color parity across `_worktree_storage.py` and `_bookkeeping_paths.py`, guarantee clean `.vscode/settings.json` at `bootstrap_worktree.sh` exit (`#2229`), and invoke `restore_ide_title_noise` before `verify_polyglot_registry.py` provider execution and Gate 4 receipt checks (`#2320`).
- Pin `PAGER=cat`, `GIT_PAGER=cat`, `NEXTEST_PAGER=cat`, `MANPAGER=cat`, `SYSTEMD_PAGER=cat`, and `FLUTTER_SUPPRESS_ANALYTICS=true` across `build_flutter_cache_env`, `build_toolchain_env`, and `agy_dispatch.py`, and document `--no-pager` in `worker-execution-rules.md` (`#2333`, `#2334`).
- Reap orphaned `.worktrees/*` Darwin Xcode `DerivedData` directories during `manage_worker_pool.py cleanup` and `d3nexus worktree-gc --apply --prune-caches` (reporting in `--dry-run`), and add `d3nexus worktree-gc --prune-cache-dir <name>` across `repo_root` plus idle/inactive worktrees with before/after free-space delta reporting (`#2220`).
- Close open observations `#2109`, `#2220`, `#2229`, `#2230`, `#2333`, and `#2334` at Stage 4 (`#2320` is already archived).

### Non-Goals

- Editing repository-local `nexus` manifests or scripts outside `/Users/danhdueexoictif/AllProjects/ai-agent-tools` (Rule 7).
- Adding background watcher daemons or external third-party Python dependencies.
- Deleting Xcode `DerivedData` entries pointing to active checkouts, unrelated repositories, or shared `ModuleCache.noindex` / `SymbolCache.noindex` folders.

## Architecture and Technical Design

```mermaid
flowchart TD
    Base["Primary Checkout (develop)"] -->|"bootstrap-seed: CoW .dart_tool + relink_dart_tool_paths + mirror_source_mtimes + normalize_dart_pub_mtimes + seed_codegen_outputs + ensure_worktree_hub_bridges"| EpicWT["Epic Worktree (.worktrees/epic)"]
    Base -.->|"maybe_trigger_warm_base (rust & dart)"| Warm["warm-base --stack dart: codegen + scrub_stale_dart_build_artifacts"]
    EpicWT -->|"bootstrap_worktree.sh exit: DART_TOOL_SEEDED=1 fast-path + restore-ide-title"| CleanWT["Clean Epic Baseline (git status clean)"]
    CleanWT -->|"manage_worker_pool init / sync: materialize_mounts + relink_dart_tool_paths + normalize_dart_pub_mtimes + seed_codegen_outputs"| Slots["Worker Slots (.worktrees/epic-slot-1..2)"]
    Dispatch["agy_dispatch.py + build_flutter_cache_env"] -->|"PAGER/GIT_PAGER/NEXTEST_PAGER/MANPAGER/SYSTEMD_PAGER=cat + FLUTTER_SUPPRESS_ANALYTICS=true"| Slots
    Slots -->|"merge_slot: sync_merged_slot_codegen (copy single-slot pkg; evict + regen 3-way collision)"| CleanWT
    CleanWT -->|"verify_polyglot_registry.py: path-scoped restore_ide_title_noise -> providers -> Gate 4 receipt"| Gate4["Gate 4 Clean-Tree Certification"]
    Slots -->|"cleanup_slots & worktree-gc --apply --prune-caches / --prune-cache-dir"| Reaper["Darwin Xcode DerivedData Reaper + Multi-Clone CoW Cache Pruner"]
```

```mermaid
sequenceDiagram
    participant Orch as Role 2.2 Orchestrator
    participant Pool as manage_worker_pool.py
    participant WS as _worktree_storage.py
    participant Epic as Epic Worktree (main_wt)
    participant Slot as Worker Slot (slot-1)
    participant VPR as verify_polyglot_registry.py

    Orch->>Pool: init / sync working (slot-1)
    Pool->>Slot: git reset --hard && git clean -fd -e /<mounts>
    Pool->>WS: materialize_mounts + relink_dart_tool_paths + mirror_source_mtimes + normalize_dart_pub_mtimes
    Pool->>WS: seed_codegen_outputs(main_wt, slot-1, replace_existing=True)
    Note over Slot: Slot compiles immediately; task-implementer edits DI & runs codegen
    Orch->>Pool: merge (slot-1 -> main_wt)
    Pool->>Epic: git merge slot-1
    Pool->>WS: sync_merged_slot_codegen(slot-1, main_wt, pre_head, merge_base, post_head)
    WS->>Epic: Replace touched-pkg codegen outputs (or evict + run manifest codegen on 3-way collision)
    Orch->>Pool: cleanup
    Pool->>WS: restore_ide_title_noise(slot) + reap_orphaned_xcode_derived_data(repo_root)
    Orch->>VPR: verify_providers / --mark-gate4-complete
    VPR->>WS: restore_ide_title_noise(main_wt) (path-scoped -- .vscode/settings.json)
    VPR-->>Orch: PASS (clean tree & fresh generated code)
```

## Feature Maintenance Map

| Capability | Canonical Entry Point | Paired Verification Suite |
| :--- | :--- | :--- |
| Dart `.dart_tool` atomic relinking, stale `.dill` scrubbing, `+1s` `pub.dart:332` mtime normalization, polyglot `maybe_trigger_warm_base`, `.worktrees/<hub>` bridges, path-scoped `restore_ide_title_noise`, pager/Flutter env defaults, and `DerivedData` reaper engine | [scripts/_worktree_storage.py](../../../scripts/_worktree_storage.py), [scripts/_bookkeeping_paths.py](../../../scripts/_bookkeeping_paths.py) | `tests/test_dwpc_dart_storage_and_bootstrap.py`, `tests/test_rwc_dart_warm.py`, `tests/test_rwc_codegen_seed.py`, `tests/test_rwc_flutter_cache_env.py` |
| `bootstrap_worktree.sh` `DART_TOOL_SEEDED=1` skip & `.vscode` exit guard, `agy_dispatch.py` headless PTY pager injection, `verify_polyglot_registry.py` pre-gate `restore_ide_title_noise`, and `--no-pager` worker rule | [bootstrap_worktree.sh](../../../skills/dev-implementation/resources/scripts/bootstrap_worktree.sh), [scripts/agy_dispatch.py](../../../scripts/agy_dispatch.py), [verify_polyglot_registry.py](../../../skills/quality_check/resources/scripts/verify_polyglot_registry.py), [worker-execution-rules.md](../../../skills/dev-implementation/references/worker-execution-rules.md) | `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_fpg_agy_dispatch.py` |
| Worker pool slot `.dart_tool` relink/mtime/codegen seeding, `merge_slot` codegen propagation & 3-way collision regen, and `cleanup_slots` `DerivedData` reclamation | [manage_worker_pool.py](../../../skills/dev-implementation/resources/scripts/manage_worker_pool.py) | `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py` |
| `d3nexus worktree-gc` Darwin `DerivedData` dry-run/apply reaper, `--prune-cache-dir` multi-clone CoW reclamation, skill guidance, and `verify.sh` §45 suite registration | [scripts/worktree_gc.py](../../../scripts/worktree_gc.py), [skills/using-git-worktrees/SKILL.md](../../../skills/using-git-worktrees/SKILL.md), [scripts/verify.sh](../../../scripts/verify.sh) | `tests/test_dwpc_worktree_gc_and_acceptance.py`, `tests/test_awso_worktree_gc_and_disk_guard.py` |

## Module Contracts and Interfaces

1. **`scripts/_worktree_storage.py` & `scripts/_bookkeeping_paths.py`**:
   - `MANAGED_VSCODE_COLOR_KEYS: frozenset[str]` (`titleBar.activeBackground`, `titleBar.inactiveBackground`, `statusBar.background`, `statusBar.inactiveBackground`, `titleBar.activeForeground`, `titleBar.inactiveForeground`, `statusBar.foreground`, `statusBar.inactiveForeground`): shared 8-key managed set matching `verify_polyglot_registry._IDE_TITLE_COLOR_KEYS`, stripped from `workbench.colorCustomizations` (popping `workbench.colorCustomizations` only when empty) in both `_worktree_storage.restore_ide_title_noise` (`L3050-L3090`) and `_bookkeeping_paths.is_title_only_settings_change` (`L38-L63`).
   - `restore_ide_title_noise(worktree: Path) -> bool`: executes `_run_git(worktree, "status", "--porcelain", "--", ".vscode/settings.json")`, requiring `lines == [" M .vscode/settings.json"]` (unstaged modification only), comparing `HEAD:.vscode/settings.json` vs working tree after stripping `window.title` and `MANAGED_VSCODE_COLOR_KEYS`, and restoring via `git -c core.hooksPath=/dev/null checkout -- .vscode/settings.json`. Exposed on CLI as `_worktree_storage.py restore-ide-title --worktree <path>`.
   - `relink_dart_tool_paths(dst_dart_tool: Path, src_root: Path, dst_root: Path) -> list[str]`: removes `dst_dart_tool / "flutter_build"` if present, rewrites `src_root` / `src_root.resolve()` and `file://` URI prefixes to `dst_root.resolve()` (using negative lookahead for `dst_root`'s suffix relative to `src_root` so repeated runs when `dst_root` sits inside `src_root` are idempotent) across `native_assets.yaml` and non-symlink, non-binary, NUL-free UTF-8 files `< 2 MiB` under `hooks_runner/**` via atomic same-dir temp-file + `os.replace`, and calls automatically from `seed_build_caches` (`L1345-L1373`).
   - `scrub_stale_dart_build_artifacts(checkout_root: Path, *, keep_newest_flutter_build: bool = False) -> list[str]`: deletes superseded root `build/*.cache.dill.track.dill` files and prunes `.dart_tool/flutter_build/*` (keeping at most 1 newest mtime hash directory when `keep_newest_flutter_build=True`); called inside `_warm_locked` (`L1701-L1748`) after `stack == "dart"` steps succeed.
   - `normalize_dart_pub_mtimes(worktree: Path) -> int`: when `(worktree / "pubspec.yaml").is_file()`, computes `max_yaml_ns` across all tracked `**/pubspec.yaml` files and stamps `os.utime(..., ns=(floor_ns, floor_ns), follow_symlinks=False)` with `floor_ns >= max_yaml_ns + 1_000_000_000` on clean `pubspec.lock` and all existing non-symlink `.dart_tool/package_config.json` files. `_cmd_bootstrap_seed` (`L3097-L3166`) triggers `mirror_source_mtimes` whenever any `target` or `.dart_tool` path is seeded, calls `normalize_dart_pub_mtimes(worktree)`, and prints `DART_TOOL_SEEDED=1` only when every `_dart_package_dirs(repo_root)` package having `.dart_tool/package_config.json` in `repo_root` was seeded into `worktree` from a matching `pubspec.lock`.
   - `seed_codegen_outputs(repo_root: Path, worktree: Path, *, replace_existing: bool = False) -> CodegenSeedResult`: adds keyword-only `replace_existing` (default `False`); when `True`, deletes pre-existing gitignored codegen outputs in `worktree` for every non-stale package before copying fresh outputs from `repo_root`.
   - `maybe_trigger_warm_base(repo_root: Path, *, env: Mapping[str, str] | None = None, spawn: Callable[[list[str], Path, Path], None] | None = None) -> str` (`L1799-L1838`): evaluates `"rust"` (`Cargo.toml` present) and `"dart"` (`pubspec.yaml` present and `_manifest_codegen_steps(repo_root) is not None`) independently; returns `"not_rust"` when neither stack is eligible (`[SE-01]`), `"skipped_branch"` when off `branch`, `"fresh"` when all eligible stacks match `HEAD`, or `"spawned"` after launching detached `warm-base --stack <stack>` for every lagging eligible stack.
   - `sync_merged_slot_codegen(slot_wt: Path, main_wt: Path, *, pre_merge_head: str, merge_base_sha: str | None, post_merge_head: str, run_codegen_on_collision: bool = True) -> CodegenMergeSyncResult`: propagates gitignored codegen outputs per touched Dart package from `slot_wt` to `main_wt` (purging prior package generated outputs in `main_wt` first), and on 3-way same-package collision (`merge_base_sha != pre_merge_head` with overlapping `_codegen_stale_packages`) purges collided package outputs in `main_wt` and executes `_manifest_codegen_steps(main_wt)`.
   - `ensure_worktree_hub_bridges(repo_root: Path) -> list[str]`: inspects git-tracked symlinks (`mode 120000`) targeting `../<hub>/...`; creates `.worktrees/<hub> -> ../../<hub>` when `(repo_root.parent / hub).is_dir()` and `.worktrees/<hub>` does not exist.
   - `NON_INTERACTIVE_PAGER_DEFAULTS` & `apply_non_interactive_cli_defaults(env: Mapping[str, str]) -> dict[str, str]`: fills unset/blank `PAGER=cat`, `GIT_PAGER=cat`, `NEXTEST_PAGER=cat`, `MANPAGER=cat`, and `SYSTEMD_PAGER=cat` (unless `D3NEXUS_PAGER_GUARD=0`), plus `FLUTTER_SUPPRESS_ANALYTICS=true` in `build_flutter_cache_env` (`L2085-L2101`).
   - `reap_orphaned_xcode_derived_data(repo_root: Path, *, dry_run: bool = True, derived_data_root: Path | None = None, platform: str = sys.platform) -> list[DerivedDataReclaimEntry]`: honors `D3NEXUS_DERIVED_DATA_GC=0` opt-out and `D3NEXUS_XCODE_DERIVED_DATA_DIR` env override; on `platform == "darwin"` (or explicit `derived_data_root`), scans `DerivedData/*/info.plist` (`Info.plist` fallback) via `plistlib.load`, matching `WorkspacePath` strictly under `<repo_root>/.worktrees/<wt_name>` where `<wt_name>` no longer exists on disk (skipping symlinks, active worktrees, root checkouts, and `ModuleCache.noindex`).
   - `check_disk_budget` (`L806-L865`): preserves existing remediation substrings while appending multi-clone CoW `--prune-cache-dir` guidance (`[SE-02]`).

2. **`skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`, `scripts/agy_dispatch.py`, & `skills/quality_check/resources/scripts/verify_polyglot_registry.py`**:
   - `bootstrap_worktree.sh`: skips copying `$REPO_ROOT/.vscode/settings.json` and skips `--sync-title` when `.vscode/settings.json` is tracked in `HEAD` (`L130-L144`), skips cold `melos bootstrap` / `flutter pub get` when `DART_TOOL_SEEDED=1` and `.dart_tool/package_config.json` exists unless `melos.yaml` declares bootstrap lifecycle hooks (`L447-L463`), creates `.worktrees/<hub>` bridges via shell fallback when `_worktree_storage.py` is absent, and calls `_worktree_storage.py restore-ide-title --worktree "$WORKTREE_ABS"` before exiting (`L386`, `L465`).
   - `agy_dispatch.py`: injects `NON_INTERACTIVE_PAGER_DEFAULTS` and `FLUTTER_SUPPRESS_ANALYTICS="true"` (via `setdefault` when unset/blank) across `_isolate_launch_env` (`L86-L95`), direct/wave launch environments (`L715-L755`), and `_run_single_attempt` (`L807-L880`).
   - `verify_polyglot_registry.py`: invokes `_worktree_storage.restore_ide_title_noise(root)` at entry to `verify_providers` (`L2582`, when `execute` is true and `repo_root is not None`), `mark_gate4_complete_on_receipt` (`L1245`), and `rebind_gate4_receipt_if_code_unchanged` (`L1377`).

3. **`skills/dev-implementation/resources/scripts/manage_worker_pool.py`**:
   - `link_shared_caches(main_wt, slot_wt)` (`L165-L178`): runs `relink_dart_tool_paths` for newly materialized `.dart_tool` `cow_copy` mounts, `mirror_source_mtimes`, `normalize_dart_pub_mtimes(slot_wt)`, and `_ws.seed_codegen_outputs(main_wt, slot_wt, replace_existing=True)` (unless `D3NEXUS_CODEGEN_SEED == "0"`).
   - `init_slots` (`L902-L905`): invokes `_ws.ensure_worktree_hub_bridges(repo_root)`.
   - `merge_slot` (`L1750-L1785`): captures `pre_merge_head` and `merge_base_sha`, executes `git merge`, invokes `_ws.sync_merged_slot_codegen` on `slot_path -> main_wt`, and logs `CODEGEN_MERGE_SYNC=<status>:<codegen_rc>` to `stderr` + heartbeat `last_event` if collision `codegen_rc != 0`.
   - `cleanup_slots_report` (`L2355-L2438`): attempts path-scoped `_ws.restore_ide_title_noise(wt_path)` before re-evaluating `git status --porcelain`, and runs `_ws.reap_orphaned_xcode_derived_data(repo_root, dry_run=False)` under `_pool_state_lock(repo_root)`, returning `"derived_data_removed"`.

4. **`scripts/worktree_gc.py`, `skills/using-git-worktrees/SKILL.md`, & `scripts/verify.sh`**:
   - `worktree_gc.py`:
     - Updates `_prune_caches_unlocked` (`L448-L484`) to check `_worktree_storage.probe_active_writer_lock(entry.path / cache_name)` before removing a cache directory (recording `"skipped:active_lock:<cache_name>"` when locked).
     - Integrates `reap_orphaned_xcode_derived_data(repo, dry_run=not (not is_dry_run and ns.apply and ns.prune_caches))` *after* `apply_removals`, reporting `"orphaned_derived_data"` in JSON and text output.
     - Adds repeatable `--prune-cache-dir <NAME>` validated against `REGENERABLE_CACHE_NAMES` (exit `2` on invalid/non-regenerable names such as `secureFiles` or `../x`), pruning `<checkout>/<NAME>` across `repo_root` plus `INACTIVE_UNMERGED`, `MERGED_CLEAN`, and `idle` pool slot worktrees (skipping active writer locks via `_worktree_storage.probe_active_writer_lock(checkout / cache_name)`, tracked files, `BRIDGE_SYMLINK_PROTECTED`, and `working`/`review`/`initializing` slots), and reporting `"reclaimed_bytes": max(0, free_after - free_before)` and `"named_cache_actions"`.
   - `scripts/verify.sh`: registers all 4 new `test_dwpc_*.py` suites under Section `45`.

## Impact Analysis

`check_code_impact.py --base-ref main` reported **🟢 CLEAN** (`0` unmerged commits on `main`) and mapped `19` downstream callers:

- **Target Files > 200 Lines (Bounded-Read Anchors)**:
  - `scripts/_worktree_storage.py` (`3283` lines): `RECLAIMABLE_CACHE_DIRS` & `TITLE_SYNC_KEYS` (`L74-L196`), `check_disk_budget` (`L806-L865`), `relink_venv_paths` & `seed_build_caches` (`L1175-L1374`), `mirror_source_mtimes` (`L1454-L1493`), `_warm_locked` & `maybe_trigger_warm_base` (`L1701-L1838`), `seed_codegen_outputs` (`L1844-L1986`), `build_flutter_cache_env` & `build_toolchain_env` (`L2085-L2240`), `restore_ide_title_noise` & `_cmd_bootstrap_seed` (`L3050-L3166`), `_build_parser` (`L3225-L3283`).
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`2927` lines): `link_shared_caches` (`L165-L178`), `init_slots` & `sync_slot` (`L882-L1055`), `merge_slot` (`L1730-L1804`), `cleanup_slots_report` (`L2290-L2438`).
  - `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` (`467` lines): `.vscode/settings.json` & `bootstrap-seed` block (`L128-L190`), exit & Flutter pub/melos block (`L385-L467`).
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`2982` lines): `_strip_ide_title_metadata` & `_check_clean_working_tree` (`L1083-L1206`), `mark_gate4_complete_on_receipt` (`L1208-L1250`), `rebind_gate4_receipt_if_code_unchanged` (`L1308-L1385`), `verify_providers` (`L2575-L2615`).
  - `scripts/agy_dispatch.py` (`1237` lines): `_isolate_launch_env` (`L86-L95`), direct/wave launch env (`L715-L755`), `_run_single_attempt` (`L807-L880`).
  - `scripts/worktree_gc.py` (`801` lines): `_prune_caches_unlocked` & `apply_removals` (`L448-L596`), `_print_text_report`, `_build_parser`, & `main` (`L649-L801`).
  - `scripts/verify.sh` (`719` lines): `SUITES` registry (`L628-L646`).
- **Downstream Regression Suites**:
  - `tests/test_rwc_flutter_cache_env.py`, `tests/test_rwc_rust_warm_cache.py`, `tests/test_rwc_codegen_seed.py`, `tests/test_rwc_dart_warm.py`, `tests/test_awso_storage_engine.py`, `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_bookkeeping_paths.py`, `tests/test_fpg_agy_dispatch.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_v142_pool_and_rust_cache.py`, `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`.

## Shared Contract Impact

None — self-contained feature inside `ai-agent-tools` (`shared-contracts/` is absent in this repository).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dart-worktree-pool-codegen-and-deriveddata-hardening.xml tests/test_dwpc_dart_storage_and_bootstrap.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py tests/test_dwpc_worktree_gc_and_acceptance.py -> build/test-results/dart-worktree-pool-codegen-and-deriveddata-hardening.xml

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| `.dart_tool` path relinking, stale `.dill` scrubbing, `+1s` pub mtimes, polyglot `warm-base`, and `.worktrees/<hub>` bridges | `_worktree_storage.py` + `bootstrap_worktree.sh` | Linked epic worktrees & Flutter/Dart CLI runners | Tier A Unit, Tier C1 Subcutaneous Git Worktree |
| Bidirectional gitignored Dart codegen sync (`main_wt <-> slot_wt`) and 3-way collision regeneration | `manage_worker_pool.py` + `_worktree_storage.py` | Wave `1..N` worker slots & Phase 4 `gate4-verifier` | Tier A Unit, Tier C1 Multi-Slot Git Merge Flow |
| Path-scoped `restore_ide_title_noise` and headless PTY `PAGER`/`NEXTEST_PAGER`/`FLUTTER_SUPPRESS_ANALYTICS` guards | `_worktree_storage.py`, `_bookkeeping_paths.py`, `bootstrap_worktree.sh`, `agy_dispatch.py`, `verify_polyglot_registry.py` | Headless Role 2.3 subagents & Gate 4 clean-tree receipts | Tier A Unit, Tier C1 Subprocess & Gate 4 Receipt Flow |
| Orphaned Darwin Xcode `DerivedData` `info.plist` reaper and multi-clone `--prune-cache-dir` GC | `_worktree_storage.py`, `manage_worker_pool.py`, `worktree_gc.py` | `cleanup_slots`, `d3nexus worktree-gc`, & `scripts/verify.sh` §45 | Tier A Unit, Tier C1 End-to-End Acceptance |

## Verification Environment

- **Data Isolation**: Every unit and Tier C1 subcutaneous integration test creates temporary git repositories, linked `.worktrees/*` checkouts, simulated `.dart_tool` / `generated` artifacts, and synthetic binary/XML `DerivedData/*/info.plist` trees strictly inside `pytest` `tmp_path` fixtures with `GIT_CONFIG_GLOBAL=/dev/null` and `D3NEXUS_CACHE_ROOT=<tmp_path>/cache`.
- **Forbidden Live Stores**: Tests must never touch real host `~/Library/Developer/Xcode/DerivedData`, real repositories under `~/AllProjects/*`, or live Antigravity profile directories (`HOME` and `REAL_HOME` are hermetic `tmp_path` directories in fixtures).
- **Needs Variables**: None (`Needs: none`; Darwin `DerivedData` tests inject `derived_data_root` and `platform="darwin"` explicitly so tests execute hermetically on both macOS and Linux CI).

## Comprehensive BDD Scenario Coverage

All 16 adversarial scenarios (`DWPC-HP-01`..`DWPC-HP-04`, `DWPC-EC-01`..`DWPC-EC-04`, `DWPC-ST-01`..`DWPC-ST-03`, `DWPC-AR-01`..`DWPC-AR-03`, `DWPC-FR-01`..`DWPC-FR-02`) across Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), and Fault Resilience (`FR`) are defined in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **3-Wave Execution Plan (100% file-disjoint parallel Wave 2 across 2-slot pool)**:
  - **Wave 1**: [Task 01](task_01_dart_storage_relink_mtime_and_warm_base.md) (`scripts/_worktree_storage.py`, `scripts/_bookkeeping_paths.py`).
  - **Wave 2 (Parallel 2-Slot)**: [Task 02](task_02_bootstrap_shell_headless_pager_and_gate4_clean_tree.md) (`bootstrap_worktree.sh`, `scripts/agy_dispatch.py`, `verify_polyglot_registry.py`, `worker-execution-rules.md`) || [Task 03](task_03_worker_pool_codegen_sync_and_slot_deriveddata_cleanup.md) (`manage_worker_pool.py`).
  - **Wave 3**: [Task 04](task_04_worktree_gc_deriveddata_multiclone_prune_and_verify_acceptance.md) (`scripts/worktree_gc.py`, `skills/using-git-worktrees/SKILL.md`, `scripts/verify.sh` §45 + full epic blast-radius certification).
- **Rollback Plan**: All behavior additions are self-contained inside `ai-agent-tools` with environment escape hatches (`D3NEXUS_CODEGEN_SEED=0`, `D3NEXUS_MTIME_MIRROR=0`, `D3NEXUS_WARM_BASE=0`, `D3NEXUS_PAGER_GUARD=0`, `D3NEXUS_DERIVED_DATA_GC=0`); reverting the epic merge commit cleanly restores `v1.43.0` behavior.

## Kanban Tasks Breakdown

1. [Task 01: Implement Dart .dart_tool Relinking, Pub Mtime Parity, Polyglot Warm-Base, Codegen Merge Sync, Path-Scoped IDE Restore, and DerivedData Reaper Engine](task_01_dart_storage_relink_mtime_and_warm_base.md) — Implement `_worktree_storage.py` & `_bookkeeping_paths.py` Dart `.dart_tool` path relinking, stale `.dill` scrubbing, `+1s` pub mtime normalization, polyglot `maybe_trigger_warm_base`, `.worktrees/<hub>` bridge creation, `sync_merged_slot_codegen`, path-scoped `restore_ide_title_noise`, pager/Flutter env defaults, and `reap_orphaned_xcode_derived_data` (`Covers: DWPC-HP-01, DWPC-HP-02, DWPC-EC-01, DWPC-EC-02, DWPC-AR-01, DWPC-FR-01`; `review_tier: "full"`).
2. [Task 02: Wire Clean-Tree Worktree Bootstrap, Headless PTY Pager Env Guards, and Gate 4 Pre-Execution Title Restoration](task_02_bootstrap_shell_headless_pager_and_gate4_clean_tree.md) — Wire `bootstrap_worktree.sh` `DART_TOOL_SEEDED=1` skip & `.vscode` exit clean-tree guard, `agy_dispatch.py` headless PTY pager & Flutter analytics env injection, `verify_polyglot_registry.py` pre-provider & receipt `restore_ide_title_noise` hooks, and `worker-execution-rules.md` `--no-pager` guidance (`Covers: DWPC-HP-03, DWPC-EC-03, DWPC-ST-01, DWPC-AR-02`; `review_tier: "full"`).
3. [Task 03: Wire Worker Pool Dart Codegen Seeding, Multi-Wave Merge Propagation, Hub Bridges, and Slot DerivedData Cleanup](task_03_worker_pool_codegen_sync_and_slot_deriveddata_cleanup.md) — Wire `manage_worker_pool.py` `link_shared_caches` Dart codegen/relink/mtime seeding, `init_slots` hub bridges, `merge_slot` single-slot propagation & 3-way collision regeneration, and `cleanup_slots_report` `DerivedData` reaper (`Covers: DWPC-HP-04, DWPC-ST-02, DWPC-ST-03`; `review_tier: "full"`).
4. [Task 04: Extend worktree-gc With Darwin DerivedData Reaper and Multi-Clone Cache Pruning, Update Worktree Skill Guidance, and Certify Epic Acceptance](task_04_worktree_gc_deriveddata_multiclone_prune_and_verify_acceptance.md) — Extend `worktree_gc.py` with Darwin orphaned `DerivedData` dry-run/apply reaper and `--prune-cache-dir` multi-clone CoW cache pruning, update `using-git-worktrees/SKILL.md`, register §45 suites in `scripts/verify.sh`, and certify end-to-end Tier C acceptance (`Covers: DWPC-EC-04, DWPC-AR-03, DWPC-FR-02`; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Backward-Compatible Return Tokens for `maybe_trigger_warm_base` (Ref: Source Spec §5.1.4)**: Downstream regression test `tests/test_rwc_rust_warm_cache.py::TestMaybeTriggerWarmBase::test_not_rust_without_cargo_manifest` (`L257-L265`) asserts `maybe_trigger_warm_base(repo) == "not_rust"` when neither `Cargo.toml` nor a Dart codegen manifest exists, and `L300` asserts `status == "spawned"`. To preserve 100% compatibility without weakening existing tests, `maybe_trigger_warm_base` returns `"not_rust"` when zero stacks are eligible, `"fresh"` when all eligible stacks match `HEAD`, and `"spawned"` when one or more lagging eligible stacks (`"rust"` and/or `"dart"`) are spawned.
- **[SE-02] Preserving `check_disk_budget` Remediation Substrings (Ref: Source Spec §5.4.2)**: Downstream regression test `tests/test_awso_storage_engine.py::test_awso_ec_02_check_disk_budget_thresholds_overrides_and_remediation` (`L676-L684`) asserts exact substrings `"d3nexus worktree-gc --all-repos --prune-caches"`, `"reclaimable caches:"`, `"d3nexus worktree-gc --all-repos --apply --prune-caches"`, and `"d3nexus clean-cache"`. The multi-clone CoW `--prune-cache-dir` note is appended after those substrings so all existing budget assertions pass unchanged.

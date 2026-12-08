---
id: "task_04_worktree_gc_deriveddata_multiclone_prune_and_verify_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "dart_worktree_pool_codegen_and_deriveddata_hardening"
dueDate: null
created: "2026-12-08T19:15:00+07:00"
modified: "2026-12-08T14:14:46Z"
completedAt: "2026-12-08T14:14:46Z"
labels: ["worktree_gc", "derived_data", "acceptance", "quality_gate"]
order: "c01"
review_tier: "full"
---

# Task 04: Extend worktree-gc With Darwin DerivedData Reaper and Multi-Clone Cache Pruning, Update Worktree Skill Guidance, and Certify Epic Acceptance

Epic: [dart_worktree_pool_codegen_and_deriveddata_hardening](../../epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md)

## Requirement Analysis

Integrate Darwin orphaned Xcode `DerivedData` discovery and deletion (`--dry-run` report by default; deletion under `--apply --prune-caches` after worktree removals) plus repeatable `--prune-cache-dir <name>` multi-clone CoW cache pruning across `repo_root` and idle/inactive worktrees into `scripts/worktree_gc.py` (`#2220`); document multi-clone CoW cache reclamation and `DerivedData` GC in `skills/using-git-worktrees/SKILL.md`; register all four `test_dwpc_*.py` suites under Section 45 of `scripts/verify.sh`; and execute full epic blast-radius Tier C verification across all 16 `DWPC-*` scenarios.

## Files

Allowed files:
- `scripts/worktree_gc.py`
- `skills/using-git-worktrees/SKILL.md`
- `scripts/verify.sh`
- `tests/test_dwpc_worktree_gc_and_acceptance.py` (new)

Read-only context:
- `.devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md`
- `.devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/bdd_scenarios.md`
- `scripts/_worktree_storage.py`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `tests/test_awso_worktree_gc_and_disk_guard.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, `d3nexus:doc_quality_check`, and `d3nexus:verification-before-completion`.
- Running `reap_orphaned_xcode_derived_data` *after* `apply_removals` inside `worktree_gc.py` ensures that `MERGED_CLEAN` and `GHOST_UNREGISTERED` worktrees deleted in the current `d3nexus worktree-gc --apply --prune-caches` invocation have their `DerivedData/Runner-*` trees reclaimed immediately in the same pass without requiring a second manual GC run.
- APFS CoW clones retain physical disk extents until every copy in the clone set (`repo_root` plus seeded idle/inactive worktrees) is removed; `--prune-cache-dir <name>` enforces `REGENERABLE_CACHE_NAMES`, writer-lock checks, and live-slot protection while reporting volume `reclaimed_bytes` (`free_after - free_before`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/worktree_gc.py` (`L448-L596`, `L649-L801`): add `--prune-cache-dir` option, `prune_named_cache_dirs`, Darwin `reap_orphaned_xcode_derived_data` integration (`orphaned_derived_data`, `named_cache_actions`, `reclaimed_bytes` in repo report JSON & `_print_text_report`), and keyword overrides (`platform`, `derived_data_root`) on `main` / helper functions for hermetic cross-platform testing.
  - `skills/using-git-worktrees/SKILL.md` (`L125-L140`): document `--prune-cache-dir <dir>` CoW multi-clone reclamation and Darwin `.worktrees/*` Xcode `DerivedData` cleanup under `d3nexus worktree-gc`.
  - `scripts/verify.sh` (`L634-L645`): register Section 45 (`Dart Worktree Pool Codegen & DerivedData Hardening suites`: `tests/test_dwpc_dart_storage_and_bootstrap.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_dwpc_worker_pool_codegen_and_cleanup.py`, `tests/test_dwpc_worktree_gc_and_acceptance.py`).
  - `tests/test_dwpc_worktree_gc_and_acceptance.py` (new): integration and acceptance tests covering `DWPC-EC-04`, `DWPC-AR-03`, `DWPC-FR-02`, and `scripts/verify.sh` Section 45 registration.
- **Downstream Callers**: `tests/test_awso_worktree_gc_and_disk_guard.py`, `tests/test_g4t_verify_flags.py`, `tests/test_lte_docs_and_rules.py`.
- **Cross-Platform Bridges**: `d3nexus worktree-gc` CLI JSON and text output contracts.
- **Target Coverage Threshold**: >= 90% across modified `worktree_gc.py` paths; 100% of all 16 `DWPC-*` BDD scenarios verified in the unified epic JUnit XML report.

### BDD SCENARIOS

Covers: DWPC-EC-04, DWPC-AR-03, DWPC-FR-02

```gherkin
Scenario: [DWPC-EC-04] [Tier C - Integration] worktree-gc --prune-cache-dir rejects non-regenerable or traversal paths and preserves active working/review slots
Given a repository with primary checkout caches "target/" and "secureFiles/", an idle slot worktree ".worktrees/epic_b-slot-1" (whose "epic_b" heartbeat updated_at is older than LIVE_HEARTBEAT_WINDOW_SEC and slot status is "idle") with "target/", an inactive unmerged worktree ".worktrees/epic_old" with "target/", and a live "working" slot ".worktrees/epic_a-slot-2" (active "epic_a" heartbeat) with "target/"
When "worktree_gc.main(['--repo-root', <repo>, '--prune-caches', '--prune-cache-dir', 'secureFiles'])" or "'--prune-cache-dir', '../outside'" runs
Then the CLI exits with code 2 without deleting "secureFiles/" or any directory
And when "worktree_gc.main(['--repo-root', <repo>, '--prune-caches', '--prune-cache-dir', 'target', '--json'])" executes
Then "<repo>/target", ".worktrees/epic_b-slot-1/target", and ".worktrees/epic_old/target" are removed, ".worktrees/epic_a-slot-2/target" and "<repo>/secureFiles" remain intact, and the JSON output reports "reclaimed_bytes" >= 0 and "named_cache_actions" for each pruned checkout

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

Scenario: [DWPC-FR-02] [Tier C - Integration] worktree-gc --apply --prune-caches reaps DerivedData of MERGED_CLEAN worktrees removed in the same GC transaction and honors active writer locks
Given a repository with a registered "MERGED_CLEAN" worktree ".worktrees/merged_epic" whose iOS build created "DerivedData/Runner-merged" pointing to "<repo>/.worktrees/merged_epic/ios/Runner.xcworkspace"
And an "INACTIVE_UNMERGED" worktree ".worktrees/paused_epic" containing "target/debug/.cargo-lock" held by an active writer lock
When "worktree_gc.main(['--repo-root', <repo>, '--apply', '--prune-caches', '--prune-cache-dir', 'target', '--json'])" executes (with platform="darwin" and derived_data_root=<dd_dir>)
Then ".worktrees/merged_epic" is removed first by "apply_removals" and "DerivedData/Runner-merged" is reaped in the same invocation
And ".worktrees/paused_epic/target" is skipped due to the active writer lock without raising an unhandled error
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dwpc_worktree_gc_and_acceptance.py::test_dwpc_ar_03_darwin_derived_data_reaper_isolates_orphaned_worktrees` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dwpc_worktree_gc_and_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_worktree_gc_and_disk_guard.py tests/test_g4t_verify_flags.py tests/test_lte_docs_and_rules.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/worktree_gc.py tests/test_dwpc_worktree_gc_and_acceptance.py && ruff format --check scripts/worktree_gc.py tests/test_dwpc_worktree_gc_and_acceptance.py && mypy scripts/worktree_gc.py tests/test_dwpc_worktree_gc_and_acceptance.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/using-git-worktrees/SKILL.md && python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan --scenarios .devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/bdd_scenarios.md --tasks .devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/task_*.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dart-worktree-pool-codegen-and-deriveddata-hardening.xml tests/test_dwpc_dart_storage_and_bootstrap.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_dwpc_worker_pool_codegen_and_cleanup.py tests/test_dwpc_worktree_gc_and_acceptance.py` | exit 0; results build/test-results/dart-worktree-pool-codegen-and-deriveddata-hardening.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/worktree_gc.py` `L448-L596`, `L649-L801`; `scripts/_worktree_storage.py` `L65-L98`, `L596-L632`; `scripts/verify.sh` `L634-L645`)**:
  - `worktree_gc.py` already measures `free_before = int(shutil.disk_usage(repo).free)` and `free_after = int(shutil.disk_usage(repo).free)` (`L755`, `L776`) and classifies entries into `BRIDGE_SYMLINK_PROTECTED`, `GHOST_UNREGISTERED`, `MERGED_CLEAN`, `INACTIVE_UNMERGED`, and `DIRTY_PROTECTED`.
  - `_worktree_storage.py` defines `REGENERABLE_CACHE_NAMES` and `ACTIVE_LOCK_MARKERS`, and exposes `probe_active_writer_lock(src: Path) -> bool` (`_worktree_storage.py:596`, keyed by `src.name` through `ACTIVE_LOCK_MARKERS`).
- **New contract**:
  - Update `_prune_caches_unlocked` (`worktree_gc.py:448-484`) so before deleting `target = entry.path / cache_name`, it checks `_worktree_storage.probe_active_writer_lock(target)` and, when locked, appends `f"skipped:active_lock:{cache_name}"` and skips deletion (`DWPC-FR-02`).
  - Add `--prune-cache-dir` (`action="append"`, `default=[]`, `dest="prune_cache_dirs"`) to `_build_parser()` in `worktree_gc.py`. Before touching any repo, validate each requested name: strip whitespace; if empty, contains `"/"` or `"\\"`, in `{".", ".."}`, or `name not in _worktree_storage.REGENERABLE_CACHE_NAMES`, print clear error to `sys.stderr` and return exit code `2`.
  - Add optional `*, platform: str | None = None, derived_data_root: Path | None = None` keyword parameters to `main(argv: Sequence[str] | None = None, ...)` (also honoring `D3NEXUS_XCODE_DERIVED_DATA_DIR` env override when set) so tests can run Darwin `DerivedData` scenarios hermetically on any OS.
  - When `--prune-cache-dir` is non-empty (and `--prune-caches` or `--apply` is active, else `is_dry_run=True`), target `repo` (primary checkout) plus every existing `entry` whose bucket is `INACTIVE_UNMERGED` or `MERGED_CLEAN`, OR an idle pool slot (`SLOT_BRANCH_RE.search(entry.name)` and `not _has_live_heartbeat(repo, entry.path, now=...)` and not dirty on tracked files). Skip any `<checkout>/<cache_name>` that is git-tracked (`git ls-files -- <cache_name>` non-empty) or has an active writer lock (`_worktree_storage.probe_active_writer_lock(checkout / cache_name)` — record `"skipped:active_lock:<checkout_label>:<cache_name>"`), else record `"would_prune:<checkout_label>:<cache_name>"` in dry-run or remove and record `"pruned:<checkout_label>:<cache_name>"` in `named_cache_actions`.
  - Run `_worktree_storage.reap_orphaned_xcode_derived_data(repo, dry_run=not (not is_dry_run and ns.apply and ns.prune_caches), derived_data_root=eff_dd_root, platform=eff_platform)` *after* `apply_removals` (including when `MERGED_CLEAN` worktrees were just removed in the same `--apply --prune-caches` pass: also consider `DerivedData` entries pointing to any `entry.path` whose `"removed"` action succeeded even if filesystem metadata hasn't settled, though `git worktree remove` deletes `entry.path` synchronously so `not os.path.lexists(owner_wt)` is immediately `True`).
  - Include `"reclaimed_bytes": max(0, free_after - free_before)`, `"orphaned_derived_data": [dataclasses.asdict(e) for e in dd_entries]`, and `"named_cache_actions": named_actions` in each `repo_reports` dict, and print concise summary lines in `_print_text_report` when `orphaned_derived_data` or `named_cache_actions` is non-empty.
  - Update `skills/using-git-worktrees/SKILL.md` (`L130`, keeping `SKILL.md` concise and frontmatter strictly `name` + `description`) to note `--prune-cache-dir <name>` across primary + idle worktrees and automatic Darwin `.worktrees/*` Xcode `DerivedData` reaping under `--apply --prune-caches`.
  - Append Section `45` in `scripts/verify.sh` `SUITES`:
    - `("45", "pytest", "tests/test_dwpc_dart_storage_and_bootstrap.py", 15, False)`
    - `("45", "pytest", "tests/test_dwpc_clean_tree_and_headless_env.py", 15, True)`
    - `("45", "pytest", "tests/test_dwpc_worker_pool_codegen_and_cleanup.py", 15, False)`
    - `("45", "pytest", "tests/test_dwpc_worktree_gc_and_acceptance.py", 15, True)`

## Definition of Done

- [x] `scripts/worktree_gc.py` implements Darwin orphaned `DerivedData` dry-run/apply reaping (post-`apply_removals`) and `--prune-cache-dir` multi-clone CoW cache pruning with `reclaimed_bytes` reporting (V2, V5) — verified: 8/8 passed (V2), 43/43 passed (V5)
- [x] `skills/using-git-worktrees/SKILL.md` documents multi-clone CoW cache reclamation and `DerivedData` GC and passes `check_document.py` + `verify.sh --static-only` (V4) — verified: ruff, mypy, check_document.py, check_bdd_traceability.py plan (16/16), verify.sh --static-only exit 0 (V4)
- [x] `scripts/verify.sh` registers all 4 `tests/test_dwpc_*.py` suites under Section 45 and unified `build/test-results/dart-worktree-pool-codegen-and-deriveddata-hardening.xml` passes covering all 16 `DWPC-*` BDD scenarios (V2, V4, V5) — verified: 43/43 passed, 16/16 BDD scenarios covered (V2, V4, V5)
- [x] Existing `worktree_gc`, `verify.sh` flags, and doc/rule regression suites pass with zero regressions (V3) — verified: 31/31 passed (V3)

## Dependencies & Blockers

- Blocked by [Task 01](task_01_dart_storage_relink_mtime_and_warm_base.md), [Task 02](task_02_bootstrap_shell_headless_pager_and_gate4_clean_tree.md), and [Task 03](task_03_worker_pool_codegen_sync_and_slot_deriveddata_cleanup.md).

## References & Rollback

- Reference HLD: [dart_worktree_pool_codegen_and_deriveddata_hardening.md](../../epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md)
- Rollback: Revert changes to `scripts/worktree_gc.py`, `skills/using-git-worktrees/SKILL.md`, and `scripts/verify.sh`, and delete `tests/test_dwpc_worktree_gc_and_acceptance.py`.

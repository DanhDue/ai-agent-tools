---
id: "task_04_worktree_gc_pool_sweep_and_disk_guard"
status: "done"
priority: "high"
assignee: null
epic: "apfs_worktree_storage_optimization"
dueDate: null
created: "2026-11-29T14:00:00+07:00"
modified: "2026-11-29T12:21:38Z"
completedAt: "2026-11-29T12:21:38Z"
labels: ["architecture", "concurrency", "storage", "worktree"]
order: "a04"
review_tier: "full"
---

# Task 04: `d3nexus worktree-gc`, Pool Ghost Sweep, and Disk Guard

Epic: [apfs_worktree_storage_optimization](../../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)

## Requirement Analysis

Ship `scripts/worktree_gc.py` as `d3nexus worktree-gc`: a classifier for `.worktrees/*` that checks `is_symlink()` before anything else (`BRIDGE_SYMLINK_PROTECTED`, never traversed or mutated), then sorts directories into `GHOST_UNREGISTERED` (metadata-only or regenerable-cache-only), `MERGED_CLEAN`, `INACTIVE_UNMERGED`, and `DIRTY_PROTECTED`; read-only by default; under `--apply` removes only ghost and merged-clean worktrees plus merged `-slot-<N>` branches; under `--prune-caches` deletes only regenerable caches; re-classifies every entry under the pool state lock immediately before mutating it; scans sibling checkouts under `--all-repos`. Make `init_slots` enforce the disk guard, create `.metadata_never_index`, sweep ghosts, and publish `initializing` slot entries under the pool state lock before creating slots; make `cleanup_slots_report` restore verified IDE title noise on merged slots, evaluate and remove each slot under the pool state lock without `--force` unless work is explicitly discarded, and sweep ghosts; make the `init` CLI exit `3` on BLOCK; make `LifecycleRunner` halt Stage 3 with a `low_disk_space` checkpoint and a `blocker` pending decision, including when `init_slots` itself raises the BLOCK (spec §5.2, §7; observation `#2044`; Principal Review round 1 findings 1 and 8, round 2 findings 5 and 6; `[SE-01]`, `[SE-05]`, `[SE-06]`, `[SE-09]`, `[SE-16]`, `[SE-20]`, `[SE-26]`).

## Files

Allowed files:
- `scripts/worktree_gc.py` (new)
- `bin/d3nexus`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_awso_worktree_gc_and_disk_guard.py` (new)

Read-only context:
- `.devtool/epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md`
- `.devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md`
- `scripts/_worktree_storage.py` (new)
- `scripts/_state_envelope.py`
- `tests/test_rsdh_orchestration.py`
- `tests/test_fpg_runner_personas.py`
- `tests/test_lifecycle_runner.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The bridge check comes first because `Path.is_dir()` follows symlinks: `nexus/.worktrees/D3Nexus -> ../../D3Nexus` would otherwise be classified, sized, or pruned as if it were a `nexus` worktree, wiping the live hub's caches.
- Every destructive branch re-classifies its entry under the same lock the pool uses for slot state and relies on `git worktree remove` (no `--force`) refusing dirty trees, so a worktree that changes after the report is skipped, not deleted. The pool publishes a slot's heartbeat entry under that lock before `git worktree add` creates it, and never holds the lock across `git worktree add`, because a consumer `post-checkout` hook may itself take the state lock.
- The runner reuses `_halt_with_decision`, so a disk BLOCK reaches Role 1.0 exactly like a quota stop.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/worktree_gc.py` (new): `BUCKETS`, `PRUNABLE_CACHE_DIRS`, `LIVE_HEARTBEAT_WINDOW_SEC`, `SLOT_BRANCH_RE`, `WorktreeEntry`, `resolve_integration_ref`, `classify_entry`, `classify_worktrees`, `prune_caches`, `apply_removals`, `discover_repos`, `main`.
  - `bin/d3nexus` (56 lines): `SUBCOMMANDS` (`L11-L28`).
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (2533 lines): imports (`L29-L43`); `_pool_state_lock` (`L269-L276`); `init_slots` (`L752-L818`); `cleanup_slots_report` (`L1971-L2093`); CLI `init` (`L2370-L2382`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (4481 lines): kit loaders (`L49-L130`); `_halt_with_decision` (`L880-L910`); `_check_low_quota_stop` (`L1038-L1052`, placement pattern); `step_implementation` pool block (`L2897-L2967`, `init_slots` at `L2916`, wave loop at `L2925`).
  - `tests/test_awso_worktree_gc_and_disk_guard.py` (new): Tier C1 tests for the ten covered scenarios.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `tests/test_rsdh_orchestration.py`, `tests/test_ohk_worktree_and_pool.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_slqr_quality_plan_resolver.py` (lists `d3nexus` subcommands).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% of `scripts/worktree_gc.py` and of the changed lines in the pool and runner.

### BDD SCENARIOS

Covers: AWSO-HP-08, AWSO-HP-09, AWSO-EC-07, AWSO-EC-08, AWSO-ST-03, AWSO-ST-04, AWSO-ST-06, AWSO-ST-07, AWSO-AR-04, AWSO-FR-04

```gherkin
Scenario: [AWSO-HP-08] [Tier C - Integration] worktree-gc dry-run classifies the four worktree buckets with zero filesystem or git mutations
Given a repository on branch "main" whose ".worktrees/" holds "ghost_a" (unregistered, only ".devtool/epic/x/review_results.md" and ".DS_Store"), "merged_epic" (registered, branch merged into main, clean), "paused_epic" (registered, 1 unmerged commit, clean), and "dirty_epic" (registered, merged, with modified tracked "src/app.py")
When "d3nexus worktree-gc --repo-root <repo> --json" runs
Then the JSON reports "mode" "dry-run", an integer "free_bytes_before" greater than 0, and buckets "GHOST_UNREGISTERED" for ghost_a, "MERGED_CLEAN" for merged_epic, "INACTIVE_UNMERGED" for paused_epic, and "DIRTY_PROTECTED" for dirty_epic
And the sorted recursive listing of ".worktrees/", "git worktree list --porcelain", and "git branch --list" are byte-identical before and after the run

Scenario: [AWSO-HP-09] [Tier C - Integration] worktree-gc --apply removes only ghost and merged-clean worktrees plus merged slot branches
Given the AWSO-HP-08 fixture plus "demo-slot-1", registered on branch "epic/demo-slot-1", merged into main, and dirty only by a ".vscode/settings.json" edit that changes "window.title"
When "d3nexus worktree-gc --repo-root <repo> --apply --json" runs
Then it exits 0, ".worktrees/ghost_a", ".worktrees/merged_epic", and ".worktrees/demo-slot-1" no longer exist, "git branch --list epic/demo-slot-1" prints nothing, and the branch of merged_epic still exists
And ".worktrees/paused_epic" and ".worktrees/dirty_epic" remain with the "src/app.py" modification intact, and "git worktree list --porcelain" no longer lists any removed path

Scenario: [AWSO-EC-07] [Tier C - Integration] worktree-gc --prune-caches removes only regenerable caches and honours --dry-run
Given an INACTIVE_UNMERGED worktree "paused_epic" with a real ".venv/lib/x.py", "target/debug/a", ".pytest_cache/v", a ".mypy_cache" symlink to an outside directory holding "keep.txt", a git-tracked "build/README.md", and a committed "src/app.py"
When "d3nexus worktree-gc --repo-root <repo> --prune-caches --dry-run --json" runs and then "d3nexus worktree-gc --repo-root <repo> --prune-caches --json" runs
Then the first run changes nothing and lists ".venv", "target", ".pytest_cache", and ".mypy_cache" as would-prune actions for paused_epic
And the second run removes ".venv", "target", and ".pytest_cache", unlinks ".mypy_cache" while "<outside>/keep.txt" still exists, keeps "build/README.md" and "src/app.py", keeps paused_epic registered with an unchanged branch tip SHA, and reports integer "free_bytes_before" and "free_bytes_after"

Scenario: [AWSO-EC-08] [Tier C - Integration] worktree-gc --all-repos scans only git checkouts with .worktrees and recognises metadata-only and regenerable-cache-only ghosts
Given a workspace root holding "repo_a" (git; a ".worktrees/.metadata_never_index" file; unregistered "g1" containing only ".metadata_never_index" and an empty "nested/" directory; unregistered "g2" shaped like a D3Nexus leftover holding only "apps/learning-web/.astro/types.d.ts" and "apps/learning-web/node_modules/.vite/deps/x.js"), "repo_b" (git, no ".worktrees"), and "notes" (a plain directory, not git)
When "d3nexus worktree-gc --all-repos --workspace-root <ws> --json" runs
Then it exits 0, the JSON holds exactly one repo entry whose repo_root ends with "repo_a", "g1" is "GHOST_UNREGISTERED" with reason "metadata_only", "g2" is "GHOST_UNREGISTERED" with reason "regenerable_cache_only", and no entry is named ".metadata_never_index"

Scenario: [AWSO-ST-03] [Tier C - Integration] cleanup_slots_report restores verified IDE title noise on merged slots but preserves real edits
Given slot 1, merged into the epic branch and dirty only by a ".vscode/settings.json" edit that changes "window.title" and "workbench.colorCustomizations", slot 2, merged and dirty by a ".vscode/settings.json" edit that changes only "editor.tabSize", and slot 3, merged and dirty by a "window.title" change plus " M src/app.py"
When cleanup_slots_report(repo, epic_dir, epic_slug, pool_size=3) runs
Then "removed" contains "epic/<slug>-slot-1", "preserved_dirty" equals ["epic/<slug>-slot-2", "epic/<slug>-slot-3"], and the slot 1 directory no longer exists
And slot 2 and slot 3 keep their modified ".vscode/settings.json" bytes and slot 3 keeps its "src/app.py" modification

Scenario: [AWSO-ST-04] [Tier C - Integration] init_slots sweeps a ghost occupying the slot path before creating the real slot worktree
Given ".worktrees/<epic>-slot-1" exists unregistered and holds only ".devtool/features/done/", and ".worktrees/" has no ".metadata_never_index"
When "manage_worker_pool.py init <epic> --pool-size 1" runs
Then it exits 0, "git worktree list --porcelain" lists "<epic>-slot-1" on branch "refs/heads/epic/<slug>-slot-1", the slot holds the tracked "README.md", ".worktrees/<epic>-slot-1/.devtool/features/done" does not exist, and ".worktrees/.metadata_never_index" exists

Scenario: [AWSO-ST-06] [Tier C - Integration] worktree-gc revalidates each worktree immediately before mutating it
Given a classification taken by classify_worktrees where "merged_epic" is "MERGED_CLEAN" and "paused_epic" is "INACTIVE_UNMERGED" with a "target/debug/a" cache
When, after classification, "merged_epic" gains a modified tracked "src/app.py" and "paused_epic" gains a heartbeat slot entry with status "working" pointing at it, and apply_removals and prune_caches then run on the stale entries with dry_run False
Then "merged_epic" still exists with its modification, "paused_epic/target/debug/a" still exists, and both entries record the action "skipped:changed_since_classification"

Scenario: [AWSO-ST-07] [Tier C - Integration] Pool slot creation and cleanup are serialized with worktree-gc and never force-remove a late-edited slot
Given a repository on "main" with no ".devtool/state/*.heartbeat.json" file, an epic "demo" whose branch "epic/demo" equals the tip of main, and manage_worker_pool.link_shared_caches patched to run classify_worktrees and then apply_removals with dry_run False for the repository before delegating
When init_slots(repo, "demo", "demo", pool_size=1) runs
Then the patched classification reports "demo-slot-1" as "DIRTY_PROTECTED" with reason "live_heartbeat", and afterwards "demo-slot-1" is a registered worktree holding the tracked "README.md" whose heartbeat slot "slot-1" has status "idle"
When "git worktree remove" is intercepted so that it first modifies the slot's tracked "README.md", and cleanup_slots_report(repo, "demo", "demo", pool_size=1) runs on the merged, clean slot
Then the intercepted argv contains no "--force", "preserved_dirty" contains "epic/demo-slot-1", and the slot keeps its "README.md" modification
And a second cleanup_slots_report with discard_unmerged True passes "--force" to "git worktree remove"

Scenario: [AWSO-AR-04] [Tier C - Integration] worktree-gc checks symlinks first, never traverses bridge symlinks, and never deletes protected worktrees
Given (a) unregistered ".worktrees/scratch" holding the user file "notes.txt", (b) registered merged "untracked_epic" holding an untracked, non-ignored "tests/new_test.py", (c) registered merged "demo-slot-2" whose ".devtool/state/demo.heartbeat.json" slot "slot-2" has status "working" and a path equal to it, and (d) ".worktrees/Hub", a symlink to "../../Hub", a sibling git repository holding "target/debug/app.bin" and its own unregistered ".worktrees/old" ghost
When "d3nexus worktree-gc --repo-root <repo> --apply --prune-caches --json" runs
Then (a), (b), and (c) still exist with their files and are "DIRTY_PROTECTED" with reasons "unexpected_files", "uncommitted_changes", and "live_heartbeat" respectively
And (d) is "BRIDGE_SYMLINK_PROTECTED" with reason "symlink" and a null "logical_bytes", ".worktrees/Hub" still points to "../../Hub", and the sibling repository's "target/debug/app.bin" and ".worktrees/old" still exist

Scenario: [AWSO-FR-04] [Tier C - Integration] Disk BLOCK halts pool init and the lifecycle runner with a remediation decision, including a BLOCK raised inside init_slots, while WARN continues
Given an epic fixture packaged for Stage 3
When "manage_worker_pool.py init <epic> --pool-size 1" and LifecycleRunner.step_implementation() run (a) with D3NEXUS_DISK_MIN_GB "1000000", and (b) with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "1000000"
Then under (a) init exits 3, creates no "<epic>-slot-1", and prints "d3nexus worktree-gc --all-repos --apply --prune-caches"
And under (a) step_implementation returns False with state.halt_reason "LOW_DISK_SPACE", heartbeat checkpoint event "low_disk_space", and a pending decision of kind "blocker" whose reason contains "d3nexus worktree-gc --all-repos --apply --prune-caches" and "d3nexus clean-cache"
And under (b) init exits 0, creates "<epic>-slot-1", and prints a line containing "WARN"
And (c) with D3NEXUS_DISK_MIN_GB "5", D3NEXUS_DISK_WARN_GB "15", and _worktree_storage.check_disk_budget patched to measure 20 GiB free on its first call and 1 GiB on every later call, step_implementation returns False with state.halt_reason "LOW_DISK_SPACE", checkpoint event "low_disk_space", a "blocker" pending decision whose reason contains "during worker pool init", and no "<epic>-slot-1"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_worktree_gc_and_disk_guard.py::test_awso_hp_08_dry_run_classifies_four_buckets` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_worktree_gc_and_disk_guard.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_rsdh_orchestration.py tests/test_ohk_worktree_and_pool.py tests/test_trc_worker_pool_triage.py tests/test_plq_worker_pool_polyglot.py tests/test_fpg_runner_personas.py tests/test_fpg_checkpoint_and_briefs.py tests/test_slqr_quality_plan_resolver.py && python3 -m unittest tests/test_lifecycle_runner.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/worktree_gc.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_awso_worktree_gc_and_disk_guard.py bin/d3nexus && ruff format --check scripts/worktree_gc.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_awso_worktree_gc_and_disk_guard.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/worktree_gc.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_awso_worktree_gc_and_disk_guard.py --ignore-missing-imports --follow-imports=silent && mypy --strict scripts/worktree_gc.py --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_worktree_gc_and_disk_guard.py --junitxml=build/test-results/awso_task_04.xml` | exit 0; results build/test-results/awso_task_04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`manage_worker_pool.py` `L29-L43`, `L269-L276`, `L752-L818`, `L1971-L2093`, `L2370-L2382`)**: `KIT_SCRIPTS_DIR = REPO_ROOT / "scripts"` is on `sys.path` before the registry import; `_pool_state_lock(repo_root)` uses `_state_envelope._state_lock((repo_root / ".devtool").resolve())` and falls back to `.devtool/.memory.lock`; `init_slots` skips `git worktree add` when `slot_path.is_dir()`; `cleanup_slots_report` marks a slot dirty when `git status --porcelain` fails or prints anything, preserves dirty or unmerged slots, otherwise runs `git worktree remove --force` (`L2042`, after the status check at `L2020`) and `git branch -D`, and returns `{"ok", "removed", "preserved_dirty", "preserved_unmerged"}`; `init_slots` runs `git worktree add` (`L794`) before its only `_emit_pool_heartbeat` call (`L809`); `_emit_pool_heartbeat` writes through `_state_envelope.update_epic_heartbeat`, and the call sites at `L1384-L1391` and `L1486-L1491` already run it inside `_pool_state_lock` (the lock is reentrant per thread); no kit, `D3Nexus`, `nexus`, or `lyrics-sync` checkout has a `.gitmodules` file (so non-forced removal is not blocked by submodules); the `init` CLI returns `0`. `tests/test_rsdh_orchestration.py` (`L889-L936`) patches `git status --porcelain` to fail and requires the slot to stay in `preserved_dirty`.
- **Source (`lifecycle_runner.py` `L49-L130`, `L880-L910`, `L2916`, `L2925`)**: `_load_kit_module(name, rel_path)` loads kit scripts by path; `_halt_with_decision(*, halt_reason, checkpoint_event, decision_kind, decision_reason, persona="orchestrator", wave=None, tasks_in_flight=None)` writes the checkpoint through `_state_envelope().update_epic_checkpoint` (no event whitelist), records the pending decision, sets `HALTED`, and saves; `step_implementation` calls `pool_mod.init_slots(...)` at `L2916` and loops waves from `L2925`.
- **Source (`bin/d3nexus` `L11-L28`)**: `SUBCOMMANDS` maps names to kit scripts; the file lints clean but is not `ruff format`-clean, so this task adds one dict line and does not reformat it.
- **Source (measured 2026-11-29)**: `git worktree remove <path>` without `--force` succeeds when only ignored files (caches) remain and refuses modified or untracked files.
- **New contract — `scripts/worktree_gc.py`** (stdlib, `_worktree_storage`, and `_state_envelope`, imported after inserting `Path(__file__).resolve().parent` into `sys.path` when absent):
  - `BUCKETS = ("BRIDGE_SYMLINK_PROTECTED", "GHOST_UNREGISTERED", "MERGED_CLEAN", "INACTIVE_UNMERGED", "DIRTY_PROTECTED")`; `PRUNABLE_CACHE_DIRS = _worktree_storage.RECLAIMABLE_CACHE_DIRS`; `LIVE_HEARTBEAT_WINDOW_SEC = 6 * 3600`; `SLOT_BRANCH_RE = re.compile(r"-slot-\d+$")`.
  - `@dataclass class WorktreeEntry: name: str; path: Path; bucket: str; reason: str; registered: bool; branch: str | None; head: str | None; logical_bytes: int | None = None; actions: list[str] = field(default_factory=list)`.
  - `resolve_integration_ref(repo_root, base) -> str`: `base` when given, else the first of `develop`, `main`, `master` existing as `refs/heads/<name>`, else `HEAD`.
  - `classify_entry(repo_root, child, *, registered: dict[Path, tuple[str | None, str | None]] | None, integration_ref, now, with_sizes) -> WorktreeEntry`, in this order: (1) `child.is_symlink()` → `BRIDGE_SYMLINK_PROTECTED` / `symlink`, `logical_bytes=None`, nothing under it is read or run; (2) registration unknown (`None`) → `DIRTY_PROTECTED` / `unexpected_files`; (3) unregistered → `GHOST_UNREGISTERED` with `_worktree_storage.ghost_reason(child)` (`metadata_only` or `regenerable_cache_only`) when not `None`, else `DIRTY_PROTECTED` / `unexpected_files`; (4) live heartbeat (`[SE-01]`: any `<repo_root>/.devtool/state/*.heartbeat.json` `slots` entry with status `working`, `review`, or `initializing` whose `path` resolves to the worktree, or the heartbeat whose stem equals the worktree name minus any `-slot-<N>` suffix, `-` and `_` equal, with `updated_at` parsed by `datetime.fromisoformat` within `LIVE_HEARTBEAT_WINDOW_SEC` of `now`) → `DIRTY_PROTECTED` / `live_heartbeat`; (5) `git status --porcelain` failing or printing anything other than nothing or exactly `" M .vscode/settings.json"` → `DIRTY_PROTECTED` / `uncommitted_changes`; (6) `HEAD` an ancestor of the integration ref (`git merge-base --is-ancestor`) → `MERGED_CLEAN` / `merged_clean` (or `merged_ide_title_noise` when the status was the settings line); (7) else `INACTIVE_UNMERGED` / `unmerged_commits`. `logical_bytes` is an `lstat` walk without following symlinks, only when `with_sizes` and never for bucket 1.
  - `classify_worktrees(repo_root, *, base_ref=None, now=None, with_sizes=False) -> list[WorktreeEntry]`: sorted children of `<repo_root>/.worktrees`; a child that is neither a symlink nor a directory (for example `.metadata_never_index`) is skipped; registration from `_worktree_storage.list_registered_worktrees` plus `HEAD`/`branch` from `git worktree list --porcelain`.
  - `prune_caches(repo_root, entry, *, dry_run) -> None`, only for `INACTIVE_UNMERGED`: unless `dry_run`, first re-classify the entry (`classify_entry`) and require the same bucket, reason, and `head`, else append `skipped:changed_since_classification` and stop; for each `PRUNABLE_CACHE_DIRS` name at the worktree top level, skip it when `git ls-files -- <name>` prints anything; a symlink is unlinked (its target untouched); a directory is removed with `shutil.rmtree`; append `would_prune:<name>`, `pruned:<name>`, or `failed:prune:<name>:<error>`.
  - `apply_removals(repo_root, entries, *, dry_run) -> None`: dry runs append `would_remove` to `GHOST_UNREGISTERED` and `MERGED_CLEAN` entries. Otherwise, per entry, re-classify and require the same bucket, reason, and `head` (else `skipped:changed_since_classification`); `GHOST_UNREGISTERED` → `shutil.rmtree` → `removed`; `MERGED_CLEAN` → for `merged_ide_title_noise` require `_worktree_storage.restore_ide_title_noise` to return `True`, then `git worktree remove <path>` (no `--force`) → `removed`, and when the branch matches `SLOT_BRANCH_RE`, re-check ancestry and run `git branch -D <branch>` → `branch_deleted:<branch>`; failures append `failed:<detail>`; finally `git worktree prune`. `BRIDGE_SYMLINK_PROTECTED`, `INACTIVE_UNMERGED`, and `DIRTY_PROTECTED` entries are never removed.
  - All mutations for one repository run inside `_state_envelope._state_lock((repo_root / ".devtool").resolve())`.
  - `discover_repos(workspace_root) -> list[Path]`: sorted immediate children that are not symlinks, hold a `.git` entry, and hold a `.worktrees` directory.
  - CLI: mutually exclusive `--repo-root PATH` / `--all-repos`; `--workspace-root PATH` (default: parent of the main checkout of the current directory); `--base REF`; `--dry-run`; `--apply`; `--prune-caches`; `--json`. Without `--apply` or `--prune-caches`, or with `--dry-run`, nothing on disk or in git changes and `.metadata_never_index` is not created. `mode` is `"dry-run"`, `"apply"`, `"prune-caches"`, or `"apply+prune-caches"` (a dry run with flags reports `"dry-run"`). A mutating run calls `ensure_worktrees_spotlight_noindex` per repository. JSON: `{"mode": str, "repos": [{"repo_root", "integration_ref", "free_bytes_before", "free_bytes_after", "entries": [{"name", "path", "bucket", "reason", "registered", "branch", "logical_bytes", "actions"}]}]}` with `free_bytes_*` from `shutil.disk_usage(repo_root).free`. Text output: one line per entry (`bucket name reason size`) and free space before and after. Exit `0`, or `1` when any action starts with `failed:`; argparse errors exit `2`.
- **New contract — `bin/d3nexus`**: add `"worktree-gc": "scripts/worktree_gc.py",` after `"sync-status"`; nothing else changes.
- **New contract — `manage_worker_pool.py`**:
  - `import _worktree_storage as _ws  # noqa: E402` beside the existing kit imports.
  - `init_slots`, right after resolving `repo_root` / `main_wt`: `budget = _ws.check_disk_budget(repo_root)`; BLOCK → `raise _ws.DiskBudgetError(budget)` before any write; WARN → `print(budget.message, file=sys.stderr)`; then `_ws.ensure_worktrees_spotlight_noindex(repo_root / ".worktrees")`; then, inside one `with _pool_state_lock(repo_root):` block, `_ws.sweep_ghost_worktrees(repo_root)` (`[SE-09]`) followed by `_emit_pool_heartbeat(..., slot_updates=<every slot with status "initializing", its branch, path, task_id None, and default counters>, last_event=f"Initializing {pool_size} worker slots")` — all before the slot loop (`[SE-26]`). The slot loop (`git worktree add`, which may run consumer `post-checkout` hooks, and `link_shared_caches`) runs outside the lock; the existing final `_emit_pool_heartbeat` with status `"idle"` runs inside `with _pool_state_lock(repo_root):`. A `worktree-gc` pass that re-classifies under the lock therefore sees either no slot directory or a slot entry with a live status.
  - CLI `init`: `except _ws.DiskBudgetError as exc: print(str(exc), file=sys.stderr); return 3`.
  - `cleanup_slots_report`: keep the `git status --porcelain` result; when the slot is dirty, merged (`not unmerged`), the status exited `0`, and its non-empty lines equal exactly `[" M .vscode/settings.json"]`, treat it as clean only if `_ws.restore_ide_title_noise(wt_path)` returns `True`. A failed status stays fail-closed. For each candidate, the status check, the IDE-noise restore, the ancestry check, and the removal run inside one `with _pool_state_lock(repo_root):` block, immediately before `git worktree remove` (`[SE-26]`); `git worktree remove` passes `--force` only when `discard_unmerged` is `True`, so git refuses modified or untracked files that appear after the check and the slot goes to `preserved_dirty` through the existing failure path; `git branch -D` is unchanged. After the final `git worktree prune`, `ghosts_removed = _ws.sweep_ghost_worktrees(repo_root)` and the returned dict gains `"ghosts_removed"`; `"ok"` keeps its meaning.
- **New contract — `lifecycle_runner.py`**:
  - `def _worktree_storage() -> Any: return _load_kit_module("_worktree_storage", "scripts/_worktree_storage.py")` beside the other loaders.
  - `def _halt_low_disk(self, budget: Any, *, wave: int | None = None, context: str) -> None`: `self._halt_with_decision(halt_reason="LOW_DISK_SPACE", checkpoint_event="low_disk_space", decision_kind="blocker", decision_reason=f"{budget.message} ({context})", wave=wave)`.
  - `def _check_disk_budget_stop(self, *, wave: int | None = None, context: str = "before worker pool init") -> bool`: `budget = _worktree_storage().check_disk_budget(self.root)`; WARN → `print(f"⚠️ {budget.message}")` and `False`; OK → `False`; BLOCK → `self._halt_low_disk(budget, wave=wave, context=context)` and `True`.
  - `step_implementation`: `if self._check_disk_budget_stop(): return False` immediately before `pool_mod.init_slots(` (`L2916`); the `init_slots(...)` call is wrapped in `try: ... except _worktree_storage().DiskBudgetError as exc: self._halt_low_disk(exc.budget, context="during worker pool init"); return False`, because free space can fall between the two checks (`[SE-26]`; the runner and the pool both resolve the class through `sys.modules["_worktree_storage"]`, so it is one class); and `if self._check_disk_budget_stop(wave=wave_num, context=f"before wave {wave_num}"): return False` first in the wave loop (`L2925`).
- **New contract — tests**: each docstring starts with its bracketed scenario ID; git runs with `GIT_CONFIG_GLOBAL=/dev/null` in `tmp_path`; worktrees come from `git worktree add`; heartbeats are JSON under `<repo>/.devtool/state/`; the CLI runs as `sys.executable bin/d3nexus worktree-gc ...`; `D3NEXUS_DISK_MIN_GB` / `D3NEXUS_DISK_WARN_GB` are explicit; ST-06 calls `classify_worktrees`, mutates the fixture, then calls `apply_removals` / `prune_caches` in-process; ST-07 patches `manage_worker_pool.link_shared_caches` with a wrapper that calls `worktree_gc.classify_worktrees` and `apply_removals` inline before delegating, and intercepts `git worktree remove` by wrapping `manage_worker_pool.subprocess.run`; FR-04(c) patches `_worktree_storage.check_disk_budget` with a wrapper that injects a two-step `disk_usage`; FR-04 builds the Stage 3 runner fixture as `tests/test_fpg_runner_personas.py` does and reads the checkpoint and pending decision back through `_state_envelope`.

## Definition of Done

- [x] `d3nexus worktree-gc` checks symlinks first, classifies the five buckets, is read-only by default, revalidates before every mutation, and removes or prunes only what the contract allows (V2, V5) — exit 0, 19 passed
- [x] `init_slots` enforces the disk guard, creates `.metadata_never_index`, sweeps ghosts, and publishes `initializing` slot entries under the pool state lock before slot creation; `init` exits 3 on BLOCK (V2, V3) — exit 0, 19 passed + 170 pytest + 28 unittest passed
- [x] `cleanup_slots_report` restores verified IDE title noise only on merged slots with a successful status, stays fail-closed otherwise, evaluates and removes each slot under the pool state lock without `--force` unless `discard_unmerged`, and reports `ghosts_removed` (V2, V3) — exit 0, 19 passed + 170 pytest + 28 unittest passed
- [x] `LifecycleRunner` halts with `LOW_DISK_SPACE`, checkpoint `low_disk_space`, and a `blocker` pending decision on BLOCK — including a BLOCK raised inside `init_slots` — and continues on WARN (V2, V3) — exit 0, 19 passed + 170 pytest + 28 unittest passed
- [x] All ten assigned scenarios pass with JUnit XML at `build/test-results/awso_task_04.xml` (V2, V5) — exit 0, 10/10 scenarios in JUnit XML
- [x] `ruff`, `mypy`, and `mypy --strict scripts/worktree_gc.py` pass across all Allowed files (V4) — exit 0, ruff + format + mypy 11 files + strict clean

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md) (`check_disk_budget`, `DiskBudgetError`, `ghost_reason`, and the IDE-noise helper must exist).

## References & Rollback

- Reference HLD: [apfs_worktree_storage_optimization.md](../../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)
- Rollback: revert `bin/d3nexus`, `manage_worker_pool.py`, and `lifecycle_runner.py`; delete `scripts/worktree_gc.py` and `tests/test_awso_worktree_gc_and_disk_guard.py`.

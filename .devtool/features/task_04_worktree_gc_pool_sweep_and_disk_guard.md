---
id: "task_04_worktree_gc_pool_sweep_and_disk_guard"
status: "todo"
priority: "high"
assignee: null
epic: "apfs_worktree_storage_optimization"
dueDate: null
created: "2026-11-29T14:00:00+07:00"
modified: "2026-11-29T07:00:00Z"
completedAt: null
labels: ["architecture", "concurrency", "storage", "worktree"]
order: "a04"
review_tier: "full"
---

# Task 04: `d3nexus worktree-gc`, Pool Ghost Sweep, and Disk Guard

Epic: [apfs_worktree_storage_optimization](../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)

## Requirement Analysis

Ship `scripts/worktree_gc.py` as `d3nexus worktree-gc`: a four-bucket classifier for `.worktrees/*` (`GHOST_UNREGISTERED`, `MERGED_CLEAN`, `INACTIVE_UNMERGED`, `DIRTY_PROTECTED`) that is read-only by default, removes only ghost and merged-clean worktrees plus merged `-slot-<N>` branches under `--apply`, deletes only regenerable caches under `--prune-caches`, and scans sibling checkouts under `--all-repos`. Make `init_slots` enforce the disk guard, create `.metadata_never_index`, and sweep ghosts before creating slots; make `cleanup_slots_report` restore IDE title noise on merged slots and sweep ghosts; make the `init` CLI exit `3` on BLOCK; and make `LifecycleRunner` halt Stage 3 with a `low_disk_space` checkpoint and a `blocker` pending decision (spec §5.2, §7; defect 6; `[SE-01]`, `[SE-05]`, `[SE-06]`, `[SE-09]`).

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
- Every destructive branch re-checks its precondition immediately before acting, and anything the classifier cannot prove safe lands in `DIRTY_PROTECTED`.
- The runner reuses `_halt_with_decision`, so a disk BLOCK looks exactly like a quota stop to Role 1.0: a checkpoint, a pending decision with recovery commands, and a clean halt.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/worktree_gc.py` (new): `BUCKETS`, `PRUNABLE_CACHE_DIRS`, `LIVE_HEARTBEAT_WINDOW_SEC`, `WorktreeEntry`, `resolve_integration_ref`, `classify_worktrees`, `prune_caches`, `apply_removals`, `discover_repos`, `main`.
  - `bin/d3nexus` (56 lines): `SUBCOMMANDS` (`L11-L28`) gains `"worktree-gc": "scripts/worktree_gc.py"`.
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (2533 lines): imports (`L29-L43`); `init_slots` (`L752-L818`); `cleanup_slots_report` (`L1971-L2093`); CLI `init` branch (`L2370-L2382`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (4481 lines): kit module loaders (`L49-L130`); `_halt_with_decision` (`L880-L910`); `_check_low_quota_stop` (`L1038-L1052`, placement pattern); `step_implementation` pool block (`L2897-L2967`, `init_slots` call at `L2916`, wave loop at `L2925`).
  - `tests/test_awso_worktree_gc_and_disk_guard.py` (new): Tier C1 tests for the eight covered scenarios.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `tests/test_rsdh_orchestration.py`, `tests/test_ohk_worktree_and_pool.py`, `tests/test_trc_worker_pool_triage.py`, `tests/test_plq_worker_pool_polyglot.py`, `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_slqr_quality_plan_resolver.py` (lists `d3nexus` subcommands).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% of `scripts/worktree_gc.py` and of the changed lines in the pool and runner.

### BDD SCENARIOS

Covers: AWSO-HP-08, AWSO-HP-09, AWSO-EC-07, AWSO-EC-08, AWSO-ST-03, AWSO-ST-04, AWSO-AR-04, AWSO-FR-04

```gherkin
Scenario: [AWSO-HP-08] [Tier C - Integration] worktree-gc dry-run classifies all four buckets with zero filesystem or git mutations
Given a repository on branch "main" whose ".worktrees/" holds "ghost_a" (unregistered, only ".devtool/epic/x/review_results.md" and ".DS_Store"), "merged_epic" (registered, branch merged into main, clean), "paused_epic" (registered, 1 unmerged commit, clean), and "dirty_epic" (registered, merged, with modified tracked "src/app.py")
When "d3nexus worktree-gc --repo-root <repo> --json" runs
Then the JSON reports "mode" "dry-run", an integer "free_bytes_before" greater than 0, and buckets "GHOST_UNREGISTERED" for ghost_a, "MERGED_CLEAN" for merged_epic, "INACTIVE_UNMERGED" for paused_epic, and "DIRTY_PROTECTED" for dirty_epic
And the sorted recursive listing of ".worktrees/", "git worktree list --porcelain", and "git branch --list" are byte-identical before and after the run

Scenario: [AWSO-HP-09] [Tier C - Integration] worktree-gc --apply removes only ghost and merged-clean worktrees plus merged slot branches
Given the AWSO-HP-08 fixture plus "demo-slot-1", registered on branch "epic/demo-slot-1", merged into main, and dirty only by " M .vscode/settings.json"
When "d3nexus worktree-gc --repo-root <repo> --apply --json" runs
Then it exits 0, ".worktrees/ghost_a", ".worktrees/merged_epic", and ".worktrees/demo-slot-1" no longer exist, "git branch --list epic/demo-slot-1" prints nothing, and the branch of merged_epic still exists
And ".worktrees/paused_epic" and ".worktrees/dirty_epic" remain with the "src/app.py" modification intact, and "git worktree list --porcelain" no longer lists any removed path

Scenario: [AWSO-EC-07] [Tier C - Integration] worktree-gc --prune-caches removes only regenerable caches and honours --dry-run
Given an INACTIVE_UNMERGED worktree "paused_epic" with a real ".venv/lib/x.py", "target/debug/a", ".pytest_cache/v", a ".mypy_cache" symlink to an outside directory holding "keep.txt", a git-tracked "build/README.md", and a committed "src/app.py"
When "d3nexus worktree-gc --repo-root <repo> --prune-caches --dry-run --json" runs and then "d3nexus worktree-gc --repo-root <repo> --prune-caches --json" runs
Then the first run changes nothing and lists ".venv", "target", ".pytest_cache", and ".mypy_cache" as would-prune actions for paused_epic
And the second run removes ".venv", "target", and ".pytest_cache", unlinks ".mypy_cache" while "<outside>/keep.txt" still exists, keeps "build/README.md" and "src/app.py", keeps paused_epic registered with an unchanged branch tip SHA, and reports integer "free_bytes_before" and "free_bytes_after"

Scenario: [AWSO-EC-08] [Tier C - Integration] worktree-gc --all-repos scans only git checkouts with .worktrees and treats metadata-only trees as ghosts
Given a workspace root holding "repo_a" (git, ".worktrees/.metadata_never_index" file plus unregistered "g1" containing only ".metadata_never_index" and an empty "nested/" directory), "repo_b" (git, no ".worktrees"), and "notes" (a plain directory, not git)
When "d3nexus worktree-gc --all-repos --workspace-root <ws> --json" runs
Then it exits 0, the JSON holds exactly one repo entry whose repo_root ends with "repo_a", "g1" is listed as "GHOST_UNREGISTERED", and no entry is named ".metadata_never_index"

Scenario: [AWSO-ST-03] [Tier C - Integration] cleanup_slots_report restores IDE title noise on merged slots but preserves real edits
Given slot 1, merged into the epic branch and dirty only by " M .vscode/settings.json", and slot 2, merged but dirty by " M .vscode/settings.json" and " M src/app.py"
When cleanup_slots_report(repo, epic_dir, epic_slug, pool_size=2) runs
Then "removed" contains "epic/<slug>-slot-1", "preserved_dirty" equals ["epic/<slug>-slot-2"], and the slot 1 directory no longer exists
And slot 2 ".vscode/settings.json" and "src/app.py" keep their modified bytes

Scenario: [AWSO-ST-04] [Tier C - Integration] init_slots sweeps a ghost occupying the slot path before creating the real slot worktree
Given ".worktrees/<epic>-slot-1" exists unregistered and holds only ".devtool/features/done/", and ".worktrees/" has no ".metadata_never_index"
When "manage_worker_pool.py init <epic> --pool-size 1" runs
Then it exits 0, "git worktree list --porcelain" lists "<epic>-slot-1" on branch "refs/heads/epic/<slug>-slot-1", the slot holds the tracked "README.md", ".worktrees/<epic>-slot-1/.devtool/features/done" does not exist, and ".worktrees/.metadata_never_index" exists

Scenario: [AWSO-AR-04] [Tier C - Integration] worktree-gc never deletes protected worktrees and never follows symlinked entries
Given (a) unregistered ".worktrees/scratch" holding the user file "notes.txt", (b) registered merged "untracked_epic" holding an untracked, non-ignored "tests/new_test.py", (c) registered merged "demo-slot-2" whose ".devtool/state/demo.heartbeat.json" slot "slot-2" has status "working" and a path equal to it, and (d) ".worktrees/link", a symlink to an outside directory holding "keep.txt"
When "d3nexus worktree-gc --repo-root <repo> --apply --prune-caches --json" runs
Then all four paths and their files still exist and "<outside>/keep.txt" still exists
And the JSON classifies (a), (b), (c), and (d) as "DIRTY_PROTECTED" with reasons "unexpected_files", "uncommitted_changes", "live_heartbeat", and "symlink" respectively

Scenario: [AWSO-FR-04] [Tier C - Integration] Disk BLOCK halts pool init and the lifecycle runner with a remediation decision, while WARN continues
Given an epic fixture packaged for Stage 3
When "manage_worker_pool.py init <epic> --pool-size 1" and LifecycleRunner.step_implementation() run (a) with D3NEXUS_DISK_MIN_GB "1000000", and (b) with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "1000000"
Then under (a) init exits 3, creates no "<epic>-slot-1", and prints "d3nexus worktree-gc --all-repos --apply --prune-caches"
And under (a) step_implementation returns False with state.halt_reason "LOW_DISK_SPACE", heartbeat checkpoint event "low_disk_space", and a pending decision of kind "blocker" whose reason contains "d3nexus worktree-gc --all-repos --apply --prune-caches" and "d3nexus clean-cache"
And under (b) init exits 0, creates "<epic>-slot-1", and prints a line containing "WARN"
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

- **Source (`manage_worker_pool.py` `L29-L43`, `L752-L818`, `L1971-L2093`, `L2370-L2382`)**: `KIT_SCRIPTS_DIR = REPO_ROOT / "scripts"` is already on `sys.path` before the registry import; `init_slots` resolves `(repo_root, default_wt)` and skips `git worktree add` when `slot_path.is_dir()`; `cleanup_slots_report` marks a slot dirty when `git status --porcelain` fails or prints anything, preserves dirty or unmerged slots, otherwise runs `git worktree remove --force` and `git branch -D`, and returns `{"ok", "removed", "preserved_dirty", "preserved_unmerged"}`; the `init` CLI prints the created paths and returns `0`. `tests/test_rsdh_orchestration.py` (`L889-L936`) patches `git status --porcelain` to fail and requires the slot to stay in `preserved_dirty`.
- **Source (`lifecycle_runner.py` `L49-L130`, `L880-L910`, `L2916`, `L2925`)**: `_load_kit_module(name, rel_path)` loads kit scripts by path; `_halt_with_decision(*, halt_reason, checkpoint_event, decision_kind, decision_reason, persona="orchestrator", wave=None, tasks_in_flight=None)` writes the checkpoint through `_state_envelope().update_epic_checkpoint` (no event whitelist), records the pending decision, sets `state.active_stage = HALTED`, and saves; `step_implementation` calls `pool_mod.init_slots(...)` at `L2916` and iterates waves from `L2925`.
- **Source (`bin/d3nexus` `L11-L28`)**: `SUBCOMMANDS` maps names to kit-relative scripts run with `sys.executable`; the file lints clean but is not `ruff format`-clean, so this task adds one dict line and does not reformat it.
- **New contract — `scripts/worktree_gc.py`** (stdlib plus `_worktree_storage`, imported after inserting `Path(__file__).resolve().parent` into `sys.path` when absent):
  - `BUCKETS = ("GHOST_UNREGISTERED", "MERGED_CLEAN", "INACTIVE_UNMERGED", "DIRTY_PROTECTED")`; `PRUNABLE_CACHE_DIRS = _worktree_storage.RECLAIMABLE_CACHE_DIRS`; `LIVE_HEARTBEAT_WINDOW_SEC = 6 * 3600`; `SLOT_BRANCH_RE = re.compile(r"-slot-\d+$")`.
  - `@dataclass class WorktreeEntry: name: str; path: Path; bucket: str; reason: str; registered: bool; branch: str | None; logical_bytes: int | None = None; actions: list[str] = field(default_factory=list)`.
  - `resolve_integration_ref(repo_root: Path, base: str | None) -> str`: `base` when given, else the first of `develop`, `main`, `master` that exists as `refs/heads/<name>`, else `HEAD`.
  - `classify_worktrees(repo_root: Path, *, base_ref: str | None = None, now: float | None = None, with_sizes: bool = False) -> list[WorktreeEntry]` over sorted children of `<repo_root>/.worktrees` (non-directory, non-symlink children such as `.metadata_never_index` are skipped), in this order: (1) a symlink child → `DIRTY_PROTECTED` / `symlink`, never followed; (2) unregistered → `GHOST_UNREGISTERED` / `metadata_only` when `_worktree_storage.is_ghost_worktree_dir`, else `DIRTY_PROTECTED` / `unexpected_files`; (3) registered with a live heartbeat (`[SE-01]`: a `slots` entry in any `<repo_root>/.devtool/state/*.heartbeat.json` with status `working` or `review` whose `path` resolves to the worktree, or the heartbeat whose stem equals the worktree name minus any `-slot-<N>` suffix, comparing with `-` replaced by `_`, and whose `updated_at` parses with `datetime.fromisoformat` to within `LIVE_HEARTBEAT_WINDOW_SEC` of `now`) → `DIRTY_PROTECTED` / `live_heartbeat`; (4) `git status --porcelain` failing, or printing anything other than nothing or exactly `" M .vscode/settings.json"` → `DIRTY_PROTECTED` / `uncommitted_changes`; (5) worktree `HEAD` is an ancestor of the integration ref (`git merge-base --is-ancestor`) → `MERGED_CLEAN` / `merged_clean` or `merged_ide_title_noise`; (6) else `INACTIVE_UNMERGED` / `unmerged_commits`. If `list_registered_worktrees` returns `None`, every child is `DIRTY_PROTECTED` / `unexpected_files`. `logical_bytes` is an `lstat` walk without following symlinks, only when `with_sizes`.
  - `prune_caches(entry: WorktreeEntry, *, dry_run: bool) -> None`, only for `INACTIVE_UNMERGED`: for each name in `PRUNABLE_CACHE_DIRS` present at the worktree top level, skip it when `git ls-files -- <name>` prints anything; a symlink is unlinked (its target is never touched); a directory is removed with `shutil.rmtree`; append `would_prune:<name>` or `pruned:<name>` (or `failed:prune:<name>:<error>`).
  - `apply_removals(repo_root: Path, entries: list[WorktreeEntry], *, dry_run: bool) -> None`: `GHOST_UNREGISTERED` → re-check unregistered and `is_ghost_worktree_dir`, then `shutil.rmtree` → `removed`; `MERGED_CLEAN` → for `merged_ide_title_noise` require `restore_ide_title_noise` to return `True`, then `git worktree remove --force <path>` → `removed`, and when the branch matches `SLOT_BRANCH_RE`, `git branch -D <branch>` → `branch_deleted:<branch>`; failures append `failed:<detail>`; dry runs append `would_remove`; finally `git worktree prune` unless dry run. `INACTIVE_UNMERGED` and `DIRTY_PROTECTED` are never removed.
  - `discover_repos(workspace_root: Path) -> list[Path]`: sorted immediate children with a `.git` entry and a `.worktrees` directory.
  - CLI: mutually exclusive `--repo-root PATH` / `--all-repos`; `--workspace-root PATH` (default: parent of the main checkout of the current directory); `--base REF`; `--dry-run`; `--apply`; `--prune-caches`; `--json`. With neither `--apply` nor `--prune-caches`, or with `--dry-run`, nothing on disk or in git changes and `.metadata_never_index` is not created. `mode` is `"dry-run"`, `"apply"`, `"prune-caches"`, or `"apply+prune-caches"` (a dry run with flags reports `"dry-run"`). A mutating run calls `ensure_worktrees_spotlight_noindex` per repository. JSON: `{"mode": str, "repos": [{"repo_root": str, "integration_ref": str, "free_bytes_before": int, "free_bytes_after": int, "entries": [{"name", "path", "bucket", "reason", "registered", "branch", "logical_bytes", "actions"}]}]}` with `free_bytes_*` from `shutil.disk_usage(repo_root).free`. Text output prints one line per entry (`bucket name reason size`) and the free space before and after. Exit `0`, or `1` when any action starts with `failed:`; argparse errors exit `2`.
- **New contract — `bin/d3nexus`**: add `"worktree-gc": "scripts/worktree_gc.py",` after `"sync-status"` in `SUBCOMMANDS`; nothing else changes.
- **New contract — `manage_worker_pool.py`**:
  - Add `import _worktree_storage as _ws  # noqa: E402` beside the existing kit imports.
  - `init_slots`, right after resolving `repo_root` / `main_wt`: `budget = _ws.check_disk_budget(repo_root)`; BLOCK → `raise _ws.DiskBudgetError(budget)` before any write; WARN → `print(budget.message, file=sys.stderr)`; then `_ws.ensure_worktrees_spotlight_noindex(repo_root / ".worktrees")` and `_ws.sweep_ghost_worktrees(repo_root)`, both before the slot loop (`[SE-09]`).
  - CLI `init`: `except _ws.DiskBudgetError as exc: print(str(exc), file=sys.stderr); return 3`.
  - `cleanup_slots_report`: keep the `git status --porcelain` result; when the slot is dirty, merged (`not unmerged`), the status call exited `0`, and its non-empty lines equal exactly `[" M .vscode/settings.json"]`, treat it as clean if `_ws.restore_ide_title_noise(wt_path)` returns `True`. Any failed status call stays fail-closed. After the final `git worktree prune`, `ghosts_removed = _ws.sweep_ghost_worktrees(repo_root)`; add `"ghosts_removed": ghosts_removed` to the returned dict; `"ok"` keeps its current meaning.
- **New contract — `lifecycle_runner.py`**:
  - `def _worktree_storage() -> Any: return _load_kit_module("_worktree_storage", "scripts/_worktree_storage.py")` beside the other loaders.
  - `def _check_disk_budget_stop(self, *, wave: int | None = None, context: str = "before worker pool init") -> bool`: `budget = _worktree_storage().check_disk_budget(self.root)`; WARN → `print(f"⚠️ {budget.message}")` and return `False`; OK → `False`; BLOCK → `self._halt_with_decision(halt_reason="LOW_DISK_SPACE", checkpoint_event="low_disk_space", decision_kind="blocker", decision_reason=f"{budget.message} ({context})", wave=wave)` and return `True`.
  - In `step_implementation`: `if self._check_disk_budget_stop(): return False` immediately before `pool_mod.init_slots(` (`L2916`), and `if self._check_disk_budget_stop(wave=wave_num, context=f"before wave {wave_num}"): return False` as the first statement in the wave loop (`L2925`).
- **New contract — tests**: each test docstring starts with its bracketed scenario ID; fixtures run git with `GIT_CONFIG_GLOBAL=/dev/null` in `tmp_path`, create worktrees with `git worktree add`, write heartbeats as JSON under `<repo>/.devtool/state/`, invoke the CLI through `bin/d3nexus worktree-gc` with `sys.executable`, and set `D3NEXUS_DISK_MIN_GB` / `D3NEXUS_DISK_WARN_GB` explicitly; FR-04 builds the Stage 3 runner fixture the same way `tests/test_fpg_runner_personas.py` does and reads the checkpoint and pending decision back through `_state_envelope`.

## Definition of Done

- [ ] `d3nexus worktree-gc` classifies the four buckets, is read-only by default, and removes or prunes only what the contract allows (V2, V5)
- [ ] `init_slots` enforces the disk guard, creates `.metadata_never_index`, and sweeps ghosts before slot creation; `init` exits 3 on BLOCK (V2, V3)
- [ ] `cleanup_slots_report` restores IDE title noise only on merged slots with a successful status, stays fail-closed otherwise, and reports `ghosts_removed` (V2, V3)
- [ ] `LifecycleRunner` halts with `LOW_DISK_SPACE`, checkpoint `low_disk_space`, and a `blocker` pending decision on BLOCK, and continues on WARN (V2, V3)
- [ ] All eight assigned scenarios pass with JUnit XML at `build/test-results/awso_task_04.xml` (V2, V5)
- [ ] `ruff`, `mypy`, and `mypy --strict scripts/worktree_gc.py` pass across all Allowed files (V4)

## Dependencies & Blockers

- Blocked by [Task 01](../epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md) (`check_disk_budget`, `DiskBudgetError`, ghost and IDE-noise helpers must exist).

## References & Rollback

- Reference HLD: [apfs_worktree_storage_optimization.md](../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)
- Rollback: revert `bin/d3nexus`, `manage_worker_pool.py`, and `lifecycle_runner.py`; delete `scripts/worktree_gc.py` and `tests/test_awso_worktree_gc_and_disk_guard.py`.

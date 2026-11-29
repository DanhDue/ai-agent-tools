---
id: "task_02_pool_mount_split_and_bootstrap_seed"
status: "todo"
priority: "high"
assignee: null
epic: "apfs_worktree_storage_optimization"
dueDate: null
created: "2026-11-29T14:00:00+07:00"
modified: "2026-11-29T07:00:00Z"
completedAt: null
labels: ["architecture", "concurrency", "storage", "worktree"]
order: "a02"
review_tier: "full"
---

# Task 02: Pool Mount Split, Engine Delegation, and `bootstrap-seed` Wiring

Epic: [apfs_worktree_storage_optimization](../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)

## Requirement Analysis

Move the mutable build and tool caches (`target`, `.gradle`, `.build`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`) from shared symlinks to per-slot CoW clones, keep symlinks only for package stores (`node_modules`, `.astro`, `Pods`, `.venv`), and route `_copy_cow_tree` through `_worktree_storage.clone_apfs_tree_safe` so slots never get `cp -c -R` mtime loss or the unbounded `copytree(symlinks=False)` fallback. Wire `bootstrap_worktree.sh` to `bootstrap-seed` so a matching `.venv` is CoW-seeded and redundant `uv sync` commands are skipped, Rust `target/` is warm before `cargo check`, `secureFiles/` is cloned instead of plain-copied, and a disk BLOCK stops the bootstrap with exit `3`. Update the three existing assertions that pinned `target` as a symlink (spec §5.3, §6.1; `[SE-10]`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`
- `tests/test_stack_lifecycle_registry.py`
- `tests/test_plq_worker_pool_polyglot.py`
- `tests/test_plq_end_to_end_acceptance.py`
- `tests/test_awso_pool_mounts_and_bootstrap.py` (new)

Read-only context:
- `.devtool/epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md`
- `.devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md`
- `scripts/_worktree_storage.py` (new)
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`
- `skills/dev-implementation/resources/scripts/test_bootstrap_worktree_validation.sh`
- `tests/test_ohk_python_env_and_doc_refusal.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Each slot clones `target` / `.gradle` / `.build` once in `init_slots`; `sync_slot` already passes every active mount to `git clean -e /<rel>` via `get_excluded_relpaths`, so incremental build state survives across waves without cross-slot lock races.
- The bootstrap change is additive and guarded: when `$KIT_ROOT/scripts/_worktree_storage.py` is absent (an older installed layout), the script behaves exactly as before.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (2314 lines): `DEFAULT_SYMLINK_MOUNTS` and `DEFAULT_COW_COPY_MOUNTS` (`L44-L65`); `_remove_path` and `_copy_cow_tree` (`L1852-L1876`); add `_load_worktree_storage()` next to them; `PoolWorkspaceStrategy.materialize_mounts` (`L2011-L2055`) is read only to confirm it needs no change.
  - `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` (231 lines): insert the seed block after the `.env` loop (`L56-L61`); Python manifest runner and default `uv sync` (`L63-L147`); `secureFiles` copy (`L190-L192`).
  - `tests/test_stack_lifecycle_registry.py` (1414 lines): `test_pool_workspace_strategy_symlink_cow_copy_and_tracked_xcconfig_protection` (`L697-L800`, edit `L758-L773`).
  - `tests/test_plq_worker_pool_polyglot.py` (912 lines): `test_plq_hp_05_worker_pool_symlink_and_cow_mounts` (`L262-L364`, edit `L264-L275` and `L334-L338`).
  - `tests/test_plq_end_to_end_acceptance.py` (1007 lines): slot mount assertions (`L724-L732`, edit `L726`).
  - `tests/test_awso_pool_mounts_and_bootstrap.py` (new): Tier C1 tests for the six covered scenarios.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`CACHE_DIR_CANDIDATES = list(DEFAULT_SYMLINK_MOUNTS)`, `link_shared_caches`, `_get_excluded_mounts`), `skills/dev-implementation/resources/scripts/test_manage_worker_pool.py`, `tests/test_ohk_python_env_and_doc_refusal.py`, `tests/test_ohk_worktree_and_pool.py`, `tests/test_trc_worker_pool_triage.py`, `skills/dev-implementation/resources/scripts/test_bootstrap_worktree_validation.sh`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% of the changed lines in `_stack_lifecycle_registry.py`.

### BDD SCENARIOS

Covers: AWSO-HP-04, AWSO-HP-05, AWSO-EC-05, AWSO-ST-02, AWSO-AR-02, AWSO-FR-02

```gherkin
Scenario: [AWSO-HP-04] [Tier C - Integration] Pool slots CoW-clone mutable build trees and keep symlinks only for package stores
Given an epic worktree with gitignored "target/debug/app.bin", ".gradle/8.5/fileHashes/fileHashes.bin", ".build/debug/out.o", ".pytest_cache/v/cache/lastfailed", ".mypy_cache/3.12/x.json", ".ruff_cache/0.6/y", "node_modules/pkg/index.js", and a ".venv" directory
When "manage_worker_pool.py init <epic> --pool-size 1" runs and then "manage_worker_pool.py sync <epic> --slot 1 --task task_02 --status working" runs
Then in "<epic>-slot-1" the paths "target", ".gradle", ".build", ".pytest_cache", ".mypy_cache", and ".ruff_cache" are real directories, not symlinks, whose files are byte-identical to the epic worktree, while "node_modules" and ".venv" are symlinks resolving into the epic worktree
And writing "slot" to "<epic>-slot-1/target/debug/app.bin" leaves "<epic_wt>/target/debug/app.bin" unchanged
And a second "sync ... --status working" keeps "<epic>-slot-1/target/debug/app.bin" reading "slot" and "git status --porcelain" in the slot prints nothing

Scenario: [AWSO-HP-05] [Tier C - Integration] bootstrap_worktree.sh skips redundant uv sync after a CoW seed while still running custom bootstrap commands
Given a main checkout and a linked worktree with identical uv.lock and pyproject dependency sections, a healthy "<repo_root>/.venv", and ".agents/quality/python-quality.json" whose "bootstrap" is [["uv", "sync", "--all-extras"], ["python3", "-c", "open('custom.marker','w').write('ok')"]], with a recording fake "uv" first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then it exits 0, "<worktree>/.venv/bin/python" exists, the fake uv recorded 0 invocations, and "<worktree>/custom.marker" reads "ok"

Scenario: [AWSO-EC-05] [Tier C - Integration] materialize_mounts replaces legacy target symlinks, skips absent caches, and never mounts tracked paths
Given a slot created under the previous defaults where "target" is a symlink into the epic worktree, an epic worktree with gitignored "target/debug/app.bin" and no ".pytest_cache", and a repository that tracks ".build/manifest.json"
When PoolWorkspaceStrategy.materialize_mounts(epic_wt, slot) runs
Then the slot "target" is a real directory whose "debug/app.bin" matches the epic worktree, and materialized["cow_copy"] contains "target" but neither ".pytest_cache" nor ".build"
And the slot ".build/manifest.json" is the unchanged tracked checkout file and not a symlink

Scenario: [AWSO-ST-02] [Tier C - Integration] Changed lockfiles fall back to a normal uv sync, and Rust target is seeded before cargo check
Given a linked worktree whose uv.lock differs from the main checkout's (which has a healthy ".venv"), a pyproject with optional dependencies and a "dev" dependency group, a Cargo.toml, and a gitignored "<repo_root>/target/debug/app.bin", with recording fake "uv" and fake "cargo" (which records whether "target/debug/app.bin" exists when invoked) first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then it exits 0, the fake uv recorded exactly one invocation with argv ["sync", "--all-extras", "--group", "dev"], and "<worktree>/.venv" does not exist
And the fake cargo recorded argv ["check", "--workspace"] with "target_seeded" true

Scenario: [AWSO-AR-02] [Tier C - Integration] PoolWorkspaceStrategy delegates cloning to the engine and never symlinks a heavy cow_copy mount it could not clone
Given "skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py" and a gitignored epic "target" holding a 65 MiB sparse file, with a fake failing "cp" first on PATH
When its mount constants and source text are inspected and materialize_mounts(epic_wt, slot) runs
Then DEFAULT_SYMLINK_MOUNTS equals ("node_modules", ".astro", "Pods", ".venv") and DEFAULT_COW_COPY_MOUNTS ends with ("target", ".gradle", ".build", ".pytest_cache", ".mypy_cache", ".ruff_cache")
And the source contains neither the cp argument '"-R"' nor "symlinks=False"
And the slot has no "target" entry at all and materialized["symlink"] does not contain "target"

Scenario: [AWSO-FR-02] [Tier C - Integration] bootstrap_worktree.sh halts on a disk BLOCK and falls back to legacy sync when the engine is absent
Given a linked Python worktree with matching dependency fingerprints and a recording fake "uv" first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs (a) with D3NEXUS_DISK_MIN_GB "1000000", and (b) from a copied kit layout whose "scripts/_worktree_storage.py" is absent, with D3NEXUS_DISK_MIN_GB "0"
Then (a) exits 3, the fake uv recorded 0 invocations, and stderr contains "d3nexus worktree-gc"
And (b) exits 0 and the fake uv recorded exactly one invocation whose first argv token is "sync"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_pool_mounts_and_bootstrap.py::test_awso_hp_04_slots_cow_clone_mutable_build_trees` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_pool_mounts_and_bootstrap.py tests/test_stack_lifecycle_registry.py tests/test_plq_worker_pool_polyglot.py tests/test_plq_end_to_end_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_manage_worker_pool.py tests/test_ohk_python_env_and_doc_refusal.py tests/test_ohk_worktree_and_pool.py tests/test_trc_worker_pool_triage.py && bash skills/dev-implementation/resources/scripts/test_bootstrap_worktree_validation.sh` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_stack_lifecycle_registry.py tests/test_plq_worker_pool_polyglot.py tests/test_plq_end_to_end_acceptance.py tests/test_awso_pool_mounts_and_bootstrap.py && ruff format --check skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_stack_lifecycle_registry.py tests/test_plq_worker_pool_polyglot.py tests/test_plq_end_to_end_acceptance.py tests/test_awso_pool_mounts_and_bootstrap.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_stack_lifecycle_registry.py tests/test_plq_worker_pool_polyglot.py tests/test_plq_end_to_end_acceptance.py tests/test_awso_pool_mounts_and_bootstrap.py --ignore-missing-imports --follow-imports=silent && bash -n skills/dev-implementation/resources/scripts/bootstrap_worktree.sh && shellcheck skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_pool_mounts_and_bootstrap.py --junitxml=build/test-results/awso_task_02.xml` | exit 0; results build/test-results/awso_task_02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`_stack_lifecycle_registry.py` `L44-L65`, `L1852-L1876`, `L2011-L2055`)**: `DEFAULT_SYMLINK_MOUNTS = ("target", "node_modules", ".astro", ".venv", ".gradle", ".build", "Pods")`; `_copy_cow_tree(src, dst)` runs `["cp", "-c", "-R", ...]` on Darwin and otherwise falls back to `shutil.copytree(src, dst, symlinks=False, dirs_exist_ok=True)` / `shutil.copy2`; `_remove_path` is called only from `_copy_cow_tree`. `materialize_mounts` already unlinks a legacy symlink at a `cow_copy` destination, skips existing destinations, requires `_is_untracked_and_gitignored(main_wt, rel)`, and records a `cow_copy` mount only when `dst.exists() and not dst.is_symlink()` after `_copy_cow_tree` returns.
- **Source (`bootstrap_worktree.sh`)**: `KIT_ROOT` (`L34`) is the kit root; `REPO_ROOT` (`L26`) is the main checkout; the manifest runner (`L68-L101`) exits `0` after running `"bootstrap"`, `1` when the key is absent, `2` on failure; the default `uv sync` / `poetry` / `pip` chain (`L103-L145`) runs when `EXECUTED_CUSTOM_BOOTSTRAP` is `0`; `secureFiles/` is copied with `cp -R` (`L190-L192`).
- **New contract — registry**:
  - `DEFAULT_SYMLINK_MOUNTS: tuple[str, ...] = ("node_modules", ".astro", "Pods", ".venv")`.
  - `DEFAULT_COW_COPY_MOUNTS: tuple[str, ...]` = the ten existing entries in their current order, followed by `"target", ".gradle", ".build", ".pytest_cache", ".mypy_cache", ".ruff_cache"`.
  - `_load_worktree_storage() -> Any | None`: returns `sys.modules["_worktree_storage"]` when present; else loads `Path(__file__).resolve().parents[4] / "scripts" / "_worktree_storage.py"` with `importlib.util.spec_from_file_location("_worktree_storage", path)`, registers it in `sys.modules`, and returns it; returns `None` when the file is missing or loading raises `ImportError`, `OSError`, or `SyntaxError`.
  - `_copy_cow_tree(src: Path, dst: Path) -> None`: when the engine is `None`, write one stderr line `f"_stack_lifecycle_registry: _worktree_storage.py unavailable; skipped cow_copy {src}"` and return; else call `ws.clone_apfs_tree_safe(src, dst)` with its default 64 MiB fallback and return. Delete `_remove_path` (orphaned). After the change the file contains neither the cp argument `"-R"` nor `symlinks=False`.
- **New contract — `bootstrap_worktree.sh`** (insert after the `.env` loop):
  ```bash
  PYTHON_VENV_SEEDED=0
  STORAGE_ENGINE="$KIT_ROOT/scripts/_worktree_storage.py"
  if [ -f "$STORAGE_ENGINE" ]; then
    SEED_STATUS=0
    SEED_OUTPUT="$(python3 "$STORAGE_ENGINE" bootstrap-seed --repo-root "$REPO_ROOT" --worktree "$WORKTREE_ABS")" || SEED_STATUS=$?
    if [ "$SEED_STATUS" -eq 3 ]; then
      echo "Worktree bootstrap halted: low disk space (see d3nexus worktree-gc above)." >&2
      exit 3
    elif [ "$SEED_STATUS" -ne 0 ]; then
      echo "bootstrap-seed failed (exit $SEED_STATUS); continuing without CoW seeding." >&2
    elif grep -qx 'PYTHON_VENV_SEEDED=1' <<<"$SEED_OUTPUT"; then
      PYTHON_VENV_SEEDED=1
    fi
  fi
  export PYTHON_VENV_SEEDED
  ```
  - The embedded manifest runner skips any command whose first two tokens are `["uv", "sync"]` when `os.environ.get("PYTHON_VENV_SEEDED") == "1"`, printing `Skipping configured bootstrap command (CoW-seeded .venv): <cmd>`, and still runs every other command and still exits `0` when the `"bootstrap"` key is present.
  - The default chain at `L103` runs only when `"$EXECUTED_CUSTOM_BOOTSTRAP" -eq 0` **and** `"$PYTHON_VENV_SEEDED" -ne 1`; otherwise print `Skipping uv sync: .venv was CoW-seeded from $REPO_ROOT`.
  - The `secureFiles/` `mkdir -p` + `cp -R` runs only when `"$WORKTREE_PATH/secureFiles"` does not already exist (seeding may have cloned it); the existence check at `L180-L188` and everything after `L193` stay unchanged.
- **New contract — superseded assertions (`[SE-10]`)**:
  - `tests/test_stack_lifecycle_registry.py`: the fake `subprocess.run` matches `cmd[:3] == ["cp", "-c", "-a"]`; assert `"target" in materialized["cow_copy"]`, `(slot_wt / "target").is_dir()`, and `not (slot_wt / "target").is_symlink()` (the 4-byte tree goes through the bounded fallback); every other assertion stays.
  - `tests/test_plq_worker_pool_polyglot.py`: assert `set(manage_worker_pool.CACHE_DIR_CANDIDATES) == {"node_modules", ".astro", "Pods", ".venv"}` and that `target`, `.gradle`, `.build` are absent from it; in the slot, `node_modules` stays a symlink while `target` is a non-symlink directory whose `debug/artifact.bin` reads `"bin"`.
  - `tests/test_plq_end_to_end_acceptance.py`: replace `assert (slot1 / "target").is_symlink()` with `(slot1 / "target").is_dir()`, `not (slot1 / "target").is_symlink()`, and `(slot1 / "target" / "debug" / "marker").read_text(encoding="utf-8") == "rust-cache\n"`; keep the `.venv` symlink assertion.
- **New contract — tests**: each test docstring starts with its bracketed scenario ID; fixtures use `tmp_path`, `GIT_CONFIG_GLOBAL=/dev/null`, and set `D3NEXUS_DISK_MIN_GB` / `D3NEXUS_DISK_WARN_GB` explicitly; fake `uv` and `cargo` are executables written into a `tmp_path` bin directory prepended to `PATH` that append their argv (and, for cargo, whether `target/debug/app.bin` exists in the cwd) as JSON lines to a record file; the 65 MiB file is created sparse with `os.truncate`; FR-02(b) copies `bootstrap_worktree.sh` into `tmp_path/kit/skills/dev-implementation/resources/scripts/` without a `tmp_path/kit/scripts/_worktree_storage.py`.

## Definition of Done

- [ ] Pool slots CoW-clone `target`, `.gradle`, `.build`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache` and symlink only `node_modules`, `.astro`, `Pods`, `.venv`; `_copy_cow_tree` delegates to the engine and `_remove_path` is gone (V2, V5)
- [ ] `bootstrap_worktree.sh` seeds via `bootstrap-seed`, skips `uv sync` only after a successful `.venv` seed, halts with exit 3 on BLOCK, and keeps legacy behaviour without the engine (V2, V3, V5)
- [ ] The three superseded assertions are updated and all six assigned scenarios pass with JUnit XML at `build/test-results/awso_task_02.xml` (V2, V5)
- [ ] Pool, bootstrap, and worker-pool regression suites pass (V3)
- [ ] `ruff`, `mypy`, `bash -n`, and `shellcheck` pass across all Allowed files (V4)

## Dependencies & Blockers

- Blocked by [Task 01](../epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md) (`scripts/_worktree_storage.py` must exist).

## References & Rollback

- Reference HLD: [apfs_worktree_storage_optimization.md](../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)
- Rollback: revert `_stack_lifecycle_registry.py`, `bootstrap_worktree.sh`, and the three updated test files; delete `tests/test_awso_pool_mounts_and_bootstrap.py`. Repositories can also pin the old behaviour per mount with `"pool_mounts": [{"path": "target", "mode": "symlink"}]`.

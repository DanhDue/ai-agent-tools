# APFS Worktree Storage Optimization and Environment Isolation — Adversarial BDD Scenarios

- **Epic**: `apfs_worktree_storage_optimization`
- **Prefix**: `AWSO`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)
- **Host**: every scenario runs as hermetic Tier C1 on a macOS APFS host inside pytest `tmp_path`; disk thresholds are always set through `D3NEXUS_DISK_MIN_GB` / `D3NEXUS_DISK_WARN_GB` or an injected `disk_usage`, never inferred from the host's real free space.

## Table of Contents

- [Dimension 1 Happy Path Scenarios](#dimension-1-happy-path-scenarios)
- [Dimension 2 Edge Cases and Boundary Conditions](#dimension-2-edge-cases-and-boundary-conditions)
- [Dimension 3 State Transitions and Idempotency](#dimension-3-state-transitions-and-idempotency)
- [Dimension 4 Architecture Isolation and Zero-Bloat Boundaries](#dimension-4-architecture-isolation-and-zero-bloat-boundaries)
- [Dimension 5 Fault Resilience and Fail-Closed Guards](#dimension-5-fault-resilience-and-fail-closed-guards)

## Dimension 1 Happy Path Scenarios

```gherkin
Scenario: [AWSO-HP-01] [Tier C - Integration] clone_apfs_tree_safe CoW-clones a build tree preserving mtime and internal relative symlinks
Given an APFS source directory "target" containing "debug/app.bin" with content "v1" and mtime 1700000000, and a relative symlink "latest" pointing to "debug/app.bin"
When clone_apfs_tree_safe(src, dst) runs with the default max_fallback_bytes
Then it returns a CloneResult with status "cloned" and method "cp_clone"
And "dst/debug/app.bin" has st_mtime 1700000000.0 and "dst/latest" is a symlink whose readlink is "debug/app.bin"
And writing "v2" to "dst/debug/app.bin" leaves "src/debug/app.bin" reading "v1"

Scenario: [AWSO-HP-02] [Tier C - Integration] build_isolated_python_env injects deterministic variables for all three .venv states
Given (a) a pool slot with a "src/" directory whose ".venv" is a symlink to an epic-worktree venv containing an executable "bin/python", (b) a linked git worktree with "src/" and no ".venv" whose uv.lock and pyproject dependency sections match a main checkout that has an executable "<repo_root>/.venv/bin/python", and (c) a main epic worktree with a real ".venv/bin/python"
When build_isolated_python_env(worktree_root, base_env={"PATH": "/usr/bin", "PYTHONPATH": "/extra"}) runs for each worktree
Then (a) returns UV_NO_SYNC "1", UV_PROJECT_ENVIRONMENT and VIRTUAL_ENV equal to the resolved epic-worktree venv, PYTHONPATH "<slot>/src:/extra", and PATH "<resolved venv>/bin:/usr/bin"
And (b) returns UV_NO_SYNC "1", UV_PROJECT_ENVIRONMENT and VIRTUAL_ENV "<repo_root>/.venv", PYTHONPATH "<linked_wt>/src:/extra", and PATH "<repo_root>/.venv/bin:/usr/bin"
And (c) returns the base env plus only UV_NO_SYNC "1", with PYTHONPATH still "/extra" and no UV_PROJECT_ENVIRONMENT key

Scenario: [AWSO-HP-03] [Tier C - Integration] bootstrap-seed CoW-seeds a matching .venv and relinks editable pointers and shebangs with path-boundary safety
Given a main checkout with uv.lock, pyproject.toml, and a ".venv" whose "bin/python" symlinks to the host interpreter, whose "lib/python3.12/site-packages/_editable_impl_demo.pth" holds the two lines "<repo_root>/src" and "<repo_root>-sibling/lib", whose "__editable___demo_0_1_0_finder.py" holds "MAPPING = {'demo': '<repo_root>/src/demo'}", whose "bin/pytest" starts with "#!<repo_root>/.venv/bin/python", and whose "lib/python3.12/site-packages/blob.so" holds the raw bytes of "<repo_root>"
And a linked worktree whose uv.lock and pyproject dependency sections are identical
When "python3 scripts/_worktree_storage.py bootstrap-seed --repo-root <repo_root> --worktree <wt>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then it exits 0 and stdout contains the line "PYTHON_VENV_SEEDED=1"
And "<wt>/.venv/lib/python3.12/site-packages/_editable_impl_demo.pth" holds the lines "<wt>/src" and "<repo_root>-sibling/lib", the finder maps 'demo' to '<wt>/src/demo', and the first line of "<wt>/.venv/bin/pytest" is "#!<wt>/.venv/bin/python"
And "<wt>/.venv/lib/python3.12/site-packages/blob.so" is byte-identical to its source and "<repo_root>/.venv/lib/python3.12/site-packages/_editable_impl_demo.pth" still holds "<repo_root>/src"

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

Scenario: [AWSO-HP-06] [Tier C - Integration] run_task_checks runs verification rows with slot-first Python isolation and the kit bin first on PATH
Given a pool slot with a "src/" directory and a ".venv" symlink to an epic-worktree venv containing an executable "bin/python"
When run_task_checks.run_command("printf '%s|%s|%s' \"$UV_NO_SYNC\" \"$PYTHONPATH\" \"$PATH\"", slot_root, 30) runs
Then the exit code is 0 and the output split on "|" yields UV_NO_SYNC "1", a PYTHONPATH whose first entry is "<slot>/src", and a PATH whose first entry is "<KIT_ROOT>/bin" and whose second entry is "<resolved venv>/bin"

Scenario: [AWSO-HP-07] [Tier C - Integration] verify_polyglot_registry isolates python3 wrapper capabilities of a Python provider, not only uv run
Given a pool slot with a symlinked ".venv" and "src/", and a registry whose provider skill is "d3nexus:python-quality-check" with a "pr" profile capability "lint" equal to ["python3", "scripts/print_env.py"], where the script writes UV_NO_SYNC and the first PYTHONPATH entry to "build/env.json"
When "verify_polyglot_registry.py .agents/quality/check_quality.json --profile pr --execute" runs with the slot as working directory
Then the provider status is "PASS" and "build/env.json" records UV_NO_SYNC "1" and a first PYTHONPATH entry of "<slot>/src"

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

Scenario: [AWSO-HP-10] [Tier C - Integration] End to end, a seeded epic worktree, an isolated pool slot, and the gc report work together
Given a git repository with uv.lock, pyproject.toml, "src/demo/__init__.py", a gitignored ".venv" whose "bin/python" symlinks to the host interpreter and whose "_editable_impl_demo.pth" holds "<repo>/src", and a gitignored "target/debug/app.bin", with fake "uv" and "cargo" first on PATH
When bootstrap_worktree.sh bootstraps ".worktrees/demo", "manage_worker_pool.py init demo --pool-size 1" creates slot 1, run_task_checks.run_command prints "$PYTHONPATH" inside the slot, and "d3nexus worktree-gc --repo-root <repo> --json" runs, all with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then "<repo>/.worktrees/demo/.venv" is a real directory whose "_editable_impl_demo.pth" holds "<resolved repo>/.worktrees/demo/src", "<repo>/.worktrees/demo-slot-1/.venv" is a symlink resolving to "<repo>/.worktrees/demo/.venv", and "<repo>/.worktrees/demo-slot-1/target" is a non-symlink directory
And the printed PYTHONPATH starts with "<resolved slot>/src", "<repo>/.worktrees/.metadata_never_index" exists, and worktree-gc lists both "demo" and "demo-slot-1" as "DIRTY_PROTECTED" with reason "live_heartbeat"
```

## Dimension 2 Edge Cases and Boundary Conditions

```gherkin
Scenario: [AWSO-EC-01] [Tier C - Integration] Bounded non-CoW fallback copies small trees, refuses large ones, and uses reflink=always off Darwin
Given a fake "cp" first on PATH that records its argv and exits 1
When clone_apfs_tree_safe runs on (a) a 1 KiB "secureFiles" holding "dev.json" and a relative symlink "current" pointing to "dev.json", (b) a "target" holding a 65 MiB sparse file "big.bin", (c) a 1 KiB ".venv" with max_fallback_bytes=0, and (d) the 1 KiB tree again with sys.platform patched to "linux"
Then (a) returns status "copied_fallback" with method "copytree" and "dst/current" is a symlink whose readlink is "dev.json"
And (b) and (c) return status "skipped_unsupported_fs" and neither destination exists
And (d) recorded the cp argv ["--reflink=always", "-a", "<src>", "<dst>"]

Scenario: [AWSO-EC-02] [Tier C - Integration] check_disk_budget applies strict thresholds, env overrides, and remediation text
Given check_disk_budget with an injected disk_usage reporting free space of 20.0, 15.0, 14.99, 5.0, and 4.99 GiB under the default environment
When each budget is computed
Then the statuses are "OK", "OK", "WARN", "WARN", and "BLOCK" respectively
And the WARN message contains "d3nexus worktree-gc --all-repos --prune-caches" and the BLOCK message contains "d3nexus worktree-gc --all-repos --apply --prune-caches" and "d3nexus clean-cache"
And D3NEXUS_DISK_MIN_GB "abc" with D3NEXUS_DISK_WARN_GB "-1" falls back to min_gb 5.0 and warn_gb 15.0, while D3NEXUS_DISK_MIN_GB "0" with D3NEXUS_DISK_WARN_GB "0" reports "OK" at 0.5 GiB free

Scenario: [AWSO-EC-03] [Tier C - Integration] bootstrap-seed refuses to seed when dependencies differ, the target is the main checkout, a venv exists, or uv.lock is missing
Given a main checkout with uv.lock, pyproject.toml, and a healthy ".venv"
When bootstrap-seed runs against (a) a worktree whose "project.dependencies" adds "requests>=2", (b) a worktree that changes only "project.description", (c) "--worktree" equal to "--repo-root", (d) a worktree that already holds ".venv/marker", and (e) a main checkout without uv.lock
Then stdout carries "PYTHON_VENV_SEEDED=0" and no new ".venv" for (a), (c), and (e), "PYTHON_VENV_SEEDED=1" for (b), and "PYTHON_VENV_SEEDED=0" for (d) with ".venv/marker" preserved
And for (c) the st_mtime_ns of "<repo_root>/.venv/bin" is unchanged

Scenario: [AWSO-EC-04] [Tier C - Integration] build_isolated_python_env handles a missing src, caller overrides, dangling links, non-git roots, and duplicate entries
Given (a) a slot with a symlinked ".venv" and no "src/" directory, (b) the same slot with base_env UV_NO_SYNC "0", (c) a slot whose ".venv" symlink is dangling, (d) a directory outside any git repository without ".venv", and (e) a slot whose base_env PYTHONPATH already starts with "<slot>/src"
When build_isolated_python_env runs for each
Then (a) sets PYTHONPATH to "<slot>", (b) keeps UV_NO_SYNC "0", (c) and (d) return a dict equal to the base env, and (e) lists "<slot>/src" exactly once in PYTHONPATH
And os.environ is byte-identical before and after all five calls

Scenario: [AWSO-EC-05] [Tier C - Integration] materialize_mounts replaces legacy target symlinks, skips absent caches, and never mounts tracked paths
Given a slot created under the previous defaults where "target" is a symlink into the epic worktree, an epic worktree with gitignored "target/debug/app.bin" and no ".pytest_cache", and a repository that tracks ".build/manifest.json"
When PoolWorkspaceStrategy.materialize_mounts(epic_wt, slot) runs
Then the slot "target" is a real directory whose "debug/app.bin" matches the epic worktree, and materialized["cow_copy"] contains "target" but neither ".pytest_cache" nor ".build"
And the slot ".build/manifest.json" is the unchanged tracked checkout file and not a symlink

Scenario: [AWSO-EC-06] [Tier C - Integration] Environment injection stays backward compatible for legacy callers and non-Python providers
Given base_env {"A": "1"} and a pool slot with a symlinked ".venv" and "src/"
When _build_capability_env(["python3", "-m", "pytest"], base_env), _build_capability_env(["uv", "run", "pytest"], base_env), _build_capability_env(["npx", "--no-install", "eslint", "."], base_env, root=slot, python_provider=False), and kit_env() with no argument run
Then they return None, {"A": "1", "UV_NO_SYNC": "1"}, None, and a dict with D3NEXUS_KIT and a kit-bin-first PATH but no UV_PROJECT_ENVIRONMENT key respectively
And _build_capability_env(["uv", "run", "pytest"], {"A": "1", "UV_NO_SYNC": "0"}, root=slot, python_provider=True) keeps UV_NO_SYNC "0" and sets the first PYTHONPATH entry to "<slot>/src"

Scenario: [AWSO-EC-07] [Tier C - Integration] worktree-gc --prune-caches removes only regenerable caches and honours --dry-run
Given an INACTIVE_UNMERGED worktree "paused_epic" with a real ".venv/lib/x.py", "target/debug/a", ".pytest_cache/v", a ".mypy_cache" symlink to an outside directory holding "keep.txt", a git-tracked "build/README.md", and a committed "src/app.py"
When "d3nexus worktree-gc --repo-root <repo> --prune-caches --dry-run --json" runs and then "d3nexus worktree-gc --repo-root <repo> --prune-caches --json" runs
Then the first run changes nothing and lists ".venv", "target", ".pytest_cache", and ".mypy_cache" as would-prune actions for paused_epic
And the second run removes ".venv", "target", and ".pytest_cache", unlinks ".mypy_cache" while "<outside>/keep.txt" still exists, keeps "build/README.md" and "src/app.py", keeps paused_epic registered with an unchanged branch tip SHA, and reports integer "free_bytes_before" and "free_bytes_after"

Scenario: [AWSO-EC-08] [Tier C - Integration] worktree-gc --all-repos scans only git checkouts with .worktrees and treats metadata-only trees as ghosts
Given a workspace root holding "repo_a" (git, ".worktrees/.metadata_never_index" file plus unregistered "g1" containing only ".metadata_never_index" and an empty "nested/" directory), "repo_b" (git, no ".worktrees"), and "notes" (a plain directory, not git)
When "d3nexus worktree-gc --all-repos --workspace-root <ws> --json" runs
Then it exits 0, the JSON holds exactly one repo entry whose repo_root ends with "repo_a", "g1" is listed as "GHOST_UNREGISTERED", and no entry is named ".metadata_never_index"
```

## Dimension 3 State Transitions and Idempotency

```gherkin
Scenario: [AWSO-ST-01] [Tier C - Integration] Active writer locks defer cloning, and the clone starts unlocked once the writer releases
Given a source "target" with "debug/.cargo-lock" held by a child process through fcntl.flock LOCK_EX, a FIFO "debug/build.fifo", and a bound Unix socket "debug/daemon.sock"
When clone_apfs_tree_safe(src, dst, lock_wait_polls=4, lock_poll_interval=0.05) runs while the lock is held
Then it returns status "skipped_locked" and dst does not exist
When the child releases the lock and clone_apfs_tree_safe runs again
Then it returns status "cloned", and "dst/debug/.cargo-lock", "dst/debug/build.fifo", and "dst/debug/daemon.sock" do not exist while all three still exist in src

Scenario: [AWSO-ST-02] [Tier C - Integration] Changed lockfiles fall back to a normal uv sync, and Rust target is seeded before cargo check
Given a linked worktree whose uv.lock differs from the main checkout's (which has a healthy ".venv"), a pyproject with optional dependencies and a "dev" dependency group, a Cargo.toml, and a gitignored "<repo_root>/target/debug/app.bin", with recording fake "uv" and fake "cargo" (which records whether "target/debug/app.bin" exists when invoked) first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then it exits 0, the fake uv recorded exactly one invocation with argv ["sync", "--all-extras", "--group", "dev"], and "<worktree>/.venv" does not exist
And the fake cargo recorded argv ["check", "--workspace"] with "target_seeded" true

Scenario: [AWSO-ST-03] [Tier C - Integration] cleanup_slots_report restores IDE title noise on merged slots but preserves real edits
Given slot 1, merged into the epic branch and dirty only by " M .vscode/settings.json", and slot 2, merged but dirty by " M .vscode/settings.json" and " M src/app.py"
When cleanup_slots_report(repo, epic_dir, epic_slug, pool_size=2) runs
Then "removed" contains "epic/<slug>-slot-1", "preserved_dirty" equals ["epic/<slug>-slot-2"], and the slot 1 directory no longer exists
And slot 2 ".vscode/settings.json" and "src/app.py" keep their modified bytes

Scenario: [AWSO-ST-04] [Tier C - Integration] init_slots sweeps a ghost occupying the slot path before creating the real slot worktree
Given ".worktrees/<epic>-slot-1" exists unregistered and holds only ".devtool/features/done/", and ".worktrees/" has no ".metadata_never_index"
When "manage_worker_pool.py init <epic> --pool-size 1" runs
Then it exits 0, "git worktree list --porcelain" lists "<epic>-slot-1" on branch "refs/heads/epic/<slug>-slot-1", the slot holds the tracked "README.md", ".worktrees/<epic>-slot-1/.devtool/features/done" does not exist, and ".worktrees/.metadata_never_index" exists
```

## Dimension 4 Architecture Isolation and Zero-Bloat Boundaries

```gherkin
Scenario: [AWSO-AR-01] [Tier C - Integration] _worktree_storage.py is a stdlib-only leaf that never mutates the parent environment
Given "scripts/_worktree_storage.py"
When its AST imports are inspected and "python3 -I <kit>/scripts/_worktree_storage.py --help" runs from a temporary directory outside the repository
Then every imported top-level module name is in sys.stdlib_module_names, the help run exits 0 and lists "bootstrap-seed"
And calling build_isolated_python_env, check_disk_budget, and clone_apfs_tree_safe leaves os.environ byte-identical

Scenario: [AWSO-AR-02] [Tier C - Integration] PoolWorkspaceStrategy delegates cloning to the engine and never symlinks a heavy cow_copy mount it could not clone
Given "skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py" and a gitignored epic "target" holding a 65 MiB sparse file, with a fake failing "cp" first on PATH
When its mount constants and source text are inspected and materialize_mounts(epic_wt, slot) runs
Then DEFAULT_SYMLINK_MOUNTS equals ("node_modules", ".astro", "Pods", ".venv") and DEFAULT_COW_COPY_MOUNTS ends with ("target", ".gradle", ".build", ".pytest_cache", ".mypy_cache", ".ruff_cache")
And the source contains neither the cp argument '"-R"' nor "symlinks=False"
And the slot has no "target" entry at all and materialized["symlink"] does not contain "target"

Scenario: [AWSO-AR-03] [Tier C - Integration] agy_dispatch injects isolation on both launch paths without mutating os.environ
Given a pool slot with a symlinked ".venv" and "src/" used as cwd, and a fake launcher that captures its env argument
When agy_dispatch launches once through the direct non-pool path and once through the pool attempt path with launch mode "direct"
Then both captured envs carry UV_NO_SYNC "1" and a first PYTHONPATH entry of "<slot>/src"
And os.environ is byte-identical before and after both launches

Scenario: [AWSO-AR-04] [Tier C - Integration] worktree-gc never deletes protected worktrees and never follows symlinked entries
Given (a) unregistered ".worktrees/scratch" holding the user file "notes.txt", (b) registered merged "untracked_epic" holding an untracked, non-ignored "tests/new_test.py", (c) registered merged "demo-slot-2" whose ".devtool/state/demo.heartbeat.json" slot "slot-2" has status "working" and a path equal to it, and (d) ".worktrees/link", a symlink to an outside directory holding "keep.txt"
When "d3nexus worktree-gc --repo-root <repo> --apply --prune-caches --json" runs
Then all four paths and their files still exist and "<outside>/keep.txt" still exists
And the JSON classifies (a), (b), (c), and (d) as "DIRTY_PROTECTED" with reasons "unexpected_files", "uncommitted_changes", "live_heartbeat", and "symlink" respectively

Scenario: [AWSO-AR-05] [Tier C - Integration] Skill docs describe the new mount split and automatic isolation, and verify.sh registers every AWSO suite
Given the updated skill documents and "scripts/verify.sh"
When check_document.py, word counts, and token assertions run
Then "skills/dev-implementation/SKILL.md", "skills/using-git-worktrees/SKILL.md", and "skills/subagent-driven-development/SKILL.md" each still contain 'UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"' and mention "build_isolated_python_env"
And "skills/dev-implementation/SKILL.md" and "skills/using-git-worktrees/SKILL.md" mention "d3nexus worktree-gc", "skills/dev-implementation/SKILL.md" no longer contains "symlinks for `target`" and stays at or below 4500 words
And "scripts/verify.sh" registers all five "tests/test_awso_*.py" suites under section "29"
```

## Dimension 5 Fault Resilience and Fail-Closed Guards

```gherkin
Scenario: [AWSO-FR-01] [Tier C - Integration] bootstrap-seed never byte-copies a venv and blocks on low disk before touching the worktree
Given a main checkout and a linked worktree with matching dependency fingerprints and a healthy "<repo_root>/.venv"
When bootstrap-seed runs (a) with a fake failing "cp" first on PATH and D3NEXUS_DISK_MIN_GB "0", and (b) with D3NEXUS_DISK_MIN_GB "1000000"
Then (a) exits 0, prints "PYTHON_VENV_SEEDED=0", writes "skipped_unsupported_fs" to stderr, and "<wt>/.venv" does not exist
And (b) exits 3, writes "BLOCK" and "d3nexus worktree-gc --all-repos --apply --prune-caches" to stderr, and "<wt>/.venv" does not exist

Scenario: [AWSO-FR-02] [Tier C - Integration] bootstrap_worktree.sh halts on a disk BLOCK and falls back to legacy sync when the engine is absent
Given a linked Python worktree with matching dependency fingerprints and a recording fake "uv" first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs (a) with D3NEXUS_DISK_MIN_GB "1000000", and (b) from a copied kit layout whose "scripts/_worktree_storage.py" is absent, with D3NEXUS_DISK_MIN_GB "0"
Then (a) exits 3, the fake uv recorded 0 invocations, and stderr contains "d3nexus worktree-gc"
And (b) exits 0 and the fake uv recorded exactly one invocation whose first argv token is "sync"

Scenario: [AWSO-FR-03] [Tier C - Integration] Runners fall back to legacy environments when the storage engine cannot be loaded
Given the "_load_worktree_storage" loaders of run_task_checks, verify_polyglot_registry, and agy_dispatch patched to return None, and a pool slot with a symlinked ".venv"
When kit_env(slot), _build_capability_env(["uv", "run", "pytest"], {"A": "1"}, root=slot, python_provider=True), and the agy direct non-pool launch env run
Then kit_env carries D3NEXUS_KIT and a kit-bin-first PATH without a PYTHONPATH change, the capability env equals {"A": "1", "UV_NO_SYNC": "1"}, the agy env has no UV_PROJECT_ENVIRONMENT key, and no exception is raised

Scenario: [AWSO-FR-04] [Tier C - Integration] Disk BLOCK halts pool init and the lifecycle runner with a remediation decision, while WARN continues
Given an epic fixture packaged for Stage 3
When "manage_worker_pool.py init <epic> --pool-size 1" and LifecycleRunner.step_implementation() run (a) with D3NEXUS_DISK_MIN_GB "1000000", and (b) with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "1000000"
Then under (a) init exits 3, creates no "<epic>-slot-1", and prints "d3nexus worktree-gc --all-repos --apply --prune-caches"
And under (a) step_implementation returns False with state.halt_reason "LOW_DISK_SPACE", heartbeat checkpoint event "low_disk_space", and a pending decision of kind "blocker" whose reason contains "d3nexus worktree-gc --all-repos --apply --prune-caches" and "d3nexus clean-cache"
And under (b) init exits 0, creates "<epic>-slot-1", and prints a line containing "WARN"
```

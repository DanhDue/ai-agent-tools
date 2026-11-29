# APFS Worktree Storage Optimization and Environment Isolation — Adversarial BDD Scenarios

- **Epic**: `apfs_worktree_storage_optimization`
- **Prefix**: `AWSO`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)
- **Host**: every scenario runs as hermetic Tier C1 on a macOS APFS host inside pytest `tmp_path`; disk thresholds are always set through `D3NEXUS_DISK_MIN_GB` / `D3NEXUS_DISK_WARN_GB` or an injected `disk_usage`, never inferred from the host's real free space.
- **Consumer-shaped fixtures**: scenarios marked "shaped like D3Nexus", "shaped like nexus", or using the lyrics-sync `pool_mounts` block reproduce those repositories' layouts in `tmp_path`; no scenario reads or writes the real consumer checkouts.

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

Scenario: [AWSO-HP-02] [Tier C - Integration] build_isolated_python_env selects the right venv and source root for all three .venv states
Given (a) a pool slot with "src/" whose ".venv" is a symlink to an epic-worktree venv containing an executable "bin/python", (b) a linked git worktree with "src/" and no ".venv" whose uv.lock and pyproject installation sections match a main checkout that has an executable "<repo_root>/.venv/bin/python", and (c) a main epic worktree with "src/" and a real ".venv/bin/python"
When build_isolated_python_env(worktree_root, base_env={"PATH": "/usr/bin", "PYTHONPATH": "/extra", "UV_NO_SYNC": "0"}) runs for each worktree
Then (a) returns UV_NO_SYNC "1", UV_PROJECT_ENVIRONMENT and VIRTUAL_ENV equal to the resolved epic-worktree venv, PYTHONPATH entries "<slot>/src", the isolation shim directory, and "/extra" in that order, PATH "<resolved venv>/bin:/usr/bin", and a D3NEXUS_EDITABLE_REMAP naming the epic worktree
And (b) returns UV_NO_SYNC "1", UV_PROJECT_ENVIRONMENT and VIRTUAL_ENV "<repo_root>/.venv", PYTHONPATH entries starting with "<linked_wt>/src" and the isolation shim directory, and PATH "<repo_root>/.venv/bin:/usr/bin"
And (c) keeps the caller's UV_NO_SYNC "0", sets UV_PROJECT_ENVIRONMENT and VIRTUAL_ENV to "<epic_wt>/.venv", PYTHONPATH "<epic_wt>/src:/extra" without the shim directory, PATH "<epic_wt>/.venv/bin:/usr/bin", and no D3NEXUS_EDITABLE_REMAP key

Scenario: [AWSO-HP-03] [Tier C - Integration] bootstrap-seed CoW-seeds a matching .venv and relinks editable pointers, direct URLs, shebangs, and trampolines with path-boundary safety
Given a main checkout with uv.lock, pyproject.toml, and a real ".venv" directory whose "bin/python" symlinks to the host interpreter, whose "lib/python3.12/site-packages/_editable_impl_demo.pth" holds the lines "<repo_root>/src" and "<repo_root>-sibling/lib", whose "__editable___demo_0_1_0_finder.py" holds "MAPPING = {'demo': '<repo_root>/src/demo'}", whose "demo-0.1.0.dist-info/direct_url.json" holds the url "file://<repo_root>", whose "bin/pytest" starts with "#!<repo_root>/.venv/bin/python", whose "bin/tool" is the trampoline "#!/bin/sh" followed by the line "'''exec' '<repo_root>/.venv/bin/python' \"$0\" \"$@\"", and whose "lib/python3.12/site-packages/blob.so" holds the raw bytes of "<repo_root>"
And a linked worktree whose uv.lock and pyproject installation sections are identical
When "python3 scripts/_worktree_storage.py bootstrap-seed --repo-root <repo_root> --worktree <wt>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then it exits 0 and stdout contains the lines "PYTHON_VENV_SEEDED=1" and "PYTHON_SEEDED_PROJECTS=."
And in "<wt>/.venv" the .pth holds "<wt>/src" and "<repo_root>-sibling/lib", the finder maps 'demo' to '<wt>/src/demo', direct_url.json holds the url "file://<wt>", the first line of "bin/pytest" is "#!<wt>/.venv/bin/python", and the second line of "bin/tool" names "<wt>/.venv/bin/python"
And "<wt>/.venv/lib/python3.12/site-packages/blob.so" is byte-identical to its source and every file under "<repo_root>/.venv" keeps its original bytes

Scenario: [AWSO-HP-04] [Tier C - Integration] Pool slots CoW-clone mutable build and codegen trees and keep symlinks only for package stores
Given an epic worktree with gitignored "target/debug/app.bin", ".gradle/8.5/fileHashes/fileHashes.bin", "android/.gradle/8.5/x.bin", ".build/debug/out.o", ".astro/types.d.ts", "apps/web/.astro/data-store.json", ".pytest_cache/v/cache/lastfailed", ".mypy_cache/3.12/x.json", ".ruff_cache/0.6/y", "packages/plugin/android/local.properties", "node_modules/pkg/index.js", "apps/web/node_modules/pkg/index.js", a ".venv" directory, and an "apps/worker/.venv" directory
When "manage_worker_pool.py init <epic> --pool-size 1" runs and then "manage_worker_pool.py sync <epic> --slot 1 --task task_02 --status working" runs
Then in "<epic>-slot-1" the paths "target", ".gradle", "android/.gradle", ".build", ".astro", "apps/web/.astro", ".pytest_cache", ".mypy_cache", ".ruff_cache", and "packages/plugin/android/local.properties" are real non-symlink entries whose files are byte-identical to the epic worktree, while "node_modules", "apps/web/node_modules", ".venv", and "apps/worker/.venv" are symlinks resolving into the epic worktree
And writing "slot" to "<epic>-slot-1/target/debug/app.bin" leaves "<epic_wt>/target/debug/app.bin" unchanged
And a second "sync ... --status working" keeps "<epic>-slot-1/target/debug/app.bin" reading "slot" and "git status --porcelain" in the slot prints nothing

Scenario: [AWSO-HP-05] [Tier C - Integration] bootstrap_worktree.sh strips inherited isolation and replaces redundant uv sync with a verified check after a CoW seed while still running custom bootstrap commands
Given a main checkout and a linked worktree with identical uv.lock and pyproject installation sections, a healthy "<repo_root>/.venv", and ".agents/quality/python-quality.json" whose "bootstrap" is [["uv", "sync", "--all-extras"], ["python3", "-c", "open('custom.marker','w').write('ok')"]], with a recording fake "uv" first on PATH that exits 0 when its argv contains "--check" and records UV_PROJECT_ENVIRONMENT, VIRTUAL_ENV, UV_NO_SYNC, D3NEXUS_EDITABLE_REMAP, and PYTHONPATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0", D3NEXUS_DISK_WARN_GB "0", and a parent-injected environment carrying UV_PROJECT_ENVIRONMENT, VIRTUAL_ENV, and D3NEXUS_PYISO_VENV "<repo_root>/.venv", UV_NO_SYNC "1", D3NEXUS_EDITABLE_REMAP "<repo_root>=<other>", PYTHONPATH "<repo_root>/src:<shim_dir>:/extra", and D3NEXUS_PYISO_PYTHONPATH "<repo_root>/src:<shim_dir>"
Then it exits 0, "<worktree>/.venv/bin/python" exists, the fake uv recorded exactly one invocation with argv ["sync", "--all-extras", "--check"], and "<worktree>/custom.marker" reads "ok"
And that invocation saw no UV_PROJECT_ENVIRONMENT, VIRTUAL_ENV, UV_NO_SYNC, or D3NEXUS_EDITABLE_REMAP and a PYTHONPATH of exactly "/extra"

Scenario: [AWSO-HP-06] [Tier C - Integration] run_task_checks runs verification rows with slot-first Python isolation and the kit bin first on PATH
Given a pool slot with a "src/" directory, a root pyproject.toml, and a ".venv" symlink to an epic-worktree venv containing an executable "bin/python"
When run_task_checks.run_command("printf '%s|%s|%s' \"$UV_NO_SYNC\" \"$PYTHONPATH\" \"$PATH\"", slot_root, 30) runs
Then the exit code is 0 and the output split on "|" yields UV_NO_SYNC "1", a PYTHONPATH whose first entry is "<slot>/src", and a PATH whose first entry is "<KIT_ROOT>/bin" and whose second entry is "<resolved venv>/bin"

Scenario: [AWSO-HP-07] [Tier C - Integration] verify_polyglot_registry isolates python3 wrapper capabilities of a Python provider, not only uv run
Given a pool slot with a symlinked ".venv", "src/", and a root pyproject.toml, and a registry whose provider skill is "d3nexus:python-quality-check" with a "pr" profile capability "lint" equal to ["python3", "scripts/print_env.py"], where the script writes UV_NO_SYNC and the first PYTHONPATH entry to "build/env.json"
When "verify_polyglot_registry.py .agents/quality/check_quality.json --profile pr --execute" runs with the slot as working directory
Then the provider status is "PASS" and "build/env.json" records UV_NO_SYNC "1" and a first PYTHONPATH entry of "<slot>/src"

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

Scenario: [AWSO-HP-10] [Tier C - Integration] End to end, a seeded epic worktree, an import-isolated pool slot, and the gc report work together
Given a git repository with uv.lock, pyproject.toml, committed "src/demo/__init__.py" and "src/legacy_mod.py", a gitignored functional ".venv" created with "python -m venv --without-pip" whose site-packages holds "_editable_impl_demo.pth" pointing at "<repo>/src", and a gitignored "target/debug/app.bin", with fake "uv" (exit 0 for "--check") and "cargo" first on PATH
When bootstrap_worktree.sh bootstraps ".worktrees/demo", "manage_worker_pool.py init demo --pool-size 1" creates slot 1, "src/legacy_mod.py" is deleted in the slot, run_task_checks.run_command runs "python -c 'import demo; print(demo.__file__)'" and "python -c 'import legacy_mod'" inside the slot, and "d3nexus worktree-gc --repo-root <repo> --json" runs, all with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then "<repo>/.worktrees/demo/.venv" is a real directory whose "_editable_impl_demo.pth" holds "<resolved repo>/.worktrees/demo/src", "<repo>/.worktrees/demo-slot-1/.venv" is a symlink resolving to it, and "<repo>/.worktrees/demo-slot-1/target" is a non-symlink directory
And the first command prints "<resolved slot>/src/demo/__init__.py", the second exits 1 with "ModuleNotFoundError" although "<repo>/.worktrees/demo/src/legacy_mod.py" exists, ".worktrees/.metadata_never_index" exists, and worktree-gc lists both "demo" and "demo-slot-1" as "DIRTY_PROTECTED" with reason "live_heartbeat"

Scenario: [AWSO-HP-11] [Tier C - Integration] The isolation shim remaps shared editable paths so parent-only modules cannot leak into a slot nested under the main checkout, including nested dispatch and the exec launcher
Given a main checkout "<main>" whose linked epic worktree "<main>/.worktrees/epic" has a root pyproject.toml, committed "src/demo/__init__.py", "src/legacy_mod.py", and "ext/extpkg/__init__.py", and a functional venv whose site-packages holds "_editable_impl_demo.pth" pointing at "<epic_wt>/src" plus a setuptools-style editable finder, installed from a .pth, whose MAPPING maps 'extpkg' to '<epic_wt>/ext/extpkg', and a linked pool slot "<main>/.worktrees/epic-slot-1" whose ".venv" symlinks to that venv and whose "src/" lacks "legacy_mod.py"
When "<slot>/.venv/bin/python" imports "demo", "extpkg", and "legacy_mod" (a) with the environment from build_isolated_python_env(slot), (b) with the plain inherited environment, (c) after build_isolated_python_env(epic_wt, base_env=<the slot environment>), and (d) through "python3 scripts/_worktree_storage.py exec --worktree <slot> -- <slot>/.venv/bin/python" with the plain inherited environment
Then (a) and (d) keep "<slot>/src" in sys.path, resolve "demo" to "<slot>/src/demo/__init__.py" and "extpkg" to "<slot>/ext/extpkg/__init__.py", and fail "import legacy_mod" with "ModuleNotFoundError"
And (b) imports "legacy_mod" from "<epic_wt>/src/legacy_mod.py" and "extpkg" from "<epic_wt>/ext/extpkg/__init__.py", proving the shim is what remaps them
And (c) yields a PYTHONPATH without "<slot>/src" and without the shim directory, no D3NEXUS_EDITABLE_REMAP key, and UV_PROJECT_ENVIRONMENT "<epic_wt>/.venv"
And remap_path with destination root "<main>" and foreign root "<main>/.worktrees/epic" maps "<main>/.worktrees/epic/src" to "<main>/src" and returns "<main>/tools" unchanged

Scenario: [AWSO-HP-12] [Tier C - Integration] Flutter worktrees honour .fvmrc and Dart Pub Workspaces and seed .dart_tool from a matching pubspec.lock
Given a main checkout shaped like nexus — ".fvmrc" pinning "3.47.0", a root "pubspec.yaml" with "workspace:" members "packages/core" and "packages/plugin", a committed "pubspec.lock", gitignored "secureFiles/dev.json" and ".dart_tool/package_config.json", no "melos.yaml", and a committed stub ".agents/skills/copy_secure_configurations/resources/scripts/copy_secure_files.sh" — and a linked worktree with an identical "pubspec.lock", with recording fakes "fvm", "flutter", and "melos" first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0", and again for a second linked worktree whose branch also commits a "melos.yaml"
Then the first run exits 0, "<worktree>/.dart_tool/package_config.json" matches the main checkout's file, the fake fvm recorded exactly ["flutter", "pub", "get"], and the fake flutter and melos recorded nothing
And the second run exits 0 and the fake fvm recorded exactly ["dart", "run", "melos", "bootstrap"]

Scenario: [AWSO-HP-13] [Tier C - Integration] Runners isolate uv --directory subprojects and default to the single Python subproject of a polyglot monorepo
Given a pool slot shaped like D3Nexus — root "Cargo.toml" and no root "pyproject.toml", "apps/align-worker" with pyproject.toml, uv.lock, "src/", and a ".venv" symlink to an epic-worktree venv, and ".agents/quality/python-quality.json" whose bootstrap is [["uv", "--directory", "apps/align-worker", "sync"]]
When _build_capability_env(["uv", "--directory", "apps/align-worker", "run", "pytest"], {"A": "1"}, root=slot, python_provider=True), the same call without root, and run_task_checks.run_command("printf '%s' \"$PYTHONPATH\"", slot_root, 30) run
Then the first returns UV_NO_SYNC "1", UV_PROJECT_ENVIRONMENT equal to the resolved "apps/align-worker" epic venv, and a first PYTHONPATH entry of "<slot>/apps/align-worker/src"
And the second returns {"A": "1", "UV_NO_SYNC": "1"}
And the run_command output starts with "<slot>/apps/align-worker/src"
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

Scenario: [AWSO-EC-03] [Tier C - Integration] bootstrap-seed refuses to seed when installation inputs differ, the target is the main checkout, a venv exists, uv.lock is missing, or the source venv is a symlink
Given a main checkout with uv.lock, pyproject.toml, and a healthy real ".venv"
When bootstrap-seed runs against (a) a worktree whose "project.dependencies" adds "requests>=2", (b) a worktree that changes only "project.description", (c) "--worktree" equal to "--repo-root", (d) a worktree that already holds ".venv/marker", (e) a main checkout without uv.lock, (f) a worktree that adds a "project.scripts" entry, and (g) a main checkout whose ".venv" is a symlink to a shared directory
Then stdout carries "PYTHON_VENV_SEEDED=1" only for (b), "PYTHON_VENV_SEEDED=0" with no new ".venv" for (a), (c), (e), (f), and (g), and "PYTHON_VENV_SEEDED=0" for (d) with ".venv/marker" preserved
And for (c) the st_mtime_ns of "<repo_root>/.venv/bin" is unchanged and for (g) every file under the shared directory keeps its original bytes

Scenario: [AWSO-EC-04] [Tier C - Integration] build_isolated_python_env handles a missing src, caller overrides, dangling links, non-git roots, and duplicate entries
Given (a) a slot with a root pyproject.toml, a symlinked ".venv", and no "src/" directory, (b) a real-directory epic worktree with base_env UV_NO_SYNC "0", (c) a slot whose ".venv" symlink is dangling, (d) a directory outside any git repository without ".venv", and (e) a slot whose base_env PYTHONPATH already starts with "<slot>/src"
When build_isolated_python_env runs for each
Then (a) sets the first PYTHONPATH entry to "<slot>", (b) keeps UV_NO_SYNC "0", (c) and (d) return a dict equal to the base env, and (e) lists "<slot>/src" exactly once in PYTHONPATH
And os.environ is byte-identical before and after all five calls

Scenario: [AWSO-EC-05] [Tier C - Integration] materialize_mounts replaces legacy target and .astro symlinks, skips absent caches, and never mounts tracked paths
Given a slot created under the previous defaults where "target" and ".astro" are symlinks into the epic worktree, an epic worktree with gitignored "target/debug/app.bin" and ".astro/types.d.ts" and no ".pytest_cache", and a repository that tracks ".build/manifest.json"
When PoolWorkspaceStrategy.materialize_mounts(epic_wt, slot) runs
Then the slot "target" and ".astro" are real directories whose files match the epic worktree, and materialized["cow_copy"] contains "target" and ".astro" but neither ".pytest_cache" nor ".build"
And the slot ".build/manifest.json" is the unchanged tracked checkout file and not a symlink

Scenario: [AWSO-EC-06] [Tier C - Integration] Environment injection stays backward compatible for legacy callers and non-Python providers and stays conservative for ambiguous monorepos
Given base_env {"A": "1"} and a pool slot with a root pyproject.toml, a symlinked ".venv", and "src/"
When _build_capability_env(["python3", "-m", "pytest"], base_env), _build_capability_env(["uv", "run", "pytest"], base_env), _build_capability_env(["uv", "--directory", "apps/x", "run", "pytest"], base_env), _build_capability_env(["npx", "--no-install", "eslint", "."], base_env, root=slot, python_provider=False), and kit_env() with no argument run
Then they return None, {"A": "1", "UV_NO_SYNC": "1"}, {"A": "1", "UV_NO_SYNC": "1"}, None, and a dict with D3NEXUS_KIT and a kit-bin-first PATH but no UV_PROJECT_ENVIRONMENT key respectively
And _build_capability_env(["uv", "run", "pytest"], {"A": "1", "UV_NO_SYNC": "0"}, root=slot, python_provider=True) forces UV_NO_SYNC "1" and sets the first PYTHONPATH entry to "<slot>/src"
And in a slot with two Python subprojects and no root pyproject.toml, _build_capability_env(["python3", "scripts/x.py"], {"A": "1"}, root=slot, python_provider=True) returns {"A": "1", "UV_NO_SYNC": "1"}

Scenario: [AWSO-EC-07] [Tier C - Integration] worktree-gc --prune-caches removes only regenerable caches and honours --dry-run
Given an INACTIVE_UNMERGED worktree "paused_epic" with a real ".venv/lib/x.py", "target/debug/a", ".pytest_cache/v", a ".mypy_cache" symlink to an outside directory holding "keep.txt", a git-tracked "build/README.md", and a committed "src/app.py"
When "d3nexus worktree-gc --repo-root <repo> --prune-caches --dry-run --json" runs and then "d3nexus worktree-gc --repo-root <repo> --prune-caches --json" runs
Then the first run changes nothing and lists ".venv", "target", ".pytest_cache", and ".mypy_cache" as would-prune actions for paused_epic
And the second run removes ".venv", "target", and ".pytest_cache", unlinks ".mypy_cache" while "<outside>/keep.txt" still exists, keeps "build/README.md" and "src/app.py", keeps paused_epic registered with an unchanged branch tip SHA, and reports integer "free_bytes_before" and "free_bytes_after"

Scenario: [AWSO-EC-08] [Tier C - Integration] worktree-gc --all-repos scans only git checkouts with .worktrees and recognises metadata-only and regenerable-cache-only ghosts
Given a workspace root holding "repo_a" (git; a ".worktrees/.metadata_never_index" file; unregistered "g1" containing only ".metadata_never_index" and an empty "nested/" directory; unregistered "g2" shaped like a D3Nexus leftover holding only "apps/learning-web/.astro/types.d.ts" and "apps/learning-web/node_modules/.vite/deps/x.js"), "repo_b" (git, no ".worktrees"), and "notes" (a plain directory, not git)
When "d3nexus worktree-gc --all-repos --workspace-root <ws> --json" runs
Then it exits 0, the JSON holds exactly one repo entry whose repo_root ends with "repo_a", "g1" is "GHOST_UNREGISTERED" with reason "metadata_only", "g2" is "GHOST_UNREGISTERED" with reason "regenerable_cache_only", and no entry is named ".metadata_never_index"

Scenario: [AWSO-EC-09] [Tier C - Integration] bootstrap-seed discovers monorepo subprojects from quality manifests and seeds their caches only when lockfiles match
Given a main checkout shaped like D3Nexus — root "Cargo.toml" without a root pyproject.toml or package.json, "apps/align-worker" with pyproject.toml, uv.lock, and a real ".venv" whose "bin/python" symlinks to the host interpreter, "apps/learning-web" with package.json, package-lock.json, and a gitignored "node_modules/pkg/index.js", ".agents/quality/python-quality.json" with bootstrap [["uv", "--directory", "apps/align-worker", "sync"]], and ".agents/quality/web-quality.json" with a capability ["npm", "--prefix", "apps/learning-web", "audit"]
And linked worktree A with identical lockfiles and linked worktree B whose "apps/learning-web/package-lock.json" differs
When bootstrap-seed runs for A and then for B with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then for A stdout carries "PYTHON_SUBPROJECTS=apps/align-worker", "NODE_SUBPROJECTS=apps/learning-web", "PYTHON_SEEDED_PROJECTS=apps/align-worker", and a "SEEDED_PATHS" line containing "apps/align-worker/.venv" and "apps/learning-web/node_modules", and both directories exist in A
And for B "apps/align-worker/.venv" is created while "apps/learning-web/node_modules" is not

Scenario: [AWSO-EC-10] [Tier C - Integration] Seeding refuses non-relocatable targets and replaces, never writes through, symlinked pointers inside the cloned venv
Given a matching main checkout and worktree where (a) the worktree path contains a space, (b) the worktree path makes "#!<wt>/.venv/bin/python" longer than 127 bytes, and (c) the source venv's "site-packages/_link.pth" is a symlink to a file outside the venv that contains "<repo_root>/src"
When bootstrap-seed runs for each
Then (a) and (b) print "PYTHON_VENV_SEEDED=0" and no "<wt>/.venv" is created
And (c) prints "PYTHON_VENV_SEEDED=1", the outside file keeps its original bytes, and "<wt>/.venv/lib/python3.12/site-packages/_link.pth" is a regular file, not a symlink, holding the line "<wt>/src"

Scenario: [AWSO-EC-11] [Tier C - Integration] bootstrap_worktree.sh bootstraps a polyglot monorepo without root Python or Web manifests
Given the AWSO-EC-09 main checkout and a linked worktree with identical lockfiles, with recording fakes "uv" (exit 0 when its argv contains "--check"), "npm", and "cargo" first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then it exits 0, the fake uv recorded exactly one invocation with argv ["--directory", "apps/align-worker", "sync", "--check"], the fake npm recorded exactly ["--prefix", "apps/learning-web", "install"], and the fake cargo recorded ["check", "--workspace"]

Scenario: [AWSO-EC-12] [Tier C - Integration] run_task_checks takes the project from each row's uv command in a multi-subproject monorepo, including operators without spaces and a literal cd, and strips inherited isolation when the project is ambiguous
Given a pool slot with no root pyproject.toml and two Python subprojects "apps/a" and "apps/b", each holding pyproject.toml, uv.lock, "src/", and a ".venv" symlink to its own epic-worktree venv with an executable "bin/python", and a test process environment set to build_isolated_python_env(slot, {"PATH": <PATH>}, project_subdir="apps/a")
When run_task_checks.run_command runs, in the slot with timeout 30, the command "printf '%s|%s|%s' \"$UV_NO_SYNC\" \"$UV_PROJECT_ENVIRONMENT\" \"$PYTHONPATH\"" followed by (a) "; true || uv --directory apps/b run pytest", (b) "; true || uv --directory apps/a run pytest; true || uv --directory apps/b run pytest", (c) ";false&&uv --directory apps/a run pytest;true||uv --directory apps/b run pytest", and (d) "; cd apps/b&&true||uv run pytest"
Then (a) and (d) print UV_NO_SYNC "1", UV_PROJECT_ENVIRONMENT equal to the resolved "apps/b" epic venv, and a PYTHONPATH whose first entry is "<slot>/apps/b/src"
And (b) and (c) print UV_NO_SYNC "1", an empty UV_PROJECT_ENVIRONMENT, and a PYTHONPATH containing neither "<slot>/apps/a/src" nor the isolation shim directory, and run_task_checks writes one stderr line containing "python isolation not applied" for each of them
And the agy_dispatch direct non-pool launch env with the slot as cwd carries UV_NO_SYNC "1" and no UV_PROJECT_ENVIRONMENT or D3NEXUS_EDITABLE_REMAP key
```

## Dimension 3 State Transitions and Idempotency

```gherkin
Scenario: [AWSO-ST-01] [Tier C - Integration] Active writer locks defer cloning, and the clone starts unlocked once the writer releases
Given a source "target" with "debug/.cargo-lock" held by a child process through fcntl.flock LOCK_EX, a FIFO "debug/build.fifo", and a bound Unix socket "debug/daemon.sock"
When clone_apfs_tree_safe(src, dst, lock_wait_polls=4, lock_poll_interval=0.05) runs while the lock is held
Then it returns status "skipped_locked" and dst does not exist
When the child releases the lock and clone_apfs_tree_safe runs again
Then it returns status "cloned", and "dst/debug/.cargo-lock", "dst/debug/build.fifo", and "dst/debug/daemon.sock" do not exist while all three still exist in src

Scenario: [AWSO-ST-02] [Tier C - Integration] Changed lockfiles fall back to a normal uv sync, a failed check triggers the real sync, and Rust target is seeded before cargo check
Given a linked worktree whose uv.lock differs from the main checkout's (which has a healthy ".venv"), a pyproject with optional dependencies and a "dev" dependency group, a Cargo.toml, and a gitignored "<repo_root>/target/debug/app.bin", with recording fake "uv" and fake "cargo" (which records whether "target/debug/app.bin" exists when invoked) first on PATH
When "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then it exits 0, the fake uv recorded exactly one invocation with argv ["sync", "--all-extras", "--group", "dev"], and "<worktree>/.venv" does not exist
And the fake cargo recorded argv ["check", "--workspace"] with "target_seeded" true
When a second worktree has an identical uv.lock and the fake uv exits 1 whenever its argv contains "--check"
Then the fake uv recorded ["sync", "--all-extras", "--group", "dev", "--check"] followed by ["sync", "--all-extras", "--group", "dev"]

Scenario: [AWSO-ST-03] [Tier C - Integration] cleanup_slots_report restores verified IDE title noise on merged slots but preserves real edits
Given slot 1, merged into the epic branch and dirty only by a ".vscode/settings.json" edit that changes "window.title" and "workbench.colorCustomizations", slot 2, merged and dirty by a ".vscode/settings.json" edit that changes only "editor.tabSize", and slot 3, merged and dirty by a "window.title" change plus " M src/app.py"
When cleanup_slots_report(repo, epic_dir, epic_slug, pool_size=3) runs
Then "removed" contains "epic/<slug>-slot-1", "preserved_dirty" equals ["epic/<slug>-slot-2", "epic/<slug>-slot-3"], and the slot 1 directory no longer exists
And slot 2 and slot 3 keep their modified ".vscode/settings.json" bytes and slot 3 keeps its "src/app.py" modification

Scenario: [AWSO-ST-04] [Tier C - Integration] init_slots sweeps a ghost occupying the slot path before creating the real slot worktree
Given ".worktrees/<epic>-slot-1" exists unregistered and holds only ".devtool/features/done/", and ".worktrees/" has no ".metadata_never_index"
When "manage_worker_pool.py init <epic> --pool-size 1" runs
Then it exits 0, "git worktree list --porcelain" lists "<epic>-slot-1" on branch "refs/heads/epic/<slug>-slot-1", the slot holds the tracked "README.md", ".worktrees/<epic>-slot-1/.devtool/features/done" does not exist, and ".worktrees/.metadata_never_index" exists

Scenario: [AWSO-ST-05] [Tier C - Integration] Shared marker locks block writers during the clone and its fallback copy, and a writer that appears mid-copy or an unreadable marker discards it
Given a source "target" with an unlocked "debug/.cargo-lock", and a fake "cp" first on PATH that records whether a non-blocking LOCK_EX on "debug/.cargo-lock" is refused, then creates "release/.cargo-lock" held by a child through fcntl.flock LOCK_EX, then runs "/bin/cp" with its arguments
When clone_apfs_tree_safe(src, dst) runs
Then the fake cp recorded that the LOCK_EX attempt was refused, and the call returns status "skipped_locked" with detail "writer_started_during_clone" while dst does not exist
And with a fresh source and a fake "cp" that instead creates "release/.cargo-lock" held by a child through fcntl.flock LOCK_EX and exits 1 without copying, clone_apfs_tree_safe(src, dst) takes the copytree fallback, records from inside that copy that a non-blocking LOCK_EX on "debug/.cargo-lock" is refused, and returns status "skipped_locked" with detail "writer_started_during_clone" while dst does not exist
And when "debug/.cargo-lock" has mode 000, a fresh clone_apfs_tree_safe returns status "skipped_locked" with detail "lock_probe_error"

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
```

## Dimension 4 Architecture Isolation and Zero-Bloat Boundaries

```gherkin
Scenario: [AWSO-AR-01] [Tier C - Integration] The storage engine and isolation shim are stdlib-only leaves that never mutate the parent environment
Given "scripts/_worktree_storage.py" and "scripts/_isolation_site/sitecustomize.py"
When their AST imports are inspected and "python3 -I <kit>/scripts/_worktree_storage.py --help" runs from a temporary directory outside the repository
Then every imported top-level module name in both files is in sys.stdlib_module_names, and the help run exits 0 and lists "bootstrap-seed"
And calling build_isolated_python_env, check_disk_budget, and clone_apfs_tree_safe leaves os.environ byte-identical

Scenario: [AWSO-AR-02] [Tier C - Integration] PoolWorkspaceStrategy delegates cloning to the engine and never symlinks a heavy cow_copy mount it could not clone
Given "skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py" and a gitignored epic "target" holding a 65 MiB sparse file, with a fake failing "cp" first on PATH
When its mount constants and source text are inspected and materialize_mounts(epic_wt, slot) runs
Then DEFAULT_SYMLINK_MOUNTS equals ("node_modules", "apps/*/node_modules", "Pods", ".venv", "apps/*/.venv") and DEFAULT_COW_COPY_MOUNTS ends with (".astro", "apps/*/.astro", "target", ".gradle", "android/.gradle", "packages/*/android/.gradle", "packages/*/android/local.properties", ".build", ".pytest_cache", ".mypy_cache", ".ruff_cache")
And the source contains neither the cp argument '"-R"' nor "symlinks=False"
And the slot has no "target" entry at all and materialized["symlink"] does not contain "target"

Scenario: [AWSO-AR-03] [Tier C - Integration] agy_dispatch injects isolation on both launch paths without mutating os.environ
Given a pool slot with a root pyproject.toml, a symlinked ".venv", and "src/" used as cwd, and a fake launcher that captures its env argument
When agy_dispatch launches once through the direct non-pool path and once through the pool attempt path with launch mode "direct"
Then both captured envs carry UV_NO_SYNC "1" and a first PYTHONPATH entry of "<slot>/src"
And os.environ is byte-identical before and after both launches

Scenario: [AWSO-AR-04] [Tier C - Integration] worktree-gc checks symlinks first, never traverses bridge symlinks, and never deletes protected worktrees
Given (a) unregistered ".worktrees/scratch" holding the user file "notes.txt", (b) registered merged "untracked_epic" holding an untracked, non-ignored "tests/new_test.py", (c) registered merged "demo-slot-2" whose ".devtool/state/demo.heartbeat.json" slot "slot-2" has status "working" and a path equal to it, and (d) ".worktrees/Hub", a symlink to "../../Hub", a sibling git repository holding "target/debug/app.bin" and its own unregistered ".worktrees/old" ghost
When "d3nexus worktree-gc --repo-root <repo> --apply --prune-caches --json" runs
Then (a), (b), and (c) still exist with their files and are "DIRTY_PROTECTED" with reasons "unexpected_files", "uncommitted_changes", and "live_heartbeat" respectively
And (d) is "BRIDGE_SYMLINK_PROTECTED" with reason "symlink" and a null "logical_bytes", ".worktrees/Hub" still points to "../../Hub", and the sibling repository's "target/debug/app.bin" and ".worktrees/old" still exist

Scenario: [AWSO-AR-05] [Tier C - Integration] Skill docs describe the new mount split, automatic isolation, and worktree-gc, and verify.sh registers every AWSO suite
Given the updated skill documents and "scripts/verify.sh"
When check_document.py, word counts, and token assertions run
Then "skills/dev-implementation/SKILL.md", "skills/using-git-worktrees/SKILL.md", and "skills/subagent-driven-development/SKILL.md" each still contain 'UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"' and mention "build_isolated_python_env" and "_worktree_storage.py exec"
And "skills/dev-implementation/SKILL.md" and "skills/using-git-worktrees/SKILL.md" mention "d3nexus worktree-gc", "skills/using-git-worktrees/SKILL.md" mentions "BRIDGE_SYMLINK_PROTECTED", "skills/dev-implementation/SKILL.md" no longer contains "symlinks for `target`" and stays at or below 4500 words
And "scripts/verify.sh" registers all five "tests/test_awso_*.py" suites under section "29"

Scenario: [AWSO-AR-06] [Tier C - Integration] pool_mounts accepts an optional boolean consistently across the registry validator, the JSON Schema, and PoolWorkspaceStrategy
Given a check_quality.json carrying the exact lyrics-sync "pool_mounts" block [{"path": ".venv", "mode": "symlink", "optional": true}, {"path": ".pytest_cache", "mode": "cow_copy", "optional": true}, {"path": ".mypy_cache", "mode": "cow_copy", "optional": true}, {"path": ".ruff_cache", "mode": "cow_copy", "optional": true}]
When validate_quality_contract.py validates the registry, the JSON Schema "pool_mounts" item properties are read, and PoolWorkspaceStrategy.from_repo(...) loads it
Then the registry validates with 0 findings, PoolWorkspaceStrategy reports validation_errors == (), no resolved rule path equals "work" or "out", and the allowed entry keys of _provider_manifest_common.py, _stack_lifecycle_registry.py, and check-quality.schema.json are all exactly {"path", "mode", "optional"}
And an entry {"path": "x", "mode": "symlink", "optional": "yes"} yields the finding "invalid_pool_mount_optional" from the validator and a validation error from PoolWorkspaceStrategy, while an entry with "extra": 1 still yields "unknown_field"

Scenario: [AWSO-AR-07] [Tier C - Integration] resume_context and check_tasks never treat a .worktrees bridge symlink as a worktree, and low_disk_space is an accepted checkpoint
Given a workspace where repository "nexus" has ".worktrees/D3Nexus" as a symlink to "../../D3Nexus" and a real registered worktree ".worktrees/feature_a" holding ".devtool/features/task_02_y.md" with status "todo", and the sibling repository "D3Nexus" holds ".devtool/features/task_01_x.md" with status "in-progress", ".devtool/epic/hub_epic/" and a modified tracked file under it
When resume_context.py scans active tasks across the workspace, check_tasks collects worktrees for the slugs "feature_a" and "D3Nexus" and resolves the active epic of "nexus", and "resume_context.py --checkpoint low_disk_space --epic demo --next 'free disk'" runs
Then the nexus scan output names "feature_a" and never attributes "task_01_x" to a nexus worktree, no collected worktree path lies under "nexus/.worktrees/D3Nexus", the active epic resolved for "nexus" is not "hub_epic", and the checkpoint command exits 0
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

Scenario: [AWSO-FR-04] [Tier C - Integration] Disk BLOCK halts pool init and the lifecycle runner with a remediation decision, including a BLOCK raised inside init_slots, while WARN continues
Given an epic fixture packaged for Stage 3
When "manage_worker_pool.py init <epic> --pool-size 1" and LifecycleRunner.step_implementation() run (a) with D3NEXUS_DISK_MIN_GB "1000000", and (b) with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "1000000"
Then under (a) init exits 3, creates no "<epic>-slot-1", and prints "d3nexus worktree-gc --all-repos --apply --prune-caches"
And under (a) step_implementation returns False with state.halt_reason "LOW_DISK_SPACE", heartbeat checkpoint event "low_disk_space", and a pending decision of kind "blocker" whose reason contains "d3nexus worktree-gc --all-repos --apply --prune-caches" and "d3nexus clean-cache"
And under (b) init exits 0, creates "<epic>-slot-1", and prints a line containing "WARN"
And (c) with D3NEXUS_DISK_MIN_GB "5", D3NEXUS_DISK_WARN_GB "15", and _worktree_storage.check_disk_budget patched to measure 20 GiB free on its first call and 1 GiB on every later call, step_implementation returns False with state.halt_reason "LOW_DISK_SPACE", checkpoint event "low_disk_space", a "blocker" pending decision whose reason contains "during worker pool init", and no "<epic>-slot-1"
```

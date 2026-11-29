---
id: "task_01_worktree_storage_engine"
status: "done"
priority: "high"
assignee: null
epic: "apfs_worktree_storage_optimization"
dueDate: null
created: "2026-11-29T14:00:00+07:00"
modified: "2026-11-29T11:15:51Z"
completedAt: "2026-11-29T11:15:51Z"
labels: ["architecture", "concurrency", "storage", "worktree"]
order: "a01"
review_tier: "full"
---

# Task 01: Worktree Storage Engine and Import-Isolation Shim

Epic: [apfs_worktree_storage_optimization](../../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)

## Requirement Analysis

Create the stdlib-only leaf module `scripts/_worktree_storage.py` and the stdlib-only shim `scripts/_isolation_site/sitecustomize.py` that every later task builds on: race-safe APFS/reflink cloning (shared marker locks held for the whole clone, post-clone recheck, scrub, bounded fallback); `.metadata_never_index`; the two-tier disk budget; monorepo subproject discovery from the quality manifests and `pool_mounts`; the installation fingerprint; `.venv` seeding with safe relinking of editable `.pth`, finder, `direct_url.json`, shebang, and trampoline launchers; lockfile-gated cache seeding (`node_modules`, `.dart_tool`); `parse_uv_command`; subproject-aware `build_isolated_python_env` with forced `UV_NO_SYNC` on shared venvs, explicit selection of a real venv, nested-call cleanup, and the editable remap consumed by the shim (destination paths first, longest foreign prefix next); per-command project selection with a conservative fallback for ambiguous monorepos; ghost detection including regenerable-cache-only leftovers; strict IDE title-noise restoration; and the `bootstrap-seed` and `exec` CLI subcommands (spec §4–§7; Principal Review round 1 findings 1–7 and 9–10, round 2 findings 1, 2, 4, and 7, round 3 findings 1–2; `[SE-02]`, `[SE-03]`, `[SE-04]`, `[SE-07]`, `[SE-08]`, `[SE-12]`, `[SE-15]`–`[SE-20]`, `[SE-23]`, `[SE-25]`, `[SE-27]`, `[SE-28]`).

## Files

Allowed files:
- `scripts/_worktree_storage.py` (new)
- `scripts/_isolation_site/sitecustomize.py` (new)
- `tests/test_awso_storage_engine.py` (new)

Read-only context:
- `.devtool/epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md`
- `.devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md`
- `.devtool/epic/apfs_worktree_storage_optimization/2026-11-29-apfs-worktree-storage-optimization-design.md`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `scripts/resume_context.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- One leaf module keeps filesystem, lock, venv, and disk logic out of the 2,000+ line registry, pool, and runner files and fixes the contract Tasks 02–04 build against in parallel.
- Every mutating primitive fails closed: unknown registration, an active or unreadable writer lock, an unsupported filesystem, a non-relocatable path, or a symlinked source results in "do nothing" plus one stderr line, never a partial or physical multi-gigabyte copy, and never a write outside the destination.
- The shim is the only way to stop parent-only modules leaking into a slot while keeping the spec's O(1) `.venv` symlinks (`[SE-19]`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/_worktree_storage.py` (new): `CloneResult`, `clone_apfs_tree_safe`, `probe_active_writer_lock`, `scrub_ephemeral_locks`, `ensure_worktrees_spotlight_noindex`, `DiskBudget`, `DiskBudgetError`, `check_disk_budget`, `Subprojects`, `discover_subprojects`, `default_python_project`, `dependency_fingerprint`, `UvCommand`, `parse_uv_command`, `seed_python_venv`, `relink_venv_paths`, `seed_build_caches`, `strip_isolation_env`, `build_isolated_python_env`, `uv_projects_in_shell`, `build_command_python_env`, `SHIM_DIR`, `ghost_reason`, `is_ghost_worktree_dir`, `list_registered_worktrees`, `find_ghost_worktrees`, `sweep_ghost_worktrees`, `restore_ide_title_noise`, `main`.
  - `scripts/_isolation_site/sitecustomize.py` (new): the remap shim and its pure `remap_path`.
  - `tests/test_awso_storage_engine.py` (new): Tier C1 tests for the fourteen covered scenarios.
- **Downstream Callers**: none yet — Tasks 02–05 add the callers.
- **Cross-Platform Bridges**: none; the non-Darwin `cp --reflink=always` branch is selected by `sys.platform`.
- **Target Coverage Threshold**: >= 90% line coverage of `scripts/_worktree_storage.py`.

### BDD SCENARIOS

Covers: AWSO-HP-01, AWSO-HP-02, AWSO-HP-03, AWSO-HP-11, AWSO-EC-01, AWSO-EC-02, AWSO-EC-03, AWSO-EC-04, AWSO-EC-09, AWSO-EC-10, AWSO-ST-01, AWSO-ST-05, AWSO-AR-01, AWSO-FR-01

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

Scenario: [AWSO-HP-11] [Tier C - Integration] The isolation shim remaps shared editable paths so parent-only modules cannot leak into a slot nested under the main checkout, including nested dispatch and the exec launcher
Given a main checkout "<main>" whose linked epic worktree "<main>/.worktrees/epic" has a root pyproject.toml, committed "src/demo/__init__.py", "src/legacy_mod.py", and "ext/extpkg/__init__.py", and a functional venv whose site-packages holds "_editable_impl_demo.pth" pointing at "<epic_wt>/src" plus a setuptools-style editable finder, installed from a .pth, whose MAPPING maps 'extpkg' to '<epic_wt>/ext/extpkg', and a linked pool slot "<main>/.worktrees/epic-slot-1" whose ".venv" symlinks to that venv and whose "src/" lacks "legacy_mod.py"
When "<slot>/.venv/bin/python" imports "demo", "extpkg", and "legacy_mod" (a) with the environment from build_isolated_python_env(slot), (b) with the plain inherited environment, (c) after build_isolated_python_env(epic_wt, base_env=<the slot environment>), and (d) through "python3 scripts/_worktree_storage.py exec --worktree <slot> -- <slot>/.venv/bin/python" with the plain inherited environment
Then (a) and (d) keep "<slot>/src" in sys.path, resolve "demo" to "<slot>/src/demo/__init__.py" and "extpkg" to "<slot>/ext/extpkg/__init__.py", and fail "import legacy_mod" with "ModuleNotFoundError"
And (b) imports "legacy_mod" from "<epic_wt>/src/legacy_mod.py" and "extpkg" from "<epic_wt>/ext/extpkg/__init__.py", proving the shim is what remaps them
And (c) yields a PYTHONPATH without "<slot>/src" and without the shim directory, no D3NEXUS_EDITABLE_REMAP key, and UV_PROJECT_ENVIRONMENT "<epic_wt>/.venv"
And remap_path with destination root "<main>" and foreign root "<main>/.worktrees/epic" maps "<main>/.worktrees/epic/src" to "<main>/src" and returns "<main>/tools" unchanged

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

Scenario: [AWSO-ST-01] [Tier C - Integration] Active writer locks defer cloning, and the clone starts unlocked once the writer releases
Given a source "target" with "debug/.cargo-lock" held by a child process through fcntl.flock LOCK_EX, a FIFO "debug/build.fifo", and a bound Unix socket "debug/daemon.sock"
When clone_apfs_tree_safe(src, dst, lock_wait_polls=4, lock_poll_interval=0.05) runs while the lock is held
Then it returns status "skipped_locked" and dst does not exist
When the child releases the lock and clone_apfs_tree_safe runs again
Then it returns status "cloned", and "dst/debug/.cargo-lock", "dst/debug/build.fifo", and "dst/debug/daemon.sock" do not exist while all three still exist in src

Scenario: [AWSO-ST-05] [Tier C - Integration] Shared marker locks block writers during the clone and its fallback copy, and a writer that appears mid-copy or an unreadable marker discards it
Given a source "target" with an unlocked "debug/.cargo-lock", and a fake "cp" first on PATH that records whether a non-blocking LOCK_EX on "debug/.cargo-lock" is refused, then creates "release/.cargo-lock" held by a child through fcntl.flock LOCK_EX, then runs "/bin/cp" with its arguments
When clone_apfs_tree_safe(src, dst) runs
Then the fake cp recorded that the LOCK_EX attempt was refused, and the call returns status "skipped_locked" with detail "writer_started_during_clone" while dst does not exist
And with a fresh source and a fake "cp" that instead creates "release/.cargo-lock" held by a child through fcntl.flock LOCK_EX and exits 1 without copying, clone_apfs_tree_safe(src, dst) takes the copytree fallback, records from inside that copy that a non-blocking LOCK_EX on "debug/.cargo-lock" is refused, and returns status "skipped_locked" with detail "writer_started_during_clone" while dst does not exist
And when "debug/.cargo-lock" has mode 000, a fresh clone_apfs_tree_safe returns status "skipped_locked" with detail "lock_probe_error"

Scenario: [AWSO-AR-01] [Tier C - Integration] The storage engine and isolation shim are stdlib-only leaves that never mutate the parent environment
Given "scripts/_worktree_storage.py" and "scripts/_isolation_site/sitecustomize.py"
When their AST imports are inspected and "python3 -I <kit>/scripts/_worktree_storage.py --help" runs from a temporary directory outside the repository
Then every imported top-level module name in both files is in sys.stdlib_module_names, and the help run exits 0 and lists "bootstrap-seed"
And calling build_isolated_python_env, check_disk_budget, and clone_apfs_tree_safe leaves os.environ byte-identical

Scenario: [AWSO-FR-01] [Tier C - Integration] bootstrap-seed never byte-copies a venv and blocks on low disk before touching the worktree
Given a main checkout and a linked worktree with matching dependency fingerprints and a healthy "<repo_root>/.venv"
When bootstrap-seed runs (a) with a fake failing "cp" first on PATH and D3NEXUS_DISK_MIN_GB "0", and (b) with D3NEXUS_DISK_MIN_GB "1000000"
Then (a) exits 0, prints "PYTHON_VENV_SEEDED=0", writes "skipped_unsupported_fs" to stderr, and "<wt>/.venv" does not exist
And (b) exits 3, writes "BLOCK" and "d3nexus worktree-gc --all-repos --apply --prune-caches" to stderr, and "<wt>/.venv" does not exist
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_storage_engine.py::test_awso_hp_01_clone_preserves_mtime_and_relative_symlinks` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_storage_engine.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_stack_lifecycle_registry.py tests/test_ohk_python_env_and_doc_refusal.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_worktree_storage.py scripts/_isolation_site/sitecustomize.py tests/test_awso_storage_engine.py && ruff format --check scripts/_worktree_storage.py scripts/_isolation_site/sitecustomize.py tests/test_awso_storage_engine.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_worktree_storage.py tests/test_awso_storage_engine.py --ignore-missing-imports --follow-imports=silent && mypy --strict scripts/_worktree_storage.py scripts/_isolation_site/sitecustomize.py` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_storage_engine.py --junitxml=build/test-results/awso_task_01.xml` | exit 0; results build/test-results/awso_task_01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (measured on this macOS APFS host, 2026-11-29)**: `cp -c -a` keeps `st_mtime` exactly and relative symlinks; BSD `cp` prints `"<path> is a socket (not copied)"`, still exits `0`, and recreates FIFOs; a read-only `fcntl.flock(fd, LOCK_EX | LOCK_NB)` raises `BlockingIOError` against both `flock` and POSIX `lockf` holders; `uv 0.10.2` supports `uv sync --check`; `git worktree remove` (no `--force`) succeeds when only ignored files remain.
- **Source (`_stack_lifecycle_registry.py` `L1805-L1850`)**: `_is_untracked_and_gitignored(repo_dir, rel_path)` is the gitignore rule to mirror (in a work tree; `git ls-files -- <rel>` empty; `git check-ignore -q -- <rel>` or `-- <rel>/` exit 0, or a directory with no unignored and at least one ignored child). Re-implement it privately; never import the registry.
- **Source (`scripts/resume_context.py` `L675-L760`)**: `sync_window_title()` writes only the top-level keys `"window.title"` and `"workbench.colorCustomizations"` of `.vscode/settings.json`. **Source (`run_external_review.py`)**: `_parse_strict_json_decimal` / `_json_strict_equal` are the strict-JSON pattern to re-implement privately (type-exact recursion, `Decimal` floats, non-finite constants rejected).
- **Source (consumer layouts, read-only, 2026-11-29)**: `D3Nexus` — root `Cargo.toml` only; `python-quality.json` `"bootstrap": [["uv", "--directory", "apps/align-worker", "sync"]]` and capabilities `["uv", "--directory", "apps/align-worker", "run", ...]`; `web-quality.json` capabilities `["npm", "--prefix", "apps/learning-web", ...]`; `apps/learning-web/package-lock.json`; ghosts holding only regenerated `apps/learning-web/.astro/*` and `node_modules/*` files. `nexus` — `.fvmrc`, root `pubspec.yaml` `workspace:`, `pubspec.lock`, no `melos.yaml`. `lyrics-sync` — ghosts holding only `.devtool/**` or `.metadata_never_index`.
- **New contract — module rules**: Python 3.11+ stdlib only in both files; no function mutates `os.environ`; every `git` call is `subprocess.run(["git", "-C", str(dir), ...], capture_output=True, text=True, check=False, timeout=30)` and treats `OSError`, `subprocess.TimeoutExpired`, or a non-zero exit as "unknown"; tests load the module through `importlib.util.spec_from_file_location` inside each test, so V1 fails with exit 1; functional venvs in tests come from `python -m venv --without-pip`.
- **New contract — cloning**:
  - `CloneStatus = Literal["cloned", "copied_fallback", "skipped_locked", "skipped_unsupported_fs", "skipped_missing", "skipped_exists", "skipped_mismatch"]`; `@dataclass(frozen=True) class CloneResult: status: CloneStatus; method: Literal["cp_clone", "reflink", "copytree", "copy2", "none"]; detail: str = ""`.
  - `DEFAULT_MAX_FALLBACK_BYTES = 64 * 1024 * 1024`, `LOCK_WAIT_POLLS = 4`, `LOCK_POLL_INTERVAL_SEC = 0.5`, `SCRUB_MAX_DEPTH = 3`, `ACTIVE_LOCK_MARKERS = {"target": ("*/.cargo-lock",), ".venv": (".lock",), ".gradle": ("*/*.lock", "*/*/*.lock"), ".build": (".lock", "*.db-wal")}` keyed by `src.name`.
  - `clone_apfs_tree_safe(src, dst, *, max_fallback_bytes=DEFAULT_MAX_FALLBACK_BYTES, lock_wait_polls=LOCK_WAIT_POLLS, lock_poll_interval=LOCK_POLL_INTERVAL_SEC) -> CloneResult`, in order: (1) `src` neither exists nor is a symlink → `skipped_missing`; (2) `dst` exists or is a symlink → `skipped_exists`; (3) `dst.parent.mkdir(parents=True, exist_ok=True)`; (4) acquire `LOCK_SH | LOCK_NB` on every regular, non-symlink marker file (read-only fds); `BlockingIOError` or any `*.db-wal` file → release all, sleep `lock_poll_interval`, retry up to `lock_wait_polls` times, then `skipped_locked` detail `active_writer`; any other `OSError` while opening or locking → release all and return `skipped_locked` detail `lock_probe_error`; (5) holding the shared locks, if `os.stat(src).st_dev != os.stat(dst.parent).st_dev` go to step (6) with detail `cross_device`; else run `["cp", "-c", "-a", str(src), str(dst)]` (method `cp_clone`) on `sys.platform == "darwin"` or `["cp", "--reflink=always", "-a", str(src), str(dst)]` (method `reflink`), by bare name so a PATH stub can replace `cp`; cp exit 0 with `dst` present is the copy, and step (6) is skipped; (6) otherwise, **still holding the locks**, remove any partial `dst`; when `max_fallback_bytes > 0` and the `lstat` logical size of `src` (walk without following symlinks, stop once the total exceeds the limit) is `<= max_fallback_bytes`, copy with `shutil.copytree(src, dst, symlinks=True, ignore_dangling_symlinks=True)` (method `copytree`) or `shutil.copy2(src, dst, follow_symlinks=False)` (method `copy2`); an `OSError` from that copy removes any partial `dst`; with no copy made, release the locks and return `skipped_unsupported_fs`; (7) still holding the locks after whichever copy ran, re-glob the markers: a marker path not in the held set, or any `*.db-wal`, means a writer started — remove `dst`, release the locks, and return `skipped_locked` detail `writer_started_during_clone`; (8) release the locks, run `scrub_ephemeral_locks(dst, src.name)`, and return `cloned` for a cp copy or `copied_fallback` for a fallback copy. The shared locks therefore cover the whole of either copy (`[SE-20]`, `[SE-28]`).
  - `skipped_locked` and `skipped_unsupported_fs` each write one stderr line `f"_worktree_storage: {status} {src} -> {dst}: {detail}"`.
  - `probe_active_writer_lock(src: Path) -> bool`: `True` when step (4) would not acquire every marker on its first attempt (including `lock_probe_error`).
  - `scrub_ephemeral_locks(dst: Path, marker_key: str) -> list[str]`: unlink regular-file matches of `ACTIVE_LOCK_MARKERS.get(marker_key, ())`, then unlink every FIFO or socket (`lstat`) within depth `SCRUB_MAX_DEPTH` using `os.scandir` without following symlinks; return sorted relative POSIX paths; non-directory `dst` → `[]`.
- **New contract — housekeeping**:
  - `ensure_worktrees_spotlight_noindex(worktrees_dir: Path) -> bool`: `mkdir(parents=True, exist_ok=True)` then `os.open(worktrees_dir / ".metadata_never_index", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)`; `True` when created, `False` on `FileExistsError`.
  - `DISK_WARN_GB_DEFAULT = 15.0`, `DISK_MIN_GB_DEFAULT = 5.0`, `RECLAIMABLE_CACHE_DIRS = (".venv", "target", ".gradle", ".build", "build", ".dart_tool", ".pytest_cache", ".mypy_cache", ".ruff_cache")`, `REGENERABLE_CACHE_NAMES = frozenset({*RECLAIMABLE_CACHE_DIRS, "node_modules", ".astro", ".next", ".nuxt", ".svelte-kit", ".turbo", ".vite", ".parcel-cache"})`.
  - `@dataclass(frozen=True) class DiskBudget: status: Literal["OK", "WARN", "BLOCK"]; free_bytes: int; free_gb: float; warn_gb: float; min_gb: float; message: str`; `class DiskBudgetError(RuntimeError)` whose `__init__(self, budget)` calls `super().__init__(budget.message)` and stores `self.budget`.
  - `check_disk_budget(path, *, env=None, disk_usage=shutil.disk_usage) -> DiskBudget`: `D3NEXUS_DISK_WARN_GB` / `D3NEXUS_DISK_MIN_GB` from `env` (default `os.environ`); empty, unparsable, negative, or non-finite → default; `0` disables that tier; measures the nearest existing ancestor of `path`; `BLOCK` if `min_gb > 0 and free_gb < min_gb`, else `WARN` if `warn_gb > 0 and free_gb < warn_gb`, else `OK`. Messages: OK → `""`; WARN → `f"WARN: {free_gb:.1f} GiB free (< {warn_gb:g} GiB). Reclaim space with: d3nexus worktree-gc --all-repos --prune-caches"` plus `"; reclaimable caches: "` and up to 10 existing `<path>/.worktrees/<entry>/<cache>` paths for `cache` in `RECLAIMABLE_CACHE_DIRS` (no size walk); BLOCK → `f"BLOCK: {free_gb:.1f} GiB free (< {min_gb:g} GiB). Refusing to create worktrees or start worker waves. Run: d3nexus worktree-gc --all-repos --apply --prune-caches && d3nexus clean-cache"`.
- **New contract — subprojects and uv parsing**:
  - `@dataclass(frozen=True) class Subprojects: python: tuple[str, ...]; node: tuple[str, ...]`; `discover_subprojects(root: Path) -> Subprojects`. Python candidates: `"."` when `root/"pyproject.toml"` exists; `project_subdir` of every `uv` command in `.agents/quality/python-quality.json` `"bootstrap"` and `"capabilities"` (list or `{"command": [...]}` values); parents of non-glob `.agents/quality/check_quality.json` `pool_mounts` paths whose last segment is `.venv`. Node candidates: `"."` when `root/"package.json"` exists; values after `--prefix` (npm), `--dir` or `-C` (pnpm), `--cwd` (yarn) in `.agents/quality/web-quality.json` capability commands; parents of non-glob `pool_mounts` paths whose last segment is `node_modules`. Keep only safe relative paths (no `..`, not absolute) whose directory holds `pyproject.toml` / `package.json`; unique; `"."` first, then sorted. Unreadable or invalid JSON contributes nothing.
  - `default_python_project(root: Path) -> str | None`: `"."` when `root/"pyproject.toml"` exists, else the only entry of `discover_subprojects(root).python`, else `None`.
  - `@dataclass(frozen=True) class UvCommand: subcommand: str | None; project_subdir: str`; `parse_uv_command(argv: Sequence[str]) -> UvCommand`: `subcommand=None, project_subdir="."` unless `Path(argv[0]).name == "uv"`. Value-taking options `UV_VALUE_OPTIONS = frozenset({"--directory", "--project", "--python", "-p", "--config-file", "--cache-dir", "--color", "--index", "--default-index", "--index-url", "--extra-index-url", "--find-links", "-f", "--with", "--group", "--extra", "--package", "--env-file"})` consume the next token; `--directory`/`--project` (also `--opt=value`) are captured; the first non-option token is the subcommand; scanning continues after the subcommand until `--` or the first positional (for `run`, the program to run). `--project` wins over `--directory`; unsafe or absolute values → `"."`; result normalised to a POSIX relative path.
- **New contract — fingerprint and seeding**:
  - `DESCRIPTIVE_PROJECT_KEYS = frozenset({"description", "readme", "authors", "maintainers", "keywords", "classifiers", "urls", "license", "license-files"})`; `dependency_fingerprint(project_dir: Path) -> str | None`: `None` unless `uv.lock` and `pyproject.toml` are files and the TOML parses; else `sha256(uv.lock bytes + b"\0" + json.dumps({"build-system": ..., "project": {k: v for k, v in project.items() if k not in DESCRIPTIVE_PROJECT_KEYS}, "dependency-groups": ..., "tool.uv": ...}, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()` (missing sections → `null`).
  - `seed_python_venv(repo_root, worktree, *, project_subdir=".") -> CloneResult` with `src_dir = repo_root/project_subdir`, `dst_dir = worktree/project_subdir`: same resolved project dir → `skipped_exists` detail `self`; `dst_dir/".venv"` exists or is a symlink → `skipped_exists`; `src_dir/".venv"` is a symlink or not a directory → `skipped_mismatch` detail `source_not_real_dir`; either fingerprint `None` or unequal → `skipped_mismatch` detail `fingerprint`; `src_dir/".venv/bin/python"` not executable → `skipped_missing`; `new_python = str(dst_dir.resolve() / ".venv" / "bin" / "python")` containing whitespace or `len(("#!" + new_python).encode()) > 127` → `skipped_mismatch` detail `nonrelocatable_path`; else `clone_apfs_tree_safe(src_dir/".venv", dst_dir/".venv", max_fallback_bytes=0)` and, only when `cloned`, `relink_venv_paths(dst_dir/".venv", src_dir, dst_dir)`.
  - `relink_venv_paths(venv, old_root, new_root) -> list[str]`: old forms `{str(old_root), str(old_root.resolve())}` longest first; replacement `str(new_root.resolve())`; pattern `(?<![A-Za-z0-9_./-])(<alternation>)(?=/|$|["'\s:;,)\]])` with `re.MULTILINE`. Targets: `lib/python*/site-packages/*.pth` and `__editable__*finder.py` (whole text, UTF-8, skip on `UnicodeDecodeError`); `lib/python*/site-packages/*.dist-info/direct_url.json` (JSON; rewrite `url` only when it equals `file://<old>` or starts with `file://<old>/`); regular files in `bin/` starting with `b"#!"` (rewrite within their first three lines only). Skip a target whose parent directory does not resolve inside `venv.resolve()`. A target that is a symlink is read through the link and never opened for writing (dangling or unreadable → skip); when its text needs a rewrite, the symlink entry itself is replaced by a regular file holding the rewritten text, so the clone stops pointing at parent-relative content while the link target keeps its bytes (`[SE-23]`). Every write goes to a sibling temp file in the entry's own directory, copies the mode bits (`os.stat`, following links), and `os.replace`s the entry at its in-venv path. Return sorted paths relative to `venv`.
  - `NODE_LOCKFILES = ("pnpm-lock.yaml", "package-lock.json", "yarn.lock", "bun.lock", "bun.lockb")`; `seed_build_caches(repo_root, worktree) -> dict[str, CloneResult]` keyed by relative path, attempting only entries present in `repo_root`, absent in `worktree`, and `_is_untracked_and_gitignored(repo_root, rel)`: `target`, `.gradle`, `secureFiles` at the root; `.dart_tool` at the root only when `pubspec.lock` exists in both roots with equal bytes; `<sub>/node_modules` for each `discover_subprojects(repo_root).node` entry only when at least one `NODE_LOCKFILES` file exists in `repo_root/<sub>` and every lockfile present on either side exists on both with equal bytes. Each uses `clone_apfs_tree_safe` with the default fallback.
- **New contract — environment isolation**:
  - `SHIM_DIR = Path(__file__).resolve().parent / "_isolation_site"`; marker variables `D3NEXUS_PYISO_PYTHONPATH` and `D3NEXUS_PYISO_PATH` hold the `os.pathsep`-joined entries the last injection prepended, and `D3NEXUS_PYISO_VENV` the venv it selected; `D3NEXUS_EDITABLE_REMAP` holds `os.pathsep`-joined `<foreign_root>=<root>` pairs that all share the destination root on the right.
  - `strip_isolation_env(env: Mapping[str, str]) -> dict[str, str]`: copy; remove the entries listed in `D3NEXUS_PYISO_PYTHONPATH` from `PYTHONPATH` and in `D3NEXUS_PYISO_PATH` from `PATH` (an emptied `PYTHONPATH` key is dropped); drop `UV_PROJECT_ENVIRONMENT` and `VIRTUAL_ENV` when equal to `D3NEXUS_PYISO_VENV`; drop `D3NEXUS_EDITABLE_REMAP` and the three markers. `UV_NO_SYNC` is kept.
  - `build_isolated_python_env(worktree_root, base_env=None, *, project_subdir=None) -> dict[str, str]`: `env = dict(os.environ if base_env is None else base_env)`; `sub = project_subdir if project_subdir is not None else default_python_project(worktree_root)`; `sub is None` → return `env` unchanged. `root = worktree_root.resolve()`, `proj = root / sub`, `venv = worktree_root / sub / ".venv"`. States: (a) `venv.is_symlink()` — `target = venv.resolve()`; without `target/"bin"/"python"` return `env` unchanged; else inject shared with `target`; (b) `venv.is_dir()` with `bin/python` — inject local with `venv.resolve()`; (c) `venv` absent — main checkout = parent of `git rev-parse --path-format=absolute --git-common-dir`; return `env` unchanged if unknown, equal to `root`, lacking `<main>/<sub>/.venv/bin/python`, or if `dependency_fingerprint(proj)` is `None` or differs from `<main>/<sub>`'s; else inject shared with `(<main>/<sub>/.venv).resolve()`; any other state → `env` unchanged.
  - Injection (both kinds): first `env = strip_isolation_env(env)`; set `UV_PROJECT_ENVIRONMENT` and `VIRTUAL_ENV` to `str(venv_dir)`; `src_entry = str(proj / "src")` if that directory exists else `str(proj)`; prepend `str(venv_dir / "bin")` to `PATH`; drop empty entries and duplicates of prepended entries. Shared: `env["UV_NO_SYNC"] = "1"` (forced); prepend `[src_entry, str(SHIM_DIR)]` to `PYTHONPATH`; `D3NEXUS_EDITABLE_REMAP` = pairs `<p>=<root>` for every resolved `git worktree list --porcelain` checkout path `p != root` of the repository. Local: `env.setdefault("UV_NO_SYNC", "1")`; prepend `[src_entry]` to `PYTHONPATH`. Record the prepended entries in the two path markers and `str(venv_dir)` in `D3NEXUS_PYISO_VENV`.
  - `uv_projects_in_shell(command: str) -> tuple[str, ...] | None` (`[SE-25]`, `[SE-28]`) returns the directories, relative to the worktree root, from which each `uv` in a Bash command starts, or `None` when that cannot be known. Tokenise with ``lex = shlex.shlex(command, posix=True, punctuation_chars="();<>|&`")``, `lex.whitespace_split = True` (`ValueError` → `None`), so `&&`, `||`, `;`, `|`, `&`, `(`, `)`, and unquoted backticks split tokens even without surrounding spaces; cut the tokens into segments at every token made only of those characters. Track `cwd = "."` through the segments in order: skip leading `NAME=value` assignments (`^[A-Za-z_][A-Za-z0-9_]*=`); a `cd` with exactly one argument that is a relative literal path (no `$`, `~`, `*`, `?`, `[`, not starting with `-` or `/`) sets `cwd = posixpath.normpath(posixpath.join(cwd, arg))`; any other `cd`, `pushd`, `popd`, a `cd` result starting with `..`, or a `cd` in a command that also holds a `(` token marks the cwd unknown. For every segment token `i` with `Path(token).name == "uv"`: an unknown cwd → return `None`; else `d = posixpath.normpath(posixpath.join(cwd, parse_uv_command(segment[i:]).project_subdir))`, and `d` starting with `..` → return `None`. Return the unique `d` values in first-seen order (`()` when the command holds no `uv`).
  - `build_command_python_env(worktree_root, base_env=None, *, command_projects: Sequence[str] | None = ()) -> tuple[dict[str, str], str]` (`[SE-25]`): `env = dict(os.environ if base_env is None else base_env)`. `command_projects is None` → `(env, "none")` when `discover_subprojects(worktree_root).python` is empty, else the `"ambiguous"` fallback below. Otherwise map each directory, as `uv` does, to its nearest ancestor (itself included, up to `worktree_root`) holding `pyproject.toml`, ignoring directories with none, and let `named` be the unique results. Exactly one `named` entry → `(build_isolated_python_env(worktree_root, env, project_subdir=named[0]), "explicit")`. No `named` entry → `sub = default_python_project(worktree_root)`; `sub` not `None` → `(build_isolated_python_env(worktree_root, env, project_subdir=sub), "auto")`; `sub is None` and `discover_subprojects(worktree_root).python` empty → `(env, "none")`. Every other case (several named projects, or several subprojects and none named) → `(fallback, "ambiguous")` where `fallback = strip_isolation_env(env)` with `UV_NO_SYNC` forced to `"1"` when any discovered Python subproject's `.venv` is a symlink, else `setdefault("UV_NO_SYNC", "1")`; no venv, `PYTHONPATH`, or shim entry is added.
- **New contract — shim (`scripts/_isolation_site/sitecustomize.py`)** (`[SE-23]`): runs at interpreter start-up after `.pth` processing; reads `D3NEXUS_EDITABLE_REMAP` and does nothing when it is empty, malformed, or its pairs do not all share one right-hand side (the destination `root`). Module-level pure function `remap_path(path: str, root: str, foreign_roots: Sequence[str], prefix: str) -> str | None`: `rp = os.path.realpath(path)`; unchanged when `rp` equals or lies under `os.path.realpath(prefix)`; the candidates are `root` (an identity mapping) and every foreign root; pick the **longest** candidate `c` with `rp == c` or `rp.startswith(c + os.sep)`; no match, or `c == root`, → unchanged, so the destination's own paths survive although the main checkout is an ancestor of `.worktrees/<slot>`; a foreign `c` → `root + rp[len(c):]` if that path exists, else `None`. A foreign root nested under `root`, or `root` nested under a foreign root, is decided by the longer, more specific prefix. Start-up applies `remap_path(p, root, foreign_roots, sys.prefix)`. Rewrite `sys.path` in place (drop `None`, de-duplicate in order); for each object in `sys.meta_path` whose module (`sys.modules.get(type-or-object __module__)`) defines a `dict` `MAPPING` or `NAMESPACES`, remap `str` values and lists of `str`, dropping keys that remap to `None`. Every step is wrapped in `try/except Exception: pass`. Afterwards, find another `sitecustomize` on `sys.path` excluding this file's directory with `importlib.machinery.PathFinder.find_spec`, and when found load and execute it under the module name `_d3nexus_chained_sitecustomize`.
- **New contract — ghosts and IDE noise**:
  - `ghost_reason(path: Path) -> str | None`: `None` for a symlink or non-directory. Walk with `os.scandir` (no following). A top-level symlink → `None`. Any directory whose name is in `REGENERABLE_CACHE_NAMES` is accepted with its whole subtree (inner symlinks included). Otherwise only directories, regular `.DS_Store` / `.metadata_never_index` files, and a non-symlink `.devtool` tree without symlinks are accepted; anything else → `None`. Return `"regenerable_cache_only"` when an accepted cache directory holds at least one entry, else `"metadata_only"`. `is_ghost_worktree_dir(path) = ghost_reason(path) is not None`.
  - `list_registered_worktrees(repo_root) -> set[Path] | None` (resolved `worktree <path>` lines; `None` when git fails); `find_ghost_worktrees(repo_root) -> list[Path]`: `[]` when `<repo_root>/.worktrees` is not a directory or registration is `None`; for each sorted child, check `is_symlink()` first and skip it, then keep unregistered directories with a non-`None` `ghost_reason`. `sweep_ghost_worktrees(repo_root) -> list[str]`: re-check `ghost_reason` right before `shutil.rmtree`; return sorted removed names; skip `OSError`.
  - `TITLE_SYNC_KEYS = ("window.title", "workbench.colorCustomizations")`; `restore_ide_title_noise(worktree) -> bool`: `git status --porcelain` must exit 0 with non-empty lines exactly `[" M .vscode/settings.json"]`; both `git show HEAD:.vscode/settings.json` and the working file must parse strictly as JSON objects; after removing `TITLE_SYNC_KEYS` from both they must be strictly equal; then `git -c core.hooksPath=/dev/null checkout -- .vscode/settings.json` (no `post-checkout` hook runs, so callers may hold the pool state lock) and return whether it exited 0; any other case returns `False` without writing.
- **New contract — CLI `exec`** (`[SE-27]`): `exec --worktree PATH [--project DIR] -- CMD [ARGS...]` is the launcher for commands run outside the kit runners. A missing or empty `CMD` → stderr, return `2`. `projects = (DIR,)` with `--project`, else `(parse_uv_command(CMD).project_subdir,)` when `Path(CMD[0]).name == "uv"`, else `()`; `env, outcome = build_command_python_env(worktree, dict(os.environ), command_projects=projects)`; `"ambiguous"` → one stderr line `_worktree_storage: python isolation not applied (ambiguous project); pass --project`; then `os.execvpe(CMD[0], CMD, env)`, and on `OSError` write it to stderr and return `127`. `os.environ` is never mutated.
- **New contract — CLI** (`main(argv=None) -> int`; `if __name__ == "__main__": sys.exit(main())`): required subcommand, `bootstrap-seed --repo-root PATH --worktree PATH` or `exec` (above). Resolve both; missing directory → stderr, return `2`. `budget = check_disk_budget(repo_root)`; print `DISK_STATUS=<status>`; BLOCK → message to stderr, return `3` before any write; WARN → message to stderr. When `worktree.parent == (repo_root/".worktrees").resolve()`, call `ensure_worktrees_spotlight_noindex`. `subs = discover_subprojects(repo_root)`; print `PYTHON_SUBPROJECTS=` and `NODE_SUBPROJECTS=` (comma-joined). Call `seed_python_venv` for each Python subproject; print `PYTHON_SEEDED_PROJECTS=` (those returning `cloned`) and `PYTHON_VENV_SEEDED=1` when that list is non-empty, else `PYTHON_VENV_SEEDED=0`. Unless `repo_root == worktree`, call `seed_build_caches`. Print `SEEDED_PATHS=` with `<sub>/.venv` entries (`.venv` for `"."`) followed by cache paths whose result is `cloned` or `copied_fallback`. Return `0`.

## Definition of Done

- [x] `scripts/_worktree_storage.py` and `scripts/_isolation_site/sitecustomize.py` implement every contract above with stdlib imports only and pass `mypy --strict` (V2, V4) — exit 0, 36 passed, mypy --strict 2 source files clean
- [x] All fourteen assigned scenarios pass with JUnit XML at `build/test-results/awso_task_01.xml` (V2, V5) — exit 0, 36 passed, 14/14 scenarios in JUnit XML
- [x] Registry and bootstrap regression suites still pass with the new modules present (V3) — exit 0, 17 passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed Python files (V4) — exit 0, ruff + format + mypy 9/2 files clean

## Dependencies & Blockers

- None (Wave 1 root task).

## References & Rollback

- Reference HLD: [apfs_worktree_storage_optimization.md](../../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)
- Rollback: delete `scripts/_worktree_storage.py`, `scripts/_isolation_site/`, and `tests/test_awso_storage_engine.py`; no existing file changes.

---
id: "task_01_worktree_storage_engine"
status: "todo"
priority: "high"
assignee: null
epic: "apfs_worktree_storage_optimization"
dueDate: null
created: "2026-11-29T14:00:00+07:00"
modified: "2026-11-29T07:00:00Z"
completedAt: null
labels: ["architecture", "concurrency", "storage", "worktree"]
order: "a01"
review_tier: "full"
---

# Task 01: Worktree Storage Engine (`scripts/_worktree_storage.py`)

Epic: [apfs_worktree_storage_optimization](../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)

## Requirement Analysis

Create the stdlib-only leaf module `scripts/_worktree_storage.py` that every later task builds on: safe APFS/reflink cloning with writer-lock probing, ephemeral lock/FIFO scrubbing and a bounded non-CoW fallback; `.metadata_never_index` creation; the two-tier disk budget; the dependency fingerprint; `.venv` CoW seeding with boundary-safe relinking of editable `.pth` / finder files and `bin/` shebangs; gitignored cache seeding; the three-state `build_isolated_python_env`; ghost-worktree detection and sweeping; IDE title-noise restoration; and the `bootstrap-seed` CLI consumed by `bootstrap_worktree.sh` in Task 02. The module imports nothing from the kit, so registry, pool, runners, and the GC CLI can all depend on it without cycles (spec §4, §5.1, §5.2, §6.1, §6.2, §7.3; `[SE-02]`, `[SE-03]`, `[SE-04]`, `[SE-07]`, `[SE-08]`, `[SE-12]`).

## Files

Allowed files:
- `scripts/_worktree_storage.py` (new)
- `tests/test_awso_storage_engine.py` (new)

Read-only context:
- `.devtool/epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md`
- `.devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md`
- `.devtool/epic/apfs_worktree_storage_optimization/2026-11-29-apfs-worktree-storage-optimization-design.md`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- One leaf module keeps filesystem, lock, venv, and disk logic out of the 2,000+ line registry, pool, and runner files, and lets Tasks 02–04 proceed in parallel against a fixed contract.
- Every mutating primitive is fail-closed: an unknown worktree registration, an active writer lock, or an unsupported filesystem results in "do nothing" plus one stderr line, never a partial or physical multi-gigabyte copy.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/_worktree_storage.py` (new): `CloneResult`, `clone_apfs_tree_safe`, `probe_active_writer_lock`, `scrub_ephemeral_locks`, `ensure_worktrees_spotlight_noindex`, `DiskBudget`, `DiskBudgetError`, `check_disk_budget`, `dependency_fingerprint`, `seed_python_venv`, `relink_venv_paths`, `seed_build_caches`, `build_isolated_python_env`, `is_ghost_worktree_dir`, `list_registered_worktrees`, `find_ghost_worktrees`, `sweep_ghost_worktrees`, `restore_ide_title_noise`, `main`.
  - `tests/test_awso_storage_engine.py` (new): Tier C1 tests for the ten covered scenarios.
- **Downstream Callers**: none yet — Tasks 02, 03, and 04 add the callers.
- **Cross-Platform Bridges**: none; the non-Darwin `cp --reflink=always` branch is selected by `sys.platform`.
- **Target Coverage Threshold**: >= 90% line coverage of `scripts/_worktree_storage.py`.

### BDD SCENARIOS

Covers: AWSO-HP-01, AWSO-HP-02, AWSO-HP-03, AWSO-EC-01, AWSO-EC-02, AWSO-EC-03, AWSO-EC-04, AWSO-ST-01, AWSO-AR-01, AWSO-FR-01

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

Scenario: [AWSO-ST-01] [Tier C - Integration] Active writer locks defer cloning, and the clone starts unlocked once the writer releases
Given a source "target" with "debug/.cargo-lock" held by a child process through fcntl.flock LOCK_EX, a FIFO "debug/build.fifo", and a bound Unix socket "debug/daemon.sock"
When clone_apfs_tree_safe(src, dst, lock_wait_polls=4, lock_poll_interval=0.05) runs while the lock is held
Then it returns status "skipped_locked" and dst does not exist
When the child releases the lock and clone_apfs_tree_safe runs again
Then it returns status "cloned", and "dst/debug/.cargo-lock", "dst/debug/build.fifo", and "dst/debug/daemon.sock" do not exist while all three still exist in src

Scenario: [AWSO-AR-01] [Tier C - Integration] _worktree_storage.py is a stdlib-only leaf that never mutates the parent environment
Given "scripts/_worktree_storage.py"
When its AST imports are inspected and "python3 -I <kit>/scripts/_worktree_storage.py --help" runs from a temporary directory outside the repository
Then every imported top-level module name is in sys.stdlib_module_names, the help run exits 0 and lists "bootstrap-seed"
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
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_worktree_storage.py tests/test_awso_storage_engine.py && ruff format --check scripts/_worktree_storage.py tests/test_awso_storage_engine.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_worktree_storage.py tests/test_awso_storage_engine.py --ignore-missing-imports --follow-imports=silent && mypy --strict scripts/_worktree_storage.py` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_storage_engine.py --junitxml=build/test-results/awso_task_01.xml` | exit 0; results build/test-results/awso_task_01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (measured on this macOS APFS host, 2026-11-29)**: `cp -c -a` keeps `st_mtime` exactly (`1700000000.0`) and relative symlinks (`readlink` unchanged); BSD `cp` prints `"<path> is a socket (not copied)"` and still exits `0`, and recreates FIFOs; a read-only `os.open(..., O_RDONLY)` plus `fcntl.flock(fd, LOCK_EX | LOCK_NB)` raises `BlockingIOError` both when another process holds `flock` and when it holds a POSIX `lockf` lock.
- **Source (`skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` `L1805-L1850`)**: `_is_untracked_and_gitignored(repo_dir, rel_path)` is the gitignore rule to mirror: inside a work tree, `git ls-files -- <rel>` empty, then `git check-ignore -q -- <rel>` or `-- <rel>/` exit 0, or (directory) no unignored children and at least one ignored child. Re-implement it privately as `_is_untracked_and_gitignored`; never import the registry.
- **New contract — module rules**: Python 3.11+ stdlib only (`from __future__ import annotations`, `argparse`, `dataclasses`, `fcntl`, `hashlib`, `json`, `os`, `re`, `shutil`, `stat`, `subprocess`, `sys`, `time`, `tomllib`, `pathlib`, `typing`, `collections.abc`, `datetime` allowed); no function mutates `os.environ`; every `git` call runs as `subprocess.run(["git", "-C", str(dir), ...], capture_output=True, text=True, check=False, timeout=30)` and treats `OSError`/`subprocess.TimeoutExpired`/non-zero exit as "unknown"; tests load the module through `importlib.util.spec_from_file_location` inside each test (not at collection), so V1 fails with exit 1.
- **New contract — cloning**:
  - `CloneStatus = Literal["cloned", "copied_fallback", "skipped_locked", "skipped_unsupported_fs", "skipped_missing", "skipped_exists", "skipped_mismatch"]`; `@dataclass(frozen=True) class CloneResult: status: CloneStatus; method: Literal["cp_clone", "reflink", "copytree", "copy2", "none"]; detail: str = ""`.
  - `DEFAULT_MAX_FALLBACK_BYTES = 64 * 1024 * 1024`, `LOCK_WAIT_POLLS = 4`, `LOCK_POLL_INTERVAL_SEC = 0.5`, `SCRUB_MAX_DEPTH = 3`, `ACTIVE_LOCK_MARKERS: dict[str, tuple[str, ...]] = {"target": ("*/.cargo-lock",), ".venv": (".lock",), ".gradle": ("*/*.lock", "*/*/*.lock"), ".build": (".lock", "*.db-wal")}`.
  - `clone_apfs_tree_safe(src: Path, dst: Path, *, max_fallback_bytes: int = DEFAULT_MAX_FALLBACK_BYTES, lock_wait_polls: int = LOCK_WAIT_POLLS, lock_poll_interval: float = LOCK_POLL_INTERVAL_SEC) -> CloneResult`, in order: (1) `src` neither exists nor is a symlink → `skipped_missing`; (2) `dst` exists or is a symlink → `skipped_exists` (never overwrite or nest); (3) `dst.parent.mkdir(parents=True, exist_ok=True)`; (4) probe, and while active sleep `lock_poll_interval` up to `lock_wait_polls` times, then `skipped_locked`; (5) if `os.stat(src).st_dev != os.stat(dst.parent).st_dev` skip straight to the fallback with detail `cross_device`; (6) run `["cp", "-c", "-a", str(src), str(dst)]` (method `cp_clone`) when `sys.platform == "darwin"`, else `["cp", "--reflink=always", "-a", str(src), str(dst)]` (method `reflink`), always by bare name so a PATH stub can replace `cp`; (7) exit 0 and `dst` exists → `scrub_ephemeral_locks(dst, src.name)` → `cloned`; (8) otherwise remove any partial `dst` (`unlink` for files/symlinks, `shutil.rmtree` for directories), then if `max_fallback_bytes > 0` and the `lstat`-based logical size of `src` (walk without following symlinks, stop as soon as the running total exceeds the limit) is `<= max_fallback_bytes`, copy with `shutil.copytree(src, dst, symlinks=True, ignore_dangling_symlinks=True)` (method `copytree`) or `shutil.copy2(src, dst, follow_symlinks=False)` (method `copy2`), scrub, and return `copied_fallback`; else return `skipped_unsupported_fs`.
  - `skipped_locked` and `skipped_unsupported_fs` each write exactly one line to `sys.stderr`: `f"_worktree_storage: {status} {src} -> {dst}: {detail}"`.
  - `probe_active_writer_lock(src: Path) -> bool`: for each glob in `ACTIVE_LOCK_MARKERS.get(src.name, ())`, any match ending in `.db-wal` that is a regular file → `True`; any regular, non-symlink match whose read-only non-blocking `flock(LOCK_EX)` raises `BlockingIOError` → `True` (release with `LOCK_UN` on success; other `OSError` → ignore that marker); otherwise `False`.
  - `scrub_ephemeral_locks(dst: Path, marker_key: str) -> list[str]`: unlink regular-file matches of `ACTIVE_LOCK_MARKERS.get(marker_key, ())` under `dst`, then walk `dst` with `os.scandir` (no symlink following) to depth `SCRUB_MAX_DEPTH` unlinking entries whose `lstat` mode is `S_ISFIFO` or `S_ISSOCK`; return sorted POSIX paths relative to `dst`; a non-directory `dst` returns `[]`.
- **New contract — housekeeping**:
  - `ensure_worktrees_spotlight_noindex(worktrees_dir: Path) -> bool`: `mkdir(parents=True, exist_ok=True)`, then `os.open(worktrees_dir / ".metadata_never_index", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)`; `True` when created, `False` on `FileExistsError`; runs on every platform.
  - `DISK_WARN_GB_DEFAULT = 15.0`, `DISK_MIN_GB_DEFAULT = 5.0`, `RECLAIMABLE_CACHE_DIRS = (".venv", "target", ".gradle", ".build", "build", ".dart_tool", ".pytest_cache", ".mypy_cache", ".ruff_cache")`.
  - `@dataclass(frozen=True) class DiskBudget: status: Literal["OK", "WARN", "BLOCK"]; free_bytes: int; free_gb: float; warn_gb: float; min_gb: float; message: str`; `class DiskBudgetError(RuntimeError)` whose `__init__(self, budget: DiskBudget)` calls `super().__init__(budget.message)` and stores `self.budget`.
  - `check_disk_budget(path: Path, *, env: Mapping[str, str] | None = None, disk_usage: Callable[[str], Any] = shutil.disk_usage) -> DiskBudget`: reads `D3NEXUS_DISK_WARN_GB` / `D3NEXUS_DISK_MIN_GB` from `env` (default `os.environ`); an empty, unparsable, negative, or non-finite value uses the default; `0` disables that tier. Measures the nearest existing ancestor of `path`; `free_gb = free_bytes / 2**30`; `BLOCK` if `min_gb > 0 and free_gb < min_gb`, else `WARN` if `warn_gb > 0 and free_gb < warn_gb`, else `OK`.
  - Messages: OK → `""`; WARN → `f"WARN: {free_gb:.1f} GiB free (< {warn_gb:g} GiB). Reclaim space with: d3nexus worktree-gc --all-repos --prune-caches"` plus, when `<path>/.worktrees` exists, `"; reclaimable caches: "` and up to 10 existing `<path>/.worktrees/<entry>/<cache>` paths for `cache` in `RECLAIMABLE_CACHE_DIRS` (names only, no size walk); BLOCK → `f"BLOCK: {free_gb:.1f} GiB free (< {min_gb:g} GiB). Refusing to create worktrees or start worker waves. Run: d3nexus worktree-gc --all-repos --apply --prune-caches && d3nexus clean-cache"`.
- **New contract — Python environments**:
  - `dependency_fingerprint(root: Path) -> str | None`: `None` unless both `root/"uv.lock"` and `root/"pyproject.toml"` are files and the TOML parses; else `sha256(uv.lock bytes + b"\0" + json.dumps({"project.dependencies": ..., "project.optional-dependencies": ..., "dependency-groups": ..., "tool.uv": ...}, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()` with missing sections as `null`.
  - `seed_python_venv(repo_root: Path, worktree: Path) -> CloneResult`: `repo_root.resolve() == worktree.resolve()` → `skipped_exists` detail `self`; `worktree/".venv"` exists or is a symlink → `skipped_exists`; either fingerprint `None` or unequal → `skipped_mismatch`; `repo_root/".venv/bin/python"` not executable (`os.access(..., os.X_OK)`) → `skipped_missing`; else `clone_apfs_tree_safe(repo_root/".venv", worktree/".venv", max_fallback_bytes=0)` and, only when `cloned`, `relink_venv_paths(worktree/".venv", repo_root, worktree)`.
  - `relink_venv_paths(venv: Path, old_root: Path, new_root: Path) -> list[str]`: old forms `{str(old_root), str(old_root.resolve())}` longest first; replacement `str(new_root.resolve())`; regex `(?<![A-Za-z0-9_./-])(<alternation>)(?=/|$|["'\s:;,)\]])` with `re.MULTILINE`. Rewrite whole text of `lib/python*/site-packages/*.pth` and `lib/python*/site-packages/__editable__*finder.py` (UTF-8; skip on `UnicodeDecodeError`), and only the first line of regular non-symlink files in `bin/` whose bytes start with `b"#!"`. Write via a sibling temp file, copy the original mode bits, then `os.replace`. Never touch other files. Return sorted paths relative to `venv`.
  - `SEED_CACHE_DIRS = ("target", ".gradle", ".dart_tool", "secureFiles")`; `seed_build_caches(repo_root: Path, worktree: Path) -> dict[str, CloneResult]`: for each name present in `repo_root`, absent in `worktree`, and `_is_untracked_and_gitignored(repo_root, name)`, call `clone_apfs_tree_safe(repo_root/name, worktree/name)` with the default fallback; return only attempted names.
  - `build_isolated_python_env(worktree_root: Path, base_env: Mapping[str, str] | None = None) -> dict[str, str]`: start from `dict(os.environ if base_env is None else base_env)`; let `root = worktree_root.resolve()`, `venv = worktree_root/".venv"`. (a) `venv.is_symlink()`: `target = venv.resolve()`; if `target/"bin"/"python"` does not exist return the copy unchanged, else inject with `target`. (b) `venv.is_dir()`: when `venv/"bin"/"python"` exists, only `setdefault("UV_NO_SYNC", "1")`. (c) `venv` absent: main checkout = parent of `git rev-parse --path-format=absolute --git-common-dir`; return unchanged if unknown, equal to `root`, lacking `<main>/.venv/bin/python`, or if `dependency_fingerprint(root)` is `None` or differs from the main checkout's; else inject with `(<main>/.venv).resolve()`. Injection: `setdefault("UV_NO_SYNC", "1")`; set `UV_PROJECT_ENVIRONMENT` and `VIRTUAL_ENV` to `str(venv_dir)`; prepend `str(root/"src")` if that directory exists else `str(root)` to `PYTHONPATH`, and `str(venv_dir/"bin")` to `PATH`, each with `os.pathsep`, dropping empty entries and any existing duplicate of the prepended entry.
- **New contract — ghosts and IDE noise**:
  - `GHOST_METADATA_NAMES = frozenset({".devtool", ".DS_Store", ".metadata_never_index"})`; `is_ghost_worktree_dir(path: Path) -> bool`: `False` for a symlink or non-directory; every top-level entry must be a non-symlink `.devtool` directory tree without symlinks, a regular `.DS_Store` or `.metadata_never_index` file, or a directory tree holding only directories and `.DS_Store` files.
  - `list_registered_worktrees(repo_root: Path) -> set[Path] | None`: resolved paths from `git worktree list --porcelain` `worktree <path>` lines; `None` when git fails.
  - `find_ghost_worktrees(repo_root: Path) -> list[Path]`: `[]` when `<repo_root>/.worktrees` is not a directory or registration is `None` (fail closed); else sorted non-symlink child directories that are unregistered and `is_ghost_worktree_dir`. `sweep_ghost_worktrees(repo_root: Path) -> list[str]` re-checks `is_ghost_worktree_dir` right before `shutil.rmtree` and returns the sorted removed names, skipping any `OSError`.
  - `restore_ide_title_noise(worktree: Path) -> bool`: `git status --porcelain` must exit 0 and its non-empty lines must equal exactly `[" M .vscode/settings.json"]`; then `git checkout -- .vscode/settings.json`, returning whether that exited 0.
- **New contract — CLI** (`main(argv: list[str] | None = None) -> int`, `if __name__ == "__main__": sys.exit(main())`): required subcommand `bootstrap-seed --repo-root PATH --worktree PATH`. Resolve both; a missing directory → message on stderr, return `2`. `budget = check_disk_budget(repo_root)`; print `DISK_STATUS=<status>`; BLOCK → message to stderr, return `3` before any write; WARN → message to stderr. When `worktree.parent == (repo_root/".worktrees").resolve()`, call `ensure_worktrees_spotlight_noindex(repo_root/".worktrees")`. Print `PYTHON_VENV_SEEDED=1` only when `seed_python_venv` returned `cloned`, else `PYTHON_VENV_SEEDED=0`. Unless `repo_root == worktree`, call `seed_build_caches`. Print `SEEDED_PATHS=` with the comma-joined names that were `cloned` or `copied_fallback` (`.venv` first). Return `0`.

## Definition of Done

- [ ] `scripts/_worktree_storage.py` implements every contract above with stdlib imports only and passes `mypy --strict` (V2, V4)
- [ ] All ten assigned scenarios pass with JUnit XML at `build/test-results/awso_task_01.xml` (V2, V5)
- [ ] Registry and bootstrap regression suites still pass with the new module present (V3)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed Python files (V4)

## Dependencies & Blockers

- None (Wave 1 root task).

## References & Rollback

- Reference HLD: [apfs_worktree_storage_optimization.md](../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)
- Rollback: delete `scripts/_worktree_storage.py` and `tests/test_awso_storage_engine.py`; no existing file changes.

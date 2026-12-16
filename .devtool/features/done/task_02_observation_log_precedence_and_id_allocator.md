---
id: "task_02_observation_log_precedence_and_id_allocator"
status: "done"
priority: "high"
assignee: null
epic: "kit_foundation_hygiene_and_memory"
dueDate: null
created: "2026-12-17T04:35:00+07:00"
modified: "2026-12-16T22:49:48Z"
completedAt: "2026-12-16T22:49:48Z"
labels: ["concurrency", "architecture", "cli"]
order: "a02"
review_tier: "full"
---

# Task 02: Add Source-Aware Observation Log Precedence, Active Duplicate-ID Check, and Locked next-id Allocator

Epic: [kit_foundation_hygiene_and_memory](../../epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md)

## Requirement Analysis

`scripts/observation_log_tools.py` currently has three reliability gaps: (1) `resolve_log_dir()` checks `_git_common_dir_parent(cwd)` before `D3NEXUS_OBS_DIR`, allowing a stale repo-local `skill-observations/` directory to shadow the pinned shared log, and lacks distinct exit-`2` diagnostics when `D3NEXUS_OBS_DIR` / `D3NEXUS_OBS_LOG` / `--log-dir` targets are missing (`LCD-2`); (2) `check_observation_log()` does not detect duplicate observation IDs among active `.md` files; and (3) concurrent sessions lack a `fcntl.flock`-serialized `next-id` command that advances `archive/.id-floor` atomically without creating phantom parent directories.

## Files

Allowed files:
- `scripts/observation_log_tools.py`
- `tests/test_kfhm_observation_log_tooling_integration.py` (new)

Read-only context:
- `.devtool/epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md`
- `.devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md`
- `scripts/resume_context.py`
- `tests/test_observation_log_hygiene.py`
- `tests/test_task_observer_id_allocator.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Promoting `D3NEXUS_OBS_DIR` ahead of `_git_common_dir_parent(cwd)` when `allow_pinned_fallback=True` without falling back silently on missing paths ensures misconfigured environment variables fail loudly with exit `2` instead of mutating a stale local log.
- Keeping duplicate-ID checks strictly scoped to active `log_dir/*.md` files catches collisions before merge while leaving historical duplicates in `archive/` (`2122`, `2304`) undisturbed.
- Locking `log_dir / ".obs.lock"` with `fcntl.flock(LOCK_EX)` across the entire scan-and-write critical section guarantees collision-free sequential IDs under parallel agent execution.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/observation_log_tools.py` (`917` lines): `_default_pinned_log_dir` (`L91-L108`), `resolve_log_dir` (`L110-L131`), `search_observations` (`L380-L402`), `_atomic_write_text` (`L503-L525`), `close_observations` (`L575-L659`), `check_observation_log` (`L768-L790`), `build_parser` (`L792-L855`), and `main` (`L857-L914`).
- **Downstream Callers**: `scripts/resume_context.py` (`L4540`, `L4580`), `tests/test_observation_log_hygiene.py`, `tests/test_task_observer_id_allocator.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage across `_resolve_log_dir_with_source`, `validate_resolved_log_dir`, duplicate active ID checks, and `allocate_next_id`.

### BDD SCENARIOS

Covers: KFHM-HP-03, KFHM-EC-02, KFHM-EC-03, KFHM-ST-01, KFHM-FR-01

```gherkin
Scenario: [KFHM-HP-03] [Tier C - Integration] D3NEXUS_OBS_DIR overrides stale repo-local observation logs and allocate_next_id advances archive/.id-floor skipping date-prefixed files
Given a temporary git repository with a repo-local "skill-observations/observation-log/0010-local-stale.md" entry and a separate directory "<pinned>/observation-log/" containing "0042-pinned-shared.md", "2026-11-25-date-named.md", and "archive/.id-floor" set to "41"
When "observation_log_tools.py search shared" and "observation_log_tools.py next-id" run from inside the temporary repository with "D3NEXUS_OBS_DIR" set to "<pinned>"
Then "search" exits with code 0, prints "#0042 [open]", and omits "#0010"
And "next-id" exits with code 0, prints "0043" to stdout, and updates "<pinned>/observation-log/archive/.id-floor" to "43"

Scenario: [KFHM-EC-02] [Tier C - Integration] Observation schema check rejects duplicate active IDs with exit 1 while ignoring historical duplicates in archive/
Given a temporary "observation-log/" containing two valid active files sharing ID 2150 ("2150-first-collision.md" and "2150-second-collision.md") alongside "archive/2122-old-a.md" and "archive/2122-old-b.md"
When "observation_log_tools.py check --log-dir <log_dir>" runs, and then runs again after removing "2150-second-collision.md"
Then the first run exits with code 1 and prints "duplicate observation id 2150: 2150-first-collision.md, 2150-second-collision.md"
And the second run exits with code 0 and prints "ok   checked 1 active observation files" without failing on "archive/2122-*.md"

Scenario: [KFHM-EC-03] [Tier C - Integration] Observation check ignores broken D3NEXUS_OBS_DIR in default repo mode with exit 0 while failing exit 2 on missing explicit --log-dir or D3NEXUS_OBS_LOG
Given a temporary git repository with no local "skill-observations/" directory and "D3NEXUS_OBS_DIR" pointing to "<tmp>/nonexistent_obs_workspace"
When "observation_log_tools.py check" runs in default repo mode versus with "--log-dir <tmp>/missing_explicit" or "D3NEXUS_OBS_LOG=<tmp>/missing_env_log"
Then default repo mode exits with code 0 and prints "ok   observation-log not present (skipped)"
And both explicit override invocations exit with code 2 and write "not found" naming "--log-dir" or "D3NEXUS_OBS_LOG" to stderr

Scenario: [KFHM-ST-01] [Tier C - Integration] Concurrent allocate_next_id and close_observations processes serialize via fcntl.flock without floor regression or duplicate IDs
Given a temporary "observation-log/" directory containing "0150-closable.md", "0100-seed.md", and "archive/.id-floor" set to "100"
When an external process holds "fcntl.flock(LOCK_EX)" on "<log_dir>/.obs.lock" while "observation_log_tools.py close 150 --resolution 'Closed concurrently' --log-dir <log_dir>" starts, then releases the lock while 12 parallel subprocesses invoke "observation_log_tools.py next-id --log-dir <log_dir>" concurrently
Then "archive/.id-floor" remains "100" until the external lock is released, all 13 subprocesses exit with code 0, the sorted list of 12 next-id stdout tokens contains 12 strictly unique 4-digit IDs >= "0151", and "archive/.id-floor" equals the maximum issued ID ("162") without dropping below any issued ID

Scenario: [KFHM-FR-01] [Tier C - Integration] obs-search, obs-close, and obs-next-id fail exit 2 with distinct diagnostics and zero phantom directories when D3NEXUS_OBS_DIR root or observation-log/ is missing
Given a temporary git repository containing a valid repo-local "skill-observations/observation-log/0001-local.md", path A "<tmp>/missing_root" that does not exist, and path B "<tmp>/root_without_child" that exists as an empty directory without "observation-log/"
When "obs-search", "obs-close", and "obs-next-id" run from inside that repository first with "D3NEXUS_OBS_DIR=<path A>" and then with "D3NEXUS_OBS_DIR=<path B>"
Then all six invocations exit with code 2 without falling back to the repo-local "0001-local.md"
And stderr for path A contains "invalid D3NEXUS_OBS_DIR (root directory not found)", stderr for path B contains "invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory)", "<path A>" still does not exist on disk, and "<path B>/observation-log" still does not exist on disk
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_observation_log_tooling_integration.py::test_kfhm_hp_03_obs_dir_precedence_and_next_id` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_observation_log_tooling_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_observation_log_hygiene.py tests/test_task_observer_id_allocator.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/observation_log_tools.py tests/test_kfhm_observation_log_tooling_integration.py && ruff format --check scripts/observation_log_tools.py tests/test_kfhm_observation_log_tooling_integration.py && mypy --strict scripts/observation_log_tools.py tests/test_kfhm_observation_log_tooling_integration.py` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/kfhm-task-02.xml tests/test_kfhm_observation_log_tooling_integration.py` | exit 0; results build/test-results/kfhm-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/observation_log_tools.py`, `L91-L131`, `L768-L914`)**: `resolve_log_dir(explicit=None, *, cwd=None, allow_pinned_fallback=True) -> Path | None` is called directly by `scripts/resume_context.py` (`L4540`, `L4580`), so its public signature and return type must remain unchanged. `FILENAME_RE` matches `^\d{4}-[a-z0-9-]+\.md$` (already excluding `YYYY-MM-DD-*` date-prefixed names).
- **New contract — `_resolve_log_dir_with_source` & `validate_resolved_log_dir` (`LCD-2`)**:
  - `_resolve_log_dir_with_source(explicit=None, *, cwd=None, allow_pinned_fallback=True) -> tuple[Path | None, str]`:
    1. `explicit` non-empty -> `(Path(explicit).expanduser(), "explicit")`.
    2. `D3NEXUS_OBS_LOG` non-empty -> `(Path(env_val).expanduser(), "env_obs_log")`.
    3. `allow_pinned_fallback` is `True` and `D3NEXUS_OBS_DIR` non-empty -> `(Path(obs_dir_env).expanduser() / "observation-log", "env_obs_dir")` **ahead of** `_git_common_dir_parent(cwd)`, with zero fallback to repo-local or default paths.
    4. `common_parent = _git_common_dir_parent(cwd)`: if not `None`, `candidate = common_parent / "skill-observations" / "observation-log"`; return `(candidate, "repo_local")` if `not allow_pinned_fallback` or `candidate.is_dir()`.
    5. If `allow_pinned_fallback`, return `(_default_pinned_log_dir(), "pinned_default")`; else `(None, "none")`.
  - `resolve_log_dir(...)` returns `_resolve_log_dir_with_source(...)[0]`.
  - `validate_resolved_log_dir(log_dir: Path | None, *, source: str | None = None) -> Path`:
    - When `log_dir is None`, raise `FileNotFoundError("Observation log directory could not be resolved")`.
    - If `log_dir.is_dir()`, return `log_dir`.
    - Infer `effective_source = source`: when `effective_source is None`, detect `"env_obs_dir"` whenever `not os.environ.get("D3NEXUS_OBS_LOG", "").strip()` and `os.environ.get("D3NEXUS_OBS_DIR", "").strip()` satisfies `(Path(os.environ["D3NEXUS_OBS_DIR"].strip()).expanduser() / "observation-log") == log_dir` (so `resume_context.py --close-obs` calling `close_observations(log_dir=...)` without `source` also gets the exact `D3NEXUS_OBS_DIR` error message!).
    - When `effective_source == "env_obs_dir"`: if `not log_dir.parent.is_dir()`, raise `FileNotFoundError(f"invalid D3NEXUS_OBS_DIR (root directory not found): {log_dir.parent} (expected {log_dir})")`; else raise `FileNotFoundError(f"invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory): {log_dir}")`.
    - When `effective_source == "explicit"`: raise `FileNotFoundError(f"Observation log directory not found (--log-dir): {log_dir}")`.
    - When `effective_source == "env_obs_log"`: raise `FileNotFoundError(f"Observation log directory not found (D3NEXUS_OBS_LOG): {log_dir}")`.
    - Otherwise: raise `FileNotFoundError(f"Observation log directory not found: {log_dir}")`.
  - Call `validate_resolved_log_dir(log_dir, source=...)` at entry of `search_observations()`, `close_observations()`, and `allocate_next_id()`.
  - In `main()` for `args.command == "check"`: resolve `log_dir, source = _resolve_log_dir_with_source(args.log_dir, allow_pinned_fallback=False)`. When `source in {"explicit", "env_obs_log"}` and `(log_dir is None or not log_dir.is_dir())`, write `f"check: {exc}\n"` via `validate_resolved_log_dir` to `sys.stderr` and return `2`; otherwise delegate to `check_observation_log(log_dir)` (returning `0` skip when repo-local dir is absent).
- **New contract — Duplicate active ID check in `check_observation_log()` (`L768-L790`)**:
  - Track `ids_to_files: dict[int, list[str]] = {}` across `active_files`: extract integer ID from frontmatter `id` (when valid positive integer) or `int(md_file.name.split("-", 1)[0])` when `FILENAME_RE.match(md_file.name)` holds. For each `obs_id` in `sorted(ids_to_files)` where `len(files) > 1`, append `f"duplicate observation id {obs_id:04d}: {', '.join(sorted(files))}"` to `all_errors`. Never scan `archive/` for duplicate IDs.
- **New contract — `_obs_id_lock`, `allocate_next_id(log_dir: Path, *, source: str | None = None) -> int`, `close_observations` lock, and `next-id` (`obs-next-id` alias) CLI**:
  - Define `@contextlib.contextmanager def _obs_id_lock(log_dir: Path) -> Iterator[None]:` opening `log_dir / ".obs.lock"` in `"a+"` mode, acquiring `fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)`, yielding, and releasing with `fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)` in `finally:`.
  - In `close_observations()` (`L648-L657`), wrap the `archive_dir / ".id-floor"` read-compare-write block inside `with _obs_id_lock(log_dir):` so a concurrent `close_observations()` run can never overwrite a higher floor value written by `allocate_next_id()`.
  - In `allocate_next_id()`: call `validate_resolved_log_dir(log_dir, source=source)` first (never call `log_dir.mkdir(parents=True)`), create `archive_dir = log_dir / "archive"` via `archive_dir.mkdir(exist_ok=True)`, and enter `with _obs_id_lock(log_dir):`.
  - Inside `_obs_id_lock(log_dir)`: scan `log_dir.iterdir()` and `archive_dir.iterdir()` for files (`is_file()`, not ending with `.vi.md`, matching `FILENAME_RE`), collecting `int(p.name.split("-", 1)[0])`; also read `archive_dir / ".id-floor"` if `.is_file()` and stripped text `.isdigit()`, including `int(floor_text)`. Compute `next_id = max(found_ids, default=0) + 1`, write `f"{next_id}\n"` to `archive_dir / ".id-floor"` via `_atomic_write_text()`, and return `next_id`.
  - Add `next-id` subparser (`aliases=["obs-next-id"]`, `--log-dir`) in `build_parser()`; in `main()`, catch `(FileNotFoundError, RuntimeError, ValueError, OSError)` printing `f"obs-next-id: {exc}\n"` to `sys.stderr` and returning `2`, otherwise print `f"{next_id:04d}"` and return `0`.

## Definition of Done

- [x] `resolve_log_dir()` prioritizes `D3NEXUS_OBS_DIR` ahead of repo-local directories without silent fallback, and `validate_resolved_log_dir()` exits `2` with distinct diagnostics on missing root, missing `observation-log/`, or missing explicit `--log-dir` / `D3NEXUS_OBS_LOG` (V2) — exit 0, 9 passed
- [x] `check_observation_log()` rejects duplicate active observation IDs with exit `1` while ignoring historical `archive/` duplicates (V2) — exit 0, 9 passed
- [x] `allocate_next_id()` (`next-id` / `obs-next-id`) and `close_observations()` serialize `.id-floor` updates under shared `fcntl.flock` on `.obs.lock`, skip `YYYY-MM-DD-*` files, never create phantom parent directories, and advance `archive/.id-floor` atomically (V2) — exit 0, 9 passed
- [x] Existing observation log hygiene and ID allocator regression suites pass cleanly (V3) — exit 0, 29 passed
- [x] `ruff check`, `ruff format --check`, and `mypy --strict` pass across all Allowed files (V4) — exit 0, 0 errors across 2 files
- [x] Assigned BDD scenarios pass with a fresh JUnit XML report at `build/test-results/kfhm-task-02.xml` (V5) — exit 0, 9 passed, 5/5 BDD covered, JUnit XML written

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [kit_foundation_hygiene_and_memory.md](../../epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md)
- Rollback: Revert `scripts/observation_log_tools.py` and delete `tests/test_kfhm_observation_log_tooling_integration.py`.

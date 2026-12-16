# Kit Foundation Hygiene, Charter Mobile Globs, and Context Memory Hardening

- **Status**: Approved (Gate 1 passed at `515f8e43`)
- **Date**: 2026-12-17
- **PIC**: trananh
- **Change kind**: feature
- **Target Epic**: `kit_foundation_hygiene_and_memory`
- **Design model**: `gemini-4-carbon-high` (Role 2.1 AI Architect & Reviewer)
- **Tracked Observations**: `#2430`, `#2064`, `#2198`, `#2262`, `#2263`, `#2269`, `#2388` (plus 3 live audit findings: `tests/` ambient Git env isolation, `observation_log_tools.py` `D3NEXUS_OBS_DIR` / duplicate-ID / atomic `next-id`, and Principle #2 linked-worktree `gate < 3` routing)

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Problem Statement and Goals](#problem-statement-and-goals)
- [Structural Inventory](#structural-inventory)
- [Architecture and Data Flow](#architecture-and-data-flow)
- [Component Design](#component-design)
- [Concurrency, Locking, and Pinned Existing-Test Audit](#concurrency-locking-and-pinned-existing-test-audit)
- [Verification Strategy](#verification-strategy)
- [Risks and Dependencies](#risks-and-dependencies)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Premises Checked Against the Repository

| Premise | Repository Shows | Consequence |
|---|---|---|
| Native Android/iOS candidate globs missing from `d3nexus charter init` (`#2430`) | `scripts/project_charter.py:38-66` defines public tuples `CANDIDATE_LOAD_BEARING_GLOBS` and `CANDIDATE_BEHAVIOUR_DOC_GLOBS` (no leading underscore) with Flutter subpaths (`android/app/build.gradle*`, `ios/Runner/Info.plist`) only. | Extend both public tuples additively; `scaffold_charter()` (`scripts/project_charter.py:381-390`) emits only globs matching tracked files, preserving existing Rust/Python/Flutter/OSS outputs. |
| `observation_log_tools.py` ignores `D3NEXUS_OBS_DIR` when a repo-local folder exists, lacks explicit missing-env diagnostics, and misses duplicate IDs | `scripts/observation_log_tools.py:110-131` checks `_git_common_dir_parent(cwd)` before `_default_pinned_log_dir()`, `check_observation_log()` (`L768-789`) skips missing explicit `--log-dir` / `D3NEXUS_OBS_LOG` paths with exit `0` and never checks active ID uniqueness, and `archive/` holds 2 historical duplicate IDs (`2122`, `2304`). `hooks/session-start:53-56` checks `[ -d "$obs_dir" ]`; `scripts/doctor.py` runs 5 repo-local checks without reading `D3NEXUS_OBS_DIR`. | Promote `D3NEXUS_OBS_DIR` ahead of repo-local discovery when `allow_pinned_fallback=True` without silent fallback on missing paths, fail with exit `2` and source-specific diagnostics when `D3NEXUS_OBS_DIR` / `D3NEXUS_OBS_LOG` / `--log-dir` targets are missing, reject duplicate active IDs in `check_observation_log()` (exit `1`), and add locked `next-id` (`d3nexus obs-next-id`) that never creates phantom parent directories. |
| Compact context drops `Next Immediate Step` when decisions are long (`#2269`) | `scripts/resume_context.py:2903-2910` slices `raw_lines[:8]` of `.devtool/state/<slug>.md`, cutting bottom sections (`Repo/Task Status`, `Next Immediate Step`) first with no truncation marker. | Parse state sections explicitly and render `Next Immediate Step` and `Repo/Task Status` ahead of `Recent Decisions Locked`, emitting a truncation pointer line whenever lines are omitted while staying within `<= 4096` UTF-8 bytes. |
| `--state` silently clears pending decisions on `"stopped"` / `"quota"` wording (`#2263`) | `scripts/resume_context.py:1194-1211` omits `stop`, `stopped`, and `quota` from `_is_paused_status()`, and `write_epic_state()` (`L1380-1389`) clears without reporting; `tests/test_lte_lean_output.py:207` requires 1-line stdout on `--state`. | Add `\bstop(?:ped)?\b` and `"quota"` to `_is_paused_status()`, add `--keep-pending`, and report actual clearances inline on the single stdout line so `LTE-HP-04` stays intact. |
| Window-title sync cannot be skipped from CLI and dirties checkout in acceptance test (`#2262`, `#2198`) | `scripts/resume_context.py:920-930` has no `--no-sync-title` or env switch; `tests/test_token_throttling_acceptance.py:1091-1105` runs `--compact` on `REPO_ROOT`; unit tests in `test_fpg_checkpoint_and_briefs.py:628`, `test_phase3_watchdog_se12_and_c7.py:833`, and `test_gfhs_vscode_settings_guard.py` test `sync_window_title` directly. | Add `--no-sync-title` and `D3NEXUS_NO_SYNC_TITLE` to `resume_context.py`; do not force `D3NEXUS_NO_SYNC_TITLE=1` globally in `tests/conftest.py`; isolate `test_token_throttling_acceptance.py:1091` explicitly and assert `.vscode/settings.json` hash invariance. |
| Wrapped `Status:` lines leave dangling continuation fragments (`#2388`) | `scripts/resume_context.py:1512-1527` uses single-line regex `[^\n\r]*$`, leaving indented continuation lines untouched. | Replace the entire matched list item including indented continuation lines atomically as one unit. |
| `--complete` leaves tracked gitignored state files in the Git index (`#2064`) | `scripts/resume_context.py:1690-1718` calls `_safe_archive_move()` (`Path.rename`) without untracking tracked-but-ignored state/log files; plain `git check-ignore -q` exits `1` on tracked index entries unless `--no-index` is passed, and `git rm --cached` without `-f` exits `1` when staged index content differs from both `HEAD` and the working tree. | Check `git ls-files --error-unmatch` plus `git check-ignore --no-index -q` on each archived `.devtool/state/` and `.devtool/logs/` file and run `git rm -f --cached --quiet` when both hold, preserving the on-disk file for archival. |
| Linked-worktree gate routing omits Gate 1 and Gate 2 (Principle #2 gap) | `scripts/resume_context.py:1767` (`record_gate_approval`) and `L2282` (`revoke_gate_approval`) gate worktree routing on `and gate >= 3`. | Remove `and gate >= 3` from both functions when `worktree_root` is a linked non-slot worktree so Gates 1–5 all preserve a clean parent checkout symmetrically. |
| Ambient Git env vars in tests can pollute parent `.git/config` | `tests/conftest.py` does not exist; 93 test files run `git config user.name`; `tests/test_lifecycle_runner.py:923-944` `_git()` inherits ambient `GIT_DIR`/`GIT_WORK_TREE`. | Add `tests/conftest.py` stripping 8 ambient Git repo-pointer env vars for all pytest runs, plus `_clean_git_env()` in `tests/test_lifecycle_runner.py` for direct `unittest` runs. |
| Cross-family review eligibility (`dev_config.py status`) | `ai_architect_reviewer` uses `gemini-4-carbon-high` (`google`); configured external reviewer uses `agy` / `claude-opus-5-5-high` (`anthropic`). | Cross-family review is eligible (`google` vs `anthropic`). |

## Shared Contract Warnings

`shared-contracts/` does not exist in `ai-agent-tools` (verified by repository inspection). No cross-repository wire contract drift or pending RFC warnings apply to this epic.

## Problem Statement and Goals

Four foundational reliability gaps currently undermine day-to-day lifecycle work and test execution across `ai-agent-tools` and its consumer repositories:

1. **Incomplete native mobile charter scaffolding (`#2430`)**: Running `d3nexus charter init` on pure Android Native (Gradle Kotlin DSL, `buildSrc`, `konsist-test`, BCV `api/`) and pure iOS Native (Tuist, SwiftPM, `ArchTests`) repositories misses almost all load-bearing build and architecture paths because only Flutter-nested subpaths are listed.
2. **Fragile observation log resolution and unguarded ID allocation**: `scripts/observation_log_tools.py` lets stale repo-local `skill-observations/` directories override `D3NEXUS_OBS_DIR`, allows duplicate active IDs to pass `check` and `scripts/verify.sh`, and provides no locked atomic ID allocator for concurrent agent sessions.
3. **Context-memory state and ledger hazards (`#2064`, `#2198`, `#2262`, `#2263`, `#2269`, `#2388`, Principle #2)**: `scripts/resume_context.py` drops `Next Immediate Step` during compact truncation, silently deletes pending human decisions on `"stopped"`/`"quota"` statuses, offers no CLI opt-out for shared-checkout `window.title` mutations, leaves dangling continuation lines when stamping wrapped `Status:` items, leaves tracked-but-ignored state files in the Git index on `--complete`, and routes Gate 1/2 approvals in linked worktrees back into the parent checkout.
4. **Ambient Git environment leakage in tests**: Without `tests/conftest.py` and isolated subprocess helpers in `tests/test_lifecycle_runner.py`, running tests under a Git hook or `rebase --exec` (where `GIT_DIR`/`GIT_WORK_TREE` are set) mutates the parent checkout's `.git/config`.

**Goals:** Resolve all four foundational areas cleanly in Python 3 stdlib with full TDD coverage, zero regressions to existing pinned test contracts, and zero impact on unrelated lifecycle subsystems (`run_external_review.py`, `manage_worker_pool.py`, `lifecycle_runner.py`).

## Structural Inventory

- **New pytest fixture module**: `tests/conftest.py` containing a single `session`-scoped `autouse=True` fixture that clears 8 ambient Git repo-pointer environment variables (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_COMMON_DIR`, `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_NAMESPACE`, `GIT_PREFIX`) for the duration of the pytest session and restores them on teardown.
- **New CLI subcommand**: `d3nexus obs-next-id` routed in `bin/d3nexus` to `scripts/observation_log_tools.py next-id [--log-dir <dir>]`, acquiring an exclusive `fcntl.flock` on `<log_dir>/.obs.lock` and atomically advancing `archive/.id-floor`.
- **New CLI options and environment switch on `scripts/resume_context.py`**:
  - `--no-sync-title` and `D3NEXUS_NO_SYNC_TITLE` (`1`/`true`/`yes`, case-insensitive) to suppress automatic `window.title` / workspace color mutations during `--state`, `--complete`, `--compact`, and `--full`.
  - `--keep-pending` to prevent `--state` from clearing an active pending decision regardless of status wording.
- **No new background services, daemons, queues, or external dependencies.**

## Architecture and Data Flow

```mermaid
flowchart TD
    subgraph TISO["Test Isolation Layer"]
        CONF["tests/conftest.py<br/>(session autouse Git env strip)"]
        TLR["tests/test_lifecycle_runner.py<br/>(_clean_git_env helper)"]
        TTA["tests/test_token_throttling_acceptance.py<br/>(--no-sync-title + hash check)"]
    end

    subgraph CHARTER["Stack-Aware Charter Scaffolding"]
        PC["scripts/project_charter.py<br/>(Native Android/iOS + Behaviour Doc Globs)"]
    end

    subgraph OBS["Observation Log Tooling"]
        BIN["bin/d3nexus<br/>(obs-next-id -> next-id)"]
        OLT["scripts/observation_log_tools.py<br/>(D3NEXUS_OBS_DIR precedence,<br/>dup-ID check, flock next-id)"]
        BIN --> OLT
    end

    subgraph MEM["Context Memory and Ledger Engine"]
        RC["scripts/resume_context.py<br/>(compact priority, --keep-pending,<br/>--no-sync-title, wrapped Status,<br/>git rm --cached, Gate 1..5 worktree)"]
        SE["scripts/_state_envelope.py<br/>(pending_decision inspection)"]
        RC --> SE
    end

    TISO -->|"protects all test runs"| CHARTER
    TISO -->|"protects all test runs"| OBS
    TISO -->|"protects all test runs"| MEM
```

## Component Design

### 1. Native Android and iOS Charter Candidate Globs (`scripts/project_charter.py`)

- **Target symbols**: `CANDIDATE_LOAD_BEARING_GLOBS` (`L38-61`) and `CANDIDATE_BEHAVIOUR_DOC_GLOBS` (`L62-66`).
- **Load-bearing globs added**:
  - Android Native: `"build.gradle*"`, `"settings.gradle*"`, `"gradle/libs.versions.toml"`, `"buildSrc/**"`, `"app/build.gradle*"`, `"app/proguard-rules.pro"`, `"app/src/main/AndroidManifest.xml"`, `"konsist-test/**"`, `"packages/*/api/**"`, `"features/*/api/**"`.
  - iOS Native / Tuist / SwiftPM: `"Project.swift"`, `"Workspace.swift"`, `"Tuist.swift"`, `"Tuist/**"`, `"Package.swift"`, `"ArchTests/**"`, `"App/Resources/Info.plist"`, `"**/*.entitlements"`.
- **Behaviour-doc globs added**: `"PROJECT_RULES.md"`, `".agents/rules/**"`.
- **Unchanged invariant**: `scaffold_charter()` continues filtering every candidate glob through `any(path_matches(glob, rel) for rel in discovered)` so no non-matching glob is ever emitted.
- **Doc sync**: Update `skills/dev-lifecycle/references/project-charter.md` concisely if needed to note standalone native mobile layout detection.

### 2. Observation Log Precedence, Duplicate-ID Check, and Locked `next-id` (`scripts/observation_log_tools.py`, `bin/d3nexus`)

1. **Source-aware `resolve_log_dir()` and missing-path validation (`scripts/observation_log_tools.py:110-131`)**:
   - Add internal helper `_resolve_log_dir_with_source(explicit, *, cwd=None, allow_pinned_fallback=True) -> tuple[Path | None, str]` (keeping public `resolve_log_dir(...) -> Path | None` signature unchanged for `scripts/resume_context.py` and existing callers), tagging the resolution source in strict priority order:
     1. `explicit` (`--log-dir`) non-empty -> `(Path(explicit).expanduser(), "explicit")`.
     2. `D3NEXUS_OBS_LOG` non-empty -> `(Path(env_val).expanduser(), "env_obs_log")`.
     3. `allow_pinned_fallback` is `True` and `D3NEXUS_OBS_DIR` non-empty -> `(Path(obs_dir_env).expanduser() / "observation-log", "env_obs_dir")` **before** checking `_git_common_dir_parent(cwd)`, with **zero silent fallback** to repo-local or default kit directories when that path is missing.
     4. `_git_common_dir_parent(cwd) / "skill-observations" / "observation-log"` -> returned with source `"repo_local"` unconditionally if `not allow_pinned_fallback`, or if `.is_dir()` when `allow_pinned_fallback=True`.
     5. `_default_pinned_log_dir()` with source `"pinned_default"` when `allow_pinned_fallback=True`; else `(None, "none")`.
   - Add `validate_resolved_log_dir(log_dir: Path | None, *, source: str | None = None) -> Path` raising `FileNotFoundError` with distinct messages so environment misconfiguration is never conflated with missing files or empty results:
     - When `source == "env_obs_dir"` and `not log_dir.parent.is_dir()`: `invalid D3NEXUS_OBS_DIR (root directory not found): <log_dir.parent> (expected <log_dir>)`.
     - When `source == "env_obs_dir"` and `log_dir.parent.is_dir()` but `not log_dir.is_dir()`: `invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory): <log_dir>`.
     - When `source in {"explicit", "env_obs_log"}` and `not log_dir.is_dir()`: `Observation log directory not found (<--log-dir|D3NEXUS_OBS_LOG>): <log_dir>`.
     - For any other missing `log_dir`: `Observation log directory not found: <log_dir>`.
   - **Cross-command & pre-flight exit-code contract**:

     | Command / Consumer | `D3NEXUS_OBS_DIR` root does not exist | `D3NEXUS_OBS_DIR` exists, `observation-log/` missing | Explicit `--log-dir` or `D3NEXUS_OBS_LOG` missing | Default repo mode (no env/CLI override, no repo-local log) |
     |---|---|---|---|---|
     | `obs-search` (`search`) | **Exit `2`**, `stderr` reports `invalid D3NEXUS_OBS_DIR (root directory not found)` | **Exit `2`**, `stderr` reports `invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory)` | **Exit `2`**, `stderr` reports missing `--log-dir` / `D3NEXUS_OBS_LOG` path | Uses pinned fallback if present (**Exit `0`**, or **Exit `2`** if empty / absent) |
     | `obs-close` (`close`) & `resume_context.py --close-obs` | **Exit `2`**, `stderr` reports `invalid D3NEXUS_OBS_DIR (root directory not found)` | **Exit `2`**, `stderr` reports `invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory)` | **Exit `2`**, `stderr` reports missing explicit path | Uses pinned fallback (**Exit `0`**, or **Exit `2`** if target `#ID` / dir missing) |
     | `obs-next-id` (`next-id`) | **Exit `2`**, `stderr` reports `invalid D3NEXUS_OBS_DIR (root directory not found)`; **never** creates missing parent dirs | **Exit `2`**, `stderr` reports `invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory)`; **never** creates `observation-log/` | **Exit `2`**, `stderr` reports missing explicit path | Uses existing pinned/repo `log_dir`, auto-creates only `archive/` if missing, prints `NNNN`, **Exit `0`** |
     | `observation_log_tools.py check` & `scripts/verify.sh` | **Exit `0`** (`skipped`) or repo-local schema result (**Exit `0`/`1`**); `D3NEXUS_OBS_DIR` is ignored (`allow_pinned_fallback=False`) so shell env errors never break repo static checks | Same (`D3NEXUS_OBS_DIR` ignored) | **Exit `2`**, `stderr` reports missing explicit `--log-dir` / `D3NEXUS_OBS_LOG` (distinct from schema **Exit `1`** and unconfigured skip **Exit `0`**) | **Exit `0`**, prints `ok   observation-log not present (skipped)` |
     | `hooks/session-start` | Checks `[ -n "$obs_dir" ] && [ -d "$obs_dir" ]`: omits prompt pin non-fatally, **Exit `0`** | Injects `<obs_dir>/observation-log/` pin, **Exit `0`** (preserves `test_task_observer_id_allocator.py:68-92`); subsequent `obs-*` calls fail fast with **Exit `2`** | N/A | Omits prompt pin, **Exit `0`** |
     | `d3nexus doctor` (`scripts/doctor.py`) | Unaffected (**Exit `0`/`1`** from its 5 repo-scoped checks; does not read `D3NEXUS_OBS_DIR`, preserving `passed=5` contract) | Unaffected | N/A | Unaffected |

2. **Duplicate active ID check in `check_observation_log()` (`L768-789`)**:
   - After validating each active `.md` file, group valid active files by integer ID (from frontmatter `id` when valid, else filename prefix when `FILENAME_RE` matches).
   - For every ID with `len(files) > 1`, append `duplicate observation id {obs_id:04d}: {', '.join(sorted(files))}` to `all_errors` and exit `1`.
   - Scope stays strictly on active `log_dir/*.md` so pre-existing historical collisions in `archive/` (`2122`, `2304`) do not break `verify.sh`.
3. **Atomic locked ID allocator `allocate_next_id(log_dir: Path) -> int` + `next-id` CLI (`bin/d3nexus` `obs-next-id`)**:
   - Validate `log_dir` exists via `validate_resolved_log_dir()` first (raising `FileNotFoundError` -> exit `2` if `log_dir` or `D3NEXUS_OBS_DIR` is missing; **never** call `log_dir.mkdir(parents=True)`). Create only `archive_dir = log_dir / "archive"` via `archive_dir.mkdir(exist_ok=True)` inside the verified `log_dir`.
   - Acquire exclusive `fcntl.flock(LOCK_EX)` on `log_dir / ".obs.lock"` (opened in `a+` mode, released in `finally`) via a shared lock helper `_obs_id_lock(log_dir)` used by **both** `allocate_next_id()` and `close_observations()`'s `archive/.id-floor` read-compare-write (`L648-L657`), so a concurrent `obs-close` can never clobber a floor value just advanced by `obs-next-id`.
   - Scan `log_dir/*.md` and `archive_dir/*.md` matching `FILENAME_RE` (strictly skipping `YYYY-MM-DD-*` date-prefixed names and `*.vi.md`), plus integer value in `archive_dir / ".id-floor"` if present; compute `next_id = max(found_ids, default=0) + 1`.
   - Atomically write `f"{next_id}\n"` to `archive_dir / ".id-floor"` via `_atomic_write_text()`.
   - Print `f"{next_id:04d}"` to stdout and exit `0`.
   - Register `"obs-next-id": "scripts/observation_log_tools.py"` and `SUBCOMMAND_PREFIX_ARGS["obs-next-id"] = ["next-id"]` in `bin/d3nexus`, and update `skills/task-observer/references/how-to-log.md` and `skills/task-observer/references/observation-log.md` to name `d3nexus obs-next-id` as the primary locked allocator while retaining the single POSIX bash fallback block pinned by `tests/test_task_observer_id_allocator.py`.

### 3. Context Memory and Ledger Hardening (`scripts/resume_context.py`)

1. **Priority-ordered compact snapshot truncation (`#2269`, `_collect_compact_snapshot:2882-2914`, `build_compact_context:3253-3296`)**:
   - Parse `.devtool/state/<slug>.md` (written in canonical `enforce_state_line_limit` format: `# Active Epic: <slug>`, `- Role: ...`, `## Recent Decisions Locked:`, `## Repo/Task Status:`, `## Next Immediate Step:`, `## Custom Prompt / Notes:`) using `startswith` matching (`## Next Immediate Step`, `## Repo/Task Status`, `## Recent Decisions Locked`, `## Custom Prompt / Notes`, matching `_read_existing_epic_state_fields:1244-1256`), omitting section heading lines from emitted bullets.
   - Build compact snapshot lines in strict priority order: header (`# Active Epic:...`, `- Role:...`) -> `Next Immediate Step` body -> `Repo/Task Status` body -> `Recent Decisions Locked` body -> `Custom Prompt / Notes` body, and raise `build_compact_context()`'s tightest `max_snap` budget tuple from `(2, 1, 3, 2)` to `(2, 1, 4, 2)` so both `Next Immediate Step` and `Repo/Task Status` survive even at the smallest budget.
   - Reserve room for header, `Next Immediate Step`, and `Repo/Task Status` before adding decision/prompt bullets. Whenever one or more lines from the state file are omitted under either the 8-line snapshot budget or the `max_bytes` (`4096`-byte) render loop, append a concise truncation marker citing the relative state file path: `... (truncated <N> lines; see .devtool/state/<slug>.md)` (keeping total encoded UTF-8 length strictly `<= max_bytes`).
2. **Pending-decision safety and explicit clearance notice (`#2263`, `_is_paused_status:1194-1211`, `write_epic_state:1270-1399`, `build_parser`, `main:4656-4669`)**:
   - Extend `_is_paused_status(status)` to match `"quota"` and word-boundary regex `r"\bstop(?:ped)?\b"` (so `"nonstop"` does not false-match).
   - Add CLI flag `--keep-pending` (`action="store_true"`), passed as `clear_pending=not args.keep_pending` to `write_epic_state()`.
   - Inside `write_epic_state()` under the state lock, inspect whether `effective_slug` (or any slug variant) currently has an active entry in `pending_decision.json` before calling `_state_envelope.clear_pending_decision()`. Have `write_epic_state()` return a boolean `cleared_pending: bool` (defaulting safely so callers ignoring the return value remain unaffected).
   - In `main()` (`L4668`), emit exactly one line to stdout:
     - When `cleared_pending` is `False`: `Recorded state for epic '{active_epic}'` (unchanged verbatim).
     - When `cleared_pending` is `True`: `Recorded state for epic '{active_epic}' (cleared pending decision; pass --keep-pending to retain)`.
3. **Window-title synchronization opt-out and deterministic flag precedence (`#2262`, `#2198`, `sync_window_title:920-930`, `build_parser:4248`, `main:4489-4518,4597,4656,4793,4849`)**:
   - Register `--no-sync-title` (`action="store_true"`) in `build_parser()` alongside existing `--sync-title` (`action="store_true"`). Do **not** place them in an `argparse` mutually exclusive group so wrapper scripts appending `--no-sync-title` onto an existing `--sync-title` invocation never crash with parser exit `2`.
   - Add helpers `_is_title_sync_disabled() -> bool` (`os.environ.get("D3NEXUS_NO_SYNC_TITLE", "").strip().lower() in {"1", "true", "yes"}`) and `_should_sync_title(*, cli_no_sync: bool = False) -> bool` (`not (cli_no_sync or _is_title_sync_disabled())`).
   - **Strict suppression-wins precedence (highest -> lowest, zero `force` bypass)**:
     1. `--no-sync-title` CLI flag -> **suppresses** all window-title and workspace-color writes unconditionally, winning over `--sync-title` (including `--sync-title --all-repos`) regardless of flag order on the command line (`--sync-title --no-sync-title` and `--no-sync-title --sync-title` behave identically).
     2. `D3NEXUS_NO_SYNC_TITLE` truthy env (`1`, `true`, `yes`, case-insensitive) -> **suppresses** all window-title and workspace-color writes unconditionally, winning over `--sync-title` as well as all implicit syncs.
     3. `--sync-title` CLI flag (when neither `#1` nor `#2` is active) -> performs standalone window-title sync and exits `0`.
     4. Default implicit sync on `--state`, `--checkpoint` (`record_checkpoint_event`), `--complete`, `--compact` (non-`--json`), and `--full` (non-`--json`) when neither `#1` nor `#2` is active.
   - **Resolution in `main()` and `sync_window_title()`**:
     - At the entry of `sync_window_title()`, return immediately if `_is_title_sync_disabled()` is `True` (defense-in-depth for direct Python callers; no `force` override parameter).
     - In `main()`, compute `effective_sync_title = _should_sync_title(cli_no_sync=bool(args.no_sync_title))` once after `parse_args()`.
     - In `if args.sync_title:` (`L4489-4518`): when `not effective_sync_title`, do **not** call `sync_window_title()`, do **not** create `.vscode/` or touch `.vscode/settings.json`, print `Window title synchronization skipped (--no-sync-title or D3NEXUS_NO_SYNC_TITLE active)` to stdout, and return (`exit 0`) instead of printing `"Window title and workspace bar colors synchronized..."`.
     - Thread keyword-only `sync_title: bool = True` through `write_epic_state()`, `record_checkpoint_event()`, `complete_feature_and_rotate()` (guarding both its `checkpoint=True` `write_epic_state` call at `L1585` and its three `sync_window_title` calls at `L1726-1730`), and the `--compact` / `--full` harvest paths.
   - Update `tests/test_token_throttling_acceptance.py::test_tto_fr_04_quantitative_byte_caps_and_fail_loud` (`L1091-1110`) to pass `--no-sync-title` (and `D3NEXUS_NO_SYNC_TITLE=1` in subprocess env) and assert `.vscode/settings.json` SHA-256 digest is identical before and after the `--compact` call.
4. **Multi-line wrapped `Status:` stamping (`#2388`, `_stamp_status_done_in_doc:1494-1535`)**:
   - Extend the Markdown body status patterns so that after matching the opening Status line (`- **Status**: ...`, `> - **Status**: ...`, `**Status**: ...`, or `Status: ...`), the match also consumes any immediately following indented continuation lines using backtrack-proof lookahead (`(?:\r?\n[ \t]+(?![ \t]|[-*+]\s|\d+\.\s|>\s|#{1,6}\s|\*\*[^*]+\*\*:)\S[^\n\r]*)*`) so nested sub-bullets (`  - sub note`) and indented bold metadata (`  **Owner**: ...`) are never deleted.
   - Replace the entire wrapped list item with `\g<1>{done_label}` so no dangling continuation phrase survives.
5. **Untrack archived gitignored state/log files on `--complete` (`#2064`, `complete_feature_and_rotate:1690-1720`)**:
   - Add helper `_untrack_if_ignored(repo_root: Path, file_path: Path) -> bool` using clean Git env (`_AMBIENT_GIT_VARS` stripped):
     1. Verify `(repo_root / ".git").exists()` (handling both primary `.git/` directories and linked-worktree `.git` files) and confirm `file_path` exists and resolves inside `repo_root / ".devtool" / ("state" | "logs")`.
     2. Compute `rel = file_path.relative_to(repo_root).as_posix()`.
     3. Verify `git -C <repo_root> ls-files --error-unmatch -- <rel>` exits `0` (file is currently tracked in the Git index).
     4. Verify `git -C <repo_root> check-ignore --no-index -q -- <rel>` exits `0`. **`--no-index` is mandatory**: plain `git check-ignore -q` skips tracked paths and always exits `1` when step 3 is `0`; `--no-index` evaluates `.gitignore`, `.git/info/exclude`, and global excludes regardless of index membership while still exiting `1` for legitimately tracked non-ignored files.
     5. Run `git -C <repo_root> rm -f --cached --quiet -- <rel>` and return `True` when exit code is `0` (fail-safe: never raise if repo is non-git or path is untracked). **`-f` with `--cached` is mandatory**: if a force-added state file has staged index changes differing from both `HEAD` and a newer working-tree write, `git rm --cached` without `-f` fails with exit `1`; `-f --cached` removes only the index entry and leaves the working-tree file intact on disk for archival.
   - Invoke `_untrack_if_ignored(devtool_dir.parent, target_file)` right before `_safe_archive_move()` for each of the 4 state/log paths (`state/<v>.md`, `state/<v>.heartbeat.json`, `logs/activity_<v>.log`, `logs/events_<v>.jsonl`).
6. **Linked-worktree Gate 1..5 symmetry (`record_gate_approval:1767`, `revoke_gate_approval:2282`)**:
   - Remove `and gate >= 3` from `active_wt` calculation in both `record_gate_approval()` (`L1767`) and `revoke_gate_approval()` (`L2282`).
   - Keep `L1789`'s `if active_wt is None and repo is None and gate >= 3:` unchanged (that branch only resolves the epic worktree SHA when invoked from the primary checkout).
   - Result: recording or revoking ANY gate (`1..5`) from inside a linked non-slot worktree writes `GATE_LEDGER.md` inside that worktree and mirrors only ephemeral `gate_ledger.jsonl` to primary, keeping the parent checkout clean (Principle #2).

### 4. Global Test Git Environment Isolation (`tests/conftest.py`, `tests/test_lifecycle_runner.py`)

- **`tests/conftest.py`**:
  - Define `_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX")`.
  - Provide `@pytest.fixture(scope="session", autouse=True)` that saves any pre-existing values for `_AMBIENT_GIT_VARS`, removes them from `os.environ` before tests execute, and restores them on session teardown.
  - Because the fixture runs at session start rather than monkeypatching `subprocess.run`, individual tests remain free to inject `GIT_DIR` explicitly via `monkeypatch.setenv` or subprocess `env=` when testing Git env handling.
- **`tests/test_lifecycle_runner.py` (`L923-944`)**:
  - Add `_clean_git_env()` stripping `_AMBIENT_GIT_VARS` and setting `GIT_CONFIG_GLOBAL=/dev/null` inside `_git()`, guaranteeing safety even when executed via `python3 -m unittest tests/test_lifecycle_runner.py`.

## Concurrency, Locking, and Pinned Existing-Test Audit

### Concurrency and Check-Then-Act Boundaries

- **`observation_log_tools.py` `allocate_next_id()` and `close_observations()`**: All reads (`log_dir/*.md`, `archive/*.md`, `archive/.id-floor`) and atomic `.id-floor` writes (`_atomic_write_text` + `os.replace`) in both `allocate_next_id()` and `close_observations()` execute inside an exclusive `fcntl.flock(LOCK_EX)` section on `log_dir / ".obs.lock"`. Zero lock release occurs between scanning the max ID and advancing `.id-floor`, so concurrent `obs-next-id` and `obs-close` callers serialize cleanly without floor regression or duplicate IDs.
- **`resume_context.py` `write_epic_state()` pending-decision inspection**: Checking whether `effective_slug` holds an active pending decision and calling `_state_envelope.clear_pending_decision()` both happen inside `with file_lock(canonical_lock_dt), _state_envelope._state_lock(canonical_lock_dt):` (`L1326`), eliminating check-then-act races between parallel state writers.
- **`complete_feature_and_rotate()` `git rm --cached`**: Executes inside `with file_lock(canonical_lock_dt), _state_envelope._state_lock(canonical_lock_dt):` and per-directory `with file_lock(devtool_dir):`, scoped strictly to the four archived `.devtool/state/` and `.devtool/logs/` paths.

### Worst-Case Numeric Bound Verification (`build_compact_context`)

- `COMPACT_MAX_BYTES = 4096`.
- Worst-case state file: 4-byte UTF-8 emojis/CJK characters across 20 lines of 200+ characters (~16,000 bytes).
- `_collect_compact_snapshot()` truncates each emitted line to `<= 160` characters and emits at most 8 snapshot lines (header `# Active Epic:` + `- Role:` + `Next Immediate Step` + `Repo/Task Status` + remaining decision lines + 1 truncation marker line).
- `build_compact_context()` iterates shrinking `(max_t, max_r, max_s, max_g)` budgets (minimum `max_s = 4` in `(2, 1, 4, 2)`) and ends with `_truncate_utf8(rendered, max_bytes)`, guaranteeing `len(rendered.encode("utf-8")) <= max_bytes` unconditionally while ensuring `Next Immediate Step` and `Repo/Task Status` sit at indices `2..3` (never dropped even at the tightest `max_s=4` budget).

### Pinned Existing-Test Audit

| Existing Test File & Assertion | Verified Compatibility |
|---|---|
| `tests/test_lfwh_charter_init_and_quota_integration.py:161-220` | Asserts `required_globs.issubset(charter.load_bearing_paths)`, `forbidden_globs.isdisjoint(...)`, and every emitted glob matches `>= 1` tracked file. Additive native Android/iOS globs never match Rust/Python/Flutter fixtures without those files. |
| `tests/test_observation_log_hygiene.py:298-341,538-548,643-664` | Line 89 explicitly pops `D3NEXUS_OBS_DIR` in `_run_cmd`; `check` keeps `allow_pinned_fallback=False`, preserving `test_missing_observation_log_skips_cleanly_in_temp_repo` and `verify.sh --static-only` check behavior. |
| `tests/test_lte_lean_output.py:206-235` | Asserts `--state` prints exactly 1 stdout line. Inline clearance suffix keeps stdout strictly 1 line when cleared, and identical verbatim when no pending decision existed. |
| `tests/test_token_throttling_acceptance.py:1091-1110` | Updated `(amend)` to pass `--no-sync-title` / `D3NEXUS_NO_SYNC_TITLE=1` and verify `.vscode/settings.json` hash invariance (`#2198`). |
| `tests/test_fpg_checkpoint_and_briefs.py:628`, `tests/test_phase3_watchdog_se12_and_c7.py:833`, `tests/test_gfhs_vscode_settings_guard.py` | Directly test `sync_window_title()` on temp repos; unaffected because `tests/conftest.py` does not set `D3NEXUS_NO_SYNC_TITLE=1`. |
| `tests/test_rsdh_orchestration.py:1005-1165` | Tests paused `--state` keeping pending decision intact and non-paused clearing it; preserved verbatim while adding `stop`/`stopped`/`quota` and `--keep-pending`. |

## Verification Strategy

1. **Unit & Integration Tests (Tier A & Tier C1)**:
   - Extend `tests/test_lfwh_charter_init_and_quota_integration.py` with native Android (Gradle/buildSrc/Konsist/BCV) and native iOS (Tuist/SPM/ArchTests/entitlements) temp-repo fixtures asserting exact matched globs and zero cross-stack false positives.
   - Extend `tests/test_observation_log_hygiene.py` covering:
     - `D3NEXUS_OBS_DIR` overriding a stale repo-local `skill-observations/observation-log/`;
     - `D3NEXUS_OBS_DIR` error-handling matrix: (a) `D3NEXUS_OBS_DIR` pointing to a non-existent root directory and (b) `D3NEXUS_OBS_DIR` pointing to an existing directory missing its `observation-log/` child across `obs-search`, `obs-close`, `resume_context.py --close-obs`, and `obs-next-id` (asserting exit `2`, distinct `invalid D3NEXUS_OBS_DIR` `stderr` messages, zero silent fallback to repo-local logs, and zero phantom directories created by `obs-next-id`), plus `check` ignoring `D3NEXUS_OBS_DIR` in default repo mode (exit `0` skip) while failing with exit `2` when an explicit `--log-dir` or `D3NEXUS_OBS_LOG` path does not exist;
     - Duplicate active ID rejection in `check` (exit `1`) while ignoring historical duplicates in `archive/`;
     - `d3nexus obs-next-id` skipping `YYYY-MM-DD-*` files and serializing concurrent processes under `fcntl.flock`.
   - Add dedicated tests in `tests/test_kit_foundation_hygiene_and_memory.py` (and extend `tests/test_gate_approval_ledger.py` / `tests/test_rsdh_orchestration.py` where appropriate) covering:
     - Compact snapshot keeping `Next Immediate Step` & `Repo/Task Status` ahead of long decisions with truncation path marker (`<= 4096` bytes);
     - `_is_paused_status` with `"stopped"`/`"quota"` + `--keep-pending` + single-line clearance notice;
     - Window-title suppression & flag-precedence matrix: `--sync-title --no-sync-title` and `--no-sync-title --sync-title` (with and without `--all-repos`), `D3NEXUS_NO_SYNC_TITLE=1` combined with `--sync-title`, and `--no-sync-title` / `D3NEXUS_NO_SYNC_TITLE=1` across `--state`, `--checkpoint`, `--complete`, `--compact`, and `--full` (asserting exit `0`, skip notice on standalone `--sync-title`, `.vscode/` not created when absent, and `.vscode/settings.json` SHA-256 unchanged when present);
     - Wrapped multi-line `Status:` stamping;
     - `_untrack_if_ignored()` on `--complete` across three scenarios: (a) `.devtool/state/<slug>.md` and `.devtool/logs/events_<slug>.jsonl` matching `.gitignore` but previously force-added (`git add -f`) and committed, then modified on disk before `--complete` (asserting exit `0`, archival to `.devtool/archive/`, removal from `git ls-files`, and preservation of tracked non-ignored files), (b) a force-staged state file whose index entry differs from both `HEAD` and a newer working-tree write (`git rm -f --cached --quiet` succeeds without `staged content different` error and archives latest working-tree content), and (c) negative guards where a tracked non-ignored file or an already-untracked ignored state file returns `False` without index mutation;
     - Gate 1/2 `record_gate_approval` / `revoke_gate_approval` inside a linked worktree leaving the parent checkout clean.
   - Add a subprocess integration test spawning `pytest` and `test_lifecycle_runner._init_git_repo` with hostile `GIT_DIR` / `GIT_WORK_TREE` pointing at a sentinel repo and asserting the sentinel's `.git/config` is byte-for-byte unchanged.
2. **Quality Gates**: Full `@quality_check` (`scripts/verify.sh`), `ruff check`, `ruff format --check`, `mypy --strict` across all touched files, and `d3nexus prove-tests` at Gate 4.

## Risks and Dependencies

- **Risk 1 (Low) — `git rm -f --cached` on tracked state files inside dirty index**: Mitigated by restricting `_untrack_if_ignored()` strictly to paths resolving inside `.devtool/state/` and `.devtool/logs/` that satisfy **both** `git ls-files --error-unmatch` (tracked in index) and `git check-ignore --no-index -q` (matched by ignore rules even while tracked), removing only the index entry while leaving the working-tree file intact for `_safe_archive_move()`.
- **Risk 2 (Low) — Downstream tests expecting Gate 1/2 in a linked worktree to write primary `GATE_LEDGER.md`**: Mitigated by mirroring the gate entry into primary `.devtool/state/gate_ledger.jsonl` (just like Gates 3–5 already do at `L1841-1842`), so `check_gate_approval()` and `scan_gate_ledger()` from the primary checkout still see Gate 1 and Gate 2 immediately.
- **Dependencies**: None external. Ships ahead of Wave C1 so every subsequent epic inherits clean Git test isolation, duplicate-ID validation, and reliable context-memory snapshots.

## Non-Goals

- Does not modify `run_external_review.py`, `agy_dispatch.py`, `manage_worker_pool.py`, `lifecycle_runner.py`, or `full_auto_mode.py` (scheduled for Wave C1).
- Does not rewrite or deduplicate pre-existing historical files inside `skill-observations/observation-log/archive/` (`2122`, `2304`).
- Does not set `D3NEXUS_NO_SYNC_TITLE=1` globally in `tests/conftest.py`, preserving direct unit tests of window-title synchronization.
- Does not alter `.agents/config/charter.json` schema version or tier semantics.

## Shipped Announcement

Native Android and iOS repositories now receive complete default load-bearing and behaviour-document protection when scaffolding a project charter, without manual glob editing. Observation logs stay free of parallel session collisions and reliably follow the shared pinned log directory across repositories. Context snapshots always preserve the next immediate step when trimmed, warn loudly instead of silently dropping pending human decisions, allow skipping shared editor title updates, cleanly rewrite wrapped status lines, untrack archived ignored state files, and keep parent checkouts clean for every gate approval inside linked worktrees. Automated test runs now isolate ambient Git environment variables globally so running the suite can never overwrite a developer repository configuration.

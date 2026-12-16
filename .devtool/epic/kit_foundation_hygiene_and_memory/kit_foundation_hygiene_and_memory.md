# Kit Foundation Hygiene, Charter Mobile Globs, and Context Memory Hardening High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Least-Confident Decisions](#least-confident-decisions)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `kit_foundation_hygiene_and_memory`
- **Status**: Packaged (2026-12-16)
- **PIC**: `trananh`
- **Target release**: `d3nexus` `v1.47.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Kit Foundation Hygiene, Charter Mobile Globs, and Context Memory Hardening](2026-12-17-kit-foundation-hygiene-and-memory-design.md)
- **Change kind**: feature
- **Design model**: `gemini-4-carbon-high`

## Background

Following the `v1.46.0` release and the comprehensive `task-observer` review across `277` observations, four foundational hygiene and reliability gaps remain in `ai-agent-tools` before executing the Wave C1 orchestration epics:

1. **Incomplete standalone mobile charter scaffolding (`Obs 2430`)**: `scripts/project_charter.py` (`L38-L66`) includes Flutter-nested `android/app/build.gradle*` and `ios/Runner/Info.plist` globs in `CANDIDATE_LOAD_BEARING_GLOBS`, missing standalone Android Native (Gradle Kotlin DSL, `buildSrc/**`, `konsist-test/**`, BCV `api/**`, ProGuard, manifest) and standalone iOS Native (Tuist `Project.swift`/`Workspace.swift`/`Tuist.swift`/`Tuist/**`, SwiftPM `Package.swift`, `ArchTests/**`, `App/Resources/Info.plist`, `**/*.entitlements`) layouts as well as `PROJECT_RULES.md` and `.agents/rules/**` in `CANDIDATE_BEHAVIOUR_DOC_GLOBS`.
2. **Observation log precedence, missing-env ambiguity, duplicate active IDs, and unlocked ID allocation**: `scripts/observation_log_tools.py` (`L110-L131`) checks `_git_common_dir_parent(cwd)` ahead of `D3NEXUS_OBS_DIR`, lacks source-specific exit-`2` diagnostics when `D3NEXUS_OBS_DIR` / `D3NEXUS_OBS_LOG` / `--log-dir` targets do not exist, permits duplicate active IDs in `check_observation_log()` (`L768-L789`), and provides no `fcntl.flock`-serialized `d3nexus obs-next-id` (`next-id`) command.
3. **Context-memory and linked-worktree ledger defects (`Obs 2064, 2198, 2262, 2263, 2269, 2388` + Principle #2)**: `scripts/resume_context.py` drops `Next Immediate Step` first when slicing `raw_lines[:8]` (`L2903-L2910`), silently clears pending decisions on `"stopped"` / `"quota"` statuses (`L1194-L1211`, `L1380-L1389`), lacks `--no-sync-title` / `D3NEXUS_NO_SYNC_TITLE` suppression (`L920`, `L4489`), leaves dangling indented lines when stamping wrapped `Status:` bullets (`L1494-L1535`), leaves force-added gitignored `.devtool/state/` and `.devtool/logs/` entries in the Git index on `--complete` (`L1690-L1718`), and gates linked-worktree ledger routing on `and gate >= 3` (`L1767`, `L2282`).
4. **Ambient Git environment leakage and shared-checkout title mutation in tests (`Obs 2198`)**: `tests/` has no `conftest.py` stripping ambient `GIT_DIR` / `GIT_WORK_TREE` variables, `tests/test_lifecycle_runner.py` (`L923-L944`) inherits ambient Git pointers during `_init_git_repo`, and `tests/test_token_throttling_acceptance.py` (`L1091-L1105`) mutates `.vscode/settings.json` on the live checkout during `--compact`.

## Goals and Non-Goals

### Goals

1. **Native Android & iOS Charter Candidate Globs (`Obs 2430`)**: Extend `CANDIDATE_LOAD_BEARING_GLOBS` and `CANDIDATE_BEHAVIOUR_DOC_GLOBS` in `scripts/project_charter.py` additively while preserving `scaffold_charter()`'s matched-file filter across Rust, Python, Flutter, and OSS layouts.
2. **Source-Aware Observation Log Resolution, Duplicate-ID Check & Locked `obs-next-id`**: Promote `D3NEXUS_OBS_DIR` ahead of repo-local discovery when `allow_pinned_fallback=True` without silent fallback, enforce distinct exit-`2` diagnostics for missing `D3NEXUS_OBS_DIR` root vs missing `observation-log/` child vs missing explicit `--log-dir`/`D3NEXUS_OBS_LOG`, reject duplicate active IDs in `check_observation_log()` (exit `1`), and ship `fcntl.flock`-locked `next-id` (`d3nexus obs-next-id`) without creating phantom parent directories.
3. **Hardened Context Memory & Linked-Worktree Gate Symmetry**: Priority-order compact snapshots so `Next Immediate Step` and `Repo/Task Status` survive truncation (`<= 4096` UTF-8 bytes) with a path pointer (`Obs 2269`); match word-bounded `stop`/`stopped` and `quota` in `_is_paused_status()`, add `--keep-pending`, and report actual clearances inline on 1 stdout line (`Obs 2263`); enforce suppression-wins `--no-sync-title` / `D3NEXUS_NO_SYNC_TITLE` precedence (`Obs 2262`); stamp wrapped multi-line `Status:` items atomically (`Obs 2388`); untrack tracked-but-ignored state/log files via `git check-ignore --no-index -q` + `git rm -f --cached --quiet` on `--complete` (`Obs 2064`); and extend linked-worktree routing to Gates `1..5` (`L1767`, `L2282`).
4. **Hermetic Test Git-Env & Checkout Title Isolation (`Obs 2198`)**: Ship `tests/conftest.py` stripping 8 ambient `GIT_*` repo-pointer vars at session scope (without setting `D3NEXUS_NO_SYNC_TITLE=1` globally), harden `tests/test_lifecycle_runner.py` `_git()`, and isolate `tests/test_token_throttling_acceptance.py` with `--no-sync-title` + `.vscode/settings.json` SHA-256 invariance check.
5. **Alphabetical CLI Wiring, Documentation Sync & Section 52 Verification**: Register `obs-next-id` alphabetically in `bin/d3nexus`, update `skills/dev-lifecycle/references/project-charter.md`, and register all five `tests/test_kfhm_*_integration.py` suites under Section `"52"` of `scripts/verify.sh`.

### Non-Goals

- Modifying `run_external_review.py`, `agy_dispatch.py`, `manage_worker_pool.py`, `lifecycle_runner.py`, or `full_auto_mode.py` (scheduled for Wave C1).
- Deduplicating or renaming historical files in `skill-observations/observation-log/archive/` (`2122`, `2304`).
- Exporting `D3NEXUS_NO_SYNC_TITLE=1` globally inside `tests/conftest.py` (which would break direct `sync_window_title()` unit tests).
- Changing `.agents/config/charter.json` schema version, `hooks/session-start` behavior, or `scripts/doctor.py`'s 5-check contract.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph TISO["1. Hermetic Test Isolation (task_04)"]
        CONF["tests/conftest.py: session autouse strip of 8 GIT_* vars"]
        TLR["tests/test_lifecycle_runner.py: _clean_git_env in _git()"]
        TTA["tests/test_token_throttling_acceptance.py: --no-sync-title + SHA-256 check"]
    end

    subgraph CHARTER["2. Stack-Aware Mobile Charter Globs (task_01)"]
        PC["scripts/project_charter.py: Android Gradle/Konsist/BCV + iOS Tuist/SPM/ArchTests + Rules Globs"]
    end

    subgraph OBS["3. Observation Log Hygiene & Locked ID Allocator (task_02, task_05)"]
        BIN["bin/d3nexus: alphabetical obs-next-id -> next-id"]
        OLT["scripts/observation_log_tools.py: source-aware D3NEXUS_OBS_DIR, exit-2 validation, active dup-ID check, flock next-id"]
        BIN --> OLT
    end

    subgraph MEM["4. Context Memory & Worktree Ledger Engine (task_03)"]
        RC["scripts/resume_context.py: priority compact, --keep-pending, suppression-wins --no-sync-title, wrapped Status, git check-ignore --no-index + rm -f --cached, Gate 1..5 worktree routing"]
        SE["scripts/_state_envelope.py: pending_decision lock & lookup"]
        RC --> SE
    end

    RC --> TTA
    TISO -->|"protects test execution"| CHARTER
    TISO -->|"protects test execution"| OBS
    TISO -->|"protects test execution"| MEM
```

## Feature Maintenance Map

| To change this | Edit here | Then run |
|---|---|---|
| Candidate `load_bearing_paths` or `behaviour_doc_paths` globs for `d3nexus charter init` | `scripts/project_charter.py`, `skills/dev-lifecycle/references/project-charter.md` | `tests/test_kfhm_charter_mobile_globs_integration.py`, `tests/test_lfwh_charter_init_and_quota_integration.py`, `tests/test_pcb_charter_unit.py` |
| Observation log precedence (`D3NEXUS_OBS_DIR`), missing-path exit-`2` diagnostics, active duplicate-ID schema check, or `allocate_next_id()` lock | `scripts/observation_log_tools.py`, `bin/d3nexus` | `tests/test_kfhm_observation_log_tooling_integration.py`, `tests/test_observation_log_hygiene.py`, `tests/test_task_observer_id_allocator.py` |
| Compact snapshot priority truncation, paused-status / `--keep-pending` notice, `--no-sync-title` / `D3NEXUS_NO_SYNC_TITLE` precedence, wrapped `Status:` stamping, `_untrack_if_ignored`, or Gate `1..5` worktree ledger routing | `scripts/resume_context.py` | `tests/test_kfhm_resume_context_memory_integration.py`, `scripts/test_resume_context.py`, `tests/test_lte_lean_output.py`, `tests/test_gate_approval_ledger.py`, `tests/test_rsdh_orchestration.py` |
| Pytest session `GIT_*` stripping, `test_lifecycle_runner._clean_git_env()`, or `test_token_throttling_acceptance.py` title isolation | `tests/conftest.py`, `tests/test_lifecycle_runner.py`, `tests/test_token_throttling_acceptance.py` | `tests/test_kfhm_git_env_isolation_integration.py`, `tests/test_token_throttling_acceptance.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_gfhs_vscode_settings_guard.py` |
| `bin/d3nexus` `obs-next-id` routing, `task-observer` & `dev-designer` docs, and Section `"52"` registration in `scripts/verify.sh` | `bin/d3nexus`, `skills/dev-designer/SKILL.md`, `skills/task-observer/references/how-to-log.md`, `skills/task-observer/references/observation-log.md`, `scripts/verify.sh` | `tests/test_kfhm_e2e_acceptance_integration.py`, `tests/test_dtrp_design_risk_consumers_integration.py`, `tests/test_task_observer_id_allocator.py`, `tests/test_vint_prove_reuse_and_faults_integration.py`, `bash scripts/verify.sh --static-only --quiet` |

## Module Contracts and Interfaces

### 1. Native Android & iOS Charter Candidate Globs (`scripts/project_charter.py:38-66`)

- Extend public tuple `CANDIDATE_LOAD_BEARING_GLOBS` additively with:
  - Android Native: `"build.gradle*"`, `"settings.gradle*"`, `"gradle/libs.versions.toml"`, `"buildSrc/**"`, `"app/build.gradle*"`, `"app/proguard-rules.pro"`, `"app/src/main/AndroidManifest.xml"`, `"konsist-test/**"`, `"packages/*/api/**"`, `"features/*/api/**"`.
  - iOS Native / Tuist / SwiftPM: `"Project.swift"`, `"Workspace.swift"`, `"Tuist.swift"`, `"Tuist/**"`, `"Package.swift"`, `"ArchTests/**"`, `"App/Resources/Info.plist"`, `"**/*.entitlements"`.
- Extend public tuple `CANDIDATE_BEHAVIOUR_DOC_GLOBS` additively with `"PROJECT_RULES.md"` and `".agents/rules/**"`.
- `scaffold_charter()` (`L381-L390`) retains its exact `any(path_matches(glob, rel) for rel in discovered)` filter (`LCD-1`).

### 2. Observation Log Precedence, Validation, Duplicate-ID Check & `next-id` (`scripts/observation_log_tools.py`)

- **`_resolve_log_dir_with_source(explicit, *, cwd=None, allow_pinned_fallback=True) -> tuple[Path | None, str]`** (`LCD-2`):
  - Priority: `explicit` (`"explicit"`) -> `D3NEXUS_OBS_LOG` (`"env_obs_log"`) -> (`D3NEXUS_OBS_DIR` / `"observation-log"`, `"env_obs_dir"`) when `allow_pinned_fallback=True` -> `_git_common_dir_parent(cwd)` (`"repo_local"`) -> `_default_pinned_log_dir()` (`"pinned_default"`).
  - Public `resolve_log_dir(...) -> Path | None` delegates to `_resolve_log_dir_with_source()[0]` so `scripts/resume_context.py:4540,4580` keeps working unchanged.
- **`validate_resolved_log_dir(log_dir: Path | None, *, source: str | None = None) -> Path`**:
  - Raises `FileNotFoundError` with source-specific messages:
    - `source == "env_obs_dir"` (or active `D3NEXUS_OBS_DIR` match) with missing root `log_dir.parent`: `invalid D3NEXUS_OBS_DIR (root directory not found): <parent> (expected <log_dir>)`.
    - `source == "env_obs_dir"` with existing root `log_dir.parent` and missing `log_dir`: `invalid D3NEXUS_OBS_DIR (missing 'observation-log/' subdirectory): <log_dir>`.
    - `source == "explicit"`: `Observation log directory not found (--log-dir): <log_dir>`.
    - `source == "env_obs_log"`: `Observation log directory not found (D3NEXUS_OBS_LOG): <log_dir>`.
    - Default missing path: `Observation log directory not found: <log_dir>`.
  - Called at the entry of `search_observations()`, `close_observations()`, and `allocate_next_id()`, plus in `main()` for `check` **only** when `source in {"explicit", "env_obs_log"}` (keeping default repo-mode `check` as exit `0` `ok   observation-log not present (skipped)`). Note: detecting active `D3NEXUS_OBS_DIR` inside `validate_resolved_log_dir()` also ensures `resume_context.py --close-obs` (which calls `resolve_log_dir()` then `close_observations()`) emits the exact `invalid D3NEXUS_OBS_DIR ...` message and aborts with exit `2` before rotating epic state.
- **Duplicate active ID check in `check_observation_log()` (`L768-L789`)**:
  - Groups active `log_dir/*.md` files by integer observation ID and appends `duplicate observation id {obs_id:04d}: {', '.join(sorted(files))}` (exit `1`) whenever `len(files) > 1`, ignoring `archive/`.
- **`allocate_next_id(log_dir: Path, *, source: str | None = None) -> int`, shared `.obs.lock`, and `next-id` (`obs-next-id` alias) subcommand**:
  - Validates `log_dir` via `validate_resolved_log_dir()` (never running `log_dir.mkdir(parents=True)`), creates only `archive_dir = log_dir / "archive"` (`exist_ok=True`), acquires `fcntl.flock(LOCK_EX)` on `log_dir / ".obs.lock"` via a shared lock context manager `_obs_id_lock(log_dir)` also used around `close_observations()`'s `archive/.id-floor` read-compare-write (`L648-L657`), computes `max(active_ids, archive_ids, id_floor) + 1` skipping `YYYY-MM-DD-*` and `*.vi.md`, writes `archive_dir / ".id-floor"` via `_atomic_write_text()`, prints `f"{next_id:04d}"`, and exits `0`.

### 3. Context Memory & Worktree Ledger Hardening (`scripts/resume_context.py`)

- **Priority-ordered compact snapshot (`L2882-L2914`, `L3253-L3296`, `Obs 2269`)**:
  - Parse `.devtool/state/<slug>.md` (canonical `enforce_state_line_limit` format: `# Active Epic: <slug>`, `- Role: ...`, `## Recent Decisions Locked:`, `## Repo/Task Status:`, `## Next Immediate Step:`, `## Custom Prompt / Notes:`) via `startswith` section matching (`_read_existing_epic_state_fields:1244-1256`), omitting section heading lines and emitting compact snapshot lines in strict priority order: header (`# Active Epic:`, `- Role:`) -> `Next Immediate Step` body -> `Repo/Task Status` body -> `Recent Decisions Locked` body -> `Custom Prompt / Notes` body, raising `build_compact_context()`'s minimum `max_snap` tuple from `(2, 1, 3, 2)` to `(2, 1, 4, 2)`.
  - When any content lines from the state file are omitted under the 8-line snapshot budget or `COMPACT_MAX_BYTES = 4096` loop, append `... (truncated <N> lines; see .devtool/state/<slug>.md)` while enforcing `len(rendered.encode("utf-8")) <= max_bytes` via UTF-8-safe codepoint boundary slicing.
- **Paused-status word boundaries, `--keep-pending`, and 1-line clearance suffix (`L1194-L1211`, `L1270-L1399`, `L4656-L4669`, `Obs 2263`)**:
  - Extend `_is_paused_status()` with `"quota"` and `re.search(r"\bstop(?:ped)?\b", lowered)`.
  - Add `--keep-pending` (`action="store_true"`), passing `clear_pending=not args.keep_pending` to `write_epic_state()`.
  - Under the state lock in `write_epic_state()`, inspect each `<dt>/state/pending_decision.json` across `primary_root / ".devtool"` and `target_devtool_dirs` via `_state_envelope.read_json_safe(..., default={})` for any active decision key in `[effective_slug, *_state_envelope.epic_slug_variants(effective_slug)]` (or legacy top-level `active is True` matching `epic`) before calling `_state_envelope.clear_pending_decision()`, returning `cleared_pending: bool`. When `True`, `main()` prints the single line `Recorded state for epic '{active_epic}' (cleared pending decision; pass --keep-pending to retain)` (preserving `LTE-HP-04`'s 1-line stdout rule).
- **Suppression-wins `--no-sync-title` and `D3NEXUS_NO_SYNC_TITLE` (`L920`, `L1282`, `L1575`, `L1726`, `L4020`, `L4248`, `L4489`, `L4793`, `L4849`, `Obs 2262`)**:
  - Add `--no-sync-title` (`action="store_true"`, independent of `--sync-title`).
  - `_is_title_sync_disabled()` returns `True` when `D3NEXUS_NO_SYNC_TITLE` (trimmed, lowercased) is in `{"1", "true", "yes"}`; `sync_window_title()` returns immediately at entry when `_is_title_sync_disabled()` is `True` (zero `force` bypass).
  - Add keyword-only `*, sync_title: bool = True` to `record_checkpoint_event()` (`L4020`, forwarded to `write_epic_state` at `L4087`) and `complete_feature_and_rotate()` (`L1575`, forwarded to `write_epic_state` at `L1585` and guarding the three `sync_window_title` calls at `L1726-L1730`).
  - `effective_sync_title = not (bool(args.no_sync_title) or _is_title_sync_disabled())`. When `--sync-title` is invoked with `not effective_sync_title`, skip all `.vscode` writes, print `Window title synchronization skipped (--no-sync-title or D3NEXUS_NO_SYNC_TITLE active)`, and return `0`. Thread `sync_title=effective_sync_title` into `write_epic_state()`, `record_checkpoint_event()`, `complete_feature_and_rotate()`, `--compact`, and `--full`.
- **Wrapped `Status:` stamping (`L1494-L1535`, `Obs 2388`)**:
  - Extend Markdown body status regexes in `_stamp_status_done_in_doc()` with backtrack-proof lookahead (`(?:\r?\n[ \t]+(?![ \t]|[-*+]\s|\d+\.\s|>\s|#{1,6}\s|\*\*[^*]+\*\*:)\S[^\n\r]*)*`) so wrapped prose continuation lines are replaced atomically while nested sub-bullets (`  - sub note`) and indented metadata (`  **Owner**: ...`) survive intact.
- **Untrack archived gitignored state/log files (`L1690-L1720`, `Obs 2064`, `LCD-3`)**:
  - `_untrack_if_ignored(repo_root: Path, file_path: Path) -> bool` strips `_AMBIENT_GIT_VARS`, verifies `(repo_root / ".git").exists()` and `file_path` resolves inside `repo_root / ".devtool" / ("state" | "logs")`, checks `git -C <repo_root> ls-files --error-unmatch -- <rel>` == `0` AND `git -C <repo_root> check-ignore --no-index -q -- <rel>` == `0`, and runs `git -C <repo_root> rm -f --cached --quiet -- <rel>` right before `_safe_archive_move()`.
- **Linked-worktree Gate `1..5` symmetry (`L1767`, `L2282`, Principle #2)**:
  - Remove `and gate >= 3` from `active_wt` resolution in `record_gate_approval()` (`L1767`) and `revoke_gate_approval()` (`L2282`), keeping `L1789`'s primary-checkout epic-worktree SHA lookup unchanged.

### 4. Global Test Git-Env & Checkout Title Isolation (`tests/conftest.py`, `tests/test_lifecycle_runner.py`, `tests/test_token_throttling_acceptance.py`)

- `tests/conftest.py` `(new)`: session-scoped `autouse=True` fixture saving, popping, and restoring `_AMBIENT_GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX")`.
- `tests/test_lifecycle_runner.py` `(amend)` (`L923-L944`): `_clean_git_env()` strips `_AMBIENT_GIT_VARS` and sets `GIT_CONFIG_GLOBAL=/dev/null` in `_git()`.
- `tests/test_token_throttling_acceptance.py` `(amend)` (`test_tto_fr_04_quantitative_byte_caps_and_fail_loud` `L1091-L1110`): passes `--no-sync-title` and `D3NEXUS_NO_SYNC_TITLE=1` to `resume_context.py --compact` and asserts `.vscode/settings.json` SHA-256 invariance (`Obs 2198`).

### 5. CLI Wiring, Documentation Sync & Section 52 Registration (`bin/d3nexus`, `project-charter.md`, `task-observer` references, `scripts/verify.sh`)

- `bin/d3nexus`: insert `"obs-next-id": "scripts/observation_log_tools.py"` between `"obs-close"` and `"obs-search"` in `SUBCOMMANDS` (`L32-L34`) and `"obs-next-id": ["next-id"]` in `SUBCOMMAND_PREFIX_ARGS` (`L48-L51`).
- `skills/dev-lifecycle/references/project-charter.md`: document native Android (Gradle/Konsist/BCV) and native iOS (Tuist/SwiftPM/ArchTests/entitlements) glob detection in `d3nexus charter init`.
- `skills/task-observer/references/how-to-log.md` and `skills/task-observer/references/observation-log.md`: promote `d3nexus obs-next-id` as the primary `fcntl.flock`-locked ID allocator when the `d3nexus` CLI is installed while keeping the single POSIX bash fallback block pinned by `tests/test_task_observer_id_allocator.py:23-29`.
- `skills/dev-designer/SKILL.md` (`L23`): restore the pinned `(exactly three entries)` wording on `## Least-Confident Decisions` (`21,189 / 22,528` bytes) required by `tests/test_dtrp_design_risk_consumers_integration.py`.
- `scripts/verify.sh`: register all five `tests/test_kfhm_*_integration.py` suites under Section `"52"` (`SUITES` list at `L718`).

## Least-Confident Decisions

### LCD-1: Broad `**/*.entitlements` and top-level `build.gradle*` / `Package.swift` globs in `CANDIDATE_LOAD_BEARING_GLOBS`

- **Assumption**: Filtering every candidate glob in `project_charter.scaffold_charter()` against `any(path_matches(glob, rel) for rel in discovered)` prevents standalone native Android and iOS globs (`build.gradle*`, `Package.swift`, `**/*.entitlements`, `PROJECT_RULES.md`) from ever appearing in non-mobile Rust, Python, or OSS kit charters while matching real multi-flavor iOS entitlements (`App/Signing/*.entitlements`, `Targets/*/Resources/*.entitlements`) without requiring hardcoded Xcode target names.
- **If wrong**: Either `path_matches("**/*.entitlements", rel)` fails to match root-level or nested `.entitlements` files under `project_charter`'s glob engine, or a polyglot Flutter repo emits duplicate overlapping globs that trip an existing `test_lfwh_charter_init_and_quota_integration.py` assertion. It shows first in `task_01` (`tests/test_kfhm_charter_mobile_globs_integration.py` and `REGRESSION` over `tests/test_lfwh_charter_init_and_quota_integration.py`).
- **Tasks**: `task_01_charter_native_mobile_globs.md`

### LCD-2: Failing `check` with exit `2` on missing explicit `--log-dir` / `D3NEXUS_OBS_LOG` while keeping default repo-mode `check` as exit `0` skip

- **Assumption**: Distinguishing explicit overrides (`source in {"explicit", "env_obs_log"}` -> exit `2` when missing) from default repo discovery (`source == "repo_local"` with `allow_pinned_fallback=False` -> exit `0` `ok   observation-log not present (skipped)`) and ignoring `D3NEXUS_OBS_DIR` during `check` surfaces operator typos in `--log-dir` / `D3NEXUS_OBS_LOG` without breaking `scripts/verify.sh` or `test_missing_observation_log_skips_cleanly_in_temp_repo`.
- **If wrong**: An existing caller or CI wrapper might pass `D3NEXUS_OBS_LOG` pointing to an uninitialized directory expecting `check` to skip with exit `0`. Verified across `tests/test_observation_log_hygiene.py` (`L515-L664`), where all explicit `--log-dir` / `D3NEXUS_OBS_LOG` callers create the directory beforehand; it shows first in `task_02` (`tests/test_kfhm_observation_log_tooling_integration.py` and `REGRESSION` over `tests/test_observation_log_hygiene.py`).
- **Tasks**: `task_02_observation_log_precedence_and_id_allocator.md`

### LCD-3: Running `git check-ignore --no-index -q` + `git rm -f --cached` inside `complete_feature_and_rotate` and enabling Gate `1..2` linked-worktree ledger routing

- **Assumption**: Requiring both `git ls-files --error-unmatch` and `git check-ignore --no-index -q` inside `.devtool/state/` and `.devtool/logs/` isolates `git rm -f --cached` strictly to accidentally force-added runtime ghosts while keeping working-tree files intact for `_safe_archive_move()`, and removing `and gate >= 3` in `record_gate_approval` / `revoke_gate_approval` mirrors `gate_ledger.jsonl` to primary so `--check-gate 1` and `--check-gate 2` remain visible from both the linked worktree and primary checkout.
- **If wrong**: Either `git rm -f --cached` encounters an index `.git/index.lock` contention or an existing gate-ledger test expects primary `GATE_LEDGER.md` (Markdown, not just `gate_ledger.jsonl`) to mutate when `--gate 1` runs inside a linked worktree. `_untrack_if_ignored` fails safe without aborting archival, and `scan_gate_ledger` reads `gate_ledger.jsonl` first (`L1879-L1885`); any mismatch shows first in `task_03` (`tests/test_kfhm_resume_context_memory_integration.py` and `REGRESSION` over `tests/test_gate_approval_ledger.py` and `tests/test_vlh_gate_ledger_utc_integration.py`).
- **Tasks**: `task_03_context_memory_and_worktree_ledger_hardening.md`

## Impact Analysis

### Semantic Touchpoint Matrix

| Capability | Target Module & Anchor | Owner Task | `Blocked by` | Existing Callers / Suites to Keep Green |
|---|---|---|---|---|
| Native Android & iOS charter globs (`Obs 2430`) | `scripts/project_charter.py` (`CANDIDATE_LOAD_BEARING_GLOBS` `L38-L61`, `CANDIDATE_BEHAVIOUR_DOC_GLOBS` `L62-L66`, `scaffold_charter` `L353-L398`) | `task_01` | None (Wave 1) | `tests/test_lfwh_charter_init_and_quota_integration.py`, `tests/test_pcb_charter_unit.py`, `tests/test_pcb_kit_charter_integration.py` |
| Source-aware `D3NEXUS_OBS_DIR`, active dup-ID check & locked `next-id` | `scripts/observation_log_tools.py` (`_default_pinned_log_dir` `L91-L108`, `resolve_log_dir` `L110-L131`, `search_observations` `L380-L402`, `close_observations` `L575-L599`, `check_observation_log` `L768-L790`, `build_parser`/`main` `L792-L914`) | `task_02` | None (Wave 1) | `tests/test_observation_log_hygiene.py`, `tests/test_task_observer_id_allocator.py` |
| Compact priority, `--keep-pending`, `--no-sync-title`, wrapped `Status:`, `_untrack_if_ignored`, Gate `1..5` worktree symmetry | `scripts/resume_context.py` (`sync_window_title` `L920-L935`, `_is_paused_status` `L1194-L1211`, `write_epic_state` `L1270-L1399`, `_stamp_status_done_in_doc` `L1494-L1535`, `complete_feature_and_rotate` `L1575-L1730`, `record_gate_approval` `L1748-L1868`, `revoke_gate_approval` `L2264-L2325`, `_collect_compact_snapshot` `L2882-L2914`, `build_compact_context` `L3253-L3296`, `record_checkpoint_event` `L4020-L4100`, `build_parser`/`main` `L4103-L4855`) | `task_03` | None (Wave 1) | `scripts/test_resume_context.py`, `tests/test_lte_lean_output.py`, `tests/test_gate_approval_ledger.py`, `tests/test_vlh_gate_ledger_utc_integration.py`, `tests/test_rsdh_orchestration.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_gfhs_vscode_settings_guard.py`, `scripts/vscode_workspace_sync.py`, `skills/dev-implementation/resources/scripts/sync_task_status.py` |
| Session `GIT_*` strip & acceptance checkout title isolation (`Obs 2198`) | `tests/conftest.py` `(new)`, `tests/test_lifecycle_runner.py` `(amend)` (`_git` `L923-L944`), `tests/test_token_throttling_acceptance.py` `(amend)` (`L1091-L1110`) | `task_04` | `task_03` (Wave 2) | `tests/test_lifecycle_runner.py`, `tests/test_token_throttling_acceptance.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_runtime_sync_and_dashboard_hardening.py` |
| `d3nexus obs-next-id` CLI wiring, charter/`task-observer`/`dev-designer` docs & Section `"52"` suites | `bin/d3nexus` (`L32-L34`, `L48-L51`), `skills/dev-lifecycle/references/project-charter.md`, `skills/dev-designer/SKILL.md` (`L23`), `skills/task-observer/references/how-to-log.md`, `skills/task-observer/references/observation-log.md`, `scripts/verify.sh` (`L718`) | `task_05` | `task_01`, `task_02`, `task_03`, `task_04` (Wave 3) | `tests/test_dtrp_design_risk_consumers_integration.py`, `tests/test_task_observer_id_allocator.py`, `tests/test_vint_prove_reuse_and_faults_integration.py`, `tests/test_tto_docs_and_slimming.py`, `bash scripts/verify.sh --static-only --quiet` |

Charter & pinned-literal check (`Check 1`): `scripts/verify.sh` (`task_05`) matches `.agents/config/charter.json` `load_bearing_paths` and `skills/dev-lifecycle/references/project-charter.md` (`task_05`) matches `behaviour_doc_paths`; all five tasks carry `review_tier: "full"`. Pinned stdout literals verified via repository grep: `"Recorded state for epic"` (`tests/test_lte_lean_output.py:240`) and `"observation-log not present"` (`tests/test_observation_log_hygiene.py:547`) are preserved verbatim. Only two pre-existing test files (`tests/test_lifecycle_runner.py` and `tests/test_token_throttling_acceptance.py`) are amended, both owned exclusively by `task_04`.

## Shared Contract Impact

None — self-contained feature. `ai-agent-tools` has no `shared-contracts/` directory, and all CLI additions (`d3nexus obs-next-id`, `observation_log_tools.py next-id`, `resume_context.py --no-sync-title` and `--keep-pending`, `D3NEXUS_NO_SYNC_TITLE`) are backward-compatible additive extensions.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/kit-foundation-hygiene-and-memory.xml tests/test_kfhm_charter_mobile_globs_integration.py tests/test_kfhm_observation_log_tooling_integration.py tests/test_kfhm_resume_context_memory_integration.py tests/test_kfhm_git_env_isolation_integration.py tests/test_kfhm_e2e_acceptance_integration.py -> build/test-results/kit-foundation-hygiene-and-memory.xml

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Native Android/iOS candidate glob filtering | `scripts/project_charter.py` (`CANDIDATE_*_GLOBS`, `scaffold_charter`) | `d3nexus charter init`, `check_epic_readiness.py` `R10`, `doctor.py` | Tier C1 temp git repo fixtures across Android, iOS, Rust, Python, Flutter, OSS |
| Source-aware observation log resolution, active dup-ID check & locked ID allocation | `scripts/observation_log_tools.py` (`_resolve_log_dir_with_source`, `validate_resolved_log_dir`, `check_observation_log`, `allocate_next_id`) | `bin/d3nexus obs-*`, `resume_context.py --close-obs`, `scripts/verify.sh` | Tier C1 multi-process `fcntl.flock` stress test + missing-env / stale-local-dir git fixtures |
| Compact state truncation, pending-decision safety, title suppression, index untracking & Gate `1..5` worktree routing | `scripts/resume_context.py` | Lifecycle agents, `sync_task_status.py`, `vscode_workspace_sync.py`, linked worktrees | Tier C1 git index (`git add -f` + dirty stage) & linked-worktree Gate `1..2` fixtures |
| Session Git-env stripping & checkout title invariance | `tests/conftest.py`, `tests/test_lifecycle_runner.py`, `tests/test_token_throttling_acceptance.py` | All `pytest` and `unittest` runs under Git hooks / `rebase --exec` | Tier C1 child `pytest` & `unittest` subprocesses under hostile `GIT_DIR` / `GIT_WORK_TREE` |
| Portable `d3nexus obs-next-id` CLI & Section `"52"` suite registration | `bin/d3nexus`, `skills/dev-lifecycle/references/project-charter.md`, `scripts/verify.sh` | Developer & agent CLI invocations, release gate `scripts/verify.sh` | Tier C1 end-to-end `./bin/d3nexus` CLI lifecycle & static verification |

## Verification Environment

- **Data Isolation**: Every test creates hermetic temporary git repositories, linked worktrees, sentinel `.git/config` fixtures, and temporary observation-log directories strictly inside pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1`.
- **Zero External Network or Live LLM Calls**: All five tasks exercise local Python 3 stdlib scripts and local `git` / `bash` subprocesses with zero network sockets or model dispatches.
- **Forbidden Live Stores**: This checkout's live `.devtool/state/`, `.devtool/GATE_LEDGER.md`, `skill-observations/observation-log/` (for write/close/next-id mutations), `.vscode/settings.json` (for writes), `<REAL_HOME>/.devtool/`, `~/.gemini`, `~/.claude`, and `~/.codex`. Read-only assertions on tracked kit files (`bin/d3nexus`, `skills/dev-lifecycle/references/project-charter.md`, `scripts/verify.sh`) are permitted. No task requires any `Needs` environment variable.
- **Live-store sentinel**: `task_01` (`tests/test_kfhm_charter_mobile_globs_integration.py::test_kfhm_ar_01_tmp_path_live_store_sentinel`) snapshots the checkout's `.devtool/state/` and simulated `REAL_HOME` before and after charter CLI execution to prove zero writes escape `tmp_path`.

## Comprehensive BDD Scenario Coverage

All 25 scenarios (`KFHM-HP-01`..`KFHM-HP-07`, `KFHM-EC-01`..`KFHM-EC-06`, `KFHM-ST-01`..`KFHM-ST-04`, `KFHM-AR-01`..`KFHM-AR-04`, `KFHM-FR-01`..`KFHM-FR-04`) across Happy Path, Edge Cases, State Transitions, Architecture and Isolation, and Fault Resilience are defined in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Three-Wave Conflict-Free Parallel Execution DAG (`0` Overlapping `Allowed files`)**:
  - **Wave 1 (Parallel across 3 disjoint modules)**: `task_01` (`scripts/project_charter.py`), `task_02` (`scripts/observation_log_tools.py`), and `task_03` (`scripts/resume_context.py`).
  - **Wave 2**: `task_04` (`tests/conftest.py`, `tests/test_lifecycle_runner.py`, `tests/test_token_throttling_acceptance.py` — blocked by `task_03` for `--no-sync-title`).
  - **Wave 3 (Final Tier C & Wiring)**: `task_05` (`bin/d3nexus`, `skills/dev-lifecycle/references/project-charter.md`, `scripts/verify.sh` Section `"52"`, end-to-end CLI acceptance — blocked by `task_01`..`task_04`).
- **Rollback Plan**: Every task is additive and stdlib-only with zero schema migrations; reverting the epic merge commit (or any individual task commit) cleanly restores pre-epic behavior while leaving existing `.agents/config/charter.json`, `.devtool/`, and `skill-observations/` files readable.
- **Post-Merge Observation Archival (Stage 4 / Gate 5)**: Upon Stage 4 local merge into `main`, close and archive Observations `2064, 2198, 2262, 2263, 2269, 2388, 2430` via `./bin/d3nexus obs-close` before opening Wave C1.

## Kanban Tasks Breakdown

1. [Task 01](task_01_charter_native_mobile_globs.md) — Extend `CANDIDATE_LOAD_BEARING_GLOBS` and `CANDIDATE_BEHAVIOUR_DOC_GLOBS` in `scripts/project_charter.py` for standalone Android Native (Gradle Kotlin DSL, `buildSrc`, `konsist-test`, BCV `api/`) and iOS Native (Tuist, SwiftPM, `ArchTests`, `Info.plist`, `**/*.entitlements`) plus `PROJECT_RULES.md` and `.agents/rules/**` (`Obs 2430`) (`KFHM-HP-01`, `KFHM-HP-02`, `KFHM-EC-01`, `KFHM-AR-01`; `LCD-1`; `review_tier: "full"`).
2. [Task 02](task_02_observation_log_precedence_and_id_allocator.md) — Add source-aware `D3NEXUS_OBS_DIR` resolution and exit-`2` `validate_resolved_log_dir()` diagnostics, active duplicate-ID rejection in `check_observation_log()`, and `fcntl.flock`-serialized `allocate_next_id()` (`next-id` subcommand) in `scripts/observation_log_tools.py` (`KFHM-HP-03`, `KFHM-EC-02`, `KFHM-EC-03`, `KFHM-ST-01`, `KFHM-FR-01`; `LCD-2`; `review_tier: "full"`).
3. [Task 03](task_03_context_memory_and_worktree_ledger_hardening.md) — Harden `scripts/resume_context.py` with priority-ordered compact truncation (`Obs 2269`), word-bounded `stop`/`stopped`/`quota` paused check + `--keep-pending` + 1-line clearance notice (`Obs 2263`), suppression-wins `--no-sync-title` / `D3NEXUS_NO_SYNC_TITLE` (`Obs 2262`), multi-line wrapped `Status:` stamping (`Obs 2388`), `_untrack_if_ignored()` (`git check-ignore --no-index -q` + `git rm -f --cached --quiet`, `Obs 2064`), and Gate `1..5` linked-worktree routing (`KFHM-HP-04`, `KFHM-HP-05`, `KFHM-EC-04`, `KFHM-EC-05`, `KFHM-ST-02`, `KFHM-ST-03`, `KFHM-AR-02`, `KFHM-FR-02`; `LCD-3`; `review_tier: "full"`).
4. [Task 04](task_04_test_git_env_and_checkout_title_isolation.md) — Add `tests/conftest.py` session-scoped `GIT_*` stripping, harden `tests/test_lifecycle_runner.py` `_git()` with `_clean_git_env()`, and isolate `tests/test_token_throttling_acceptance.py` with `--no-sync-title` + `.vscode/settings.json` SHA-256 invariance check (`Obs 2198`) (`KFHM-HP-06`, `KFHM-EC-06`, `KFHM-AR-03`, `KFHM-FR-03`; `review_tier: "full"`).
5. [Task 05](task_05_cli_wiring_docs_and_section52_acceptance.md) — Register `obs-next-id` alphabetically in `bin/d3nexus`, document native Android/iOS charter glob detection in `skills/dev-lifecycle/references/project-charter.md`, register Section `"52"` suites in `scripts/verify.sh`, and run end-to-end CLI acceptance tests (`KFHM-HP-07`, `KFHM-ST-04`, `KFHM-AR-04`, `KFHM-FR-04`; `R10` load-bearing path; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Verification Strategy and Component Design §2.3**: Dedicated `tests/test_kfhm_*_integration.py` suite layout and centralized `bin/d3nexus` registration in `task_05` (non-AC-changing). Instead of amending prior-epic test files (`test_lfwh_charter_init_and_quota_integration.py`, `test_observation_log_hygiene.py`, `test_gate_approval_ledger.py`, `test_rsdh_orchestration.py`), each task authors a dedicated `tests/test_kfhm_*_integration.py` file registered under Section `"52"` of `scripts/verify.sh` (keeping those prior-epic files untouched in `REGRESSION` rows and restricting `(amend)` markers strictly to `tests/test_lifecycle_runner.py` and `tests/test_token_throttling_acceptance.py`, where the existing test files themselves are the defect targets), while `bin/d3nexus` `obs-next-id` registration is owned exclusively by `task_05` so Wave 1 tasks (`task_01`..`task_03`) remain 100% file-disjoint.

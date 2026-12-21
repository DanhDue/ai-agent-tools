# Tasks Dashboard Parallel Telemetry, Side-Worktree Reviews, SDD Plans, and Timing — Design Spec

- **Epic Slug**: `tasks_dashboard_parallel_telemetry_and_timing`
- **Batch**: Batch 2C (`C-B3-13` + `#2454`)
- **Date**: 2026-12-21
- **PIC**: lixitet
- **Base Commit (`main`)**: `7ee84150`
- **Observations Covered**: `#2339`, `#2265`, `#2059`, `#2063`, `#2340`, `#2454`

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Problem Statement and Scope](#problem-statement-and-scope)
- [Architecture and Component Design](#architecture-and-component-design)
- [Concurrency and Worst-Case Bounds](#concurrency-and-worst-case-bounds)
- [Pinned Existing-Test Audit and Verification Strategy](#pinned-existing-test-audit-and-verification-strategy)
- [Proposed Wave and Task Breakdown](#proposed-wave-and-task-breakdown)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Premises Checked Against the Repository

| Premise | Repository Shows | Consequence |
|---|---|---|
| `#2339`: `verify_polyglot_registry.py` does not mirror `quality_active.json` to main checkout | `_resolve_shared_devtool_dirs` (`verify_polyglot_registry.py:L250-L295`) and `_run_quality_state_transaction` (`L298-L342`) already resolve `git rev-parse --git-common-dir` and mirror under `_IN_PROCESS_STATE_LOCK` + `fcntl.flock`; however, `_QualityRunCoordinator._write_run_state` (`L770-L810`) only emits a single sequential cursor (`provider`, `capability`, `step_index`) and lacks `running_checks`, `total_checks`, `completed_checks`, `cached_checks`, `failed_checks`, and `worktree` | Extend `_QualityRunCoordinator` additively (preserving all existing fields) to emit concurrent capability counters/sets and `worktree`, pass `cached=True` from `complete_step` on `cache_hit` (`L2794-L2855`), and upgrade `tasks_dashboard.html` (`renderLiveTelemetryBanner`, `L4682-L4716`) to render concurrent running checks and `completed_checks/total_checks` progress |
| `#2265`: Side-worktree reviews are invisible and Round 1 opens by default even without a verdict | `_build_epic_review_roots` (`tasks_server.py:L726-L742`) checks only `.worktrees/<exact_variant>` and `repo_dir`; `check_tasks.py:L4045-L4080` filters via `_worktree_matches_slug`; `parse_review_results` (`tasks_server.py:L1318-L1326`) selects `available_rounds[0]` when `target_round is None` | Expand review root discovery in `tasks_server.py` and `check_tasks.py` to scan all linked git worktrees holding `.devtool/epic/<variant>/`, pick the freshest review file across roots, and default `parse_review_results` to the highest round with a completed verdict (updates pinned test `test_cehm_history_aggregator.py:L412`) |
| `#2059`: 100%-complete SDD standalone plans are classified as `in_progress` | `harvest_epics_overview` (`check_tasks.py:L2136-L2145`) maps any `has_sdd_progress` plan without a ledger entry to `in_progress` without checking whether all tasks are `done`; `extract_task_progress` routes active tasks accordingly | Classify non-empty standalone plans as `done` when every task is `done` (via SDD `progress.md` or all `- [x]` checkboxes when no active worktree exists), route their tasks to `completed_tasks`, and add 1–2 line completion reminders in `subagent-driven-development/SKILL.md` and `executing-plans/SKILL.md` |
| `#2063`: Legacy `.en.md` plans miss `.superpowers/sdd/<stem>.en/progress.md` | `_discover_standalone_plans` (`check_tasks.py:L1746-L1751`) strips `.en.md` to `plan_stem`, then `_parse_sdd_progress` (`L1681-L1711`) and `effective_mtime` (`L1865-L1871`) probe only `<plan_stem>/progress.md` | Probe both `<plan_stem>` and `<plan_stem>.en` under `.superpowers/sdd/` across root and worktrees (deduplicated by resolved path, choosing highest `mtime`), and add a 1-line stem-normalization note in `subagent-driven-development/SKILL.md` |
| `#2340`: Stage 1 inception timestamp missing, Stage 0 placeholders pollute `started_at`, relocated spec `mtime` resets, and `!== undefined` blocks fallback | `harvest_epics_overview` (`check_tasks.py:L1937-L2200`) omits `docs/superpowers/specs/*-design.md` Stage 1 epics; `compute_epic_timing` (`L5060-L5096`) accepts `Stage 0` events, skips streams on `done` epics (`TEET-AR-01` explicitly bans reading `.devtool/archive/events_*.jsonl` on `done` epics), and never queries `git log --follow --diff-filter=A`; `resolveEpicTimingMeta` (`tasks_dashboard.html:L5434-L5440`) checks `!== undefined` | Harvest Stage 1 spec/state epics, exclude `Stage 0` / `Ready for Stage 1` events from `start_candidates`, add bounded `git log --follow --diff-filter=A --format=%cI` fallback (while keeping `.devtool/archive/events_*.jsonl` unread on `done` epics to honour `TEET-AR-01`), fix `!= null` in `resolveEpicTimingMeta`, and add a 1-line Stage 1 stamp in `dev-brainstorming/SKILL.md` |
| `#2454`: `estimate_heartbeat.py` rejects `--quality-profile scheduled` | `PROFILE_BASELINES` (`scripts/estimate_heartbeat.py:L23-L29`) and `--quality-profile` `choices` (`L409-L410`) omit `scheduled`; `verify_polyglot_registry.py:L3699` `--profile` help text omits `scheduled` | Add `"scheduled": 245` (matching `"release"`) to `PROFILE_BASELINES` and parser `choices`, update `verify_polyglot_registry.py:L3699` help text, and add a contract test covering all 4 canonical registry profiles |
| UI verification tool availability on host | Neither Python `playwright` nor `npx playwright` is installed on host; Google Chrome (`/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`) and Node.js are installed and used by `tests/test_rsdh_tasks_dashboard_ui.py` (`launchHeadlessChromeCdp`) | Verify `tasks_dashboard.html` changes with both Node VM unit tests and headless Chrome CDP E2E tests asserting zero console errors, DOM visibility, and `getComputedStyle`/`getBoundingClientRect` layout |

## Problem Statement and Scope

This epic delivers **Batch 2C** (`C-B3-13` + `#2454`), closing six open telemetry, discovery, plan-lifecycle, timing, and CLI-contract defects across `quality_check`, `check-tasks`, and `estimate_heartbeat.py`.

### Owned Modules and Parallel-Session Boundary

Sibling epics concurrently own `Sub-Epic C1b` (`scripts/verify.sh` Section `"54"`), `Batch 2A-1` (Section `"57"`), and `Batch 2B` (Section `"58"`). To guarantee zero merge overlap, this epic strictly limits edits to:

1. `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`_QualityRunCoordinator` / `quality_active.json` mirroring, `complete_step` cache flag, and `--profile` help string only)
2. `scripts/estimate_heartbeat.py` (`PROFILE_BASELINES` and `--quality-profile` choices)
3. `skills/check-tasks/resources/scripts/check_tasks.py`
4. `skills/check-tasks/resources/scripts/tasks_server.py`
5. `skills/check-tasks/resources/dashboard/tasks_dashboard.html`
6. Concise 1–2 line doc updates in `skills/dev-brainstorming/SKILL.md`, `skills/subagent-driven-development/SKILL.md`, and `skills/executing-plans/SKILL.md`
7. `scripts/verify.sh` — **Section `"59"`** exclusively for this epic's new integration test suites, plus pinned test update in `tests/test_cehm_history_aggregator.py`

## Architecture and Component Design

```mermaid
flowchart TD
    VPR["verify_polyglot_registry.py (_QualityRunCoordinator)"] -->|"flock mirrored JSON"| QA["quality_active.json (primary + worktree)"]
    QA --> CT["check_tasks.py (_read_quality_state)"]
    WT["Linked Git Worktrees (.worktrees/* + git worktree list)"] --> CT
    WT --> TS["tasks_server.py (_build_epic_review_roots + parse_review_results)"]
    SDD["Standalone Plans + .superpowers/sdd/<stem>[.en]/progress.md"] --> CT
    SPEC["Stage 1 Specs + git log --diff-filter=A + Stage 1+ Events"] --> CT
    CT -->|"RepoMetadata JSON"| UI["tasks_dashboard.html (Live Quality Banner + Timing + Review Viewer)"]
    TS -->|"/api/review + /api/epic/history"| UI
    EH["scripts/estimate_heartbeat.py (--quality-profile scheduled)"] -->|"JSON cadence"| QC["quality_check Pre-Flight"]
```

### 1. Parallel `quality_check` Capability Telemetry (`#2339`)

- **`_QualityRunCoordinator` (`verify_polyglot_registry.py:L510-L850`)**:
  - In `start_step(provider, capability)`, record `"started_at": _utc_now_iso()` on the matched/appended step dict in `self._steps`.
  - Extend `complete_step(..., cached: bool = False)` so `execute_provider` (`L2848`) passes `cached=bool(cache_outcome and cache_outcome.get("hit"))`. Record `"cached": bool(cached)` on the step dict.
  - In `_write_run_state`, compute under `self._lock` from `steps_copy`:
    - `worktree`: `str(self.repo_root)`
    - `total_checks`: `max(self.step_total, len(steps_copy))`
    - `completed_checks`: count of steps with `status in ("passed", "failed", "aborted")`
    - `cached_checks`: count of steps with `bool(s.get("cached"))` and `status == "passed"`
    - `failed_checks`: count of steps with `status in ("failed", "aborted")`
    - `running_checks`: list of `{"provider": s["provider"], "capability": s["capability"], "label": s["label"], "started_at": s.get("started_at") or self.started_at}` for every step with `status == "running"`
  - Preserve all legacy fields (`provider`, `capability`, `capability_label`, `step_index`, `step_total`, `steps`) unchanged for full backward compatibility.
- **`tasks_dashboard.html` (`renderLiveTelemetryBanner`, `L4682-L4716`)**:
  - Derive `totalChecks = Number(run.total_checks || run.step_total || 0)` and `completedChecks = Number(run.completed_checks ?? (run.running_checks ? 0 : run.step_index || 0))` (falling back to legacy `step_index / step_total` when `total_checks` is absent).
  - Compute progress percentage from `completedChecks / totalChecks` (clamped `0..100`).
  - Render all entries in `run.running_checks` (falling back to `run.steps.filter(s => s.status === 'running')`) as concurrent active-capability rows/badges showing label and per-check elapsed seconds, plus `completed/total` summary, optional `cached` / `failed` pills when `> 0`, and a compact `worktree` badge when `run.worktree` points to a non-root worktree.

### 2. Side-Worktree Review Discovery and Default Verdicted Round (`#2265`)

- **Linked-worktree discovery (`tasks_server.py:L726-L742` and `check_tasks.py:L4045-L4080`, `L3438-L3444`)**:
  - Expand `_build_epic_review_roots(repo_dir, active_epic)` to include:
    1. Exact slug-variant worktrees under `repo_dir / ".worktrees" / v`,
    2. All linked git worktrees from `check_tasks.scan_worktrees(repo_dir)` (and any other subdirectories of `repo_dir / ".worktrees"`), filtered to those containing `.devtool/epic/<variant>/` for any slug variant of `active_epic`,
    3. `repo_dir` itself.
  - When selecting the review file for a kind (`principal` or `cross-model`) across multiple candidate roots that all hold a matching file, prefer the file with the **newest `mtime`** (breaking ties by worktree-before-root order), so a side-worktree review is immediately visible and a newer commit merged to `main` is never shadowed by a stale worktree.
  - Apply the same linked-worktree scan in `check_tasks.py` when locating `principal_review.md` and `review_results.md` for pipeline telemetry.
- **Default to latest round with a completed verdict (`tasks_server.py:L1318-L1326`)**:
  - Define `_has_completed_verdict(round_text: str) -> bool`: extracts the verdict line with the existing verdict regex and returns `True` iff the stripped value is non-empty and not in `{"unknown", "pending", "none", "tbd", "n/a", "-", "—"}`.
  - When `target_round is None` and `m_file_round is None`, evaluate every round in `available_rounds` (checking both `parsed_rounds` sections in `review_file` and sibling per-round files `*_round_N.md` in `review_file.parent`):
    - Pick `max(verdicted_rounds)` if any round has a completed verdict.
    - If that winning round lives in a sibling `*_round_N.md` file (not in `review_file`), read that sibling file for `round_content`.
    - If zero rounds have a completed verdict, fall back to `max(available_rounds)` (or `1`).
  - Include watched sibling round files in `_REVIEW_PARSE_CACHE` `watch_sigs` so cache invalidation remains exact.

### 3. Standalone SDD Plan Completion and Legacy `.en` Progress Lookup (`#2059`, `#2063`)

- **Dual-stem SDD progress lookup (`#2063`, `check_tasks.py:L1681-L1711`, `L1865-L1871`)**:
  - Add helper `_iter_sdd_progress_paths(roots: Sequence[Path], plan_stem: str) -> list[Path]` probing both `plan_stem` and `f"{plan_stem}.en"` (unless `plan_stem` already ends with `.en`) under `<root>/.superpowers/sdd/<candidate>/progress.md`, deduplicating by resolved path.
  - Use `_iter_sdd_progress_paths` in both `_parse_sdd_progress` and the `effective_mtime` scan inside `_discover_standalone_plans`.
- **100%-complete standalone plan classification (`#2059`, `check_tasks.py:L1880-L1925`, `L2120-L2165`, `L2341+`)**:
  - In `_discover_standalone_plans`, also parse markdown task checkboxes (`- [x]` / `- [ ]`) per task section when SDD `progress.md` has no entry for a task, recording `all_checkboxes_done: bool` (true only when every parsed task has at least one checkbox and zero unchecked `- [ ]` boxes).
  - Define `_is_standalone_plan_all_done(plan: Mapping[str, Any], *, has_active_wt: bool) -> bool`: returns `True` when `plan["tasks"]` is non-empty and either:
    1. Every task in `plan["tasks"]` has `status == "done"` (from SDD `progress.md`), OR
    2. `not has_active_wt` and `plan.get("all_checkboxes_done") is True`.
  - In `harvest_epics_overview`, classify standalone plans matching `_is_standalone_plan_all_done` as `status = "done"` before the `has_wt or has_sdd_progress or has_state_md` branch.
  - In `get_completed_epic_slugs` / `extract_task_progress`, include all-done standalone plan slugs in completed routing so their tasks appear under `completed_tasks` (not active Kanban `tasks`), preventing active `done`/`todo` inflation.
- **Skill doc updates (1–2 lines each)**:
  - `skills/subagent-driven-development/SKILL.md`: note normalizing `.en` out of `.superpowers/sdd/<plan_stem>/` and running `resume_context.py --complete "<plan_slug>" "<summary>"` when finishing standalone plans.
  - `skills/executing-plans/SKILL.md`: note running `resume_context.py --complete "<plan_slug>" "<summary>"` (or archiving the plan) before completing standalone plans.

### 4. Stage 1 Epic Start-Time Anchoring (`#2340`)

- **Exclude `Stage 0` placeholders (`check_tasks.py:L5034-L5100`)**:
  - Add `_is_stage0_placeholder_text(text: str) -> bool` matching `(?i)(?:^|\b)stage\s*0\b|ready\s+for\s+stage\s*1\b`.
  - In `compute_epic_timing`, skip any stream event whose `stage` or `message` matches `_is_stage0_placeholder_text`, and skip `hb_snap["updated_at"]` when the heartbeat's `stage`/`status`/`last_event` is a Stage 0 placeholder and there are no Stage 1+ events.
- **Preserve `TEET-AR-01` while anchoring relocated specs on `done` epics**:
  - Keep `.devtool/archive/events_*.jsonl` unread for `done` epics (preserving `TEET-AR-01`'s I/O performance guard).
  - For active non-archived `.devtool/logs/events_<slug>.jsonl`, include Stage 1+ events in `start_candidates` for both `in_progress` and `done` epics (without touching `.devtool/archive/`).
  - Add bounded `_git_first_added_utc(repo_path: Path, rel_paths: Sequence[Path]) -> list[datetime]` running a single batched `git -C <repo> log --follow --diff-filter=A --format=%cI -- <spec_path>` (only for spec/design files, capped at `<= 2` spec files per epic and cached in `_SCAN_CTX.cache` with a `2.0s` subprocess timeout) so relocated `*-design.md` files keep their original git-add inception timestamp even when filesystem `mtime` resets.
- **Discover Stage 1 spec-only and Stage 1 state epics (`check_tasks.py:L1937-L2200`)**:
  - After scanning `.devtool/epic/*` and `docs/superpowers/plans/*` in `harvest_epics_overview`, scan `docs/superpowers/specs/*-design.md` (excluding `*.vi.md` and dotfiles) and `.devtool/state/*.md` (excluding Stage 0-only placeholders and non-epic global state files like `current.md`).
  - Deduplicate against `seen_norm_slugs`; emit Stage 1 entries with `source_kind: "spec"`, `status: "in_progress"` (or `"done"` if in `completed_slugs`/`ledger_milestones`), and computed `started_at` via `compute_epic_timing`.
- **Dashboard fallback fix (`tasks_dashboard.html:L5434-L5440`)**:
  - Change `epicMeta.started_at !== undefined || epicMeta.ended_at !== undefined` to `epicMeta.started_at != null || epicMeta.ended_at != null` in `resolveEpicTimingMeta` so `{started_at: null, ended_at: null}` falls back cleanly to `repo.active_epic_timing`.
- **Skill doc update (1 line)**:
  - `skills/dev-brainstorming/SKILL.md` (Checklist step 1): stamp Stage 1 inception via `resume_context.py --state --epic <topic_slug> --role architect --status "Stage 1: Brainstorming design spec"`.

### 5. `estimate_heartbeat.py` `scheduled` Profile Support (`#2454`)

- Add `"scheduled": 245` to `PROFILE_BASELINES` (`scripts/estimate_heartbeat.py:L23-L29`).
- Add `"scheduled"` to `--quality-profile` `choices` (`L409-L410`): `("fast", "pr", "epic", "scheduled", "release", "full")`.
- Update `skills/quality_check/resources/scripts/verify_polyglot_registry.py:L3699` `--profile` help text to `"Quality profile (pr, epic, scheduled, release)"`.

## Concurrency and Worst-Case Bounds

1. **Shared mutable state in `_QualityRunCoordinator`**:
   - Every mutation to `self._steps`, `self._next_step`, `self._last_provider`, and `self._last_capability` occurs strictly inside `with self._lock:`.
   - `_write_run_state` snapshots `steps_copy` and derives `running_checks`/`completed_checks`/`cached_checks`/`failed_checks`/`total_checks` inside `with self._lock:` before releasing `self._lock`, then executes `_run_quality_state_transaction` under `_IN_PROCESS_STATE_LOCK` + `fcntl.flock` on `<primary_devtool>/state/.state_envelope.lock`.
   - No check-then-act race across lock release: each transaction writes a monotonic `generation` and mirrors only when `mirror_gen < next_gen`.
2. **Review parse cache (`_REVIEW_PARSE_CACHE`)**:
   - Protected by `_REVIEW_PARSE_CACHE_LOCK`; `watch_sigs` includes all candidate root paths and discovered sibling round files so edits in a side worktree invalidate the cache on the next poll.
3. **Worst-case numeric bounds**:
   - `git log --follow --diff-filter=A` is invoked at most once per unique spec file per scan (cached in `_SCAN_CTX.cache`, `<= 2` spec files per epic, `2.0s` subprocess timeout per call); worst-case overhead for a 10-epic repo with 1 spec each is bounded by `10 * 1` local git-log lookups (~50–150ms total in practice, hard-capped at `2.0s` timeout per call on stalled IO).
   - `running_checks` length is bounded by `len(self._steps)` (at most total capabilities across active providers, typically `<= 20`), keeping `quality_active.json` under `16 KiB`.

## Pinned Existing-Test Audit and Verification Strategy

### Audited Existing Suites

| Test Suite | Pinned Assertion Audit Result |
|---|---|
| `tests/test_cehm_history_aggregator.py:L412` | **Expected update**: `mixed_epic` has Round 1 (`🔴 REVISE`) in `principal_review.md` and Round 2 (`🟢 LGTM`) in `principal_review_round_2.md`. With `#2265` defaulting to the latest verdicted round, `pl_mx1["reviews"]["principal"]["round"]` changes from `1` to `2`. Update `test_cehm_hp_03` to assert `round == 2` and `"LGTM"` on default load, and explicit `round_principal=1` returning `1`. |
| `tests/test_teet_harvester_timing.py:L364-L437` | **Preserved**: `TEET-AR-01` asserts `.devtool/archive/events_<slug>_*.jsonl` is NOT read for `done` epics. Our `#2340` design honours this by using `git log --follow --diff-filter=A` + active logs/spec files instead of reading `.devtool/archive/`. |
| `tests/test_teet_dashboard_timing_ui.py` | **Preserved**: All existing `resolveEpicTimingMeta` tests pass valid ISO strings or `undefined`; changing `!== undefined` to `!= null` strictly improves `null` fallback without breaking existing assertions. |
| `tests/test_check_tasks_standalone_plans.py` | **Preserved**: `live-feature` has `[done, in-progress, todo]` (`in_progress`) and `preview` has a ledger entry (`done`); zero regressions. |
| `tests/test_rsdh_heartbeat_quality.py` & `tests/test_rsdh_tasks_dashboard_ui.py` | **Preserved**: All legacy `quality_active.json` fields (`step_index`, `step_total`, `provider`, `capability`, `steps`) remain intact alongside new additive parallel fields. |
| `tests/test_gfhs_semaphore_and_estimator.py` | **Preserved**: Adding `scheduled` to `PROFILE_BASELINES` and `--quality-profile` choices is strictly additive. |

### Verification Strategy (Section `"59"` in `scripts/verify.sh`)

- Add dedicated integration and E2E suites registered exclusively under **Section `"59"`** of `scripts/verify.sh`:
  1. `tests/test_tdpt_parallel_quality_and_estimator_integration.py` (`#2339` + `#2454` backend & contract tests)
  2. `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py` (`#2265` + `#2059` + `#2063` backend & server tests)
  3. `tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py` (`#2340` harvester timing + Node VM + **Headless Chrome CDP** browser E2E verification of `tasks_dashboard.html` asserting zero console errors, concurrent quality progress bars, `null` timing fallback, and default verdicted review round rendering with `getComputedStyle`/`getBoundingClientRect` checks).

## Proposed Wave and Task Breakdown

| Wave | Task | Scope & Owned Files |
|---|---|---|
| **Wave 1** (Parallel) | **Task 01**: Parallel `quality_check` Telemetry & `scheduled` Estimator Profile (`#2339` backend + `#2454`) | `verify_polyglot_registry.py`, `scripts/estimate_heartbeat.py`, `tests/test_tdpt_parallel_quality_and_estimator_integration.py` |
| **Wave 1** (Parallel) | **Task 02**: Side-Worktree Review Discovery & Default Verdicted Round (`#2265`) | `tasks_server.py`, `check_tasks.py` (review file discovery), `tests/test_cehm_history_aggregator.py` (`L412` update), `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py` (review portion) |
| **Wave 2** (Parallel) | **Task 03**: 100%-Complete SDD Standalone Plans & Legacy `.en` Lookup (`#2059`, `#2063`) | `check_tasks.py` (`_parse_sdd_progress`, `_discover_standalone_plans`, `harvest_epics_overview`, `extract_task_progress`), `skills/subagent-driven-development/SKILL.md`, `skills/executing-plans/SKILL.md`, `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py` |
| **Wave 2** (Parallel) | **Task 04**: Stage 1 Epic Start-Time Anchoring (`#2340` backend) | `check_tasks.py` (`harvest_epics_overview`, `compute_epic_timing`, `_collect_epic_timing_file_candidates`), `skills/dev-brainstorming/SKILL.md`, `tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py` (harvester portion) |
| **Wave 3** | **Task 05**: Dashboard UI Upgrades, Headless Chrome CDP E2E & `verify.sh` Section `"59"` (`#2339` UI + `#2340` UI + `#2265` UI) | `tasks_dashboard.html`, `tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py` (Node VM + Chrome CDP), `scripts/verify.sh` (Section `"59"`) |

## Shared Contract Warnings

No `shared-contracts/` directory exists in `/Users/danhdueexoictif/AllProjects/ai-agent-tools` (verified on `main` at `7ee84150`). Zero cross-repo contract drift or warnings apply.

## Non-Goals

- Modifying sibling-owned files (`scripts/agy_dispatch.py`, `scripts/dev_config.py`, `scripts/resume_context.py`, `scripts/full_auto_mode.py`, `skills/dev-implementation/resources/scripts/*`, `integrate_branch.py`, `_provider_manifest_common.py`, `.vscode/settings.json`, or `skills/check-quota/resources/dashboard/quota_dashboard.html`).
- Editing `skills/finishing-a-development-branch/SKILL.md` (outside the assigned Batch 2C module boundary; standalone plan completion reminders are placed in `subagent-driven-development/SKILL.md` and `executing-plans/SKILL.md`).
- Reading `.devtool/archive/events_*.jsonl` during `scan_repo` for historical `done` epics (explicitly prohibited by `TEET-AR-01`).
- Introducing external Python/Node dependencies (all changes use Python standard library and existing vanilla JS/HTML in `tasks_dashboard.html`).

## Shipped Announcement

The task dashboard now tracks live parallel quality checks across isolated worktrees with concurrent progress bars, discovers review reports written in any linked side worktree while opening the latest completed verdict round by default, automatically marks fully completed standalone implementation plans as done including legacy English-suffixed progress folders, anchors epic start times accurately at brainstorming specification inception without counting pre-inception handoff placeholders, and accepts the scheduled quality profile in the heartbeat duration estimator.

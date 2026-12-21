# Epic: Tasks Dashboard Parallel Telemetry, Side-Worktree Reviews, SDD Plans, and Timing

## Table of Contents

- [Meta Data](#meta-data)
- [Background and Goals](#background-and-goals)
- [Architecture](#architecture)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Impact Analysis and Blast Radius](#impact-analysis-and-blast-radius)
- [Shared Contract Impact](#shared-contract-impact)
- [Verification Environment](#verification-environment)
- [Least-Confident Decisions](#least-confident-decisions)
- [Rollout Strategy](#rollout-strategy)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `tasks_dashboard_parallel_telemetry_and_timing`
- **Status**: Packaged (2026-12-21)
- **PIC**: lixitet
- **Change kind**: feature
- **Design model**: gemini-4-neon-medium
- **Platform**: Python + Vanilla HTML/JS Dashboard (`ai-agent-tools`)
- **Depends on epic**: None
- **Source Spec**: [2026-12-21-tasks-dashboard-parallel-telemetry-and-timing-design.md](2026-12-21-tasks-dashboard-parallel-telemetry-and-timing-design.md)
- **Approved Visual Companions**: None

## Background and Goals

Batch 2C (`C-B3-13` + `#2454`) resolves six open observations across `quality_check`, `check-tasks`, and `scripts/estimate_heartbeat.py`:

1. **`#2339`**: Emit concurrent capability telemetry (`running_checks`, `total_checks`, `completed_checks`, `cached_checks`, `failed_checks`, `worktree`) from `_QualityRunCoordinator` in `verify_polyglot_registry.py` into mirrored `quality_active.json`, and render live parallel progress bars in `tasks_dashboard.html`.
2. **`#2265`**: Discover `principal_review.md` and `review_results.md` across all linked git worktrees holding the epic directory in `tasks_server.py` and `check_tasks.py`, and default `parse_review_results` to the latest round with a completed verdict.
3. **`#2059`**: Classify 100%-complete standalone SDD plans (or all-checked `- [x]` plans with no active worktree) as `done` in `check_tasks.py`, routing their tasks to `completed_tasks`, plus 1–2 line completion reminders in `subagent-driven-development/SKILL.md` and `executing-plans/SKILL.md`.
4. **`#2063`**: Probe both `.superpowers/sdd/<plan_stem>/progress.md` and `.superpowers/sdd/<plan_stem>.en/progress.md` for legacy `.en.md` standalone plans in `check_tasks.py`.
5. **`#2340`**: Anchor epic `started_at` at Stage 1 brainstorming spec inception, exclude `Stage 0` handoff placeholders, add process-memoized per-file `git log --follow --diff-filter=A --format=%aI` fallback for relocated specs without reading `.devtool/archive/events_*.jsonl` on `done` epics (`TEET-AR-01`), fix `!== undefined` to `!= null` in `resolveEpicTimingMeta`, and add a 1-line Stage 1 inception stamp in `dev-brainstorming/SKILL.md`.
6. **`#2454`**: Accept `--quality-profile scheduled` (`245s` baseline matching `release`) in `scripts/estimate_heartbeat.py` and update `--profile` help text in `verify_polyglot_registry.py`.

### Non-Goals

- Modifying sibling-owned files (`scripts/agy_dispatch.py`, `scripts/dev_config.py`, `scripts/resume_context.py`, `scripts/full_auto_mode.py`, `skills/dev-implementation/resources/scripts/*`, `integrate_branch.py`, `_provider_manifest_common.py`, `.vscode/settings.json`, `quota_dashboard.html`, or `skills/finishing-a-development-branch/SKILL.md`).
- Reading `.devtool/archive/events_*.jsonl` on historical `done` epics during `scan_repo` (`TEET-AR-01`).

## Architecture

```mermaid
flowchart TD
    VPR["verify_polyglot_registry.py (_QualityRunCoordinator)"] -->|"flock mirrored state"| QA["quality_active.json (primary + worktree)"]
    QA --> CT["check_tasks.py (_read_quality_state)"]
    WT["All Linked Git Worktrees"] --> CT
    WT --> TS["tasks_server.py (_build_epic_review_roots + parse_review_results)"]
    SDD["Standalone Plans + .superpowers/sdd/<stem>[.en]/progress.md"] --> CT
    SPEC["Stage 1 Specs + git log --diff-filter=A + Stage 1+ Events"] --> CT
    CT -->|"RepoMetadata JSON"| UI["tasks_dashboard.html"]
    TS -->|"/api/review + /api/epic/history"| UI
    EH["scripts/estimate_heartbeat.py (--quality-profile scheduled)"] -->|"JSON cadence"| QC["quality_check Pre-Flight"]
```

```mermaid
sequenceDiagram
    participant W as Parallel Provider Threads
    participant C as _QualityRunCoordinator
    participant F as Primary + Worktree quality_active.json
    participant D as tasks_dashboard.html
    W->>C: start_step(provider, capability)
    C->>C: lock + record started_at + snapshot running_checks
    C->>F: flock read-modify-write (monotonic generation)
    W->>C: complete_step(provider, capability, status, cached)
    C->>C: lock + increment completed/cached/failed + remove from running_checks
    C->>F: flock read-modify-write + mirror
    D->>F: poll via tasks_server.py
    D->>D: render concurrent running_checks and completed/total bar
```

## Feature Maintenance Map

| Capability | Canonical Entry Point | Supporting Tests |
|---|---|---|
| Parallel quality telemetry (`#2339`) | `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`_estimate_ttl_sec` `L185-L195`, `_QualityRunCoordinator` `L510-L850`, `L2848`) | `tests/test_tdpt_parallel_quality_and_estimator_integration.py` |
| `scheduled` estimator profile (`#2454`) | `scripts/estimate_heartbeat.py` (`PROFILE_BASELINES`, `build_parser`, `L23-L29`, `L409-L410`) | `tests/test_tdpt_parallel_quality_and_estimator_integration.py` |
| Side-worktree reviews & default verdicted round (`#2265`) | `skills/check-tasks/resources/scripts/tasks_server.py` (`_build_epic_review_roots`, `parse_review_results`, `L726-L830`, `L1212-L1375`) and `check_tasks.py` (`L3438-L3444`, `L4045-L4085`) | `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py`, `tests/test_cehm_history_aggregator.py` |
| Standalone SDD completion & `.en` lookup (`#2059`, `#2063`) | `skills/check-tasks/resources/scripts/check_tasks.py` (`_parse_sdd_progress`, `_discover_standalone_plans`, `harvest_epics_overview`, `extract_task_progress`, `L1681-L2400`) | `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py` |
| Stage 1 inception timing (`#2340`) | `skills/check-tasks/resources/scripts/check_tasks.py` (`harvest_epics_overview`, `_collect_epic_timing_file_candidates`, `compute_epic_timing`, `L1937-L2200`, `L4970-L5155`) | `tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py` |
| Dashboard parallel banner, timing fallback & review viewer | `skills/check-tasks/resources/dashboard/tasks_dashboard.html` (`renderLiveTelemetryBanner` `L4682-L4735`, `resolveEpicTimingMeta` `L5434-L5450`, review tabs `L8055-L8080`) | `tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py` |

## Impact Analysis and Blast Radius

- **Upstream Git Conflict Status**: Clean against `main` (`7ee84150`).
- **Downstream Callers**:
  - `tests/test_rsdh_heartbeat_quality.py`, `tests/test_hwt_wait_telemetry.py`, `tests/test_gfhs_semaphore_and_estimator.py`, `tests/test_gfhs_fast_path_and_runner.py`
  - `tests/test_check_tasks_server.py`, `tests/test_cehm_history_aggregator.py` (pinned assertion at `L412` updated for `#2265`), `tests/test_cehm_dashboard_modal_ui.py`, `tests/test_cqra_review_action_e2e.py`
  - `tests/test_check_tasks_standalone_plans.py`, `tests/test_check_tasks_harvester.py`, `tests/test_phase2b_cli_and_stage4.py`
  - `tests/test_teet_harvester_timing.py` (`TEET-AR-01` preserved), `tests/test_teet_dashboard_timing_ui.py`, `tests/test_rsdh_tasks_dashboard_ui.py`
- **Load-Bearing Path**: `scripts/verify.sh` (Section `"59"` added in Task 05; Task 05 carries `review_tier: "full"` per `.agents/config/charter.json`).

## Shared Contract Impact

None — self-contained feature (`shared-contracts/` does not exist in `ai-agent-tools`).

## Verification Environment

- **Data isolation**: All unit and integration tests create isolated `tmp_path` git repositories, temporary `.devtool/` directories, and ephemeral local HTTP ports (`port=0`). No test mutates the live repository's `.devtool/state/`, `.devtool/GATE_LEDGER.md`, or user `$HOME` profile stores.
- **Forbidden live stores**: Live repo `.devtool/state/quality_active.json`, `.devtool/PROJECT_LEDGER.md`, and `$HOME/.d3nexus/`. When snapshotting `.devtool/state/` in tests, exclude transient ambient telemetry files (`quality_active.json`, `*.lock`, `*.tmp`, `.tmp-*`).
- **Browser E2E (`Needs: CHROME_BIN`)**: Headless Google Chrome CDP (`/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`, matching `tests/test_rsdh_tasks_dashboard_ui.py`) verifies `tasks_dashboard.html` with zero console errors and `getComputedStyle` / `getBoundingClientRect` assertions.
Integration test roots: tests/
Protected paths: .agents/quality/**, .devtool/epic/tasks_dashboard_parallel_telemetry_and_timing/bdd_scenarios.md
Integration results: pytest -q --tb=short tests/test_tdpt_parallel_quality_and_estimator_integration.py tests/test_tdpt_review_worktree_and_sdd_plans_integration.py tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py --junitxml=build/test-results/tdpt_integration.xml -> build/test-results/tdpt_integration.xml
Integration results (live, needs: CHROME_BIN): pytest -q --tb=short tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py::test_tdpt_hp_06_headless_chrome_cdp_parallel_banner_and_timing --junitxml=build/test-results/task_05_cdp.xml -> build/test-results/task_05_cdp.xml

## Least-Confident Decisions

### LCD-1: Parallel capability snapshot ordering and cache accounting inside `_QualityRunCoordinator`

- **Assumption**: Stamping each `_QualityRunCoordinator` snapshot with a monotonic `snapshot_seq` under `self._lock` and ignoring incoming entries with `incoming.snapshot_seq <= existing.snapshot_seq` inside `_mutate` prevents out-of-order writes across parallel `ThreadPoolExecutor` threads from regressing `completed_checks` or resurrecting finished capabilities into `running_checks`.
- **If wrong**: `running_checks` could leak stale running entries or `completed_checks` could move backwards under thread contention, surfacing first in `tests/test_tdpt_parallel_quality_and_estimator_integration.py` and `tests/test_rsdh_heartbeat_quality.py`.
- **Tasks**: `task_01_parallel_quality_telemetry_and_scheduled_estimator.md`

### LCD-2: Side-worktree review file precedence and cache invalidation across linked worktrees

- **Assumption**: Restricting extra review roots to worktrees matching `_worktree_matches_slug` or holding untracked/modified review files against `HEAD`, ranking candidate review files by content first (highest verdicted round, then highest available round, `mtime` tie-break), and watching all candidate paths plus `<git-common-dir>/worktrees` and `.worktrees/` in `_REVIEW_PARSE_CACHE` prevents freshly checked-out stale copies from shadowing active reviews and guarantees immediate cache invalidation.
- **If wrong**: Stale tracked copies in unrelated worktrees could shadow newer rounds or cross-worktree writes could hide behind stale cache entries, surfacing first in `tests/test_tdpt_review_worktree_and_sdd_plans_integration.py` and `tests/test_cehm_history_aggregator.py`.
- **Tasks**: `task_02_side_worktree_review_discovery_and_verdict_round.md`

### LCD-3: Process-cached `git log --follow --diff-filter=A --format=%aI` inception lookup and Headless Chrome CDP UI rendering

- **Assumption**: Memoizing per-file `git log --follow --diff-filter=A --format=%aI` lookups in a process-level cache keyed by `(repo, rel_path, blob_sha)` (skipping when an earlier Gate Ledger timestamp already exists) survives Stage 4 rebases with near-zero repeat poll latency while preserving `TEET-AR-01`, and `tasks_dashboard.html` renders concurrent progress bars and `null` timing fallbacks cleanly in Headless Chrome CDP.
- **If wrong**: Rebased `done` epics could lose original inception dates, repeat dashboard polls could stall on subprocess overhead, or DOM layout/console errors could appear in `tasks_dashboard.html`, surfacing first in `tests/test_tdpt_stage1_timing_and_dashboard_ui_integration.py` and `tests/test_teet_harvester_timing.py`.
- **Tasks**: `task_04_stage1_epic_timing_anchoring.md`, `task_05_dashboard_ui_cdp_and_verify_section59.md`

## Rollout Strategy

1. Land Tasks 01 and 02 in parallel (Wave 1) on the epic worktree with zero file overlap.
2. Land Task 03 (Wave 2) and Task 04 (Wave 3) sequentially on `check_tasks.py` to avoid merge conflicts.
3. Land Task 05 (Wave 4) for `tasks_dashboard.html`, Headless Chrome CDP E2E, and `scripts/verify.sh` Section `"59"` registration.
4. Run Pre-Review Gate (`--profile pr`), Cross-Model Review, and full Gate 4 (`--profile epic`) before Stage 4 integration onto `main`.

## Kanban Tasks Breakdown

- **Wave 1 (Parallel)**:
  - [Task 01](task_01_parallel_quality_telemetry_and_scheduled_estimator.md) — Parallel `_QualityRunCoordinator` telemetry (`#2339` backend) and `estimate_heartbeat.py` `scheduled` profile (`#2454`)
  - [Task 02](task_02_side_worktree_review_discovery_and_verdict_round.md) — Linked side-worktree review discovery and default latest verdicted round (`#2265`)
- **Wave 2**:
  - [Task 03](task_03_sdd_standalone_plan_completion_and_en_lookup.md) — 100%-complete standalone SDD plan `done` classification (`#2059`) and legacy `.en` progress directory lookup (`#2063`)
- **Wave 3**:
  - [Task 04](task_04_stage1_epic_timing_anchoring.md) — Stage 1 epic start-time anchoring, `Stage 0` exclusion, and bounded `git log --diff-filter=A` fallback (`#2340` backend)
- **Wave 4**:
  - [Task 05](task_05_dashboard_ui_cdp_and_verify_section59.md) — `tasks_dashboard.html` parallel quality progress UI, `!= null` timing fallback, Headless Chrome CDP E2E, and `scripts/verify.sh` Section `"59"`

## Spec Errata

- **[SE-01] Wave Serialization for Shared `check_tasks.py`**: Stage 1 spec listed Tasks 03 and 04 in parallel Wave 2; because both tasks modify `skills/check-tasks/resources/scripts/check_tasks.py`, Stage 2 serialized them into Wave 2 (Task 03), Wave 3 (Task 04), and Wave 4 (Task 05) to guarantee zero 2-slot merge conflicts.
- **[SE-02] Per-File `git log --follow --format=%aI` and Process-Level Memoization**: Stage 1 spec (`Architecture §4`) described a batched `git log --follow --format=%cI` over multiple paths. Because Git rejects `--follow` with more than one pathspec and Stage 4 rebases overwrite committer date `%cI`, Task 04 invokes per-file `git log --follow --diff-filter=A --format=%aI`, skips the lookup when an earlier Gate Ledger timestamp already exists, and memoizes results in a process-level cache keyed by `(repo, rel_path, blob_sha)`.
- **[SE-03] Side-Worktree Review Root Selection and Content-First Ranking**: Replaces Stage 1 spec (`Architecture §2`, L88–L90, all linked worktrees ranked by newest `mtime`). Because `.devtool/epic/` is tracked on `main`, extra roots are restricted to worktrees matching `_worktree_matches_slug` or holding untracked/modified review files against `HEAD`, and candidates are ranked by content first `(max_verdicted_round, max_available_round, mtime)`.
- **[SE-04] Spec-Only Epic Status Rule**: Replaces Stage 1 spec (`Architecture §4`, L127, spec-only epics always `in_progress`). Spec-only entries are marked `in_progress` only when a Stage 1+ event, heartbeat, or `.devtool/state/<slug>.md` exists; orphan historical specs are marked `unstarted`.
- **[SE-05] Monotonic `snapshot_seq` Ordering and Full Linked-Worktree Cache Watch Set**: Replaces Stage 1 spec (`Concurrency and Worst-Case Bounds`, L144–L146). `_QualityRunCoordinator` guards against out-of-order thread writes using a per-coordinator `snapshot_seq`, and `_REVIEW_PARSE_CACHE` `watch_sigs` stats `.devtool/epic/<variant>/` and review files across every linked worktree from `scan_worktrees` (stat-only, zero git calls) plus `<git-common-dir>/worktrees` and `.worktrees/`.

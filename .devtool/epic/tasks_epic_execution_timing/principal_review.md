# Principal Review: tasks_epic_execution_timing

## Round 1

- **Date**: 2026-12-03T23:08:33Z
- **SHA**: 53bb7fb7eee9febe36741ecc98566ffca23bc85f
- **Base**: main
- **CLI**: agy
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/tasks_epic_execution_timing_principal_round1_53bb7fb.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | tasks_epic_execution_timing.md + 2026-12-04-tasks-epic-execution-timing-design.md + bdd_scenarios.md + task_01_harvester_epic_execution_timing.md:Module Contracts/Impact Analysis/Payload Attachment/TEET-HP-01,EC-01,EC-02,AR-01,FR-01/Decisions Already Made/DoD | `analyze_repo` does not exist (zero grep hits); the harvester entry point is `scan_repo` (check_tasks.py:5531), which wraps `_scan_repo_impl` (L5537-L5887). Task_01 tells the implementer to add `analyze_repo(..., now_utc=None)`, and the "symbol does not match the repository" Stop-and-Report rule will fire. Proposed: replace every `analyze_repo` with `scan_repo`/`_scan_repo_impl`, and say that `now_utc: datetime \| None = None` is added as a keyword-only parameter on `scan_repo` and passed through `_scan_scope` to `_scan_repo_impl` (backward compatible for tasks_server.py:3371 and check_tasks.py:6528/6534). | fixed in 1d247789 |
| 2 | Important | task_01_harvester_epic_execution_timing.md:Verification V4 | `ruff check skills/web-quality-check tests … check_tasks.py` already exits 1 before any change (343 errors under the listed targets, 326 of them in `tests/`, plus 25 in check_tasks.py). Most of those files are outside Allowed files, so this GREEN gate can't pass and Stop-and-Report is guaranteed. Proposed: limit V4 `ruff check` to `tests/test_teet_harvester_timing.py` plus a check that fails only on lint introduced in changed hunks of check_tasks.py (or pin the ruff version/rule set the kit's provider passes with), and record the existing lint debt as out of scope. | fixed in 1d247789 |
| 3 | Important | task_02_dashboard_pic_timing_and_live_ticker.md:Verification V4 | same problem: `ruff check skills/web-quality-check tests …` exits 1 before any change because of 326+ existing errors in files outside Allowed files. Proposed: limit V4 `ruff check` to `tests/test_teet_dashboard_timing_ui.py` (or the pinned ruff version/rule set), and record the existing lint debt as out of scope. | fixed in 1d247789 |
| 4 | Important | task_03_e2e_timing_acceptance_and_verify_registry.md:Verification V4 | same problem: the `tests` lint target exits 1 before any change. Proposed: limit V4 `ruff check` to the three `tests/test_teet_*.py` files (or the pinned ruff version/rule set). | fixed in 1d247789 |
| 5 | Important | task_03_e2e_timing_acceptance_and_verify_registry.md:Decisions Already Made (TEET-ST-03) + bdd_scenarios.md:TEET-ST-03 | task_02 makes `fetchTasks()` call `updateLiveEpicDurations()` with the real `Date.now()` after `renderRepoDetailView` (tasks_dashboard.html:8215). Task_03's order — call `updateLiveEpicDurations(Date.now()+120000)`, then trigger `fetchTasks()`, then expect "+2m" — overwrites the advanced text, so the test fails for a reason other than its Expect. Proposed: specify `await fetchTasks()` first and then `updateLiveEpicDurations(Date.now()+120000)`, or stub page `Date.now` via CDP (`Runtime.evaluate` override) so the ticker and the poll both see the advanced clock. | fixed in 1d247789 |
| 6 | Minor | task_01_harvester_epic_execution_timing.md:Decisions Already Made + tasks_epic_execution_timing.md:Module Contracts | `_parse_strict_tz_datetime(ev["ts"])` on `_merge_epic_heartbeats` step_events can't reject naive values, because `_normalize_step_event` (check_tasks.py:4406) already turned them into `…Z` UTC (probe: `"2026-12-03 05:00:00"` → `"2026-12-03T05:00:00Z"`). Events with no `message` are also dropped. Proposed: state that step_event `ts` arrives already normalized (naive treated as UTC) and limit the strict-tz guarantee to raw ledger, heartbeat `updated_at` and execution-state fields; require the TEET-HP-01 stream fixture to include a `message`. | fixed in 1d247789 |
| 7 | Minor | tasks_epic_execution_timing.md + 2026-12-04-tasks-epic-execution-timing-design.md + task_01_harvester_epic_execution_timing.md:started_at sources | heartbeat snapshots have no `started_at` field (live heartbeat keys: generation, updated_at, events…; `started_at` exists only on quality runs at _state_envelope.py:1262). Proposed: drop `heartbeat.started_at` and keep `step_events[].ts` plus heartbeat `updated_at` as candidates. | fixed in 1d247789 |
| 8 | Minor | tasks_epic_execution_timing.md:Module Contracts/Impact Analysis + task_01_harvester_epic_execution_timing.md:Decisions Already Made | the `RepoMetadata` anchor `L375-L389` is off; the class is at check_tasks.py:L357-L390. Proposed: update the anchor to `L357-L390`. | fixed in 1d247789 |
| 9 | Minor | task_01_harvester_epic_execution_timing.md:Decisions Already Made | the text is unclear in places: the undefined token `_ TIMING_NOW_OVERRIDE`, a "let's standardize…" aside, `_collect_epic_doc_creation_timestamps()` (Impact) vs `_file_creation_utc()` (Decisions), and a `plan_path` parameter missing from the HLD signature. Proposed: remove `_ TIMING_NOW_OVERRIDE`, state only `.astimezone(timezone.utc).replace(microsecond=0).isoformat()`, use one helper name, and add `plan_path: str \| None = None` to the HLD `compute_epic_timing` signature. | fixed in 1d247789 |
| 10 | Minor | 2026-12-04-tasks-epic-execution-timing-design.md:Frontend Optimistic State Transitions/Completed/Testing Plan/Scope | the spec names `submitEpicExecutionState` (the real function is `updateEpicExecutionState`, tasks_dashboard.html:5191), says done epics fall back to stream/heartbeat timestamps (which conflicts with the HLD's no-stream done path), and puts tests in existing files instead of `tests/test_teet_*.py`. Proposed: list these as spec errata in the HLD `## Spec Errata`. | fixed in 1d247789 |
| 11 | Minor | tasks_epic_execution_timing.md:Verification Environment | it claims a "deterministic Node VM fallback" when Chrome is missing, but the reused `_resolve_chrome_binary` calls `pytest.fail` (tests/test_rsdh_tasks_dashboard_ui.py:58-62). Proposed: state that Chrome is required (CHROME_BIN or macOS Chrome) and drop the fallback claim. | fixed in 1d247789 |
| 12 | Minor | bdd_scenarios.md:TEET-ST-01 | Gate 5 alone doesn't make an epic's status `done`; that comes from HLD status, PROJECT_LEDGER or archive (`get_completed_epic_slugs`, check_tasks.py:709). Proposed: add to the Given/When that the fixture marks the HLD status Done (or adds a PROJECT_LEDGER entry) together with the Gate 5 record. | fixed in 1d247789 |
| 13 | Minor | bdd_scenarios.md:TEET-HP-03 + task_03_e2e_timing_acceptance_and_verify_registry.md:Decisions Already Made | it doesn't say where `stage1_epic` timing appears (`epics_summary.epics` vs `active_epic_timing`) when `handoff_epic` is the active epic. Proposed: say that `stage1_epic` has a Gate-1-only `.devtool/epic/stage1_epic/` directory (so it shows up in `epics_summary.epics`), or make it the active epic and check `active_epic_timing`. | fixed in 1d247789 |
| 14 | Minor | task_02_dashboard_pic_timing_and_live_ticker.md:Decisions Already Made | `_run_node_script` (tests/test_rsdh_tasks_dashboard_ui.py:65) has no `env` parameter, so "pass TZ in the subprocess environment" can't be done by reusing it. Proposed: tell the implementer to set `process.env.TZ = 'Asia/Ho_Chi_Minh'` at the top of the Node script, or use a local runner that takes `env`. | fixed in 1d247789 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-03T23:19:03Z
- **SHA**: 775dd4cfaa5b24168dc5df42e4d7464c3f6771b9
- **Base**: main
- **CLI**: agy
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Kind**: principal
- **Scope**: delta from round 1 (53bb7fb)
- **Raw log**: `build/reviews/tasks_epic_execution_timing_principal_round2_775dd4c.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | task_01_harvester_epic_execution_timing.md:Decisions Already Made | the cited anchor `tasks_server.py (L3371)` is the `scan_repo(resolved_repo)` call, not the `dataclasses.asdict()` serialization, which is at L581. Proposed: cite `tasks_server.py` `L581` (asdict) and `L3371` (scan_repo call) | fixed in d58732e5 |
| 2 | Minor | task_01_harvester_epic_execution_timing.md:Decisions Already Made | `.config/ruff/ruff.toml` does not exist in the repo; the lint rules come from the host's user-level ruff config. Proposed: say "the host ruff configuration" instead of a repo-relative path | fixed in d58732e5 |
| 3 | Minor | task_01_harvester_epic_execution_timing.md:Decisions Already Made | the new test file must pass `ruff check` with no ignores, but the active config enables UP017 and I001, so the BDD literal `tzinfo=timezone.utc` would fail if copied as written (probe: UP017 "Use datetime.UTC alias"). Proposed: tell the implementer to use `datetime.UTC` and sorted imports in `tests/test_teet_harvester_timing.py` | fixed in d58732e5 |

Raw output:

```text
Verdict: PASS
```

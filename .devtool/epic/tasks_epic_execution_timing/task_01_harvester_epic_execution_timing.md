---
id: "task_01_harvester_epic_execution_timing"
status: "done"
priority: "high"
assignee: null
epic: "tasks_epic_execution_timing"
dueDate: null
created: "2026-12-04T05:56:00+07:00"
modified: "2026-12-03T23:33:12Z"
completedAt: "2026-12-03T23:33:12Z"
labels: ["dashboard", "telemetry", "harvester"]
order: "a01"
---

# Task 01: Implement Full-Lifecycle Epic Execution Timing Harvester in check_tasks.py

Epic: [tasks_epic_execution_timing](tasks_epic_execution_timing.md)

## Requirement Analysis

Extend `skills/check-tasks/resources/scripts/check_tasks.py` to compute deterministic, timezone-aware UTC `started_at`, `ended_at`, and `duration_seconds` fields for epics in `epics_summary.epics` and `RepoMetadata.active_epic_timing`, selecting the earliest verified full-lifecycle timestamp (JSONL stream events, heartbeats, Gate 1+ ledger entries, or Spec/Epic file creation timestamps) while excluding naive local `activity_*.log` entries, clamping negative clock skew to `0`, and skipping `.jsonl` stream reads for historical `done` epics.

## Files

Allowed files:
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `tests/test_teet_harvester_timing.py` (new)

Read-only context:
- `.devtool/epic/tasks_epic_execution_timing/tasks_epic_execution_timing.md`
- `.devtool/epic/tasks_epic_execution_timing/bdd_scenarios.md`
- `tests/test_check_tasks_harvester.py`
- `tests/test_check_tasks_standalone_plans.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check` (Python 3 stdlib only, full `mypy` and `ruff` compliance).
- Requiring an explicit timezone offset (`Z` or `±HH:MM`) via `_parse_strict_tz_datetime()` guarantees naive local timestamps in `activity_*.log` cannot shift `started_at` or `ended_at` by the host UTC offset.
- Skipping `_merge_epic_heartbeats` when `status == "done"` keeps 5-second `/api/tasks` polling O(1) with respect to archived `.jsonl` streams while preserving exact timing for all Section II (`Doing`, `Pending`, `Cancelled`, Stage 1) epics.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/check-tasks/resources/scripts/check_tasks.py` (`L165-L175`, `L357-L390`, `L1769-L2020`, `L4312-L4346`, `L4474-L4595`, `L5531-L5888`): add `active_epic_timing: dict[str, Any] | None = None` to `RepoMetadata`, add `_parse_strict_tz_datetime()`, `_file_creation_utc()`, and `compute_epic_timing()`, add keyword-only `*, now_utc: datetime | None = None` to `scan_repo()` and `_scan_repo_impl()`, attach `started_at`, `ended_at`, and `duration_seconds` to each epic in `epics_summary.epics` and to `active_epic_timing` in `_scan_repo_impl()`, and format `check_tasks.py` with `ruff format`.
  - `tests/test_teet_harvester_timing.py` (new): unit and subcutaneous repository tests covering `TEET-HP-01`, `TEET-EC-01`, `TEET-EC-02`, `TEET-ST-01`, `TEET-AR-01`, and `TEET-FR-01`.
- **Downstream Callers**: `tests/test_check_tasks_harvester.py`, `tests/test_check_tasks_standalone_plans.py`, `tests/test_ltsp_harvester_pipeline.py`, `tests/test_check_tasks_kanban_and_telemetry_fixes.py`.
- **Cross-Platform Bridges**: JSON payload consumed by `tasks_dashboard.html` via `GET /api/tasks`.
- **Target Coverage Threshold**: >= 90% across `compute_epic_timing` and helper functions, 100% on clock-skew clamping and naive-timestamp rejection paths.

### BDD SCENARIOS

Covers: TEET-HP-01, TEET-EC-01, TEET-EC-02, TEET-ST-01, TEET-AR-01, TEET-FR-01

```gherkin
Scenario: [TEET-HP-01] [Tier C - Integration] Harvester resolves earliest UTC lifecycle started_at and live doing duration across stream, Gate Ledger, and Spec files
Given a Git repository containing epic "alpha_epic" in status "in_progress" and execution_state "doing" with a Gate 1 ledger timestamp "2026-12-03T07:31:26+00:00", an earlier JSONL stream event with non-empty message and timestamp "2026-12-03T07:23:40Z", and a design spec file modified at "2026-12-03T08:00:00+00:00"
When check_tasks.scan_repo(repo_path, now_utc=datetime(2026, 12, 3, 9, 23, 40, tzinfo=timezone.utc)) harvests the repository
Then the matching entry in epics_summary.epics has started_at equal to "2026-12-03T07:23:40+00:00", ended_at equal to None, and duration_seconds equal to 7200
And repo_meta.active_epic_timing for active epic "alpha_epic" has started_at equal to "2026-12-03T07:23:40+00:00" and ended_at equal to None

Scenario: [TEET-EC-01] [Tier C - Integration] Harvester resolves active_epic_timing for a Stage 1 Gate-1-only epic before .devtool/epic/<slug> exists
Given a Git repository whose active_epic is "stage1_only_epic" recorded via Gate 1 in gate_ledger.jsonl at "2026-12-03T10:00:00+00:00" and pending_decision.json, with no ".devtool/epic/stage1_only_epic" directory on disk
When check_tasks.scan_repo(repo_path, now_utc=datetime(2026, 12, 3, 10, 45, 0, tzinfo=timezone.utc)) harvests the repository
Then repo_meta.active_epic equals "stage1_only_epic" and repo_meta.active_epic_timing equals {"started_at": "2026-12-03T10:00:00+00:00", "ended_at": None, "duration_seconds": 2700}

Scenario: [TEET-EC-02] [Tier C - Integration] Harvester clamps negative clock skew to 0 seconds when ended_at precedes started_at
Given a Git repository containing paused epic "skew_epic" with Gate 1 started_at "2026-12-03T12:00:00+00:00" and epic_execution_state.json state "pending" with updated_at "2026-12-03T11:55:00+00:00"
When check_tasks.scan_repo(repo_path) harvests the repository
Then the matching epic entry has started_at "2026-12-03T12:00:00+00:00", ended_at clamped to "2026-12-03T12:00:00+00:00", and duration_seconds equal to 0

Scenario: [TEET-ST-01] [Tier C - Integration] Pausing, cancelling, resuming, and completing an epic transition ended_at and duration_seconds deterministically
Given epic "lifecycle_epic" starting at "2026-12-03T08:00:00+00:00" in Doing state
When epic_execution_state transitions to "pending" at "2026-12-03T09:30:00+00:00", back to "doing" evaluated at "2026-12-03T10:00:00+00:00", and later reaches status "done" by setting HLD Status to "Done" and recording Gate 5 at "2026-12-03T11:15:00+00:00"
Then in "pending" ended_at equals "2026-12-03T09:30:00+00:00" and duration_seconds equals 5400, upon resume to "doing" ended_at equals None and duration_seconds equals 7200, and in "done" ended_at equals "2026-12-03T11:15:00+00:00" and duration_seconds equals 11700

Scenario: [TEET-AR-01] [Tier C - Integration] Harvester excludes naive local activity log timestamps and avoids reading archived JSONL streams for historical done epics
Given epic "tz_epic" with UTC Gate 1 timestamp "2026-12-03T07:30:00+00:00" and a naive local entry "[2026-12-03 05:00:00] local note" in ".devtool/logs/activity_tz_epic.log", alongside a completed epic "old_done_epic" in PROJECT_LEDGER.md with an archived ".devtool/archive/events_old_done_epic_20261101_1200.jsonl"
When check_tasks.scan_repo(repo_path) harvests the repository
Then "tz_epic" resolves started_at to "2026-12-03T07:30:00+00:00" (ignoring the naive activity log line) and harvesting "old_done_epic" completes without calling _read_stream_events on "events_old_done_epic_20261101_1200.jsonl"

Scenario: [TEET-FR-01] [Tier C - Integration] Harvester tolerates corrupt stream lines and malformed timestamps without raising exceptions
Given an epic whose events JSONL file contains truncated JSON lines and an invalid timestamp "not-a-timestamp" alongside a valid Spec file on disk
When check_tasks.scan_repo(repo_path) harvests the repository
Then scan_repo() completes without raising an exception and resolves started_at from the valid Spec file timestamp
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_teet_harvester_timing.py::test_teet_hp_01_harvester_resolves_earliest_utc_started_at_and_live_doing_duration` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_teet_harvester_timing.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_check_tasks_harvester.py tests/test_check_tasks_standalone_plans.py tests/test_ltsp_harvester_pipeline.py tests/test_check_tasks_kanban_and_telemetry_fixes.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check --ignore SIM102,RUF100,RUF015,EXE001,I001,F401,UP041,S112,BLE001,UP017,FURB188,PLW1510,RUF059,B005,ISC004,FLY002,RUF007 skills/check-tasks/resources/scripts/check_tasks.py tests/test_teet_harvester_timing.py && ruff check tests/test_teet_harvester_timing.py && ruff format --check skills/check-tasks/resources/scripts/check_tasks.py tests/test_teet_harvester_timing.py && mypy skills/check-tasks/resources/scripts/check_tasks.py tests/test_teet_harvester_timing.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_teet_harvester_timing.py --junitxml=build/test-results/teet_task_01.xml` | exit 0; results build/test-results/teet_task_01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/check-tasks/resources/scripts/check_tasks.py` `L357-L390`, `L1897-L1985`, `L4312-L4338`, `L4406`, `L4474-L4595`, `L5531-L5887`; `tasks_server.py` `L581`, `L3371`)**: `RepoMetadata` is serialized via `dataclasses.asdict()` in `tasks_server.py` (`L581`) after `scan_repo()` is called (`L3371`); `scan_repo(repo_path: Path)` (`check_tasks.py` `L5531`) wraps `_scan_repo_impl(repo_path: Path)` (`L5537-L5887`). `_parse_utc_datetime()` treats naive strings as UTC, whereas `_normalize_step_event()` (`L4406`) already normalizes `step_events[].ts` to `...Z` (dropping events with empty `message`), and live heartbeat snapshots contain `updated_at` and `events` (no `started_at` key). Pre-existing lint rules ignored in the host ruff configuration on legacy lines of `check_tasks.py` are out of scope and pinned explicitly via `--ignore` in `V4`, while `tests/test_teet_harvester_timing.py` passes default `ruff check` with zero ignores (use `datetime.UTC` instead of `timezone.utc` and keep imports sorted so `UP017` and `I001` pass cleanly).
- **New contract**:
  - `_parse_strict_tz_datetime(raw_ts: Any) -> datetime | None`: strips whitespace, converts trailing `"Z"` / `"z"` to `"+00:00"`, parses via `datetime.fromisoformat`, and returns `dt.astimezone(timezone.utc)` ONLY when `dt.tzinfo is not None`, else `None`. Applied to raw ledger `timestamp`, heartbeat `updated_at`, `execution_state_updated_at`, and `last_updated_iso` fields (`activity_*.log` is never read).
  - `_file_creation_utc(path: Path) -> datetime | None`: reads `st = path.stat()`; uses `min(birthtime, st.st_mtime)` when `getattr(st, "st_birthtime", 0.0) > 0` else `st.st_mtime`, returning `datetime.fromtimestamp(epoch, tz=timezone.utc)` so both real files and `os.utime`-seeded test fixtures honor the earliest file timestamp.
  - `compute_epic_timing(repo_path: Path, epic_slug: str, *, status: str, execution_state: str = "doing", execution_state_updated_at: str = "", last_updated_iso: str = "", plan_path: str | None = None, gate_entries: Sequence[Mapping[str, Any]] | None = None, now_utc: datetime | None = None) -> dict[str, Any]`:
    - Formats all returned ISO strings with `.astimezone(timezone.utc).replace(microsecond=0).isoformat()` (`"YYYY-MM-DDTHH:MM:SS+00:00"`).
    - Collects `start_candidates: list[datetime]`:
      - From `gate_entries` (resolved via `parse_gate_ledger_entries(repo_path, epic_slug)` if `None`): `_parse_strict_tz_datetime(g.get("timestamp"))` for `g` with `gate >= 1`.
      - When `status != "done"`: calls `_merge_epic_heartbeats(repo_path, epic_slug)` and collects `_parse_strict_tz_datetime(ev.get("ts"))` across `step_events` plus `_parse_strict_tz_datetime(hb.get("updated_at"))` (never reading `activity_*.log`; `TEET-HP-01` stream fixtures include a non-empty `"message"` field).
      - Across `.devtool/epic/<variant>/` files (in root + `_collect_matching_worktrees(repo_path, epic_slug)`), `Path(plan_path)` when present, and matching `docs/superpowers/specs/*<variant>*-design*.md` files: `_file_creation_utc(f)` for regular files.
    - If `start_candidates` is empty, returns `{"started_at": None, "ended_at": None, "duration_seconds": None}`.
    - `started_dt = min(start_candidates).astimezone(timezone.utc).replace(microsecond=0)`.
    - Reference clock `ref_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0)`. Add keyword-only `*, now_utc: datetime | None = None` to `scan_repo(repo_path: Path, *, now_utc: datetime | None = None) -> RepoMetadata` and forward `now_utc=now_utc` to `_scan_repo_impl` (100% backward compatible for `tasks_server.py` and CLI callers).
    - End resolution:
      - If `status == "done"`: pick latest valid `_parse_strict_tz_datetime` from Gate 5 entries in `gate_entries`, else latest gate entry, else `_parse_strict_tz_datetime(last_updated_iso)`, else `started_dt`.
      - Else if `execution_state in ("pending", "cancelled")` or `status in ("abandon", "abandoned", "discarded", "cancelled")`: pick `_parse_strict_tz_datetime(execution_state_updated_at)`, else latest stream `step_events[].ts` / heartbeat `updated_at` / gate entry / `_parse_strict_tz_datetime(last_updated_iso)`, else `started_dt`.
      - Else (`doing` and active): `ended_at = None`, `duration_seconds = max(0, int((ref_now - started_dt).total_seconds()))`.
      - When `ended_dt` is resolved (non-doing or done/abandoned): clamp `ended_dt = max(ended_dt.astimezone(timezone.utc).replace(microsecond=0), started_dt)` and set `duration_seconds = max(0, int((ended_dt - started_dt).total_seconds()))`.
  - In `_scan_repo_impl()`, attach `ep.update(compute_epic_timing(...))` for every `ep` in `epics_summary.epics` (including `done` and `abandoned` branches before `continue`, passing `plan_path=ep.get("plan_path")`), and set `active_epic_timing`: if `active_epic` matches an already-computed `ep` in `epics_summary.epics`, reuse `{k: ep[k] for k in ("started_at", "ended_at", "duration_seconds")}`; otherwise (e.g. Stage 1 Gate-1-only `active_epic` not in `epics_summary.epics`), compute `compute_epic_timing(repo_path, active_epic, status="in_progress", execution_state=..., execution_state_updated_at=..., now_utc=now_utc)`.
  - Run `ruff format skills/check-tasks/resources/scripts/check_tasks.py` so pre-existing line 168 formatting passes `ruff format --check`.

## Definition of Done

- [x] `check_tasks.py` implements `_parse_strict_tz_datetime`, `_file_creation_utc`, `compute_epic_timing`, `RepoMetadata.active_epic_timing`, and `scan_repo(..., *, now_utc=None)` wiring across all `epics_summary.epics` statuses and Stage 1 `active_epic` (V2, V5) — exit 0, 22 passed
- [x] All 6 assigned scenarios (`TEET-HP-01`, `TEET-EC-01`, `TEET-EC-02`, `TEET-ST-01`, `TEET-AR-01`, `TEET-FR-01`) pass in `tests/test_teet_harvester_timing.py` with JUnit XML written to `build/test-results/teet_task_01.xml` (V2, V5) — exit 0, 6/6 BDD scenarios covered, 22 passed
- [x] Downstream harvester, standalone plan, pipeline telemetry, and Kanban regression suites pass without regressions (V3) — exit 0, 31 passed, 15 subtests passed
- [x] `ruff check`, `ruff format --check`, `mypy`, and `scripts/verify.sh --static-only --quiet` pass with exit 0 (V4) — exit 0, all static checks clean

## Dependencies & Blockers

- None (Wave 1 root task, parallel with Task 02).

## References & Rollback

- Reference HLD: [tasks_epic_execution_timing.md](tasks_epic_execution_timing.md)
- Rollback: Revert changes to `skills/check-tasks/resources/scripts/check_tasks.py` and delete `tests/test_teet_harvester_timing.py`.

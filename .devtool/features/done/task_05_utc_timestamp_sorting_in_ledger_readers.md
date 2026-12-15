---
id: "task_05_utc_timestamp_sorting_in_ledger_readers"
status: "done"
priority: "high"
assignee: null
epic: "verification_and_ledger_hardening"
dueDate: null
created: "2026-12-16T03:30:00+07:00"
modified: "2026-12-15T21:20:23Z"
completedAt: "2026-12-15T21:20:23Z"
labels: ["back_pressure", "gate_ledger", "bug", "concurrency"]
order: "a05"
review_tier: "full"
---

# Task 05: Pure Read-Only Gate Ledger Scan and Unified UTC Timestamp Sorting

Epic: [verification_and_ledger_hardening](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)

## Requirement Analysis

Two defects currently affect gate-ledger readers: (1) `scripts/resume_context.py:scan_gate_ledger` calls `hydrate_gate_ledger_jsonl_if_needed` and `gate_ledger_lock` (`open("a+")` + `fcntl.LOCK_EX`), while `collect_harvest_data` (`:2663`) and `scan_project_ledger` (`:2380`) call `ensure_ledger(root)` unconditionally, raising `PermissionError` inside read-only `--sandbox` sessions or `0o555` directories; and (2) `scripts/back_pressure.py:224` and `skills/check-tasks/resources/scripts/check_tasks.py:3009` sort timestamps lexicographically (`'Z' > '.' > '+'`) while `resume_context.py` sorts parsed UTC datetimes, producing conflicting Gate 4 active/revoked verdicts across mixed ISO-8601 formats. This task makes `scan_gate_ledger` a pure read-only in-memory merge with shared advisory `fcntl.LOCK_SH` under `contextlib.suppress(OSError)` (`LCD-2`), guards `ensure_ledger(root)` and `migrate_legacy_storage` against `OSError` on read-only harvests (`[SE-04]`), exports `parse_gate_timestamp_utc` and `gate_entry_utc_sort_key` from `scripts/resume_context.py`, enforces fail-closed ISO-8601 timestamp validation and UTC sorting in `scripts/back_pressure.py`, and aligns `check_tasks.parse_gate_ledger_entries` to the same UTC chronological order.

## Files

Allowed files:
- `scripts/resume_context.py`
- `scripts/back_pressure.py`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `tests/test_vlh_gate_ledger_utc_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md`
- `.devtool/epic/verification_and_ledger_hardening/bdd_scenarios.md`
- `scripts/_state_envelope.py`
- `tests/test_gate_approval_ledger.py`
- `tests/test_pcb_back_pressure_integration.py`
- `tests/test_check_tasks_fsm.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `LCD-2` & `[SE-04]`: `scan_gate_ledger` and read-only harvest paths must never fail with `PermissionError` when `.devtool/` and `.devtool/state/` are read-only (`0o555` / `--sandbox`). Opening `gate_ledger.jsonl` with `"r"` and acquiring `fcntl.flock(fh.fileno(), fcntl.LOCK_SH)` inside `contextlib.suppress(OSError)` serializes cleanly against concurrent `LOCK_EX` writers on writable filesystems while suppressing `OSError` on read-only mounts, and wrapping `ensure_ledger(root)` in `collect_harvest_data` (`L2663`) and `scan_project_ledger` (`L2380`) in `try ... except OSError` (plus `contextlib.suppress(OSError)` on `migrate_legacy_storage` writes) keeps read-only harvests side-effect-free while all write/render paths continue calling `hydrate_gate_ledger_jsonl_if_needed` under `gate_ledger_lock`.
- `back_pressure.py` is a safety gate (`PCB-FR-04`), so unparsable timestamps in either `gate_ledger.jsonl` or `GATE_LEDGER.md` raise `_BackPressureError` (`status=stop`, exit `2`), whereas `resume_context.scan_gate_ledger` and `check_tasks.parse_gate_ledger_entries` sort malformed historical timestamps into a deterministic tail bucket without crashing status dashboards.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/resume_context.py` (4852 lines): `migrate_legacy_storage` (`L304-L323`), `_gate_entry_key` (`L532-L539`), `_gate_entry_sort_key` (`L541-L547`), `_dedup_and_sort_gate_entries` (`L564-L576`), `scan_gate_ledger` (`L1818-L1845`), `scan_project_ledger` (`L2378-L2382`), `collect_harvest_data` (`L2660-L2674`); new `parse_gate_timestamp_utc` and `gate_entry_utc_sort_key`.
  - `scripts/back_pressure.py` (441 lines): `_read_jsonl_ledger` (`L153-L183`), `_read_markdown_ledger` (`L185-L211`), `awaiting_epics` (`L213-L243`).
  - `skills/check-tasks/resources/scripts/check_tasks.py` (7142 lines): `_load_state_envelope` (`L47-L62`), `parse_gate_ledger_entries` (`L2958-L3019`); new `_gate_utc_sort_key`.
  - `tests/test_vlh_gate_ledger_utc_integration.py` (new): unit and integration tests for mixed-TZ UTC ordering, in-memory merge vs on-write hydration, `0o555`/`0o444` read-only CLI invocation, and fail-closed `back_pressure.py` errors.
- **Downstream Callers**: `resume_context.check_gate_approval`, `resume_context.collect_harvest_data`, `back_pressure.evaluate`, `check_tasks.py` dashboard/CLI state collector, `LifecycleRunner`.
- **Cross-Platform Bridges**: `.devtool/state/gate_ledger.jsonl` and `.devtool/GATE_LEDGER.md`.
- **Target Coverage Threshold**: 100% branch coverage on `parse_gate_timestamp_utc`, `gate_entry_utc_sort_key`, `scan_gate_ledger` (JSONL-only, Markdown-only, dual-file merge, `0o555`/`0o444` permissions), and `back_pressure` corrupt-timestamp handling.

### BDD SCENARIOS

Covers: VLH-HP-04, VLH-EC-03, VLH-ST-01, VLH-AR-03, VLH-FR-02

```gherkin
Scenario: [VLH-HP-04] [Tier C - Integration] All three gate ledger readers agree on UTC chronological ordering across Z, fractional +00:00, and +07:00 offsets
Given a git repository with an HLD ".devtool/epic/alpha/alpha.md" at Status "Packaged" (not landed) and an HLD ".devtool/epic/beta/beta.md" at Status "Packaged" (not landed)
And ".devtool/state/gate_ledger.jsonl" records Gate 4 approved for "alpha" at "2026-12-14T10:00:00Z" and Gate 4 REVOKED for "alpha" at "2026-12-14T10:00:00.500000+00:00"
And ".devtool/GATE_LEDGER.md" records Gate 4 REVOKED for "beta" at "2026-12-14T16:30:00+07:00" and Gate 4 approved for "beta" at "2026-12-14T10:00:00Z"
When "resume_context.check_gate_approval", "back_pressure.awaiting_epics", and "check_tasks.parse_gate_ledger_entries" evaluate the repository
Then "check_gate_approval(root, 'alpha', 4)" returns None and "check_gate_approval(root, 'beta', 4)" returns the entry at "2026-12-14T10:00:00Z"
And "back_pressure.awaiting_epics(root, exclude='demo')" returns ["beta"]
And the last Gate 4 entry for "alpha" in "check_tasks.parse_gate_ledger_entries(root)" has status "REVOKED" while the last Gate 4 entry for "beta" is the "2026-12-14T10:00:00Z" approval

Scenario: [VLH-EC-03] [Tier A - Unit] parse_gate_timestamp_utc and gate_entry_utc_sort_key normalize offsets and order malformed timestamps deterministically
Given four gate entries with timestamps "2026-12-14T17:00:01+07:00", "2026-12-14T10:00:00Z", "not-a-timestamp", and "2026-12-14T10:00:00.250000+00:00"
When the entries are sorted with "resume_context.gate_entry_utc_sort_key"
Then the sorted timestamps appear in the exact order ["2026-12-14T10:00:00Z", "2026-12-14T10:00:00.250000+00:00", "2026-12-14T17:00:01+07:00", "not-a-timestamp"]
And "resume_context.parse_gate_timestamp_utc(None)" and "resume_context.parse_gate_timestamp_utc('')" both return None

Scenario: [VLH-ST-01] [Tier C - Integration] scan_gate_ledger merges JSONL and Markdown in memory without creating disk state, while record_gate_approval hydrates on write
Given a git repository with ".devtool/GATE_LEDGER.md" containing Gate 1 for "demo" and an absent ".devtool/state" directory
When "resume_context.scan_gate_ledger(repo, 'demo')" runs
Then it returns 1 entry with gate equal to 1 and ".devtool/state" still does not exist on disk
When ".devtool/state/gate_ledger.jsonl" is created containing only Gate 2 for "demo" (without Gate 1) and "resume_context.scan_gate_ledger(repo, 'demo')" runs again
Then it returns 2 entries with gates [1, 2] in chronological order without modifying ".devtool/state/gate_ledger.jsonl"
When "resume_context.record_gate_approval" records Gate 3 for "demo"
Then ".devtool/state/gate_ledger.jsonl" on disk is hydrated and holds all 3 entries for gates 1, 2, and 3

Scenario: [VLH-AR-03] [Tier C - Integration] resume_context.py read-only modes succeed on a 0o555 and 0o444 read-only .devtool tree without PermissionError
Given a git repository with ".devtool/GATE_LEDGER.md" and ".devtool/state/gate_ledger.jsonl" holding Gate 1 and Gate 2 approvals for "demo"
And ".devtool/GATE_LEDGER.md" and ".devtool/state/gate_ledger.jsonl" have mode 0o444 while ".devtool/state" and ".devtool" have mode 0o555
When "resume_context.py --check-gate 2 --epic demo" and "resume_context.py --json --epic demo" run as subprocesses
Then both commands exit with code 0 and empty stderr
And "--check-gate 2" prints JSON with "gate" equal to 2 and "--json" prints JSON whose "gate_approvals" list has length 2

Scenario: [VLH-FR-02] [Tier C - Integration] back_pressure.py fails closed with exit code 2 and status=stop on unparsable timestamps in JSONL or GATE_LEDGER.md
Given a git repository with the oss charter and an HLD ".devtool/epic/alpha/alpha.md" at Status "Packaged" (not landed)
When ".devtool/state/gate_ledger.jsonl" holds a Gate 4 entry for "alpha" whose "timestamp" is "not-an-iso-date" and "scripts/back_pressure.py --epic demo" runs
Then it exits with code 2, stdout starts with "BACK_PRESSURE: status=stop", and stderr contains "timestamp"
When ".devtool/state/gate_ledger.jsonl" is removed and ".devtool/GATE_LEDGER.md" holds a Gate 4 row for "alpha" whose Timestamp cell is "2026-99-99" and "scripts/back_pressure.py --epic demo" runs
Then it exits with code 2, stdout starts with "BACK_PRESSURE: status=stop", and stderr contains "timestamp"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_gate_ledger_utc_integration.py::test_vlh_hp_04_all_three_gate_ledger_readers_agree_on_utc_ordering` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_gate_ledger_utc_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_resume_context.py tests/test_gate_approval_ledger.py tests/test_pcb_back_pressure_integration.py tests/test_pcb_runner_integration.py tests/test_check_tasks_fsm.py tests/test_rsdh_harvester_and_pic.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/resume_context.py scripts/back_pressure.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_vlh_gate_ledger_utc_integration.py && ruff format --check tests/test_vlh_gate_ledger_utc_integration.py && mypy scripts/resume_context.py scripts/back_pressure.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_vlh_gate_ledger_utc_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vlh-task-05.xml tests/test_vlh_gate_ledger_utc_integration.py` | exit 0; results build/test-results/vlh-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/resume_context.py`, L304-L323, L541-L547, L1818-L1845, L2378-L2382 & L2660-L2674)**:
  - Add `parse_gate_timestamp_utc(raw: object) -> datetime | None`: returns `_state_envelope._parse_iso_datetime(raw)` when `isinstance(raw, str)` and non-empty, else `None`.
  - Add `gate_entry_utc_sort_key(entry: Mapping[str, object]) -> tuple[int, datetime, str]`: parses `entry.get("timestamp")` via `parse_gate_timestamp_utc`; returns `(0, parsed, "")` when not `None`, else `(1, datetime.min.replace(tzinfo=timezone.utc), str(entry.get("timestamp", "")))`. Keep `_gate_entry_sort_key = gate_entry_utc_sort_key`.
  - In `scan_gate_ledger(root: Path, epic_slug: str | None = None)`: remove `hydrate_gate_ledger_jsonl_if_needed(devtool_dir)` and `gate_ledger_lock(devtool_dir)`. Read `jsonl_entries: list[dict[str, object]] = []` when `jsonl_path.is_file()` using `with jsonl_path.open("r", encoding="utf-8") as fh:`, acquiring shared advisory `fcntl.flock(fh.fileno(), fcntl.LOCK_SH)` inside `contextlib.suppress(OSError)` (and `LOCK_UN` in `finally` under `contextlib.suppress(OSError)`) so read-only filesystems and `--sandbox` sessions never raise `PermissionError`. Read `md_entries = parse_gate_ledger_markdown(md_path) if md_path.is_file() else []`, and merge `entries = _dedup_and_sort_gate_entries([*jsonl_entries, *md_entries])` (JSONL first, preserving structured fields). Leave `hydrate_gate_ledger_jsonl_if_needed` untouched on all write/render functions.
  - In `collect_harvest_data` (`L2663`, and `scan_project_ledger` at `L2380`), wrap `ensure_ledger(root)` as `try: ledger_path = ensure_ledger(root) except OSError: ledger_path = root / ".devtool" / "PROJECT_LEDGER.md"` (falling back to `DEFAULT_LEDGER_TEMPLATE.strip()` in `scan_project_ledger` when `not ledger_path.exists()`), and wrap directory/file creation in `migrate_legacy_storage` (`L310-L323`) inside `contextlib.suppress(OSError)` so read-only harvests (`--json`, `--full`, default compact) never write or fail on `0o555`/`0o444` `.devtool` trees (`[SE-04]`).
- **Source (`scripts/back_pressure.py`, L171-L226)**:
  - In `_read_jsonl_ledger`, require `resume_context.parse_gate_timestamp_utc(data.get("timestamp")) is not None`, otherwise `raise _BackPressureError(f"gate ledger: line {lineno} lacks a valid ISO-8601 timestamp")`.
  - In `_read_markdown_ledger`, after `entries = resume_context.parse_gate_ledger_markdown(md_path)` and the existing `len(entries) != data_rows` check, require `all(resume_context.parse_gate_timestamp_utc(e.get("timestamp")) is not None for e in entries)`, otherwise `raise _BackPressureError("gate ledger: GATE_LEDGER.md holds a row without a valid ISO-8601 timestamp")`.
  - In `awaiting_epics`, replace `merged.sort(key=lambda entry: str(entry.get("timestamp", "")))` with `merged.sort(key=resume_context.gate_entry_utc_sort_key)`.
- **Source (`skills/check-tasks/resources/scripts/check_tasks.py`, L3008-L3011)**:
  - Add `_gate_utc_sort_key(entry: Mapping[str, Any]) -> tuple[int, datetime, str, int]` using `_load_state_envelope()._parse_iso_datetime(raw_ts)` when `_load_state_envelope()` is available, returning `(0, parsed, "", int(entry.get("gate", 0)))` on valid timestamps and `(1, datetime.min.replace(tzinfo=timezone.utc), raw_ts, int(entry.get("gate", 0)))` on malformed historical timestamps, and sort `merged.sort(key=_gate_utc_sort_key)`.
- **Permission cleanup in tests**: in `VLH-AR-03`, always restore `0o755` / `0o644` in a `finally:` block so pytest `tmp_path` teardown can remove the temporary directory cleanly.

## Definition of Done

- [x] `resume_context`, `back_pressure`, and `check_tasks` agree on chronological UTC ordering across `Z`, fractional `+00:00`, and `+07:00` timestamps (V2) — exit 0, 7 passed
- [x] `scan_gate_ledger` merges JSONL and Markdown entries in memory without creating `.devtool/state/gate_ledger.jsonl`, while `record_gate_approval` still hydrates on write (V2) — exit 0, 7 passed
- [x] `resume_context.py --check-gate` and `--json` exit `0` on `0o555`/`0o444` read-only `.devtool` trees without `PermissionError` (V2) — exit 0, 7 passed
- [x] `back_pressure.py` fails closed with exit `2` and `BACK_PRESSURE: status=stop` on unparsable timestamps in JSONL or Markdown ledgers (V2) — exit 0, 7 passed
- [x] Existing `resume_context`, gate-ledger, back-pressure, runner, and `check_tasks` suites pass unchanged (V3) — exit 0, 98 passed
- [x] Lint, format, and type checks pass across Allowed files (V4) — exit 0, ruff + mypy clean
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/vlh-task-05.xml` (V5) — exit 0, 7 passed, JUnit XML written

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [verification_and_ledger_hardening.md](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)
- Rollback: Revert `scripts/resume_context.py`, `scripts/back_pressure.py`, and `skills/check-tasks/resources/scripts/check_tasks.py`; delete `tests/test_vlh_gate_ledger_utc_integration.py`.

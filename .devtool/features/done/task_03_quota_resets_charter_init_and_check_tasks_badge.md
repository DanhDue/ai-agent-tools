---
id: "task_03_quota_resets_charter_init_and_check_tasks_badge"
status: "done"
priority: "high"
assignee: null
epic: "lean_factory_workflow_hardening"
dueDate: null
created: "2026-12-16T17:50:00+07:00"
modified: "2026-12-16T14:11:08Z"
completedAt: "2026-12-16T14:11:08Z"
labels: ["architecture", "config", "contract"]
order: "a03"
review_tier: "full"
---

# Task 03: Add Quota Reset Telemetry, Stack-Aware Charter Scaffolder, and Check-Tasks Charter Badge

Epic: [lean_factory_workflow_hardening](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)

## Requirement Analysis

To roll `.agents/config/charter.json` out cleanly across `D3Nexus` (Rust/Web), `lyrics-sync` (Python/Alembic), and `nexus` (Flutter/Mobile) and give Role 1.0 stage-fit budget visibility (`Obs 2418`), three capabilities are needed: `dev_config.py quota-check` must expose `5h` and `7d` reset timestamps without breaking existing `quota_line` consumers (`SE-02`) and export one canonical read-only SQLite snapshot helper `extract_cached_quota_snapshot` over `agy_quota.SESSION_STORE_DB`, `scripts/project_charter.py` needs a CLI (`show`, `validate`, and stack-aware `init` emitting only matched globs), and `skills/check-tasks/resources/scripts/check_tasks.py` needs to surface repository `Charter: tier=... | Back-Pressure: ...` metadata via `back_pressure.evaluate`.

## Files

Allowed files:
- `scripts/dev_config.py`
- `scripts/project_charter.py`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `tests/test_lfwh_charter_init_and_quota_integration.py` (new)

Read-only context:
- `.devtool/epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md`
- `.devtool/epic/lean_factory_workflow_hardening/bdd_scenarios.md`
- `scripts/agy_quota.py`
- `scripts/back_pressure.py`
- `tests/test_fpg_dispatch_and_quota.py`
- `tests/test_pcb_charter_unit.py`
- `tests/test_check_tasks_fsm.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Filtering `scaffold_charter` candidate globs against actual files in `--repo` guarantees `check-readiness` `R10` never emits unmatched-glob warnings when `d3nexus charter init` runs on `D3Nexus`, `lyrics-sync`, or `nexus`.
- Keeping `entry["quota_line"]` untouched while adding `entry["resets"]` (`SE-02`) preserves 100% compatibility with `tests/test_fpg_dispatch_and_quota.py`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/dev_config.py` (`3221` lines): `_evaluate_binding_quota` (`L348-L435`), `_check_agy_pool_quota` (`L1605-L1661`), and `cmd_quota_check` (`L1663-L1775`).
  - `scripts/project_charter.py` (`241` lines): `parse_charter` (`L92-L136`), `load_charter` (`L148-L174`), `summary` (`L232-L241`), plus new `scaffold_charter` and `main` CLI (`L241+`).
  - `skills/check-tasks/resources/scripts/check_tasks.py` (`7167` lines): `RepoMetadata` dataclass (`L359-L410`), repository scanner/harvester (`L3150-L3320`), JSON serializer (`L6550-L6650`), and `render_single_repo` (`L6983-L7040`).
- **Downstream Callers**: `tests/test_fpg_dispatch_and_quota.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_pcb_charter_unit.py`, `tests/test_pcb_charter_git_integration.py`, `tests/test_check_tasks_fsm.py`, `tests/test_check_tasks_server.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage across `_extract_quota_resets`, `scaffold_charter`, `project_charter.main`, and `check_tasks` charter/back-pressure enrichment.

### BDD SCENARIOS

Covers: LFWH-HP-03, LFWH-EC-03, LFWH-FR-02

```gherkin
Scenario: [LFWH-HP-03] [Tier C - Integration] Stack-aware charter init generates matched globs across Rust, Python, and Flutter layouts and check-tasks renders charter tier and back-pressure
Given three temporary git repositories shaped like Rust+Web ("Cargo.toml", "crates/core/Cargo.toml", "migrations/001.sql", "shared-contracts/api.md"), Python ("pyproject.toml", "alembic.ini", "migrations/v1.py"), and Flutter ("pubspec.yaml", "packages/native_security/lib/pin.dart", "android/app/build.gradle")
When "project_charter.py init --repo <repo>" runs on each repository
Then each repository receives ".agents/config/charter.json" with "tier" equal to "client-production", "parse_charter" succeeds, and every emitted glob in "load_bearing_paths" matches at least one tracked file in that repository
And running "check_tasks.py" against the repository prints "Charter: tier=client-production | Back-Pressure: ok (0/3)"

Scenario: [LFWH-EC-03] [Tier C - Integration] dev_config.py quota-check preserves quota_line verbatim while surfacing 5H and 7D reset timestamps in JSON and text output
Given a temporary project and isolated "REAL_HOME" where the quota fetcher returns 5-hour fraction 0.85 with "resets_at" "2026-12-16T15:00:00Z" and 7-day fraction 0.78 with "resetTime" "2026-12-20T00:00:00Z"
When "dev_config.py quota-check --json" and "dev_config.py quota-check" run
Then the JSON persona entry preserves "quota_line" equal to "5H=85.0% 7D=78.0%" and includes "resets" with keys "5h" and "7d" populated
And plain-text stdout includes "resets:" alongside the persona status while a payload without reset fields emits "resets" equal to {} and no "resets:" text suffix

Scenario: [LFWH-FR-02] [Tier C - Integration] d3nexus charter init refuses to overwrite an existing charter without --force and rejects invalid --tier values with exit code 2
Given a repository that already contains ".agents/config/charter.json"
When "project_charter.py init --repo <repo>" runs without "--force", and when "project_charter.py init --repo <repo> --tier enterprise --force" runs
Then both commands exit with non-zero error codes (exit 2 on existing file without "--force"; exit 1 or 2 on invalid tier) and the existing ".agents/config/charter.json" bytes remain unchanged
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_charter_init_and_quota_integration.py::test_lfwh_hp_03_stack_aware_charter_init_and_check_tasks_badge` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_charter_init_and_quota_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_dispatch_and_quota.py tests/test_urc_dev_config_cli.py tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py tests/test_check_tasks_fsm.py tests/test_check_tasks_server.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/dev_config.py scripts/project_charter.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_lfwh_charter_init_and_quota_integration.py && ruff format --check scripts/project_charter.py tests/test_lfwh_charter_init_and_quota_integration.py && mypy scripts/dev_config.py scripts/project_charter.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_lfwh_charter_init_and_quota_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lfwh-task-03.xml tests/test_lfwh_charter_init_and_quota_integration.py` | exit 0; results build/test-results/lfwh-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/dev_config.py`, `L1605-L1765`, `SE-02`)**: Keep `entry["quota_line"]` unchanged! Add `_extract_quota_resets(binding: PersonaBinding, quota_data: Mapping[str, Any]) -> dict[str, str]` checking both 5h buckets (`gemini5h`, `claude5h`, `five_hour`, `five_h`, top-level `reset_5h`) and 7d buckets (`argonWeekly`, `geminiWeekly`, `claudeWeekly`, `weekly`, `primary_window`, top-level `reset_weekly`) for `resets_at`, `resetTime`, `reset_time`, or `reset_after_seconds` (formatting integer unix timestamps > `1_000_000_000` as UTC ISO `YYYY-MM-DDTHH:MM:SSZ` and relative seconds as `<NhNm>` or ISO). Return `{"5h": ..., "7d": ...}` containing only present non-empty keys (`{}` when none). In `_check_agy_pool_quota`, return `(ok, detail, warn, resets)` (or populate `resets` from `chosen`); in `cmd_quota_check`, set `entry["resets"] = resets` and when `resets` is non-empty append `; resets: " + ", ".join(f"{k.upper()}={v}" for k, v in resets.items())` inside the bracketed text summary line.
- **New contract — `dev_config.extract_cached_quota_snapshot(real_home: Path | None = None) -> dict[str, Any] | None` (`Obs 2418`)**:
  - Canonical single reader consumed by `resume_context.py` (`task_02`) and `doctor.py` (`task_04`).
  - Resolves `eff_home` checking explicit `real_home` first, then `os.environ.get("REAL_HOME")` (mirroring `agy_quota._derive_real_home` so an overridden `REAL_HOME` in tests wins even when `HOME` sits under `/antigravity_homes/<profile>`), and only then falling back to `persona_config.get_real_home()`; sets `db_path = eff_home / ".devtool" / "state" / ".session_store.db"` (`agy_quota.SESSION_STORE_DB`, `agy_quota.py:663`).
  - If `not db_path.is_file()`, returns `None` immediately (never calling `agy_quota.init_session_store_db` or creating files/directories).
  - Opens `sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=0.05)` and queries `SELECT profile_hash, reset_5h, reset_weekly, fraction_5h, last_checked, is_active FROM session_store ORDER BY is_active DESC, last_checked DESC;` (closing in `finally:`; returning `None` if `rows` is empty or on any `sqlite3.Error`/`OSError`).
  - Returns `{"records": len(rows), "active_records": sum(1 for r in rows if r[5]), "max_fraction_5h": round(max(float(r[3]) for r in rows), 4), "min_fraction_5h": round(min(float(r[3]) for r in rows), 4), "reset_5h": int(rows[0][1]), "reset_weekly": int(rows[0][2]), "last_checked": int(rows[0][4]), "resets": ...}` (formatting positive unix timestamps in `"resets"` as UTC ISO `YYYY-MM-DDTHH:MM:SSZ` under keys `"5h"` / `"7d"`).
  - Include dedicated `V2` test cases in `tests/test_lfwh_charter_init_and_quota_integration.py` covering `extract_cached_quota_snapshot` against a populated read-only `.session_store.db`, a missing DB (returning `None` without creating any file/directory), and a corrupt DB file (returning `None`).
- **New contract — `scripts/project_charter.py` CLI & `scaffold_charter`**:
  - `CANDIDATE_LOAD_BEARING_GLOBS: tuple[str, ...] = ("rules/**", ".agents/quality/**", "hooks/**", "hooks.json", "plugin.json", ".claude-plugin/**", ".codex-plugin/**", "scripts/verify.sh", "shared-contracts/**", "migrations/**", "alembic/**", "alembic.ini", "infra/**", "Cargo.toml", "crates/*/Cargo.toml", "apps/*/package.json", "pyproject.toml", "docker-compose*.yml", "pubspec.yaml", "packages/native_security/**", "android/app/build.gradle*", "ios/Runner/Info.plist")`.
  - `CANDIDATE_BEHAVIOUR_DOC_GLOBS: tuple[str, ...] = ("skills/**/*.md", "rules/**/*.md", "AGENTS.md")`.
  - `_discover_repo_files(root: Path) -> list[str]`: uses `git ls-files` when `returncode == 0` and non-empty, unioned with `root.rglob("*")` skipping `.git`, `.worktrees`, `.devtool`, `node_modules`, `target`, `build`, `__pycache__`, and `*.vi.md`.
  - `scaffold_charter(root: Path, *, tier: str | None = None, max_awaiting: int = DEFAULT_MAX_AWAITING) -> dict[str, Any]`: resolves `effective_tier = tier or ("oss" if (root / "plugin.json").is_file() or (root / ".claude-plugin" / "plugin.json").is_file() else "client-production")`, keeps only candidate globs matching `>= 1` discovered file via `path_matches`, builds `{"schema_version": 1, "tier": effective_tier, "load_bearing_paths": [...], "behaviour_doc_paths": [...], "max_epics_awaiting_finish": max_awaiting}`, and validates via `parse_charter(json.dumps(doc))`.
  - `main(argv: Sequence[str] | None = None) -> int`: subcommands `show [--repo <path>] [--json]`, `validate [--repo <path>]`, and `init [--repo <path>] [--tier <tier>] [--max-awaiting <int>] [--force] [--dry-run]`. Invalid `--tier` or `--max-awaiting < 1` or existing charter without `--force` writes an `error:` message to `sys.stderr` and returns `2`; invalid existing charter on `show`/`validate` returns `1`.
- **New contract — `check_tasks.py` Charter & Back-Pressure display**:
  - Call `project_charter.load_charter(repo_path)` and `ev = back_pressure.evaluate(repo_path, "")` (`scripts/back_pressure.py:53-60, 304`, returning `Evaluation(status, awaiting, limit, tier, released, error)`). Populate `charter_tier` (`charter.tier` when valid, `"none"` when absent, `"invalid"` on `CharterError` or non-empty `ev.error`) and `back_pressure` (`{"status": "stop" if ev.error else ev.status, "awaiting": len(ev.awaiting), "limit": ev.limit}`) during repo harvesting; include both in JSON API serialization and append `Charter: tier={repo.charter_tier} | Back-Pressure: {bp_status} ({bp_awaiting}/{bp_limit})` in `render_single_repo`.

## Definition of Done

- [x] `dev_config.py quota-check` preserves `quota_line` verbatim while adding `resets` (`5h`, `7d`) in `--json` and text output, and exports `extract_cached_quota_snapshot` (V2) — exit 0, 7 passed
- [x] `scripts/project_charter.py` implements `show`, `validate`, and stack-aware `init` generating 100% matched globs across Rust, Python, and Flutter repositories and refusing overwrite without `--force` (V2) — exit 0, 7 passed
- [x] `check_tasks.py` surfaces `Charter: tier=... | Back-Pressure: ...` in single-repo CLI output and JSON serialization (V2) — exit 0, 7 passed
- [x] Existing `dev_config`, `project_charter`, and `check_tasks` regression suites pass cleanly (V3) — exit 0, 140 passed
- [x] Lint, format, and type checks pass across all Allowed files (V4) — exit 0, ruff + format + mypy clean
- [x] Assigned BDD scenarios pass with a fresh JUnit XML report at `build/test-results/lfwh-task-03.xml` (V5) — exit 0, 7 passed, JUnit XML written

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [lean_factory_workflow_hardening.md](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)
- Rollback: Revert `scripts/dev_config.py`, `scripts/project_charter.py`, and `skills/check-tasks/resources/scripts/check_tasks.py`; delete `tests/test_lfwh_charter_init_and_quota_integration.py`.

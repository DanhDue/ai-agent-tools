---
id: "task_04_pre_flight_doctor_command"
status: "done"
priority: "high"
assignee: null
epic: "lean_factory_workflow_hardening"
dueDate: null
created: "2026-12-16T17:52:00+07:00"
modified: "2026-12-16T15:36:28Z"
completedAt: "2026-12-16T15:36:28Z"
labels: ["architecture", "contract", "cli"]
order: "a04"
review_tier: "full"
---

# Task 04: Implement Sub-2-Second Pre-Flight Health Command (scripts/doctor.py)

Epic: [lean_factory_workflow_hardening](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)

## Requirement Analysis

Before starting Stage 3 or onboarding a consumer repository, developers lack a single sub-2-second pre-flight health check covering Factory item #3 and `Obs 2402` (base-branch health and back-pressure) alongside `Obs 2418` cached quota resets. This task implements `scripts/doctor.py` (`LCD-3`), evaluating five deterministic local checks (`charter`, `quality_manifests`, `workspace_hygiene`, `base_branch`, and `review_and_quota`) without network hangs or working-tree mutations, and emitting both structured `--json` and the canonical `DOCTOR: status=<ok|warn|fail> passed=<n> warned=<n> failed=<n> tier=<tier|none> base=<ref>` verdict line.

## Files

Allowed files:
- `scripts/doctor.py` (new)
- `tests/test_lfwh_doctor_integration.py` (new)

Read-only context:
- `.devtool/epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md`
- `.devtool/epic/lean_factory_workflow_hardening/bdd_scenarios.md`
- `scripts/project_charter.py`
- `scripts/back_pressure.py`
- `scripts/_bookkeeping_paths.py`
- `scripts/persona_config.py`
- `scripts/dev_config.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Reading local SQLite/session cached quota by default (`LCD-3`) with an opt-in `--live-quota` flag guarantees `d3nexus doctor` finishes in `< 2.0 s` offline and inside sandboxed test environments while catching fatal configuration errors (`0` cross-family providers on load-bearing repositories, broken charters, placeholder-tainted quality manifests, or `client-production` back-pressure stops).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/doctor.py` (new): `CheckResult`, `run_doctor`, `main`.
- **Downstream Callers**: `tests/test_pcb_back_pressure_integration.py`, `tests/test_pcb_charter_git_integration.py`, `tests/test_fpg_persona_config.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage across all five `scripts/doctor.py` checks and CLI argument validation.

### BDD SCENARIOS

Covers: LFWH-HP-04, LFWH-EC-04, LFWH-ST-03, LFWH-FR-03

```gherkin
Scenario: [LFWH-HP-04] [Tier C - Integration] d3nexus doctor passes in under 2 seconds on a healthy repository and prints the canonical DOCTOR verdict line
Given a clean git repository on branch "main" with a valid ".agents/config/charter.json" ("tier": "oss"), a valid ".agents/quality/python-quality.json", cross-family review providers configured, and zero stale worktrees or state ghosts
When "scripts/doctor.py --repo <repo> --base main" and "scripts/doctor.py --repo <repo> --base main --json" run
Then both invocations finish in under 2.0 seconds with exit code 0
And text output contains "[OK] charter:", "[OK] quality_manifests:", "[OK] workspace_hygiene:", "[OK] base_branch:", "[OK] review_and_quota:", and ends with "DOCTOR: status=ok passed=5 warned=0 failed=0 tier=oss base=main"

Scenario: [LFWH-EC-04] [Tier C - Integration] d3nexus doctor warns on stale Done .devtool/state ghosts, orphan .worktrees directories, and absent charters without failing exit code
Given a git repository with no charter, an unregistered directory ".worktrees/orphan_slot", and ".devtool/state/old_epic.md" whose ".devtool/epic/old_epic/old_epic.md" HLD has "- **Status**: Done"
When "scripts/doctor.py --repo <repo> --base main --json" runs
Then the command exits with code 0, reports overall "status" equal to "warn", and lists "orphan_slot" and "old_epic.md" inside "workspace_hygiene" warnings

Scenario: [LFWH-ST-03] [Tier C - Integration] d3nexus doctor transitions base_branch check from warn to fail when back-pressure stops on client-production
Given a git repository on tier "client-production" with "max_epics_awaiting_finish" equal to 1 and one unfinished Gate-4-approved epic in ".devtool/GATE_LEDGER.md"
When "scripts/doctor.py --repo <repo> --base main" runs before and after that awaiting epic's HLD Status transitions to "Done"
Then the first run exits with code 1 and "DOCTOR: status=fail" citing back-pressure stop on "base_branch", and the second run exits with code 0 and "DOCTOR: status=ok"

Scenario: [LFWH-FR-03] [Tier C - Integration] d3nexus doctor exits 1 when quality manifests contain unresolved placeholders or malformed JSON or when load-bearing charter lacks cross-family reviewers
Given a repository with a load-bearing charter where ".agents/quality/python-quality.json" contains a "TODO" placeholder command (or malformed JSON) and "review.provider_priority" has zero cross-family providers
When "scripts/doctor.py --repo <repo> --base main" runs
Then the command exits with code 1, marks both "quality_manifests" and "review_and_quota" as "[FAIL]", and prints "DOCTOR: status=fail"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_doctor_integration.py::test_lfwh_hp_04_doctor_passes_under_two_seconds_on_healthy_repo` | exit 1; contains "ModuleNotFoundError" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_doctor_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_back_pressure_integration.py tests/test_pcb_charter_git_integration.py tests/test_fpg_persona_config.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/doctor.py tests/test_lfwh_doctor_integration.py && ruff format --check scripts/doctor.py tests/test_lfwh_doctor_integration.py && mypy scripts/doctor.py tests/test_lfwh_doctor_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lfwh-task-04.xml tests/test_lfwh_doctor_integration.py` | exit 0; results build/test-results/lfwh-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/project_charter.py`, `scripts/back_pressure.py`, `scripts/_bookkeeping_paths.py`, `scripts/persona_config.py`, `scripts/dev_config.py`)**: Reuse `project_charter.load_charter`, `project_charter.path_matches`, `back_pressure.evaluate(root, "")`, `back_pressure.has_landed(root, slug)`, `_bookkeeping_paths.is_bookkeeping_path`, `_bookkeeping_paths.is_title_only_settings_change(root)`, `persona_config.cross_family_review_candidates`, and `dev_config.extract_cached_quota_snapshot` without duplicating validation logic.
- **RED phase import rule**: In `tests/test_lfwh_doctor_integration.py`, import `doctor` (`scripts/doctor.py`) inside each test function body (function-local import, not module top-level) so `V1` (`RED`) fails inside the test with pytest exit code `1` and `"ModuleNotFoundError"` rather than collection exit code `4`.
- **New contract — `scripts/doctor.py` (`LCD-3`)**:
  - CLI flags: `--repo <path>` (default `.`), `--base <ref>` (optional; auto-detects `develop` if `refs/heads/develop` exists, else `main` if `refs/heads/main` exists, else `HEAD`), `--live-quota` (bool, default `False`), `--json` (bool, default `False`). Reject empty `--base ""` or non-existent `--repo` with `exit 2` (`error: ...` on `stderr`, zero tracebacks).
  - Check 1 `charter`: `load_charter(root)` -> `fail` on `CharterError`; `warn` when `None` (`"charter absent (using lenient defaults)"`); when present, check tracked files (`git ls-files`) against `load_bearing_paths` and `behaviour_doc_paths` -> `warn` if any glob matches `0` tracked files, else `ok`.
  - Check 2 `quality_manifests`: inspect `(root / ".agents" / "quality").glob("*.json")`. If directory missing or 0 JSON files -> `warn`. For each JSON file: parse JSON (`fail` on syntax error or non-dict root); if filename is `check_quality.json`, require `"providers"` list; otherwise require `"capabilities"` or `"profiles"` dict and if `"heavy_capabilities"` is present require it to be a `list` of non-empty `str` capability names (`fail` otherwise); scan all command string values inside `"capabilities"` (and `"profiles"` if string commands appear) for unresolved placeholders matching angle-bracket tokens `re.search(r"<[A-Z][A-Z0-9_-]*>", val)` or leading placeholder markers `re.match(r"^\s*(?:TODO|TBD|CHANGEME)(?:\b|:|$)", val, re.IGNORECASE)` (so `"TODO"` or `"TODO: configure"` fails, while real shell commands like `"grep -rn TODO src"` are not false-flagged) -> `fail` naming the file and placeholder. Else `ok`.
  - Check 3 `workspace_hygiene`: compare directories under `root / ".worktrees"` against registered worktree paths from `git worktree list --porcelain` (any unregistered subdirectory -> warning item); scan `(root / ".devtool" / "state").glob("*.md")` (excluding `*.vi.md`) and call `back_pressure.has_landed(root, md_file.stem)` to detect stale state files whose epic HLD already has `Status: Done` -> `warn` naming any orphan worktree directory or `Done` state ghost filename (`old_epic.md`), else `ok`.
  - Check 4 `base_branch`: verify `git rev-parse --verify --quiet <base_ref>^{commit}` (`fail` if unresolved); evaluate back-pressure via `ev = back_pressure.evaluate(root, "")` (`fail` if `ev.error` is non-empty or `ev.status == "stop"`, `warn` if `ev.status == "warn"`); check `git status --porcelain -uno` on `root`, ignoring paths where `_bookkeeping_paths.is_bookkeeping_path(rel_path)` is `True` and ignoring `.vscode/settings.json` when `_bookkeeping_paths.is_title_only_settings_change(root)` is `True` -> `warn` if any remaining tracked file is dirty, else `ok`.
  - Check 5 `review_and_quota` (`LCD-3`): resolve `ai_architect_reviewer` model family and `resolve_review_config(root)` via `persona_config` (`fail` on `PersonaConfigError`); compute `cross_family_review_candidates` (`fail` if `len(cross_family) == 0` and charter has non-empty `load_bearing_paths`; `warn` if `len(cross_family) == 0` otherwise). Read cached quota snapshot via `dev_config.extract_cached_quota_snapshot(real_home)` (or live `cmd_quota_check` only when `--live-quota` is set); absent cache is non-failing (`ok` with `"quota cache empty"` note), cached `max_fraction_5h` below configured threshold (`0.10`) emits `warn`.
  - Aggregate status: `"fail"` if `failed >= 1`, else `"warn"` if `warned >= 1`, else `"ok"`. Text mode prints `[OK|WARN|FAIL] <name>: <detail>` per check and ends with `DOCTOR: status=<status> passed=<passed> warned=<warned> failed=<failed> tier=<tier|none|invalid> base=<base_ref>`. Exit `1` when `failed >= 1`, else `0`.

## Definition of Done

- [x] `scripts/doctor.py` completes all 5 checks in `< 2.0 s` on a healthy repo and emits `DOCTOR: status=ok passed=5 warned=0 failed=0 ...` with exit `0` (V2) — PASS (9 passed in 3.95s)
- [x] `doctor.py` emits `warn` (exit `0`) on absent charter, orphan `.worktrees/*` directories, and stale `Done` `.devtool/state/*.md` ghosts (V2) — PASS (9 passed in 3.95s)
- [x] `doctor.py` emits `fail` (exit `1`) on `client-production` back-pressure stop, invalid/placeholder-tainted quality manifests, invalid charter, or `0` cross-family providers on load-bearing repos (V2) — PASS (9 passed in 3.95s)
- [x] Downstream `back_pressure`, `charter`, and `persona_config` regression suites pass cleanly (V3) — PASS (64 passed in 9.78s)
- [x] Lint, format, and type checks pass across all Allowed files (V4) — PASS (ruff check, ruff format --check, mypy: 0 issues)
- [x] Assigned BDD scenarios pass with a fresh JUnit XML report at `build/test-results/lfwh-task-04.xml` (V5) — PASS (9 passed; fresh JUnit XML written)

## Dependencies & Blockers

- Blocked by [Task 03](task_03_quota_resets_charter_init_and_check_tasks_badge.md).

## References & Rollback

- Reference HLD: [lean_factory_workflow_hardening.md](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)
- Rollback: Delete `scripts/doctor.py` and `tests/test_lfwh_doctor_integration.py`.

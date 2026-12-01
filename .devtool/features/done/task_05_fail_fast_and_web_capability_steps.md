---
id: "task_05_fail_fast_and_web_capability_steps"
status: "done"
priority: "high"
assignee: null
epic: "gate4_throughput"
dueDate: null
created: "2026-12-01T17:30:00+07:00"
modified: "2026-12-01T11:26:02Z"
completedAt: "2026-12-01T11:26:02Z"
labels: ["architecture", "quality-gate", "contract"]
order: "a05"
review_tier: "full"
---

# Task 05: Fail-Fast Capability Loops and Per-Capability Web Steps

Epic: [gate4_throughput](../../epic/gate4_throughput/gate4_throughput.md)

## Requirement Analysis

The quality runner keeps executing heavy capabilities after an earlier capability of the same
provider has failed (about 33 minutes of wasted capability time in each of two consumer
repositories), and the web provider reports its whole run as one step named `web`, so its
capabilities cannot be timed or attributed. Add one shared skip rule used by both capability loops
(the generic loop in `execute_provider`, which also serves the Android, iOS, Flutter, Rust and
Python providers, and the web loop in `validate_web_quality.run_capabilities`), a `--no-fail-fast`
switch, and per-capability step planning and reporting for the web provider (`[SE-03]`, `[SE-08]`,
`[SE-10]`).

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/quality_check/resources/scripts/_provider_manifest_common.py`
- `skills/web-quality-check/resources/scripts/validate_web_quality.py`
- `tests/test_g4t_fail_fast_and_web_steps.py` (new)

Read-only context:
- `.devtool/epic/gate4_throughput/gate4_throughput.md`
- `.devtool/epic/gate4_throughput/bdd_scenarios.md`
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`
- `scripts/_state_envelope.py`
- `tests/test_polyglot_gate4.py`
- `tests/test_web_quality_provider.py`
- `tests/test_rsdh_heartbeat_quality.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Declared order is kept because some capabilities read artifacts written by earlier ones
  (`coverage` reads the report `test` produces). The rule only truncates the list.
- The quality contract has four statuses (`PASS`, `FAIL`, `BLOCKED`, `NOT_APPLICABLE`), so a skipped
  capability is `BLOCKED` with a dedicated blocker code rather than a new status.
- Web steps are reported through two optional `proc_hooks` callbacks so
  `validate_web_quality.py` keeps working standalone and with older runners.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (2497 lines): `_collect_planned_steps` (`L1244-L1272`, web branch at `L1254-L1256`);
    `_execute_web_provider` (`L1589-L1726`; `start_step` at `L1603`, hooks dict at `L1662-L1671`,
    `complete_step` at `L1699-L1704` and `L1707`); `execute_provider` (`L1793-L2097`, capability
    loop at `L1950-L2060`); `verify_polyglot_execution` (`L2100-L2251`); `main` (`L2354-L2492`);
    `_QualityRunCoordinator.start_step` (`L530-L582`) and `complete_step` (`L584-L619`).
  - `skills/quality_check/resources/scripts/_provider_manifest_common.py` (482 lines): add `should_skip_after_failure` next to `is_safe_relative_path`
    (`L69-L81`).
  - `skills/web-quality-check/resources/scripts/validate_web_quality.py` (855 lines): `run_capabilities` (`L277-L775`; loop start `L356`, heavy decision
    `L375-L388`, check append `L571`, status aggregation `L578-L590`).
  - `tests/test_g4t_fail_fast_and_web_steps.py` (new): Tier C1 tests for the nine covered scenarios.
- **Downstream Callers**: `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` and the
  `gate4-verifier` brief (CLI), `skills/check-tasks/resources/scripts/check_tasks.py` (reads step
  labels from `quality_active.json`); suites `tests/test_polyglot_gate4.py`,
  `tests/test_web_quality_provider.py`, `tests/test_web_quality_integration.py`,
  `tests/test_rsdh_heartbeat_quality.py`, `tests/test_gfhs_fast_path_and_runner.py`,
  `tests/test_gfhs_semaphore_and_estimator.py`, `tests/test_awso_subprocess_env_isolation.py`,
  `tests/test_ohk_python_env_and_doc_refusal.py`,
  `skills/quality_check/resources/scripts/test_quality_provider_acceptance.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of `should_skip_after_failure` and of the new branches in both loops.

### BDD SCENARIOS

Covers: G4T-HP-06, G4T-HP-07, G4T-HP-08, G4T-EC-06, G4T-EC-07, G4T-EC-13, G4T-ST-04, G4T-AR-02, G4T-FR-03

```gherkin
Scenario: [G4T-HP-06] [Tier C - Integration] A failed static capability stops the provider before its first heavy capability
Given a fixture repository whose Python provider manifest declares "heavy_capabilities" ["test", "coverage"] and an "epic" profile ["format", "lint", "test", "coverage", "contracts"], where "format" exits 1 and every other capability exits 0
When the runner runs with profile "epic"
Then the exit code is 1 and marker files exist for "format" and "lint" only
And the provider result has status "FAIL", checks "test", "coverage" and "contracts" have status "BLOCKED", and "blockers" holds one entry per skipped capability with code "skipped_after_failure" whose message names "format"

Scenario: [G4T-HP-07] [Tier C - Integration] The web provider applies the same fail-fast rule in its own capability loop
Given a fixture repository whose web provider manifest has an "epic" profile ["type_check", "lint", "test_unit", "test_e2e"], where "type_check" exits 1 and the others exit 0
When the runner runs with profile "epic"
Then marker files exist for "type_check" and "lint" only
And the web provider result has status "FAIL" and its "test_unit" and "test_e2e" checks have status "BLOCKED", each with a blocker whose code is "skipped_after_failure" and whose message names "type_check"

Scenario: [G4T-HP-08] [Tier C - Integration] Web capabilities are planned and reported as individual steps
Given a fixture repository on branch "epic/demo" with a single web provider "web-quality" whose "pr" profile is ["type_check", "lint", "test_unit"], all exiting 0
When the runner runs with profile "pr"
Then ".devtool/logs/events_demo.jsonl" contains completion messages naming "(web-quality:type_check)", "(web-quality:lint)" and "(web-quality:test_unit)" and none naming "(web-quality:web)"
And every quality-check message of that run carries the counter total 3 in the form "[<i>/3]"

Scenario: [G4T-EC-06] [Tier C - Integration] A failed heavy capability skips every later capability of the provider
Given a fixture repository whose Python provider declares "heavy_capabilities" ["test", "coverage"] and an "epic" profile ["format", "test", "coverage", "contracts"], where "test" exits 1 and the others exit 0
When the runner runs with profile "epic"
Then marker files exist for "format" and "test" only
And checks "coverage" and "contracts" have status "BLOCKED" with code "skipped_after_failure" naming "test"

Scenario: [G4T-EC-07] [Tier C - Integration] A failure after the last heavy capability skips nothing
Given a fixture repository whose Python provider declares "heavy_capabilities" ["test"] and an "epic" profile ["format", "test", "contracts", "docs"], where "contracts" exits 1 and the others exit 0
When the runner runs with profile "epic"
Then marker files exist for all four capabilities, no check has status "BLOCKED", and the provider status is "FAIL"

Scenario: [G4T-EC-13] [Tier C - Integration] Android- and iOS-shaped manifests follow the same fail-fast rule through the generic loop
Given (a) a fixture repository whose provider skill is "d3nexus:android-quality-check" with an "epic" profile ["license", "format", "lint", "bcv", "architecture", "test", "coverage"] and no "heavy_capabilities", where "lint" exits 1, and (b) a fixture repository whose provider skill is "d3nexus:ios-quality-check" with "heavy_capabilities" ["architecture", "test", "coverage"] and an "epic" profile ["format", "lint", "architecture", "boundaries", "test", "coverage"], where "format" exits 1; every other capability exits 0
When the runner runs with profile "epic" in each repository
Then in (a) marker files exist for "license", "format", "lint", "bcv" and "architecture" only, and "test" and "coverage" have status "BLOCKED" with code "skipped_after_failure" naming "lint"
And in (b) marker files exist for "format" and "lint" only, and "architecture", "boundaries", "test" and "coverage" have status "BLOCKED" with code "skipped_after_failure" naming "format"

Scenario: [G4T-ST-04] [Tier C - Integration] Profiles scheduled and release run every capability despite failures
Given the fixture repository of G4T-HP-06 with identical "release" and "scheduled" profiles
When the runner runs with profile "release" and then with profile "scheduled"
Then after each run marker files exist for all five capabilities and no check has status "BLOCKED"

Scenario: [G4T-AR-02] [Tier C - Integration] --no-fail-fast restores run-everything behaviour for profile epic
Given the fixture repository of G4T-HP-06
When the runner runs with profile "epic" and "--no-fail-fast"
Then marker files exist for all five capabilities and no check has status "BLOCKED"

Scenario: [G4T-FR-03] [Tier C - Integration] A web capability that cannot start still closes its step
Given a fixture repository on branch "epic/demo" whose web provider "pr" profile is ["type_check", "lint", "test_unit"], where "type_check" is the command ["definitely-not-a-binary-g4t"] and the others exit 0
When the runner runs with profile "pr"
Then the web provider status is "BLOCKED", the "type_check" check has status "BLOCKED" with blocker code "binary_execution_blocker", and "test_unit" is skipped with blocker code "skipped_after_failure"
And the run's entry in ".devtool/state/quality_active.json" has a status other than "running" and the event log has a completion message naming "(web-quality:type_check)"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_fail_fast_and_web_steps.py::test_g4t_hp_06_static_failure_stops_before_first_heavy_capability` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_fail_fast_and_web_steps.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest skills/quality_check/resources/scripts/test_quality_provider_acceptance.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_polyglot_gate4.py tests/test_web_quality_provider.py tests/test_web_quality_integration.py tests/test_rsdh_heartbeat_quality.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_semaphore_and_estimator.py tests/test_awso_subprocess_env_isolation.py tests/test_ohk_python_env_and_doc_refusal.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/_provider_manifest_common.py && ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/_provider_manifest_common.py skills/web-quality-check/resources/scripts/validate_web_quality.py tests/test_g4t_fail_fast_and_web_steps.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/quality_check/resources/scripts/_provider_manifest_common.py tests/test_g4t_fail_fast_and_web_steps.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_fail_fast_and_web_steps.py --junitxml=build/test-results/g4t_task_05.xml` | exit 0; results build/test-results/g4t_task_05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/quality_check/resources/scripts/verify_polyglot_registry.py` `L1950-L2060`)**: `execute_provider` iterates `caps_to_run` in profile order,
  resolves `cmd` from a list or from `cap_val["command"]`, calls `coordinator.start_step`, runs
  `_run_capability_subprocess(...)` which returns `(c_status, summary, cap_duration)`, calls
  `coordinator.complete_step(p_id, cap_name, status="passed" if c_status == "PASS" else "failed", elapsed_sec=...)`,
  appends a check dict `{"id": cap_name, "category": "quality-check", "status": c_status, "source": " ".join(substituted_cmd), ...}`,
  and records failures as blocker dicts `{"code", "capability", "message"}`. The loop never stops
  on a failure.
- **Source (`L1244-L1272`, `L1589-L1726`)**: `_collect_planned_steps` plans one `(p_id, "web")`
  step for any provider whose id or skill contains `web`; `_execute_web_provider` opens that single
  step, passes a `proc_hooks` dict with `register_proc`, `unregister_proc`, `is_aborted`,
  `terminate_group`, `on_wait_tick`, `on_slot_acquired` and `heartbeat_interval` when
  `run_capabilities` accepts `proc_hooks`, and closes the step from `web_res["status"]`.
- **Source (`skills/web-quality-check/resources/scripts/validate_web_quality.py` `L277-L290`, `L356-L388`)**: `run_capabilities(config, profile, repository_sha, repo_root, base_ref="main", provider_id="web-quality", skills_dir=None, check_watchdog_evidence=True, log_dir=None, proc_hooks=None, host_slot_count=None)`
  loops `for cap_name in caps_to_run`, takes `cmd` from `cap_val["command"]` for `coverage` and from
  the list otherwise, and decides `heavy = is_heavy_capability(cap_name, config)`. `blockers` is a
  `list[dict[str, Any]]` built with `_finding(code, message, **extra)` (`L329`, `L546-L553`);
  `MANDATORY_PR_CAPABILITIES = {"type_check", "lint", "test_unit"}` and
  `MANDATORY_EPIC_CAPABILITIES` adds `test_e2e` (`L37-L38`); a command that cannot be started
  (`FileNotFoundError`, `PermissionError`) yields check status `BLOCKED` with blocker code
  `binary_execution_blocker` (`L537-L554`); every check references `log_file` (`L556-L557`).
- **Source (`_host_heavy_semaphore.py` `L133-L144`)**: `is_heavy_capability(cap_name, manifest_data)`
  uses the manifest's `heavy_capabilities` when present, else the default set (`coverage`,
  `diff_coverage`, `test`, `test_unit`, `test_e2e`, `acceptance`, `wasm`, `ffi`).
- **New contract — shared rule** (`skills/quality_check/resources/scripts/_provider_manifest_common.py`):
  `FAIL_FAST_PROFILES = frozenset({"pr", "epic"})` and
  `should_skip_after_failure(*, cap_is_heavy: bool, prior_statuses: Sequence[str], profile: str, fail_fast: bool, already_skipping: bool) -> bool`
  returning `True` when `already_skipping` is true, or when `fail_fast` is true, `profile` is in
  `FAIL_FAST_PROFILES`, `cap_is_heavy` is true and any of `prior_statuses` is `"FAIL"` or
  `"BLOCKED"`; `False` otherwise. `prior_statuses` holds the statuses of the capabilities of this
  provider that ran before, in order.
- **New contract — generic loop**: `execute_provider(..., fail_fast: bool = True)`. Before
  `coordinator.start_step`, evaluate the rule; once it returns `True` it stays true for the rest of
  the provider. A skipped capability does not start a subprocess, takes no heavy slot, is reported
  with `coordinator.start_step` then `coordinator.complete_step(..., status="failed", elapsed_sec=0.0)`,
  gets a check dict with `"status": "BLOCKED"` and summary
  `skipped_after_failure: <first failed capability>`, and adds the blocker
  `{"code": "skipped_after_failure", "capability": <name>, "message": "<name>: skipped after <first failed capability> failed"}`.
  The provider status keeps the existing aggregation (`FAIL` wins).
- **New contract — web loop**: `run_capabilities(..., fail_fast: bool = True)` applies the same
  rule with the same check status and summary, appends the blocker
  `_finding("skipped_after_failure", "<name>: skipped after <first failed capability> failed", capability=<name>)`,
  and writes `log_file` with the two lines `$ <command>` and
  `SKIPPED: <first failed capability> failed` so the check's evidence reference resolves. When `proc_hooks`
  carries `on_capability_start` it is called with the capability name before the capability (or its
  skip); `on_capability_complete(name, status, elapsed_sec)` is called after it with `status`
  `"passed"` or `"failed"`, including when the command cannot be started or raises.
- **New contract — web steps**: `_collect_planned_steps` plans one step per capability of the web
  manifest's profile (falling back to the single `(p_id, "check")` step when the manifest cannot be
  read, as for other providers). `_execute_web_provider` no longer opens a `web` step; it maps the
  two hooks to `coordinator.start_step(p_id, name)` and
  `coordinator.complete_step(p_id, name, status=..., elapsed_sec=...)`, passes `fail_fast` when
  `run_capabilities` accepts it, uses the capability currently running for heartbeat and slot
  callbacks, and on an exception closes a step that was started and not completed with
  `status="failed"`.
- **New contract — plumbing**: `verify_polyglot_execution(..., fail_fast: bool = True)` forwards the
  value to both provider paths; `main` adds `--no-fail-fast` (`action="store_true"`) and passes
  `fail_fast=not args.no_fail_fast`. Profiles `scheduled` and `release` never skip because of
  `FAIL_FAST_PROFILES`.
- **New contract — tests**: each docstring starts with its bracketed scenario ID. Fixture
  repositories are `git init` repositories under `tmp_path` with a committed
  `.agents/quality/check_quality.json` and provider manifest; capability commands are
  `["python3", "-c", "<write build/markers/<name>; exit code>"]`; the runner is started as a
  subprocess with the fixture repository as `cwd`. Event-log scenarios create the branch
  `epic/demo` first. The Android and iOS fixtures of `G4T-EC-13` use provider skills
  `d3nexus:android-quality-check` and `d3nexus:ios-quality-check` with manifests
  `android-quality.json` and `ios-quality.json`. Every fixture manifest must pass its stack
  validator before the loop is reached: `coverage` is `{"command": [...], "threshold": 0.0}`,
  Python, Android and iOS manifests define `architecture`, and web manifests define `type_check`,
  `lint`, `test_unit` and `test_e2e` (`validate_python_quality.py` `L169-L180`,
  `validate_web_quality.py` `L37-L38`).

## Definition of Done

- [x] In profiles `pr` and `epic` no capability runs once a heavy capability is reached after a failure, in the generic loop and in the web loop (V2, V5) — exit 0, 23 passed
- [x] Skipped capabilities are `BLOCKED` with `skipped_after_failure` naming the first failed capability (V2, V5) — exit 0, 23 passed
- [x] `--no-fail-fast`, `release` and `scheduled` run every capability (V2, V5) — exit 0, 23 passed
- [x] Android- and iOS-shaped manifests follow the same rule (V2, V5) — exit 0, 23 passed
- [x] Web capabilities are planned and reported as individual steps and a capability that cannot start closes its step (V2, V5) — exit 0, 23 passed
- [x] All nine assigned scenarios pass with JUnit XML at `build/test-results/g4t_task_05.xml` (V5) — exit 0, 23 passed, 0 failed
- [x] Runner, web provider, semaphore and telemetry suites pass (V3) — exit 0, 15 unittest OK, 76 pytest passed
- [x] `ruff`, `ruff format --check` and `mypy` pass for the Allowed files (V4) — exit 0, 9 source files clean

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/gate4_throughput/task_01_restore_green_baseline.md).

## References & Rollback

- Reference HLD: [gate4_throughput.md](../../epic/gate4_throughput/gate4_throughput.md)
- Rollback: revert `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `skills/quality_check/resources/scripts/_provider_manifest_common.py` and `skills/web-quality-check/resources/scripts/validate_web_quality.py`, delete `tests/test_g4t_fail_fast_and_web_steps.py`.

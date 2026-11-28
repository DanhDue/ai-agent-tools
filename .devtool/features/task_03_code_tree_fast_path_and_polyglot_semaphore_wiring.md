---
id: "task_03_code_tree_fast_path_and_polyglot_semaphore_wiring"
status: "todo"
priority: "high"
assignee: null
epic: "gate4_fast_path_and_host_semaphore"
dueDate: null
created: "2026-11-28T14:26:30+07:00"
modified: "2026-11-28T14:26:30+07:00"
completedAt: null
labels: ["architecture", "concurrency", "contract", "gate4"]
order: "a03"
review_tier: "full"
---

# Task 03: Receipt-Backed Code-Tree Equivalence Fast-Path and Polyglot Runner Semaphore Wiring

Epic: [gate4_fast_path_and_host_semaphore](gate4_fast_path_and_host_semaphore.md)

## Requirement Analysis

Wire `_host_heavy_semaphore.acquire_heavy_capability_slot` into `verify_polyglot_registry.py` (`_run_capability_subprocess`) and `validate_web_quality.py` (`run_capabilities`) with live `waiting_for_host_slot` heartbeat updates; extend `verify_polyglot_registry.py` to record `verified_code_sha` and `code_tree_sha` in `build/quality/gate4_receipt.json` and expose `--rebind-if-code-unchanged` (`rebind_gate4_receipt_if_code_unchanged`); wire `lifecycle_runner.py::step_cross_model_review()` to use the `< 2s` code-tree equivalence fast-path when zero non-`.devtool/`/`docs/` files changed; and verify the cross-unit `.vscode/settings.json` restore -> clean `git status --porcelain -uno` -> fast-path receipt re-bind pipeline (`#0021`, `#0026`, `#2028`, `#2035`, `[SE-01]`).

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/web-quality-check/resources/scripts/validate_web_quality.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_gfhs_fast_path_and_runner.py` (new)

Read-only context:
- `.devtool/epic/gate4_fast_path_and_host_semaphore/gate4_fast_path_and_host_semaphore.md`
- `.devtool/epic/gate4_fast_path_and_host_semaphore/bdd_scenarios.md`
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_polyglot_gate4.py`
- `tests/test_web_quality_provider.py`
- `tests/test_lifecycle_runner.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:quality_check`, and `d3nexus:python-quality-check`.
- Computing `code_tree_sha` from `git ls-tree -r -z <ref>` excluding `.devtool/` and `docs/` guarantees cryptographic blob-level equivalence of every source, test, build, schema, and configuration file while permitting fast (`< 2s`) receipt re-binding across `review_results.md` and documentation commits.
- Wrapping subprocess execution in `acquire_heavy_capability_slot` inside both `verify_polyglot_registry.py` and `validate_web_quality.py` ensures Rust/Python/Flutter/Android/iOS and Web suites contend fairly on the exact same `K=2` host lock pool while emitting `waiting_for_host_slot=True` heartbeats to `quality_active.json`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`L280-L520`, `L897-L1095`, `L1161-L1375`, `L1550-L1787`): add `waiting_for_host_slot: bool = False` support on `coordinator.emit_heartbeat()`, wrap heavy capabilities in `acquire_heavy_capability_slot()` inside `_run_capability_subprocess()` (passing `registry_data` / `manifest_data` slot config down through `execute_provider` and `_execute_web_provider`), add `compute_code_tree_fingerprint()`, write `verified_code_sha` + `code_tree_sha` into `gate4_receipt.json`, add `rebind_gate4_receipt_if_code_unchanged()`, and add `--rebind-if-code-unchanged` CLI flag in `main()`.
  - `skills/web-quality-check/resources/scripts/validate_web_quality.py` (`L267-L470`): accept optional `host_slot_count: int | None = None` on `run_capabilities()` (defaulting via `resolve_heavy_slot_count()`), wrapping heavy capabilities (`is_heavy_capability(cap_name, config)`) in `acquire_heavy_capability_slot()` with `proc_hooks["is_aborted"]` and optional `proc_hooks.get("on_wait_tick")`.
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`L3868-L4060`): add `_try_fast_path_gate4_rebind()` (verifying `run_external_review.py check --epic-dir <slug>`, `audit_epic.py --epic-dir <slug> --base <base_ref>`, and `verify_polyglot_registry.py --rebind-if-code-unchanged`) and invoke it in `step_cross_model_review()` on `AUTO_PASS_CLEAN` (and post-convergence when code tree is unchanged), falling back to `self.run_gate4()` whenever ineligible.
  - `tests/test_gfhs_fast_path_and_runner.py` (new): Tier A + Tier C1 tests covering `GFHS-HP-04`, `GFHS-EC-04`, `GFHS-ST-02`, `GFHS-ST-03`, `GFHS-ST-04`, `GFHS-AR-02`, `GFHS-FR-04`.
- **Downstream Callers**: `tests/test_polyglot_gate4.py`, `tests/test_slqr_receipt_coverage_and_scaffolder.py`, `tests/test_web_quality_provider.py`, `tests/test_rsdh_heartbeat_quality.py`, `tests/test_lifecycle_runner.py`, `tests/test_urc_lifecycle_runner_review_config.py`.
- **Cross-Platform Bridges**: None.
- **Target Coverage Threshold**: >= 90% across fast-path re-binding, heartbeat slot wait integration, and `lifecycle_runner.py` `step_cross_model_review` branching.

### BDD SCENARIOS

Covers: GFHS-HP-04, GFHS-EC-04, GFHS-ST-02, GFHS-ST-03, GFHS-ST-04, GFHS-AR-02, GFHS-FR-04

```gherkin
Scenario: [GFHS-HP-04] [Tier C - Integration] verify_polyglot_registry writes code_tree_sha and lifecycle_runner skips redundant Gate 4 on AUTO_PASS_CLEAN
Given a git repository where verify_polyglot_registry.py --profile epic --execute passed on SHA_1 (writing gate4_receipt.json with repository_sha, verified_code_sha, and code_tree_sha)
When lifecycle_runner.py::step_cross_model_review() commits only ".devtool/epic/<slug>/review_results.md" at SHA_2 with triage action "AUTO_PASS_CLEAN"
Then step_cross_model_review() verifies review_results.md and audit_epic.py, re-binds gate4_receipt.json repository_sha to SHA_2 (preserving verified_code_sha=SHA_1), invokes run_gate4() 0 additional times, and transitions state to "awaiting_finish"

Scenario: [GFHS-EC-04] [Tier C - Integration] Multi-commit .devtool and docs chain re-binds idempotently while preserving original verified_code_sha
Given a valid gate4_receipt.json written at SHA_1 with verified_code_sha=SHA_1
When commit SHA_2 modifies ".devtool/epic/demo/review_results.md" and commit SHA_3 modifies "docs/architecture/notes.md", and --rebind-if-code-unchanged runs at SHA_2 and again at SHA_3
Then both re-bind calls exit 0, setting repository_sha=SHA_3 and rebound_from_sha=SHA_2 while keeping verified_code_sha=SHA_1 and the original code_tree_sha intact

Scenario: [GFHS-ST-02] [Tier C - Integration] Source-file fix during Cross-Model Review invalidates code-tree equivalence and forces a full Gate 4 run
Given a passing gate4_receipt.json at SHA_1 followed by a review-fixer commit SHA_2 modifying "src/app.py" and ".devtool/epic/demo/review_results.md"
When verify_polyglot_registry.py --rebind-if-code-unchanged and lifecycle_runner.py evaluate SHA_2
Then --rebind-if-code-unchanged exits 1 with status "REBIND_INELIGIBLE" without mutating gate4_receipt.json, and lifecycle_runner.py executes full run_gate4() once on SHA_2

Scenario: [GFHS-ST-03] [Tier C - Integration] Benign window.title mutation during review restores clean working tree so immediate Unit 1 receipt re-bind succeeds
Given a repository with a tracked ".vscode/settings.json" and a valid gate4_receipt.json at SHA_1
When run_external_review.py runs a PASS round during which a background hook rewrites "window.title" in ".vscode/settings.json", commits ".devtool/epic/demo/review_results.md" at SHA_2, and verify_polyglot_registry.py --rebind-if-code-unchanged runs immediately on SHA_2
Then ".vscode/settings.json" matches before_vscode_settings byte-for-byte, "git status --porcelain -uall" is empty, and --rebind-if-code-unchanged exits 0 updating gate4_receipt.json repository_sha to SHA_2

Scenario: [GFHS-ST-04] [Tier C - Integration] Queued polyglot provider refreshes quality_active.json heartbeat while waiting for a busy host heavy slot
Given slot_count=1 where heavy_quality_slot_1.lock is held by an external process for 0.60 seconds and heartbeat_interval=0.15 seconds
When verify_polyglot_registry.py executes a heavy "test" capability on a synthetic provider manifest
Then coordinator heartbeats update quality_active.json at least once with waiting_for_host_slot=True before the lock releases, and the capability subsequently acquires slot 1 and completes with status "PASS"

Scenario: [GFHS-AR-02] [Tier C - Integration] validate_web_quality shares the host flock pool across peer processes while nested child executions avoid self-deadlock at K=1
Given slot_count=1 in a shared D3NEXUS_LOCK_DIR
When peer verify_polyglot_registry.py and validate_web_quality.run_capabilities() processes contend concurrently, AND an outer verify_polyglot_registry.py (host_heavy_concurrency=1) spawns a "test" subprocess that invokes a nested heavy provider inheriting D3NEXUS_HEAVY_SLOT_HELD="1"
Then peer processes serialize strictly without overlapping in the critical section, while the nested child provider reuses the outer held slot and completes in under 2.0 seconds without deadlocking

Scenario: [GFHS-FR-04] [Tier C - Integration] --rebind-if-code-unchanged fails closed on dirty tracked files, non-ignored untracked test files, base_ref mismatch, or corrupt receipt
Given a repository with a passing gate4_receipt.json at SHA_1 and a ".devtool/epic/demo/review_results.md" commit at SHA_2
When --rebind-if-code-unchanged runs with either (a) an uncommitted edit to a tracked file, (b) an untracked "tests/test_rogue.py" file, (c) a mismatched --base-ref, or (d) corrupt JSON in gate4_receipt.json
Then all four invocations exit 1 without mutating a valid receipt or forging a PASS verdict
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_fast_path_and_runner.py::test_gfhs_hp_04_receipt_code_tree_sha_and_runner_fast_path` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_fast_path_and_runner.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_polyglot_gate4.py tests/test_slqr_receipt_coverage_and_scaffolder.py tests/test_web_quality_provider.py tests/test_rsdh_heartbeat_quality.py tests/test_urc_lifecycle_runner_review_config.py && python3 -m unittest tests/test_lifecycle_runner.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/validate_web_quality.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_gfhs_fast_path_and_runner.py && ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/validate_web_quality.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_gfhs_fast_path_and_runner.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_gfhs_fast_path_and_runner.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_fast_path_and_runner.py --junitxml=build/test-results/gfhs_task_03.xml` | exit 0; results build/test-results/gfhs_task_03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`verify_polyglot_registry.py` `L897-L1095`, `L1581-L1603`; `validate_web_quality.py` `L267-L470`; `lifecycle_runner.py` `L3092-L3099`, `L3935-L3942`)**: `verify_polyglot_execution()` writes `gate4_receipt.json` without `verified_code_sha` or `code_tree_sha`; `lifecycle_runner.py::step_cross_model_review()` unconditionally invokes `self.run_gate4()` on `AUTO_PASS_CLEAN`.
- **New contract**:
  - **Nested Re-Entrancy & Every-Pytest-Entrypoint Isolation**: Whenever `_run_capability_subprocess` (`verify_polyglot_registry.py`) or `run_capabilities` (`validate_web_quality.py`) acquires a host heavy slot (`slot_idx is not None`), inject `D3NEXUS_HEAVY_SLOT_HELD="1"` into the child subprocess environment (`child_env`), so when `.agents/quality/python-quality.json`'s `test` capability launches `python3 -m pytest tests` (even at `K=1`), nested `verify_polyglot_registry.py` / `validate_web_quality.py` calls inside tests inherit `D3NEXUS_HEAVY_SLOT_HELD="1"` and never self-deadlock on the outer slot (combined with `PYTEST_CURRENT_TEST` + `VERIFY_SH_ACTIVE` isolation in `resolve_heavy_slot_count()` from Task 01; isolated contention tests explicitly set `D3NEXUS_LOCK_DIR=str(tmp_path / "locks")` and `env.pop("D3NEXUS_HEAVY_SLOT_HELD", None)` when testing peer contention). If `HeavySlotAbortedError` is raised while waiting for a slot, return `"FAIL"`, `f"{cap_name}: aborted by signal"`, `cap_duration` cleanly.
  - `compute_code_tree_fingerprint(repo_root: Path, ref: str = "HEAD") -> str`: executes `git -C <repo_root> ls-tree -r -z <ref>`, parses `<meta>\t<path>` entries, excludes paths starting with `".devtool/"` or `"docs/"`, sorts remaining entries deterministically, and returns SHA-256 hex digest.
  - **Full Porcelain Cleanliness (`-uall`)**: `rebind_gate4_receipt_if_code_unchanged` runs `git -C <repo_root> status --porcelain -uall` and rejects any output line whose path does not start with `".devtool/state/"` (matching `lifecycle_runner.py:L3092-L3099` and rejecting non-ignored untracked files such as `tests/test_rogue.py`, not merely `-uno` tracked edits!).
  - `verify_polyglot_registry.py` CLI: `registry_file` becomes `nargs="?"` (default `".agents/quality/check_quality.json"`) when `--rebind-if-code-unchanged` is passed (preserving positional `registry_file` compatibility for all existing callers). When `--rebind-if-code-unchanged` is passed, runs `rebind_gate4_receipt_if_code_unchanged(repo_root, profile=args.profile, base_ref=args.base_ref, target_sha=sha)`, prints JSON (or `GATE_PASS: gate4_receipt_rebound` under `--compact`), and exits `0` on `PASS` or `1` on `REBIND_INELIGIBLE`.
  - In `lifecycle_runner.py`: `_try_fast_path_gate4_rebind()` runs ONLY when a valid `gate4_receipt.json` already exists on disk (when absent in mock-based `test_lifecycle_runner.py` unit tests, it returns `False` and falls through to `self.run_gate4()`). When `gate4_receipt.json` exists and `rebind_gate4_receipt_if_code_unchanged` + `run_external_review.py check` + `audit_epic.py` all exit `0`, `_try_fast_path_gate4_rebind()` returns `True` and `step_cross_model_review` transitions to `StageName.AWAITING_FINISH` without calling `self.run_gate4()`.

## Definition of Done

- [ ] `verify_polyglot_registry.py` writes `verified_code_sha` and `code_tree_sha` into `gate4_receipt.json` and implements `rebind_gate4_receipt_if_code_unchanged` / `--rebind-if-code-unchanged` failing closed on code/test commits, dirty tracked edits, and non-ignored untracked files (`git status --porcelain -uall`) (V2, V3, V5)
- [ ] `verify_polyglot_registry.py` and `validate_web_quality.py` share `_host_heavy_semaphore` around heavy capabilities, propagate `D3NEXUS_HEAVY_SLOT_HELD="1"` to prevent nested `K=1` self-deadlock, and emit live `waiting_for_host_slot=True` heartbeats in `quality_active.json` (V2, V3, V5)
- [ ] `lifecycle_runner.py::step_cross_model_review()` skips redundant `run_gate4()` via `_try_fast_path_gate4_rebind()` on unchanged code trees while falling back to `run_gate4()` when code changed or receipt is absent (V2, V3, V5)
- [ ] Cross-unit scenario `GFHS-ST-03` verifies that after a benign `"window.title"`-only mutation during `run_external_review.py`, `.vscode/settings.json` is restored, `git status --porcelain -uall` is empty, and `--rebind-if-code-unchanged` succeeds; all 7 assigned scenarios pass with JUnit XML at `build/test-results/gfhs_task_03.xml` (V2, V5)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed Python files (V4)

## Dependencies & Blockers

- Blocked by [Task 01](task_01_host_heavy_semaphore_schemas_and_wave_estimator.md), [Task 02](task_02_slot_window_title_and_review_vscode_restore.md)

## References & Rollback

- Reference HLD: [gate4_fast_path_and_host_semaphore.md](gate4_fast_path_and_host_semaphore.md)
- Rollback: Revert changes to `verify_polyglot_registry.py`, `validate_web_quality.py`, and `lifecycle_runner.py`, and delete `tests/test_gfhs_fast_path_and_runner.py`.

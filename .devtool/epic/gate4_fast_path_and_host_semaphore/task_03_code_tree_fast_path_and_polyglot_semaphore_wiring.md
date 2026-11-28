---
id: "task_03_code_tree_fast_path_and_polyglot_semaphore_wiring"
status: "done"
priority: "high"
assignee: null
epic: "gate4_fast_path_and_host_semaphore"
dueDate: null
created: "2026-11-28T14:26:30+07:00"
modified: "2026-11-28T09:03:34Z"
completedAt: "2026-11-28T09:03:34Z"
labels: ["architecture", "concurrency", "contract", "gate4"]
order: "a03"
review_tier: "full"
---

# Task 03: Receipt-Backed Code-Tree Equivalence Fast-Path and Polyglot Runner Semaphore Wiring

Epic: [gate4_fast_path_and_host_semaphore](gate4_fast_path_and_host_semaphore.md)

## Requirement Analysis

Wire `_host_heavy_semaphore.acquire_heavy_capability_slot` into `verify_polyglot_registry.py` (`_run_capability_subprocess`) and `validate_web_quality.py` (`run_capabilities`) with `D3NEXUS_HEAVY_SLOT_HELD_DIR` re-entrancy and live `waiting_for_host_slot` heartbeat updates; extend `verify_polyglot_registry.py` to record `verified_code_sha`, `code_tree_sha` (excluding only `REBIND_ALLOWED_METADATA_PATTERNS` review/ledger/docs paths), `base_sha`, `merge_base_sha`, and `gate4_complete` (`--mark-gate4-complete`) in `build/quality/gate4_receipt.json` and expose `--rebind-if-code-unchanged` (`rebind_gate4_receipt_if_code_unchanged`); wire `lifecycle_runner.py` (`_build_gate4_verifier_prompt`, `run_gate4`, and `step_cross_model_review`) to generate and certify complete Gate 4 receipts before `sync_gate_ledger(4)` and use the `< 2s` code-tree equivalence fast-path when only allowed metadata files changed; and verify the cross-unit `.vscode/settings.json` restore -> clean `git status --porcelain -uall` -> fast-path receipt re-bind pipeline (`#0021`, `#0026`, `#2028`, `#2035`, `[SE-01]`).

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
- Computing `code_tree_sha` from `git ls-tree -r -z <ref>` excluding only `REBIND_ALLOWED_METADATA_PATTERNS` (archival review, ledger, runtime state/logs, and `docs/` outside `docs/superpowers/`) guarantees cryptographic blob-level equivalence of every source, test, build, schema, configuration, BDD scenario, HLD, and task contract file while permitting fast (`< 2s`) receipt re-binding across `review_results.md` and documentation commits on a clean `git status --porcelain -uall` tree.
- Wrapping subprocess execution in `acquire_heavy_capability_slot` inside both `verify_polyglot_registry.py` and `validate_web_quality.py` ensures Rust/Python/Flutter/Android/iOS and Web suites contend fairly on the exact same `K=2` host lock pool while emitting `waiting_for_host_slot=True` heartbeats to `quality_active.json`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`L280-L520`, `L897-L1095`, `L1161-L1375`, `L1550-L1787`): add `waiting_for_host_slot: bool = False` support on `coordinator.emit_heartbeat()`, wrap heavy capabilities in `acquire_heavy_capability_slot()` inside `_run_capability_subprocess()` (exporting `D3NEXUS_HEAVY_SLOT_HELD_DIR=str(resolved_lock_dir.resolve())` in spawned child env), add `_is_rebind_allowed_metadata_path()`, `compute_code_tree_fingerprint()`, and `_resolve_base_and_merge_base()`, write `verified_code_sha`, `code_tree_sha`, `base_sha`, `merge_base_sha`, and `gate4_complete: False` into `gate4_receipt.json`, add `mark_gate4_complete_on_receipt()` (`--mark-gate4-complete`) and `rebind_gate4_receipt_if_code_unchanged()` (`--rebind-if-code-unchanged`).
  - `skills/web-quality-check/resources/scripts/validate_web_quality.py` (`L267-L470`): accept optional `host_slot_count: int | None = None` on `run_capabilities()` (defaulting via `resolve_heavy_slot_count()`), wrapping heavy capabilities (`is_heavy_capability(cap_name, config)`) in `acquire_heavy_capability_slot()` with `D3NEXUS_HEAVY_SLOT_HELD_DIR`, `proc_hooks["is_aborted"]`, and optional `proc_hooks.get("on_wait_tick")`.
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`L3010-L3140`, `L3868-L4060`): call `verify_polyglot_registry.py --mark-gate4-complete` at the end of `run_gate4()` once integration, BDD traceability, `audit_epic.py`, and provider checks all pass; add `_try_fast_path_gate4_rebind()` (`run_external_review.py check` + `audit_epic.py` + `verify_polyglot_registry.py --rebind-if-code-unchanged`) and invoke it in `step_cross_model_review()` on `AUTO_PASS_CLEAN` (and post-convergence when code tree is unchanged), falling back to `self.run_gate4()` whenever ineligible.
  - `tests/test_gfhs_fast_path_and_runner.py` (new): Tier A + Tier C1 tests covering `GFHS-HP-04`, `GFHS-EC-04`, `GFHS-ST-02`, `GFHS-ST-03`, `GFHS-ST-04`, `GFHS-AR-02`, `GFHS-FR-04`.
- **Downstream Callers**: `tests/test_polyglot_gate4.py`, `tests/test_slqr_receipt_coverage_and_scaffolder.py`, `tests/test_web_quality_provider.py`, `tests/test_rsdh_heartbeat_quality.py`, `tests/test_lifecycle_runner.py`, `tests/test_urc_lifecycle_runner_review_config.py`.
- **Cross-Platform Bridges**: None.
- **Target Coverage Threshold**: >= 90% across fast-path re-binding, heartbeat slot wait integration, and `lifecycle_runner.py` `step_cross_model_review` branching.

### BDD SCENARIOS

Covers: GFHS-HP-04, GFHS-EC-04, GFHS-ST-02, GFHS-ST-03, GFHS-ST-04, GFHS-AR-02, GFHS-FR-04

```gherkin
Scenario: [GFHS-HP-04] [Tier C - Integration] Complete Gate 4 receipt certification (--mark-gate4-complete) enables lifecycle_runner to skip redundant Gate 4 on AUTO_PASS_CLEAN while provider-only receipts remain ineligible
Given a git repository with ".agents/quality/check_quality.json" where _build_gate4_verifier_prompt() emits "verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute", verify_polyglot_registry.py writes gate4_receipt.json on SHA_1 with gate4_complete=False, and run_gate4() stamps mark_gate4_complete_on_receipt(SHA_1, base_branch) BEFORE sync_gate_ledger(4) (setting gate4_complete=True)
When lifecycle_runner.py::step_cross_model_review() commits only ".devtool/epic/<slug>/review_results.md" at SHA_2 with triage action "AUTO_PASS_CLEAN"
Then --rebind-if-code-unchanged rejects any receipt where gate4_complete is False (e.g. provider PASS followed by integration/BDD failure), and once gate4_complete is True, step_cross_model_review() verifies review_results.md and audit_epic.py, re-binds gate4_receipt.json repository_sha to SHA_2 (preserving verified_code_sha=SHA_1), invokes run_gate4() 0 additional times, and transitions state to "awaiting_finish"

Scenario: [GFHS-EC-04] [Tier C - Integration] Multi-commit .devtool and docs chain re-binds idempotently while preserving original verified_code_sha
Given a complete gate4_receipt.json (gate4_complete=True) written at SHA_1 with verified_code_sha=SHA_1
When commit SHA_2 modifies ".devtool/epic/demo/review_results.md" and commit SHA_3 modifies "docs/architecture/notes.md", and --rebind-if-code-unchanged runs at SHA_2 and again at SHA_3
Then both re-bind calls exit 0, setting repository_sha=SHA_3 and rebound_from_sha=SHA_2 while keeping verified_code_sha=SHA_1 and the original code_tree_sha intact

Scenario: [GFHS-ST-02] [Tier C - Integration] Source-file fix or epic BDD/task contract amendment invalidates code-tree equivalence and forces a full Gate 4 run
Given a complete gate4_receipt.json (gate4_complete=True) at SHA_1
When either (a) a review-fixer commit SHA_2 modifies "src/app.py" or (b) a commit SHA_2 modifies ".devtool/epic/demo/bdd_scenarios.md" (or "task_01.md")
Then in both cases --rebind-if-code-unchanged exits 1 with status "REBIND_INELIGIBLE" without mutating gate4_receipt.json, and lifecycle_runner.py executes full run_gate4() once on SHA_2

Scenario: [GFHS-ST-03] [Tier C - Integration] Benign window.title mutation during review restores clean working tree so immediate Unit 1 receipt re-bind succeeds
Given a repository with a tracked ".vscode/settings.json" and a complete gate4_receipt.json (gate4_complete=True) at SHA_1
When run_external_review.py runs a PASS round during which a background hook rewrites "window.title" in ".vscode/settings.json", commits ".devtool/epic/demo/review_results.md" at SHA_2, and verify_polyglot_registry.py --rebind-if-code-unchanged runs immediately on SHA_2
Then ".vscode/settings.json" matches before_vscode_settings byte-for-byte, "git status --porcelain -uall" is empty, and --rebind-if-code-unchanged exits 0 updating gate4_receipt.json repository_sha to SHA_2

Scenario: [GFHS-ST-04] [Tier C - Integration] Queued polyglot provider refreshes quality_active.json heartbeat while waiting for a busy host heavy slot
Given slot_count=1 where heavy_quality_slot_1.lock is held by an external process for 0.60 seconds and heartbeat_interval=0.15 seconds
When verify_polyglot_registry.py executes a heavy "test" capability on a synthetic provider manifest
Then coordinator heartbeats update quality_active.json at least once with waiting_for_host_slot=True before the lock releases, and the capability subsequently acquires slot 1 and completes with status "PASS"

Scenario: [GFHS-AR-02] [Tier C - Integration] validate_web_quality shares the host flock pool across peer processes while nested child executions avoid self-deadlock at K=1 even with explicit D3NEXUS_LOCK_DIR
Given slot_count=1 in an explicit shared D3NEXUS_LOCK_DIR
When peer verify_polyglot_registry.py and validate_web_quality.run_capabilities() processes contend concurrently, AND an outer verify_polyglot_registry.py (host_heavy_concurrency=1, D3NEXUS_LOCK_DIR=<shared_dir>) spawns a "test" subprocess that invokes a nested heavy provider inheriting both D3NEXUS_LOCK_DIR=<shared_dir> and D3NEXUS_HEAVY_SLOT_HELD_DIR=<resolved_shared_dir>
Then peer processes serialize strictly without overlapping in the critical section, while the nested child provider detects matching D3NEXUS_HEAVY_SLOT_HELD_DIR, bypasses re-acquisition, and completes in under 2.0 seconds without deadlocking

Scenario: [GFHS-FR-04] [Tier C - Integration] --rebind-if-code-unchanged fails closed on dirty tracked files, non-ignored untracked test files, advanced base_ref commit, base_ref mismatch, or corrupt receipt
Given a repository with a complete gate4_receipt.json (gate4_complete=True) at SHA_1 and a ".devtool/epic/demo/review_results.md" commit at SHA_2
When --rebind-if-code-unchanged runs with either (a) an uncommitted edit to a tracked file, (b) an untracked "tests/test_rogue.py" file, (c) base_ref ("develop") advanced to a new commit changing base_sha/merge_base_sha, (d) a mismatched --base-ref name, or (e) corrupt JSON in gate4_receipt.json
Then all five invocations exit 1 without mutating a valid receipt or forging a PASS verdict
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

- **Source (`verify_polyglot_registry.py` `L897-L1095`, `L1581-L1603`; `validate_web_quality.py` `L267-L470`; `lifecycle_runner.py` `L3013-L3135`, `L3935-L3942`)**: `verify_polyglot_execution()` writes `gate4_receipt.json` independently of integration/BDD/audit checks without `verified_code_sha`, `code_tree_sha`, `base_sha`, `merge_base_sha`, or `gate4_complete`; `lifecycle_runner.py::step_cross_model_review()` unconditionally invokes `self.run_gate4()` on `AUTO_PASS_CLEAN`.
- **New contract**:
  - **Lock-Directory-Scoped Re-Entrancy (`D3NEXUS_HEAVY_SLOT_HELD_DIR`) & Every-Pytest-Entrypoint Isolation**: Whenever `_run_capability_subprocess` (`verify_polyglot_registry.py`) or `run_capabilities` (`validate_web_quality.py`) acquires a host heavy slot (`slot_idx is not None`), export `D3NEXUS_HEAVY_SLOT_HELD_DIR=str(resolved_lock_dir.resolve())` into the child subprocess environment (`child_env`), so nested child provider runs sharing the same lock directory (even when `D3NEXUS_LOCK_DIR` is explicitly set in `GFHS-AR-02` at `K=1`) detect matching `D3NEXUS_HEAVY_SLOT_HELD_DIR` and never self-deadlock, while inner tests specifying a distinct `D3NEXUS_LOCK_DIR` test real contention. If `HeavySlotAbortedError` is raised while waiting for a slot, return `"FAIL"`, `f"{cap_name}: aborted by signal"`, `cap_duration` cleanly.
  - **Narrow `REBIND_ALLOWED_METADATA_PATTERNS` & `compute_code_tree_fingerprint(repo_root: Path, ref: str = "HEAD") -> str`**: `_is_rebind_allowed_metadata_path(rel_path: str) -> bool` returns `True` ONLY for archival review/ledger/docs paths: `.devtool/epic/<slug>/review_results.md`, `.devtool/epic/<slug>/principal_review.md`, `.devtool/epic/<slug>/fix_plan_round*.md`, `.devtool/GATE_LEDGER.md`, `.devtool/PROJECT_LEDGER.md`, `.devtool/state/*`, `.devtool/logs/*`, and `docs/*` (excluding `docs/superpowers/*`). Grading and contract files (`bdd_scenarios.md`, `<epic_dir>.md`, `task_*.md`, `.devtool/features/*`, `manual_smoke_checklist.md`) return `False` and remain hashed inside `code_tree_sha`!
  - **Complete Gate 4 Certification (`gate4_complete`) & Resolved Base Commit Binding (`base_sha`, `merge_base_sha`)**: Provider execution (`verify_polyglot_execution`) writes `gate4_receipt.json` with `"gate4_complete": False`, `"verified_code_sha": repository_sha`, `"code_tree_sha": ...`, `"base_ref": base_ref`, `"base_sha": ...`, and `"merge_base_sha": ...` (via `_resolve_base_and_merge_base`). `mark_gate4_complete_on_receipt` (`--mark-gate4-complete`) verifies an existing `PASS` receipt matches `HEAD` on a clean `git status --porcelain -uall` tree and sets `"gate4_complete": True` (invoked at the end of `lifecycle_runner.py::run_gate4()` once integration, BDD, `audit_epic.py`, and `@quality_check` all pass).
  - **Full Fail-Closed Validation in `rebind_gate4_receipt_if_code_unchanged`**: Requires `status == "PASS"`, **`gate4_complete is True`**, matching `profile` and `base_ref`, unchanged `(base_sha, merge_base_sha)`, clean `git status --porcelain -uall` (excluding `.devtool/state/`), `is_ancestor(verified_code_sha, head_sha)`, every path in `git diff --name-only <verified_code_sha>..HEAD` satisfying `_is_rebind_allowed_metadata_path(p)`, and `compute_code_tree_fingerprint(repo_root, head_sha) == receipt["code_tree_sha"]`.
  - `verify_polyglot_registry.py` CLI: `registry_file` becomes `nargs="?"` (default `".agents/quality/check_quality.json"`) when `--mark-gate4-complete` or `--rebind-if-code-unchanged` is passed.
  - In `lifecycle_runner.py`:
    1. In `_build_gate4_verifier_prompt()` (`L3013-L3035`): when `(self.root / ".agents/quality/check_quality.json").is_file()`, step 5 emits `5. python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --base-ref {self.config.base_branch}` and instructs reporting `"quality_check_report": "build/quality/gate4_receipt.json"` (keeping `5. bash scripts/verify.sh --quiet` as the fallback when `.agents/quality/check_quality.json` does not exist in `self.root` so existing synthetic mock tests in `tests/test_lifecycle_runner.py` continue to pass unchanged!).
    2. In `run_gate4()` (`L3129-L3136`): once `candidate_sha`, `clean_tree`, `audit_exit`, `failures`, and `_validate_gate4_report` all pass (`if not reasons:`), if `(self.root / "build/quality/gate4_receipt.json").is_file()`, invoke `mark_gate4_complete_on_receipt(self.root, sha=candidate_sha, base_ref=self.config.base_branch)` **BEFORE** `self.sync_gate_ledger(4, ...)` (so `sync_gate_ledger` never dirties `.devtool/GATE_LEDGER.md` prior to `--mark-gate4-complete`'s clean-tree check!).
    3. `_try_fast_path_gate4_rebind()` runs ONLY when a complete `gate4_receipt.json` (`gate4_complete is True`) exists on disk and `rebind_gate4_receipt_if_code_unchanged` + `run_external_review.py check` + `audit_epic.py` all exit `0`, recording `self.state.last_commit_sha = head_sha`, `self.sync_gate_ledger(4, ...)`, and transitioning `step_cross_model_review` to `StageName.AWAITING_FINISH` without calling `self.run_gate4()`.

## Definition of Done

- [x] `verify_polyglot_registry.py` writes `verified_code_sha`, `code_tree_sha`, `base_sha`, `merge_base_sha`, and `gate4_complete: False` into `gate4_receipt.json`, exposes `--mark-gate4-complete` (`gate4_complete: True`), and implements `--rebind-if-code-unchanged` failing closed on `gate4_complete != True`, `bdd_scenarios.md`/`task_*.md`/code commits, `base_ref` movement, dirty tracked edits, and untracked files (`git status --porcelain -uall`) (V2, V3, V5) — exit 0, 9 passed (V2/V5), regression suite PASS (V3)
- [x] `verify_polyglot_registry.py` and `validate_web_quality.py` share `_host_heavy_semaphore` around heavy capabilities, propagate `D3NEXUS_HEAVY_SLOT_HELD_DIR` to prevent nested `K=1` self-deadlock even with explicit `D3NEXUS_LOCK_DIR`, and emit live `waiting_for_host_slot=True` heartbeats in `quality_active.json` (V2, V3, V5) — exit 0, 9 passed (V2/V5), regression suite PASS (V3)
- [x] `lifecycle_runner.py::step_cross_model_review()` skips redundant `run_gate4()` via `_try_fast_path_gate4_rebind()` on unchanged code trees while falling back to `run_gate4()` when code changed or receipt is absent (V2, V3, V5) — exit 0, 9 passed (V2/V5), lifecycle regression suite PASS (V3)
- [x] Cross-unit scenario `GFHS-ST-03` verifies that after a benign `"window.title"`-only mutation during `run_external_review.py`, `.vscode/settings.json` is restored, `git status --porcelain -uall` is empty, and `--rebind-if-code-unchanged` succeeds; all 7 assigned scenarios pass with JUnit XML at `build/test-results/gfhs_task_03.xml` (V2, V5) — exit 0, 9 passed, 7/7 BDD scenarios PASS with Tier C JUnit provenance
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed Python files (V4) — exit 0, 0 ruff issues, 4 files formatted, 9 files mypy clean

## Dependencies & Blockers

- Blocked by [Task 01](task_01_host_heavy_semaphore_schemas_and_wave_estimator.md), [Task 02](task_02_slot_window_title_and_review_vscode_restore.md)

## References & Rollback

- Reference HLD: [gate4_fast_path_and_host_semaphore.md](gate4_fast_path_and_host_semaphore.md)
- Rollback: Revert changes to `verify_polyglot_registry.py`, `validate_web_quality.py`, and `lifecycle_runner.py`, and delete `tests/test_gfhs_fast_path_and_runner.py`.

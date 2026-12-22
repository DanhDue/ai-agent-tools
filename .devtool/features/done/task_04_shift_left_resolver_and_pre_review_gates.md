---
id: "task_04_shift_left_resolver_and_pre_review_gates"
status: "done"
priority: "high"
assignee: null
epic: "tierc_provenance_done_gate_and_shift_left_replay"
dueDate: null
created: "2026-12-22T08:10:00+07:00"
modified: "2026-12-22T12:14:02Z"
completedAt: "2026-12-22T12:14:02Z"
labels: ["feature", "security", "architecture"]
order: "a04"
review_tier: "full"
---

# Task 04: Shift-Left Quality Resolver (`relpath`, Audits, Security) & Pre-Review Fast Gates

Epic: [tierc_provenance_done_gate_and_shift_left_replay](../../epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md)

## Requirement Analysis

Resolve seven shift-left quality-resolver and Pre-Review Gate defects (`#2054`, `#2117`, `#2153`, `#2159`, `#2373`, `#2274`, `#2470`; `LCD-3`):

1. **Out-of-wrapper `posixpath.relpath` in `resolve_task_quality_plan.py` (`#2054`)**:
   - In `skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py` (`_rewrite_for_wrapper_dir`, `L619-L627`), when `path` is outside `wrapper_dir`, return `posixpath.relpath(path, wrapper_dir.rstrip("/"))` instead of returning `path` unchanged, so commands like `uv --directory apps/align-worker ruff check ../../scripts/quality/foo.py` execute cleanly and round-trip symmetrically with `check_task_contract._resolve_target_with_wrapper_dir`.
2. **Shift-left `contract_map.json`, `pr_impact`, repo-wide source audits, and `security` in `resolve_task_quality_plan.py` (`#2117`, `#2153`, `#2159`, `#2373`)**:
   - Intersect planned `Allowed files` with `.agents/contract_map.json` domains and emit required contract ack/waiver guidance in the resolved plan (`#2117`).
   - Read `pr_impact` lockstep rules from `.agents/quality/*-quality.json` / `.agents/quality/standards_catalog.json` and emit matching co-change counterpart warnings (`#2153`).
   - Emit task-scoped `TIER-B` rows for manifest-declared repo-wide source audits (`pr_diff_audit`, `anti_stub`, `license`) when `Allowed files` touch scanned roots (`#2159`).
   - Emit a task-scoped `security` `TIER-B` row (scanning `Allowed files` without branch history) whenever the quality manifest declares a `security` capability (`#2373`).
3. **Pre-Review Gate default fast static `epic`-only capabilities, 6-stack schema support & unfiltered downstream test execution (`#2274`, `#2470`, `LCD-3`)**:
   - Add optional top-level `"run_before_review"` (array of declared capability names, inserted after `"proof_keep_globs"` to preserve `tests/test_g4t_capability_cache.py:680`) to all six `skills/*-quality-check/resources/schemas/*-quality.schema.json` files and validate it in `skills/quality_check/resources/scripts/_provider_manifest_common.py::validate_additive_provider_fields` (`L541`, rejecting non-lists, booleans, or undeclared capability names).
   - In `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, add one shared helper `_effective_profile_capabilities(manifest_data, profile, *, include_fast_epic_static=True) -> list[str]` invoked uniformly by `_collect_planned_steps`, `plan_polyglot_execution`, `execute_provider`, `verify_polyglot_execution`, and `_execute_web_provider` (passing a shallow-copied manifest with `profiles[profile]` set to `_effective_profile_capabilities(...)` intersected with `capabilities` into `web_mod.run_capabilities`).
   - Default-enable fast static `epic`-only expansion for `profile == "pr"` (opt-out via `--no-fast-epic-static` so `lifecycle_runner.py`'s existing `--profile pr` call activates automatically): append any capability in `profiles["epic"]` (not in `profiles["pr"]` and not in `manifest_data.get("heavy_capabilities", [])`) that is listed in top-level `"run_before_review"` OR in `FAST_STATIC_EPIC_CAPABILITIES` (`format`, `type_check`, `ui_audit`, `style_audit`, `divergence`, `license`, `anti_stub`, `boundaries`, `security`, `pr_diff_audit`, `contract_diff`).
   - Add `discover_downstream_test_targets(repo_root: Path, changed_files: Sequence[str]) -> list[str]` and run discovered unfiltered pytest targets as a synthetic `downstream_tests` check inside the Python provider's `execute_provider` result during `--profile pr --execute` whenever `pr` lacks an unfiltered pytest run covering the target (treating `-k` or `::` as filtered), aggregating its pass/fail verdict directly into the Pre-Review Gate result (`#2470`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/quality_check/resources/scripts/_provider_manifest_common.py`
- `skills/android-quality-check/resources/schemas/android-quality.schema.json`
- `skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json`
- `skills/ios-quality-check/resources/schemas/ios-quality.schema.json`
- `skills/python-quality-check/resources/schemas/python-quality.schema.json`
- `skills/rust-quality-check/resources/schemas/rust-quality.schema.json`
- `skills/web-quality-check/resources/schemas/web-quality.schema.json`
- `tests/test_tpdr_resolver_and_prereview_integration.py` (new)

Read-only context:
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md`
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/bdd_scenarios.md`
- `tests/test_slqr_quality_plan_resolver.py`
- `tests/test_slqr_receipt_coverage_and_scaffolder.py`
- `tests/test_v142_task_contract_and_dispatch.py`
- `tests/test_g4t_capability_cache.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Default-enabling fast static `epic`-only capabilities on `--profile pr` (with `--no-fast-epic-static` opt-out and `heavy_capabilities` exclusion) ensures Pre-Review catches static style/format/type/security defects without pulling slow builds/e2e suites (`LCD-3`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py` (`1339` lines): `_rewrite_for_wrapper_dir` (`L619-L627`), `format_compact_plan` (`L1226-L1275`), `main` (`L1307-L1339`), plus new `_resolve_contract_map_hits`, new `_resolve_pr_impact_hits`, and new `_collect_audit_and_security_rows`.
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`3998` lines): `execute_provider` (`L2588-L2735`), `verify_polyglot_execution` (`L3302-L3490`), `main` (`L3753-L3960`), plus new `FAST_STATIC_EPIC_CAPABILITIES`, new `_effective_profile_capabilities`, and new `discover_downstream_test_targets`.
  - `skills/quality_check/resources/scripts/_provider_manifest_common.py` (`600+` lines): `validate_additive_provider_fields` (`L541-L600`).
  - `skills/android-quality-check/resources/schemas/android-quality.schema.json` (`354` lines): `proof_keep_globs` (`L171-L185`).
  - `skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json` (`354` lines): `proof_keep_globs` (`L171-L185`).
  - `skills/ios-quality-check/resources/schemas/ios-quality.schema.json` (`349` lines): `proof_keep_globs` (`L171-L185`).
  - `skills/python-quality-check/resources/schemas/python-quality.schema.json` (`388` lines): `proof_keep_globs` (`L180-L195`).
  - `skills/rust-quality-check/resources/schemas/rust-quality.schema.json` (`394` lines): `proof_keep_globs` (`L171-L185`).
  - `skills/web-quality-check/resources/schemas/web-quality.schema.json` (`389` lines): `proof_keep_globs` (`L171-L185`).
- **Downstream Callers**: `tests/test_slqr_quality_plan_resolver.py`, `tests/test_slqr_receipt_coverage_and_scaffolder.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_g4t_capability_cache.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: TPDR-HP-04, TPDR-EC-04, TPDR-ST-04, TPDR-AR-04, TPDR-FR-04

```gherkin
Scenario: [TPDR-HP-04] [Tier C - Integration] resolve_task_quality_plan relativizes out-of-wrapper paths and emits contract_map, pr_impact, source-audit, and security shift-left guidance
Given a temporary git repository with ".agents/quality/python-quality.json" using "uv --directory apps/worker", ".agents/contract_map.json", a "pr_impact" lockstep rule, "anti_stub", "license", and "security" capabilities, and a task touching "scripts/quality/tool.py"
When "resolve_task_quality_plan.py" resolves the task's Allowed files
Then out-of-wrapper paths are rewritten as "../../scripts/quality/tool.py" via "posixpath.relpath", and the resolved plan emits task-scoped "security", source-audit, "contract_map", and "pr_impact" entries

Scenario: [TPDR-EC-04] [Tier C - Integration] Pre-Review Gate runs fast static epic-only capabilities by default and executes unfiltered downstream test targets for changed source files
Given a temporary git repository with a valid ".agents/quality/python-quality.json" (passing "validate_python_quality.py") declaring a top-level "run_before_review" fast static capability only in the "epic" profile and a changed source module "src/auth/cancel.py" covered by "tests/test_cancel_rbac.py" containing a failing test outside any narrow "-k" filter
When "verify_polyglot_registry.py --profile pr --execute" runs without extra flags
Then the fast static "epic"-only capability executes during the default "pr" Pre-Review run, "discover_downstream_test_targets" executes "tests/test_cancel_rbac.py" unfiltered as a synthetic Pre-Review step, and the aggregated Pre-Review verdict is "FAIL" naming the failing downstream test

Scenario: [TPDR-ST-04] [Tier C - Integration] resolve_task_quality_plan surfaces contract_map.json domain hits and pr_impact lockstep counterparts for planned Allowed files
Given a temporary git repository with ".agents/contract_map.json" mapping "src/api/**" and a "pr_impact" lockstep rule pairing "apps/bindings-wasm/src/**" with "apps/web-app/src/wasm/**"
When "resolve_task_quality_plan.py" resolves planned Allowed files touching "src/api/routes.py" and "apps/bindings-wasm/src/lib.rs"
Then the resolved plan reports both the matched "contract_map.json" domain requiring an ack/waiver carrier and the unmatched "pr_impact" lockstep counterpart "apps/web-app/src/wasm/**"

Scenario: [TPDR-AR-04] [Tier C - Integration] Out-of-wrapper relpath never escapes repository root or corrupts in-wrapper targets
Given a temporary git repository with wrapper "--directory apps/align-worker" and Allowed files mixing in-wrapper "apps/align-worker/src/core.py" and sibling "scripts/quality/check.py"
When "resolve_task_quality_plan._rewrite_for_wrapper_dir" and "check_task_contract._resolve_target_with_wrapper_dir" round-trip both paths
Then "apps/align-worker/src/core.py" rewrites to "src/core.py", "scripts/quality/check.py" rewrites to "../../scripts/quality/check.py", and both normalize back to their exact repo-relative paths

Scenario: [TPDR-FR-04] [Tier C - Integration] Pre-Review Gate fails fast when a fast static epic-only capability fails so fixes land before Cross-Model Review
Given a temporary git repository where a fast static "epic"-only capability listed in top-level "run_before_review" exits 1
When "verify_polyglot_registry.py --profile pr --execute" executes without extra flags
Then the aggregated Pre-Review verdict is "FAIL" naming the failing fast static capability before external review starts
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_resolver_and_prereview_integration.py::test_tpdr_hp_04_resolver_relpath_and_shift_left_guidance` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_resolver_and_prereview_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_slqr_quality_plan_resolver.py tests/test_slqr_receipt_coverage_and_scaffolder.py tests/test_v142_task_contract_and_dispatch.py tests/test_g4t_capability_cache.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/_provider_manifest_common.py tests/test_tpdr_resolver_and_prereview_integration.py && ruff format --check skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/_provider_manifest_common.py tests/test_tpdr_resolver_and_prereview_integration.py && mypy skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/_provider_manifest_common.py tests/test_tpdr_resolver_and_prereview_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/tpdr-task-04.xml tests/test_tpdr_resolver_and_prereview_integration.py` | exit 0; results build/test-results/tpdr-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py:619-627`)**:
  - Update `_rewrite_for_wrapper_dir(path, wrapper_dir)` to return `posixpath.relpath(path, wrapper_dir.rstrip("/"))` when `path` is not inside `wrapper_dir`.
  - Add `_resolve_contract_map_hits`, `_resolve_pr_impact_hits`, and `_collect_audit_and_security_rows` and render them cleanly in `format_compact_plan`.
- **Source (`skills/quality_check/resources/scripts/verify_polyglot_registry.py:2588-2735,3302-3490,3753-3960`, `LCD-3`)**:
  - Add `FAST_STATIC_EPIC_CAPABILITIES = frozenset({"format", "type_check", "ui_audit", "style_audit", "divergence", "license", "anti_stub", "boundaries", "security", "pr_diff_audit", "contract_diff"})`, `_effective_profile_capabilities()`, and `--no-fast-epic-static` opt-out (default enabled on `--profile pr`), reading top-level manifest `"run_before_review": [...]` without altering capability command-array schemas.
  - Add `discover_downstream_test_targets(repo_root: Path, changed_files: Sequence[str]) -> list[str]` and run discovered unfiltered pytest files as a synthetic `downstream_tests` Pre-Review step aggregated into the final verdict.

## Definition of Done

- [x] `resolve_task_quality_plan.py` relativizes out-of-wrapper paths via `posixpath.relpath` and emits `contract_map`, `pr_impact`, source-audit, and `security` shift-left items (V2, V3, V5) — exit 0, V2: 15 passed, V3: 150 passed, V5: 15 passed
- [x] `verify_polyglot_registry.py` runs fast static `epic`-only capabilities by default on `--profile pr` (opt-out via `--no-fast-epic-static`), validates top-level `"run_before_review"` across all 6 provider schemas, and executes unfiltered downstream test targets as a synthetic Pre-Review check (V2, V3, V5) — exit 0, V2: 15 passed, V3: 150 passed, V5: 15 passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, 0 errors across 4 Python files

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/tierc_provenance_done_gate_and_shift_left_replay/task_01_tierc_provenance_and_c2_gating.md)

## References & Rollback

- Rollback: revert the Task 04 commit.

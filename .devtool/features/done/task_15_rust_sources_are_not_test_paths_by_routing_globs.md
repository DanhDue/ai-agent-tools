---
id: "task_15_rust_sources_are_not_test_paths_by_routing_globs"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T17:05:00+07:00"
modified: "2026-12-13T10:24:46Z"
completedAt: "2026-12-13T10:24:46Z"
labels: ["quality_gate", "rust", "contract"]
order: "a15"
review_tier: "full"
---

# Task 15: Classify a Rust File as a Test Path by the Built-In Rule Only, Never by a Routing Glob

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

Task 13 measured the proof on a real Rust workspace and got `NOT_PROVEN — passes without the change` with nothing reverted. That workspace lists source globs such as `crates/*/src/**/*.rs` under `test_routing.canonical_test_globs`, because Rust inline tests live in `src/`, so every Rust source file was a test path: the revert set kept all of them, and the existing-test lock would report every production edit as a change to an existing test. This task narrows the one test-path classifier so that a routing glob never classifies a `.rs` file (HLD SE-25). It changes no signature and no caller.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `tests/test_vint_rust_routing_globs_integration.py` (new)
- `tests/test_vint_registry_signals.py` (amend) — Role 1.0 decision of 2026-12-13 (HLD SE-25): routing globs no longer classify `.rs` paths, so the two `.rs` assertions of `test_vint_ec_17_is_test_path_uses_builtin_and_configured_globs` are inverted

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/proof_revert.py`
- `tests/vint_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The lock, the revert set and the `(amend)` design rule all call `is_test_path`, so the rule changes in that one function and the three stay in agreement. Filtering `.rs` paths in each caller is ruled out.
- A `.rs` file that is not a test path already has a defined treatment: the lock compares its trailing test module or locks it whole when it is `unsplittable` (Task 03 steps 5 and 5a), and the Rust revert adapter keeps its trailing test module (Task 05). Routing source files there is what lets the proof revert a Rust production change.
- The rule fails safe: a Rust integration test kept in an unconventional directory is reverted with the code and its row becomes `UNPROVABLE`, which raises `HUMAN_READ_REQUIRED`, never a false `PROVEN`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (2657 lines): `is_test_path` (L2535-L2539); `test_path_globs` (L2518-L2532) and `TriageSurfaceRegistry.is_test_file` (L2241-L2262) are read, not changed.
  - `tests/test_vint_registry_signals.py` (420 lines): `test_vint_ec_17_is_test_path_uses_builtin_and_configured_globs` (L388-L415), the assertions on L412-L413.
  - `tests/test_vint_rust_routing_globs_integration.py` (new).
- **Downstream Callers**:
  - `task_contract.existing_test_modifications` (L1296-L1329): `tests/test_vint_amend_and_test_lock_integration.py`.
  - `proof_revert.compute_revert_set` (L124-L137): `tests/test_vint_proof_revert_integration.py`, `tests/test_vint_prove_classification_integration.py`.
  - `check_task_contract.check_amend` (L304-L330): `tests/test_vint_amend_and_test_lock_integration.py`.
  - `audit_epic.audit_existing_tests` (L312-L329) and the `run_task_checks` SCOPE row, `scope_row` (L729-L767), reach `is_test_path` through `existing_test_modifications`: `tests/test_vint_audit_and_flag_integration.py`, `tests/test_vint_task_checks_integration.py`.
  - The registry's own suites: `tests/test_stack_lifecycle_registry.py`, `tests/test_slqr_registry_and_schemas.py`, `tests/test_plq_task_contract_polyglot.py`, `tests/test_plq_quality_contracts_and_scaffolder.py`, `tests/test_awso_pool_mounts_and_bootstrap.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: a `.rs` path and a non-`.rs` path matched only by a routing glob, a `.rs` path under `tests/`, and a `trailing` and an `unsplittable` source file matched by a routing glob each have a test.

### BDD SCENARIOS

Covers: VINT-EC-18

```gherkin
Scenario: [VINT-EC-18] [Tier C - Integration] A Rust source file matched by a configured test glob stays production code
Given a repository whose rust provider manifest under ".agents/quality/" declares test_routing.canonical_test_globs ["crates/*/src/**/*.rs", "crates/*/tests/**/*.rs"]
And pre-existing files "crates/core/src/price.rs" with one production function followed by one trailing "#[cfg(test)] mod tests", and "crates/core/tests/price_it.rs"
And the epic branch changes one line of the production function in "crates/core/src/price.rs" and one assertion in "crates/core/tests/price_it.rs"
When "compute_revert_set" and "existing_test_modifications" run for the merge base and HEAD
Then the revert paths contain "crates/core/src/price.rs" and the kept paths contain "crates/core/tests/price_it.rs"
And "existing_test_modifications" returns exactly one entry: "crates/core/tests/price_it.rs" with kind "changed-lines"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_rust_routing_globs_integration.py::test_vint_ec_18_rust_source_matched_by_routing_glob_stays_production` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_rust_routing_globs_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_registry_signals.py tests/test_vint_amend_and_test_lock_integration.py tests/test_vint_proof_revert_integration.py tests/test_vint_prove_classification_integration.py tests/test_vint_task_checks_integration.py tests/test_vint_audit_and_flag_integration.py tests/test_stack_lifecycle_registry.py tests/test_slqr_registry_and_schemas.py tests/test_plq_task_contract_polyglot.py tests/test_plq_quality_contracts_and_scaffolder.py tests/test_awso_pool_mounts_and_bootstrap.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_vint_rust_routing_globs_integration.py tests/test_vint_registry_signals.py && ruff format --check skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_vint_rust_routing_globs_integration.py tests/test_vint_registry_signals.py && mypy skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_vint_rust_routing_globs_integration.py tests/test_vint_registry_signals.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-15.xml tests/test_vint_rust_routing_globs_integration.py` | exit 0; results build/test-results/vint-task-15.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`)**: Task 02 delivered the contract "`is_test_path(rel_path: str, routing_globs: Sequence[str] = ()) -> bool` is true when `TriageSurfaceRegistry.is_test_file(rel_path)` is true or `_glob_matches(glob, rel_path)` is true for any glob. Tasks 03 and 05 call it with `test_path_globs(root)`; it is the only definition of a test path in this epic." `TriageSurfaceRegistry.is_test_file` is true for `crates/core/tests/price_it.rs` (a `tests` directory part) and false for `crates/core/src/price.rs`. The two call sites with routing globs are `existing_test_modifications` in `skills/dev-implementation/resources/scripts/task_contract.py` (L1312), which falls through to `split_rust_inline_tests` for a `.rs` path that is not a test path, and `compute_revert_set` in `skills/dev-implementation/resources/scripts/proof_revert.py` (L132); `check_amend` in `skills/dev-implementation/resources/scripts/check_task_contract.py` (L327) is the third caller.
- **New contract (HLD SE-25)**: `is_test_path(rel_path, routing_globs)` ignores `routing_globs` when `rel_path` ends with `.rs`; for such a path it returns `TriageSurfaceRegistry.is_test_file(rel_path)`. Every other path keeps the Task 02 rule. No signature changes; `test_path_globs` is unchanged; no caller changes. Update the docstring of `is_test_path` to name the `.rs` exception.
- **Amended test (`tests/test_vint_registry_signals.py`)**: only `test_vint_ec_17_is_test_path_uses_builtin_and_configured_globs` changes. The assertions `assert registry.is_test_path("qa/deep/case.rs", globs) is True` (L412) and `assert registry.is_test_path("checks/case.rs", globs) is True` (L413) become `is False`, and one assertion is inserted after them: `assert registry.is_test_path("acceptance/case.py", globs) is True`, a non-`.rs` path matched only by the routing glob `acceptance/**`. No other existing line of the file changes.
- **New contract — tests (`tests/test_vint_rust_routing_globs_integration.py`)**: load `_stack_lifecycle_registry`, `task_contract` and `proof_revert` at module top with `support.load_script_module`, and build every repository with `support.make_repo` and `support.commit`; the rust manifest is the file `.agents/quality/rust-quality.json` holding `{"test_routing": {"canonical_test_globs": [...]}}`. Reference `test_path_globs` only through the module object (`registry.test_path_globs`), never with `from ... import test_path_globs`, which pytest would collect as a test. Besides the scenario test, add:
  - a non-`.rs` path matched only by a routing glob is still a test path, through `test_path_globs` of a python manifest declaring `checks/**/*.py` (SE-13 holds);
  - a `.rs` file under a `tests/` directory is a test path with and without routing globs (parametrized);
  - a pre-existing `.rs` file under `crates/core/src/` with a `#[test]` function between two production functions, matched by a routing glob, whose production line changes on the epic branch: `existing_test_modifications` returns it with kind `changed-lines` (locked whole, Task 03 step 5a) and `compute_revert_set` puts it in `revert_paths`.
- Test conventions for this epic: import existing modules at module top and reference behaviour inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-18] [Tier C - Integration]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] A `.rs` source file matched by a routing glob is in the revert paths and its production edit is not reported by the lock, while a `.rs` file under `tests/` stays kept and locked (V1, V2) — V1 exit 1 (1 failed) before the change; V2 exit 0, 14 passed
- [x] A non-`.rs` path matched only by a routing glob is still a test path, and an `unsplittable` `.rs` source file matched by a routing glob is locked whole and reverted (V2) — V2 exit 0, 14 passed
- [x] The two `.rs` assertions of the EC-17 registry test are inverted, one non-`.rs` assertion is added, and no other existing test line changes (V3) — V3 exit 0, 401 passed
- [x] Existing epic, registry, schema and provider-contract suites pass (V3) — V3 exit 0, 401 passed
- [x] Lint, format and type checks pass on the three Python files (V4) — V4 exit 0, ruff check, ruff format --check and mypy clean on 3 files
- [x] The assigned scenario passes with a fresh JUnit report (V5) — V5 exit 0, 14 passed, build/test-results/vint-task-15.xml written

## Dependencies & Blockers

- Blocked by [Task 02](../../epic/verification_integrity/task_02_registry_runner_signals_and_rust_splitter.md), [Task 03](../../epic/verification_integrity/task_03_amend_grammar_and_existing_test_detector.md) and [Task 05](../../epic/verification_integrity/task_05_proof_revert_set_and_adapters.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` and `tests/test_vint_registry_signals.py`, and delete `tests/test_vint_rust_routing_globs_integration.py`.

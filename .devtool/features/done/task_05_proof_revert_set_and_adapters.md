---
id: "task_05_proof_revert_set_and_adapters"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T08:03:17Z"
completedAt: "2026-12-13T08:03:17Z"
labels: ["quality_gate", "architecture", "rust"]
order: "a05"
review_tier: "full"
---

# Task 05: Compute the Revert Set and Restore It With the Default and Rust Adapters

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

The proof needs the tree as it would be without the epic's production change, with the tests, the manifests and the lifecycle files left at HEAD. This task adds the module that computes which paths go back to the merge base and restores them inside a worktree it is given. It never creates a worktree and never runs a test.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/proof_revert.py` (new)
- `tests/test_vint_proof_revert_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `tests/vint_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Paths are restored with `git checkout <merge_base> -- <path>` or removed. No patch is applied in reverse, so there is no patch-application failure mode.
- Manifests stay at HEAD so that a test dependency added by the epic does not turn into a false proof, and so that third-party packages are not rebuilt.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/proof_revert.py` (new): `RevertPlan`, `RevertOutcome`, `compute_revert_set`, `apply_revert`, `STATE_PROBES`, `PROBE_PROGRAMS`, `row_stack`.
  - `tests/test_vint_proof_revert_integration.py` (new).
- **Downstream Callers**: `tests/test_stack_lifecycle_registry.py` (registry functions this module consumes).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: every Rust adapter rule and the default adapter's two cases have a test.

### BDD SCENARIOS

Covers: VINT-HP-07, VINT-EC-04, VINT-EC-16, VINT-FR-09

```gherkin
Scenario: [VINT-HP-07] [Tier C - Integration] The Rust adapter keeps inline tests and the module wiring they need
Given a git fixture whose merge base has "src/lib.rs" containing "pub mod cart;"
And HEAD adds the line "pub mod discount;" to "src/lib.rs" and adds "src/discount.rs" with one production function and a trailing "#[cfg(test)] mod tests"
When "apply_revert" restores the revert set in a detached worktree
Then "src/lib.rs" equals the merge-base content followed by the line "pub mod discount;"
And "src/discount.rs" contains the HEAD test module and does not contain the production function

Scenario: [VINT-EC-04] [Tier C - Integration] Manifests stay at HEAD while source returns to the merge base
Given the epic branch changes "requirements.txt", "pyproject.toml", "src/calc.py" and "tests/test_calc.py"
When "compute_revert_set" and "apply_revert" run in a detached worktree at HEAD
Then the revert set is exactly ["src/calc.py"]
And "requirements.txt", "pyproject.toml" and "tests/test_calc.py" have their HEAD content while "src/calc.py" has its merge-base content

Scenario: [VINT-EC-16] [Tier C - Integration] A configured test glob keeps a file out of the revert set
Given a repository whose python provider manifest under ".agents/quality/" declares test_routing.canonical_test_globs ["checks/**/*.py"]
And the epic branch changes "checks/case_math.py" and "src/calc.py"
When "compute_revert_set" runs for the merge base and HEAD
Then the revert paths are exactly ["src/calc.py"] and the kept paths contain "checks/case_math.py"

Scenario: [VINT-FR-09] [Tier C - Integration] An unsplittable Rust file is reverted whole
Given a git fixture where HEAD modifies "src/pricing.rs", which has a "#[cfg(test)]" function in the middle of the file followed by production code
When "apply_revert" restores the revert set
Then "src/pricing.rs" is byte-identical to its merge-base content
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_proof_revert_integration.py::test_vint_ec_04_manifests_stay_at_head_while_source_reverts` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_proof_revert_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_stack_lifecycle_registry.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/proof_revert.py tests/test_vint_proof_revert_integration.py && ruff format --check skills/dev-implementation/resources/scripts/proof_revert.py tests/test_vint_proof_revert_integration.py && mypy skills/dev-implementation/resources/scripts/proof_revert.py tests/test_vint_proof_revert_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-05.xml tests/test_vint_proof_revert_integration.py` | exit 0; results build/test-results/vint-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`, after Task 02)**: `is_test_path`, `test_path_globs`, `proof_keep_globs`, `is_proof_kept_path`, `split_rust_inline_tests`.
- **New contract — `compute_revert_set(root: Path, merge_base: str, head: str = "HEAD") -> RevertPlan`** with `RevertPlan(merge_base: str, revert_paths: tuple[str, ...], kept_paths: tuple[str, ...])`, both tuples sorted: the changed paths are both sides of every entry of `git diff --name-status -M -z <merge_base> <head>`. A path is kept when `is_test_path(path, test_path_globs(root))` is true, when it starts with `.devtool/` or `.agents/`, or when `is_proof_kept_path(path, proof_keep_globs(root))` is true. Every other changed path is in `revert_paths`. This is the same test-path classifier the existing-test lock uses.
- **New contract — `apply_revert(worktree: Path, plan: RevertPlan) -> RevertOutcome`** with `RevertOutcome(unsplittable: tuple[str, ...], probe_failures: dict[str, str])`:
  - Pass 1, per path. Default: `git checkout <merge_base> -- <path>` when the path exists at the merge base, otherwise delete the file and any directory left empty. For a `.rs` path, split the content found in the worktree (`head`) and the merge-base content (`base`):
    - `head` is `unsplittable`, or `base` is `unsplittable`: default behaviour, and the path is added to `unsplittable`.
    - `head` is `none`: default behaviour.
    - `head` is `trailing` and the path exists at the merge base: write the base production part (the whole base text when `base` is `none`), stripped of trailing blank lines, then one blank line, then the head test module.
    - `head` is `trailing` and the path is new: write the head test module alone.
    - A new crate root (`src/lib.rs` or `src/main.rs` directly under a directory that holds a `Cargo.toml`) is never deleted; it is left empty when nothing else applies.
  - Pass 2, module wiring. For each `.rs` path in the plan that still exists, take the `mod <name>;` declarations (with any visibility prefix) that the head production part had and the merge-base text does not. Append a declaration when its module file (`<name>.rs` or `<name>/mod.rs`, resolved by Rust's rules for the declaring file) exists in the worktree after pass 1.
  - Then run each probe in `STATE_PROBES` and store the non-`None` results in `probe_failures`.
- **New contract — probes**: `STATE_PROBES: dict[str, Callable[[Path], str | None]]` maps a stack id to a probe that returns `None` on success or a short failure text. Built-in: `rust` runs `cargo metadata --no-deps --format-version 1` with a 120 second timeout when the worktree root has a `Cargo.toml` and `cargo` is on `PATH`, and returns the last five output lines on a non-zero exit. `PROBE_PROGRAMS: dict[str, tuple[str, ...]] = {"rust": ("cargo",)}`. `row_stack(command: str) -> str | None` returns the stack whose program name equals the base name of any shell token of the command.
- The module imports the registry by putting its own directory on `sys.path`, like `audit_epic.py` does. It has no command-line interface.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies. Rust adapter tests work on text and git only and must not call `cargo`; replace `STATE_PROBES` with an empty mapping in those tests.

## Definition of Done

- [x] The revert set excludes test paths, including a path matched only by a configured routing glob, `.devtool/`, `.agents/` and kept manifests (V2) — exit 0, 45 passed
- [x] The Rust adapter keeps a trailing test module, re-appends module wiring and reverts an unsplittable file whole (V2) — exit 0, 45 passed
- [x] Probe failures are returned per stack and never raised (V2) — exit 0, 45 passed
- [x] The registry suite passes (V3) — exit 0, 11 passed
- [x] Lint, format and type checks pass on both files (V4) — exit 0, ruff check/format and mypy clean on both files
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 45 passed, JUnit build/test-results/vint-task-05.xml 0 failures

## Dependencies & Blockers

- Blocked by [Task 02](../../epic/verification_integrity/task_02_registry_runner_signals_and_rust_splitter.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Delete `skills/dev-implementation/resources/scripts/proof_revert.py` and `tests/test_vint_proof_revert_integration.py`.

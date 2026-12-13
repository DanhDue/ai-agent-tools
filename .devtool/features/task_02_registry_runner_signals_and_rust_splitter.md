---
id: "task_02_registry_runner_signals_and_rust_splitter"
status: "todo"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T14:30:00+07:00"
completedAt: null
labels: ["quality_gate", "registry", "rust"]
order: "a02"
review_tier: "full"
---

# Task 02: Add Runner No-Tests Rules, the Rust Inline-Test Splitter and Proof Keep Globs to the Stack Registry

Epic: [verification_integrity](../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

The proof must tell "the test failed without the code" apart from "the test no longer exists without the code", and the revert must leave manifests and inline Rust tests in place. This task adds the three pieces of stack data those decisions need. It adds functions and one dataclass field; it changes no existing behaviour.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `tests/test_vint_registry_signals.py` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `tests/fixtures/vint_runner_output/MANIFEST.json` (new)
- `tests/vint_support.py` (new)
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The rules are data-driven from `MANIFEST.json`: a runner gets a rule only when Task 01 captured its output, so no rule is written from memory.
- The splitter is a text transformation with three outcomes. Anything it cannot split with certainty is `unsplittable`, which the proof reports as `UNPROVABLE`, never as `PROVEN`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (2367 lines): add field to `StackDescriptor` (L226-L262); add per-stack values in `BUILTIN_STACKS` (L259-L552); read the manifest override in `_load_repo_manifests` (L1185-L1262); add module-level `no_tests_ran`, `InlineTestSplit`, `split_rust_inline_tests`, `proof_keep_globs`, `is_proof_kept_path` after `TriageSurfaceRegistry` (L2138-L2250).
  - `tests/test_vint_registry_signals.py` (new).
- **Downstream Callers**: `tests/test_stack_lifecycle_registry.py`, `tests/test_slqr_registry_and_schemas.py`, `tests/test_plq_task_contract_polyglot.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: every branch of `no_tests_ran` and every `kind` of `split_rust_inline_tests` has a test.

### BDD SCENARIOS

Covers: VINT-HP-06, VINT-EC-05

```gherkin
Scenario: [VINT-HP-06] [Tier A - Unit] The Rust splitter separates a trailing test module
Given Rust source text whose last top-level item is "#[cfg(test)]\nmod tests { ... }" preceded by two production functions
When "split_rust_inline_tests" is called with that text
Then it returns kind "trailing", a production part that ends immediately before "#[cfg(test)]" and a tests part that starts with "#[cfg(test)]" and ends with the final closing brace
And for the same text with a "#[test]" function placed between the two production functions it returns kind "unsplittable"

Scenario: [VINT-EC-05] [Tier A - Unit] The no-tests detector recognises captured runner output
Given the fixtures "cargo_test_no_match.txt" (exit 0), "cargo_nextest_no_match.txt" (exit 4), "pytest_node_missing.txt" (exit 4), "pytest_file_missing.txt" (exit 4) and "pytest_deselected.txt" (exit 5) under "tests/fixtures/vint_runner_output/", each captured from a real runner whose selection matched no test
And the fixtures "pytest_collection_error.txt" (exit 4, ends with "1 error in") and "cargo_test_compile_error.txt" (exit 101) captured from real runners whose test build broke
When "no_tests_ran" is called with each fixture's recorded command, exit code and text
Then it returns True for the five no-match fixtures
And it returns False for the two build-break fixtures and for pytest output containing "1 failed" with exit code 1
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_registry_signals.py::test_vint_ec_05_no_tests_ran_recognises_captured_runner_output` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_registry_signals.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_stack_lifecycle_registry.py tests/test_slqr_registry_and_schemas.py tests/test_plq_task_contract_polyglot.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_vint_registry_signals.py && ruff format --check skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_vint_registry_signals.py && mypy skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_vint_registry_signals.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-02.xml tests/test_vint_registry_signals.py` | exit 0; results build/test-results/vint-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`)**: `StackDescriptor` is a frozen dataclass (L226); stack ids are `python`, `flutter`, `rust`, `web`, `android`, `ios`; `_glob_matches(pattern, path)` (L628) matches a glob against a path. `skills/dev-implementation/resources/scripts/check_task_contract.py` L2362 holds `_RUST_INSOURCE_TEST_ATTR_RE`, the existing pattern for Rust test attributes.
- **New contract — `no_tests_ran(command: str, exit_code: int | None, output: str) -> bool`**:
  - Runner detection is by command tokens: `cargo` followed by `nextest` is `cargo-nextest`; `cargo` followed by `test` is `cargo-test`; a token `pytest` or the pair `-m pytest` is `pytest`.
  - `pytest`: `True` when the exit code is 5, or when it is 4 and the output matches `no tests ran in`.
  - `cargo-test`: `True` when the exit code is 0, at least one line matches `^running (\d+) tests?$`, and every such line has the number 0.
  - `cargo-nextest`: `True` when the exit code is 4 and the output contains `no tests to run`.
  - `None` exit code, or a command no rule recognises: `False`.
  - For every fixture in `MANIFEST.json`, required or optional, the function returns the fixture's `no_tests_ran` value. When Task 01 captured an optional runner, add its rule from that fixture's exit code and output.
- **New contract — `split_rust_inline_tests(source: str) -> InlineTestSplit`** with `InlineTestSplit(kind: str, production: str, tests: str)`:
  - `none`: the source has no `#[cfg(test)]` attribute and no attribute whose last path segment is `test` (`#[test]`, `#[tokio::test]`). `production` is the source, `tests` is empty.
  - `trailing`: exactly one `#[cfg(test)]` occurs at brace depth 0; it is followed, after optional whitespace, comments and further attributes, by `mod <identifier> {`; the matching closing brace is followed only by whitespace and comments; and no test attribute occurs before that `#[cfg(test)]`. `production` is everything before the `#[cfg(test)]` line, `tests` is the rest, and `production + tests == source`.
  - `unsplittable`: every other source that contains a test attribute. `production` and `tests` are empty.
  - Brace depth ignores braces inside line comments, block comments, string literals, raw string literals and char literals. When the scanner cannot balance the braces, the result is `unsplittable`.
- **New contract — keep globs**: `StackDescriptor.proof_keep_globs: tuple[str, ...] = ()`. Built-in values: rust `Cargo.toml`, `Cargo.lock`, `rust-toolchain*`, `.cargo/config.toml`; python `pyproject.toml`, `uv.lock`, `poetry.lock`, `requirements*.txt`; web `package.json`, `pnpm-lock.yaml`, `package-lock.json`, `yarn.lock`, `tsconfig*.json`; flutter `pubspec.yaml`, `pubspec.lock`, `analysis_options.yaml`; android `*.gradle`, `*.gradle.kts`, `gradle.properties`, `gradle/**`; ios `Package.swift`, `Package.resolved`, `Podfile`, `Podfile.lock`, `*.xcodeproj/**`. A list under the key `proof_keep_globs` in `.agents/quality/<stack>-quality.json` replaces the built-in list of that stack. `proof_keep_globs(repo_root: Path) -> tuple[str, ...]` returns the sorted union over all stacks. `is_proof_kept_path(rel_path: str, globs: Sequence[str]) -> bool` matches a glob that contains no `/` against the file name at any depth, and any other glob against the whole path.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [ ] `no_tests_ran` returns the manifest's value for every captured fixture and `False` for a failing pytest run (V2)
- [ ] `split_rust_inline_tests` returns `trailing`, `unsplittable` and `none` for the three layouts, with `production + tests == source` for `trailing` (V2)
- [ ] `proof_keep_globs` returns the built-in union and honours a manifest override (V2)
- [ ] Existing registry suites pass (V3)
- [ ] Lint, format and type checks pass on both files (V4)
- [ ] The assigned scenarios pass with a fresh JUnit report (V5)

## Dependencies & Blockers

- Blocked by [Task 01](../epic/verification_integrity/task_01_runner_output_fixtures_and_test_support.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` and delete `tests/test_vint_registry_signals.py`.

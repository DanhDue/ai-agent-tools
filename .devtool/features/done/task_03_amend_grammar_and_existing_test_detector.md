---
id: "task_03_amend_grammar_and_existing_test_detector"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T08:03:19Z"
completedAt: "2026-12-13T08:03:19Z"
labels: ["contract", "quality_gate"]
order: "a03"
review_tier: "full"
---

# Task 03: Add the (amend) Grammar, the Existing-Test Modification Detector and the Integrity Mode Reader

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

A task that must change a pre-existing test says so with `(amend)` and a reason on the `Allowed files` bullet. This task teaches the parser that token, adds the one function that decides whether a diff modifies pre-existing test content, and adds the design-time rules that keep the opt-in honest. No caller enforces the lock yet; Tasks 04 and 10 do.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `tests/test_vint_amend_and_test_lock_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `tests/vint_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- One detector with two callers: the SCOPE row and the audit must never disagree about what counts as a modification.
- Deleted or changed lines are the signal. A net count of assertions, which the pool triage uses today, cannot see an assertion replaced by a weaker one.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/task_contract.py` (1593 lines): `ALLOWED_BULLET` (L41-L43), `AllowedPath` (L107-L110), `parse_allowed_files` (L230-L245); new `ExistingTestChange`, `existing_test_modifications`, `red_command_could_not_run`, `integrity_mode` next to `changed_paths` (L1184-L1198).
  - `skills/dev-implementation/resources/scripts/check_task_contract.py` (3543 lines): `check_allowed` (L293-L365) for the `(amend)` problems.
  - `tests/test_vint_amend_and_test_lock_integration.py` (new).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_check_task_contract.py`, `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`, `tests/test_task_contract_ergonomics_e2e.py`, `tests/test_plq_task_contract_polyglot.py`, `tests/test_v142_task_contract_and_dispatch.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: every `kind` of `ExistingTestChange` and every `(amend)` problem has a test.

### BDD SCENARIOS

Covers: VINT-EC-07, VINT-EC-08, VINT-EC-09, VINT-EC-10, VINT-EC-15

```gherkin
Scenario: [VINT-EC-07] [Tier A - Unit] Appending to a pre-existing test file is not a modification
Given "tests/test_legacy.py" exists at the merge base with two test functions
And HEAD appends a third test function and changes no existing line
When "existing_test_modifications" compares the merge base with HEAD
Then it returns an empty list

Scenario: [VINT-EC-08] [Tier A - Unit] An added skip marker counts as a modification
Given "tests/test_legacy.py" exists at the merge base
And HEAD inserts the line "@pytest.mark.skip" above an existing test function and deletes no line
When "existing_test_modifications" compares the merge base with HEAD
Then it returns one entry with path "tests/test_legacy.py" and kind "skip-marker"

Scenario: [VINT-EC-09] [Tier A - Unit] Deletions, renames and changed lines are modifications and whitespace is not
Given pre-existing test files "tests/test_a.py", "tests/test_b.py", "tests/test_c.py" and "tests/test_d.py"
And HEAD changes one assertion in test_a, deletes test_b, renames test_c to "tests/test_c2.py" and re-indents one blank line in test_d
When "existing_test_modifications" compares the merge base with HEAD
Then it returns kinds "changed-lines" for test_a, "deleted" for test_b and "renamed" for test_c
And it returns no entry for test_d

Scenario: [VINT-EC-10] [Tier C - Integration] The designer check rejects a malformed (amend) bullet
Given four task files whose Allowed files contain respectively "- `tests/test_x.py` (amend)", "- `tests/test_new.py` (new) (amend) — reason", "- `tests/missing.py` (amend) — reason" and "- `src/calc.py` (amend) — reason"
When "check_task_contract.py --design" runs on each
Then each run exits with code 1 and the outputs contain respectively "(amend) requires a reason", "(amend) cannot be combined with (new)", "(amend) path does not exist" and "(amend) path is not a test"

Scenario: [VINT-EC-15] [Tier A - Unit] The lock covers configured test globs and unsplittable Rust files
Given a repository whose python provider manifest under ".agents/quality/" declares test_routing.canonical_test_globs ["checks/**/*.py"]
And pre-existing files "checks/case_math.py", "src/pricing.rs" with a "#[test]" function between two production functions, and "src/cart.rs" with one trailing "#[cfg(test)] mod tests"
And HEAD changes one assertion in "checks/case_math.py", one line of the last production function in "src/pricing.rs" and one line of the production part of "src/cart.rs"
When "existing_test_modifications" compares the merge base with HEAD
Then it returns exactly two entries: "checks/case_math.py" with kind "changed-lines" and "src/pricing.rs" with kind "changed-lines"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_amend_and_test_lock_integration.py::test_vint_ec_09_deletions_renames_and_changed_lines_are_modifications` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_amend_and_test_lock_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_task_contract.py skills/dev-implementation/resources/scripts/test_run_task_checks.py skills/dev-implementation/resources/scripts/test_audit_epic.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_task_contract_ergonomics_e2e.py tests/test_plq_task_contract_polyglot.py tests/test_v142_task_contract_and_dispatch.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_vint_amend_and_test_lock_integration.py && ruff format --check skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_vint_amend_and_test_lock_integration.py && mypy skills/dev-implementation/resources/scripts/task_contract.py skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_vint_amend_and_test_lock_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-03.xml tests/test_vint_amend_and_test_lock_integration.py` | exit 0; results build/test-results/vint-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`, after Task 02)**: `is_test_path`, `test_path_globs`, `split_rust_inline_tests`. `skills/dev-implementation/resources/scripts/task_contract.py` imports the registry the way `skills/dev-implementation/resources/scripts/check_task_contract.py` does.
- **Source (`skills/dev-implementation/resources/scripts/task_contract.py`)**: `ALLOWED_BULLET` accepts the annotation tokens `(new)`, `(L<a>-<b>)`, `:: symbol` and a trailing dash followed by text. `parse_allowed_files` stops at the first bullet that does not match, so a token the pattern does not know silently truncates the list. `AllowedPath(pattern, new)` is constructed positionally in several places.
- **New contract — grammar**: `ALLOWED_BULLET` gains `\(amend\)` as one more alternative in the annotation group. `AllowedPath` becomes `AllowedPath(pattern: str, new: bool, amend: bool = False, reason: str = "")`. `parse_allowed_files` sets `amend` when the annotations contain `(amend)` and sets `reason` to the stripped text after the first dash annotation, or `""` when there is none.
- **New contract — `existing_test_modifications(root: Path, base_rev: str, head_rev: str | None = None) -> list[ExistingTestChange]`** with `ExistingTestChange(path: str, kind: str)`, sorted by path:
  1. List changes with `git diff --name-status -M -z <base_rev> [<head_rev>]`. With `head_rev=None` the comparison is against the working tree; untracked files are ignored.
  2. A path is a test path when `is_test_path(path, test_path_globs(root))` from the stack registry is true. Compute `test_path_globs(root)` once per call.
  3. Status `D` on a test path gives kind `deleted`. Status `R` whose old path is a test path gives kind `renamed`, reported under the old path.
  4. Status `M` on a test path: read `git diff -U0 -w --ignore-blank-lines <base_rev> [<head_rev>] -- <path>`. Any removed line gives kind `changed-lines`. Otherwise, an added line that matches a `test_weakening` pattern of the stack that owns the file suffix gives kind `skip-marker`. Otherwise the file is not reported.
  5. A `.rs` path that is not a test path and whose content at `base_rev` splits as `trailing` (`split_rust_inline_tests`): compare the base test module with the head test module, or with an empty text when the head file is gone or does not split as `trailing`, line by line after stripping whitespace and dropping blank lines. A base line missing from the head sequence gives kind `changed-lines`; an added line matching the rust `test_weakening` patterns gives kind `skip-marker`.
  5a. A `.rs` path that is not a test path and whose content at `base_rev` splits as `unsplittable` is treated exactly like a test path in steps 3 and 4: the whole file is pre-existing test content, because its test lines cannot be told apart from its production lines (HLD SE-14). A production-only edit of such a file therefore needs `(amend)`.
  6. Paths under `.devtool/` are never reported.
- **New contract — helpers**: `red_command_could_not_run(exit_code: int | None) -> bool` is true for 126 and 127 only. `integrity_mode(root: Path) -> str` reads the key `verification_integrity` of `<root>/.agents/quality/check_quality.json` and returns `"report"` only for that exact value; a missing file, unreadable JSON or any other value returns `"enforce"`.
- **New contract — `skills/dev-implementation/resources/scripts/check_task_contract.py --design`**: for each `Allowed files` entry with `amend=True`, report through `check.problem` (location `<stem>:Files`): `(amend) requires a reason` when `reason` is empty; `(amend) cannot be combined with (new)` when `new` is true; `(amend) requires an exact path` when the pattern contains `*`, `?` or `[`; `(amend) path does not exist` when the path is neither in the repository nor declared `(new)` in the `Allowed files` of another task of the same epic; `(amend) path is not a test` when the path exists, is not a test path by `is_test_path(path, test_path_globs(root))`, and is not a `.rs` file that splits as `trailing` or `unsplittable`. Each message ends with `: <path>`. `--design` emits no RED and GREEN same-command warning (HLD SE-22); `check_task` is not changed by this task.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] `(amend)` bullets parse with `amend` and `reason`, and every existing bullet form parses as before (V2, V3) — exit 0, 80 passed (V2); exit 0, 172 passed, 40 subtests passed (V3)
- [x] The detector reports `changed-lines`, `deleted`, `renamed` and `skip-marker`, and reports nothing for append-only and whitespace-only edits (V2) — exit 0, 80 passed
- [x] A path matched only by a configured routing glob and a pre-existing unsplittable `.rs` file are locked; a production-only edit of a `trailing` file is not reported (V2) — exit 0, 80 passed
- [x] `--design` rejects the four malformed `(amend)` bullets of VINT-EC-10 and the glob form, and emits no RED and GREEN same-command warning (V2, V3) — exit 0, 80 passed (V2); exit 0, 172 passed incl. test_plq_task_contract_polyglot.py (V3)
- [x] Existing task-contract, readiness, audit and task-check suites pass (V3) — exit 0, 172 passed, 40 subtests passed
- [x] Lint, format and type checks pass on the three files (V4) — exit 0; ruff clean, 3 files formatted, mypy no issues in 3 source files
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 80 passed, build/test-results/vint-task-03.xml

## Dependencies & Blockers

- Blocked by [Task 02](../../epic/verification_integrity/task_02_registry_runner_signals_and_rust_splitter.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/task_contract.py` and `skills/dev-implementation/resources/scripts/check_task_contract.py`, and delete `tests/test_vint_amend_and_test_lock_integration.py`.

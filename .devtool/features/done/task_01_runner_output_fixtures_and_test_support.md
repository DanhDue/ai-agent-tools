---
id: "task_01_runner_output_fixtures_and_test_support"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T06:34:29Z"
completedAt: "2026-12-13T06:34:29Z"
labels: ["testing", "fixtures"]
order: "a01"
review_tier: "full"
---

# Task 01: Capture Real Runner Output as Fixtures and Add the Shared Fixture-Epic Test Support

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

Later tasks classify a test run as "no tests ran" from the exit code and output of real runners, and build disposable epics to exercise the audit and the proof. This task produces both inputs: text fixtures captured from the runners installed on this host, and one support module that builds a git repository with a done epic in `tmp_path`. Nothing in this task changes kit behaviour.

## Files

Allowed files:
- `tests/vint_support.py` (new)
- `tests/vint_capture_runner_output.py` (new)
- `tests/test_vint_runner_fixtures.py` (new)
- `tests/fixtures/vint_runner_output/MANIFEST.json` (new)
- `tests/fixtures/vint_runner_output/pytest_deselected.txt` (new)
- `tests/fixtures/vint_runner_output/pytest_node_missing.txt` (new)
- `tests/fixtures/vint_runner_output/pytest_file_missing.txt` (new)
- `tests/fixtures/vint_runner_output/pytest_collection_error.txt` (new)
- `tests/fixtures/vint_runner_output/cargo_test_no_match.txt` (new)
- `tests/fixtures/vint_runner_output/cargo_test_compile_error.txt` (new)
- `tests/fixtures/vint_runner_output/cargo_nextest_no_match.txt` (new)
- `tests/fixtures/vint_runner_output/cargo_nextest_compile_error.txt` (new)
- `tests/fixtures/vint_runner_output/optional_flutter_test_no_match.txt` (new)
- `tests/fixtures/vint_runner_output/optional_swift_test_no_match.txt` (new)
- `tests/fixtures/vint_runner_output/optional_node_test_no_match.txt` (new)

Evidence files:
- `.devtool/epic/verification_integrity/evidence/runner_capture_summary.json` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `skills/dev-implementation/resources/scripts/test_audit_epic.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:verification-before-completion`.
- The fixtures are evidence, not hand-written samples. A rule written from memory of a runner's output guesses the text and the exit code at once; pytest returns exit 4 for two different situations.
- One fixture-epic builder keeps eleven later test files from each inventing a slightly different epic layout.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `tests/vint_capture_runner_output.py` (new): capture script with `main(argv)`.
  - `tests/vint_support.py` (new): `git`, `make_repo`, `commit`, `FixtureTask`, `FixtureEpic`, `make_fixture_epic`, `write_proof_receipt`, `run_script`, `load_script_module`.
  - `tests/fixtures/vint_runner_output/` (new): eight required fixtures, optional fixtures and `MANIFEST.json`.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_audit_epic.py` (the evidence and mirror format the builder must satisfy).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: every helper in `tests/vint_support.py` is exercised by at least one test in this task.

### BDD SCENARIOS

No scenario is assigned to this task; it produces inputs or records for other tasks.

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | MEASURE | `python3 tests/vint_capture_runner_output.py --manifest tests/fixtures/vint_runner_output/MANIFEST.json --summary .devtool/epic/verification_integrity/evidence/runner_capture_summary.json` | exit 0; contains "captured: cargo_nextest_no_match" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_runner_fixtures.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_audit_epic.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/vint_support.py tests/vint_capture_runner_output.py tests/test_vint_runner_fixtures.py && ruff format --check tests/vint_support.py tests/vint_capture_runner_output.py tests/test_vint_runner_fixtures.py && mypy tests/vint_support.py tests/vint_capture_runner_output.py tests/test_vint_runner_fixtures.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |

RED: n/a — fixtures and test support only; every file of this task is a test path, so no production change exists for a RED row to fail on

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/test_audit_epic.py` L32-L110, `skills/dev-implementation/resources/scripts/audit_epic.py` L74-L174)**: `marked_done` reads the frontmatter status of the mirror at HEAD; `audit_evidence` reads `.devtool/epic/<epic_dir>/evidence/<task_stem>.json`. `AuditCase.setUp` and `mirror_text` in `test_audit_epic.py` show a layout the audit accepts.
- **New contract — capture script** `python3 tests/vint_capture_runner_output.py --manifest <file> --summary <file> [--timeout 300]`:
  - For each case it creates a minimal project in a fresh temporary directory, runs the command with stdout and stderr merged, and writes `<name>.txt` into the directory of the manifest, creating that directory when needed.
  - Environment for every run: `PAGER=cat`, `NO_COLOR=1`, `CARGO_TERM_COLOR=never`, and `CARGO_TARGET_DIR` inside the temporary directory.
  - Fixture layout: header lines `# runner: <id>`, `# version: <first line of the runner's --version>`, `# command: <command>`, `# exit: <code>`, `# ---`, then the output. Every occurrence of the temporary directory is replaced by `<TMP>` and of the home directory by `<HOME>`. No absolute path of this host may remain in a fixture.
  - Required cases and the exit code each must produce (the script exits 1 naming the case when a code differs):

    | Fixture | Runner id | Command shape | Exit | `no_tests_ran` |
    |---|---|---|---|---|
    | `pytest_deselected` | `pytest` | `python3 -m pytest -q tests/test_a.py -k vint_no_match` | 5 | true |
    | `pytest_node_missing` | `pytest` | `python3 -m pytest -q tests/test_a.py::test_gone` | 4 | true |
    | `pytest_file_missing` | `pytest` | `python3 -m pytest -q src/calc.py::test_inline` | 4 | true |
    | `pytest_collection_error` | `pytest` | `python3 -m pytest -q tests/test_imp.py::test_add` (module imports a missing name) | 4 | false |
    | `cargo_test_no_match` | `cargo-test` | `cargo test --lib vint_no_match` | 0 | true |
    | `cargo_test_compile_error` | `cargo-test` | `cargo test --lib adds` (test calls a removed function) | 101 | false |
    | `cargo_nextest_no_match` | `cargo-nextest` | `cargo nextest run --lib vint_no_match` | 4 | true |
    | `cargo_nextest_compile_error` | `cargo-nextest` | `cargo nextest run --lib adds` | 101 | false |

  - Optional cases, each skipped without failing when the program is absent, needs the network, or exceeds the timeout: `optional_flutter_test_no_match` (`flutter test --plain-name vint_no_match`), `optional_swift_test_no_match` (`swift test --filter VintNoMatch`), `optional_node_test_no_match` (`node --test --test-name-pattern vint_no_match`).
  - `MANIFEST.json`: `{"schema": 1, "fixtures": [{"file", "runner", "case", "command", "exit", "no_tests_ran", "required"}], "unavailable": [{"runner", "reason"}]}`. `gradle` and `vitest` are listed under `unavailable` when `shutil.which` does not find `gradle` or `vitest`.
  - Stdout: one line `captured: <name>` per fixture written and one line `unavailable: <runner> (<reason>)` per skipped runner. The summary file holds the manifest plus the runner versions.
- **New contract — `tests/vint_support.py`** (stdlib and pytest only):
  - `KIT_ROOT: Path`, `DI_SCRIPTS: Path`, `QC_SCRIPTS: Path`; `load_script_module(name: str) -> ModuleType` imports a kit script by file name after putting its directory on `sys.path`.
  - `git(cwd: Path, *args: str) -> str` runs git with `GIT_CONFIG_GLOBAL=/dev/null`, a fixed author and committer, and returns stripped stdout; it raises on a non-zero exit.
  - `make_repo(tmp_path: Path, files: Mapping[str, str]) -> Path` creates `<tmp_path>/repo` on branch `main` with one commit. Unless `files` provides `.gitignore`, the commit contains one with the lines `build/` and `.worktrees/`, so receipts written by the scripts under test never make a worktree dirty.
  - `commit(repo: Path, message: str, files: Mapping[str, str | None]) -> str` writes or deletes (`None`) files, commits and returns the SHA.
  - `FixtureTask(stem: str, allowed: Sequence[str], rows: Sequence[tuple[str, str, str, str, str]], files: Mapping[str, str | None], red_na: str | None = None, done: bool = True)`; a row is `(id, phase, command, expect, needs)`.
  - `FixtureEpic(repo: Path, worktree: Path, epic_dir: str, base: str)`.
  - `make_fixture_epic(tmp_path: Path, *, base_files: Mapping[str, str], tasks: Sequence[FixtureTask], epic_dir: str = "demo", registry: Mapping[str, object] | None = None) -> FixtureEpic`: commits `base_files` on `main`; adds the worktree `<repo>/.worktrees/<epic_dir>` on branch `epic/<epic_dir>`; commits an HLD with the three Integration Test Plan lines, a `bdd_scenarios.md` and one mirror per task; then, per done task, commits its `files` together with an evidence file that the audit accepts and a mirror whose status is `done`. When `registry` is given it is written to `.agents/quality/check_quality.json` in the base commit. `base` is `main`.
  - `write_proof_receipt(worktree: Path, *, status: str = "PASS", mode: str = "enforce", rows: Sequence[Mapping[str, object]] = (), revert_set: Sequence[str] = (), base: str = "main", epic_dir: str | None = None, rows_digest: str | None = None) -> Path` writes `build/quality/negative_proof.json` in the HLD's receipt shape, with `code_tree_sha` from `compute_code_tree_fingerprint(worktree)` and `merge_base_sha` from `git merge-base <base> HEAD` (the empty string when `base` does not resolve). `rows_digest` is the argument when given; otherwise, when `epic_dir` is given, it is `prove_epic_tests.rows_digest(prove_epic_tests.collect_units(worktree, epic_dir))`, with `prove_epic_tests` loaded at call time through `load_script_module` (that script exists from Task 07 on); otherwise it is the empty string.
  - `run_script(script: str, *args: str, cwd: Path, env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess[str]` runs a kit script by file name with the current interpreter.
- **New contract — tests**: `test_vint_required_runner_fixtures_are_captured_and_sanitised` asserts that each required fixture and the manifest exist, that each header `# exit:` equals the table above, and that no fixture contains the home directory of the current user or the string `/private/var/folders`. A second test builds a fixture epic with one done task and asserts that `audit_epic.py --epic-dir demo --base main` exits 0 in its worktree and that `git status --porcelain` there is empty after `write_proof_receipt` has run.
- **Why no RED row**: the capture script, the support module, the fixtures and the test file are all test paths. The negative-test proof keeps test paths at HEAD, so a RED row here could never fail without "the change". The MEASURE row produces the fixtures from real runners and the GREEN row asserts their content.

## Definition of Done

- [x] The eight required fixtures and `MANIFEST.json` are captured from real runners with the expected exit codes, and every unavailable runner is listed with a reason (V1, V2) — V1 exit 0, 11 fixtures captured, gradle and vitest listed as unavailable; V2 exit 0, 26 passed
- [x] No fixture contains an absolute path of the capturing host (V2) — exit 0, 26 passed, no host path in any fixture
- [x] `make_fixture_epic` produces an epic that the unchanged `audit_epic.py` accepts, and a written proof receipt leaves its worktree clean (V2, V3) — V2 exit 0, 26 passed; V3 exit 0, 19 passed, 10 subtests passed
- [x] Lint, format and type checks pass on the three Python files (V4) — exit 0, ruff check, ruff format --check and mypy clean on 3 files

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Delete `tests/vint_support.py`, `tests/vint_capture_runner_output.py`, `tests/test_vint_runner_fixtures.py` and `tests/fixtures/vint_runner_output/`.

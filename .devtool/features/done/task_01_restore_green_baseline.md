---
id: "task_01_restore_green_baseline"
status: "done"
priority: "high"
assignee: null
epic: "gate4_throughput"
dueDate: null
created: "2026-12-01T17:30:00+07:00"
modified: "2026-12-01T10:54:29Z"
completedAt: "2026-12-01T10:54:29Z"
labels: ["tooling", "baseline"]
order: "a01"
---

# Task 01: Restore the Green Baseline on main

Epic: [gate4_throughput](../../epic/gate4_throughput/gate4_throughput.md)

## Requirement Analysis

`main` has failed `tests/test_token_throttling_acceptance.py` since commit `d2e5773b`, which made
`check_epic_readiness.py` rule R7 require an HLD `- **Status**:` line that starts with a valid
lifecycle token. The `demo_epic` fixture HLD written by `test_tto_hp_08_end_to_end_pipeline` has no
such line, so R7 reports `got '<missing>'` and the test fails; `test_tto_ec_06_verify_suite_registration`
then fails as well when it is not running under `VERIFY_SH_ACTIVE=1`, because it runs the live
`scripts/verify.sh --quiet`, which executes the failing suite. Fix the fixture so all eight tests of
the file pass. A second pre-existing defect surfaces only inside dispatched workers: their
environment carries `CARGO_BUILD_JOBS=6`, and
`tests/test_rwc_rust_cache_env.py::test_warm_runner_uses_cache_env_without_job_limits` asserts that
the variable is absent from an environment that `_default_warm_runner` builds from `os.environ`, so
the live `verify.sh` run fails there. Make that test independent of ambient job-limit variables.
Every other task of this epic needs this baseline for its regression rows (`[SE-07]`, `[SE-17]`).

## Files

Allowed files:
- `tests/test_token_throttling_acceptance.py`
- `tests/test_rwc_rust_cache_env.py`

Read-only context:
- `.devtool/epic/gate4_throughput/gate4_throughput.md`
- `.devtool/epic/gate4_throughput/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`
- `scripts/_worktree_storage.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:systematic-debugging` and `d3nexus:python-quality-check`.
- The readiness rule is intended behaviour and has its own tests; the fixture is what drifted. The
  fix is one status line in the fixture, not a change to the checker.
- `_default_warm_runner` passes `job_limits=False`, meaning it adds no job limits of its own; it is
  not specified to strip limits the caller's environment already carries. The test therefore has to
  clear the ambient variables it asserts on, as its sibling fixture already does for other keys.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `tests/test_token_throttling_acceptance.py` (1221 lines): `test_tto_hp_08_end_to_end_pipeline` (`L229-L745`), the `demo_epic.en.md`
    fixture string (`L368-L383`), and the readiness assertion that fails (`L525-L534`).
  - `tests/test_rwc_rust_cache_env.py` (225 lines): `test_warm_runner_uses_cache_env_without_job_limits`
    (`L204-L225`).
- **Downstream Callers**: `scripts/verify.sh` section 11 runs this file; `tests/test_ohk_docs_and_acceptance.py`
  and this file's own `test_tto_ec_06_verify_suite_registration` (`L748-L843`) run `verify.sh` and
  therefore depend on it passing.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: not applicable (test fixture only).

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_token_throttling_acceptance.py::test_tto_hp_08_end_to_end_pipeline` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_token_throttling_acceptance.py` | exit 0; contains "8 passed" | — |
| V3 | GREEN | `env CARGO_BUILD_JOBS=6 RUST_TEST_THREADS=4 NEXTEST_TEST_THREADS=4 python3 -m pytest -q --tb=short --maxfail=3 tests/test_rwc_rust_cache_env.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m unittest skills/dev-implementation/resources/scripts/test_check_epic_readiness.py && env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_ohk_docs_and_acceptance.py` | exit 0 | — |
| V5 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py && ruff format --check tests/test_token_throttling_acceptance.py tests/test_rwc_rust_cache_env.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_token_throttling_acceptance.py tests/test_rwc_rust_cache_env.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`check_epic_readiness.py` `L677-L679`, `L690-L712`)**: R7 reads the status with
  `re.search(r"^- \*\*Status\*\*:\s*(.*)$", ctx.hld_text, re.MULTILINE)` and, before packaging,
  requires it to start with one of `Draft`, `Design`, `Proposed`, `Planning`, `Planned`, `Queued`,
  `Todo`, `Backlog`, `Ready`, `Inception`, `Unstarted`, `In Progress`, `Done`, `Completed`.
- **Source (`tests/test_token_throttling_acceptance.py` `L368-L383`)**: the fixture writes `demo_epic.en.md` starting with
  `"# Demo Epic HLD\n\n## Table of Contents\n\n"` and contains no `- **Status**:` line.
- **New contract — fixture**: insert the literal `"- **Status**: Draft (fixture)\n\n"` between the
  H1 line and `## Table of Contents` in that string. No other test body, assertion or helper
  changes.
- **Source (`scripts/_worktree_storage.py` `L1572-L1580`, `L1885-L1889`)**: `_default_warm_runner(argv, cwd)`
  runs the command with `env=build_toolchain_env(os.environ, job_limits=False)`;
  `RUST_JOB_LIMIT_DEFAULTS` is `(("CARGO_BUILD_JOBS", 6), ("RUST_TEST_THREADS", 4), ("NEXTEST_TEST_THREADS", 4))`.
- **Source (`tests/test_rwc_rust_cache_env.py` `L204-L225`)**: the test patches `ws.subprocess.run`,
  calls `ws._default_warm_runner(("cargo", "build"), tmp_path)` and asserts
  `"CARGO_BUILD_JOBS" not in seen["env"]`; it does not clear the variable first, so it fails
  whenever the process environment already carries it.
- **New contract — hermetic test**: at the start of
  `test_warm_runner_uses_cache_env_without_job_limits`, before `_default_warm_runner` is called,
  add `for name, _value in ws.RUST_JOB_LIMIT_DEFAULTS: monkeypatch.delenv(name, raising=False)`.
  No assertion is weakened and no other test or production file changes.
- **New contract — scope**: `check_epic_readiness.py`, `scripts/_worktree_storage.py` and their
  tests are read-only. If a test of either Allowed file still fails after these two changes, stop
  and report instead of editing assertions.

## Definition of Done

- [x] The fixture HLD carries a valid initial Status line and `test_tto_hp_08_end_to_end_pipeline` passes (V2) — V2 exit 0
- [x] All eight tests of the file pass outside `VERIFY_SH_ACTIVE`, including the live `verify.sh --quiet` run (V2) — V2 exit 0, 8 passed
- [x] The Rust cache environment suite passes with ambient job-limit variables set (V3) — V3 exit 0
- [x] The readiness checker's own suite and the downstream documentation acceptance suite pass (V4) — V4 exit 0
- [x] `ruff check`, `ruff format --check` and `mypy` pass for the Allowed files (V5) — V5 exit 0

## Dependencies & Blockers

- None. This task blocks every other task of the epic.

## References & Rollback

- Reference HLD: [gate4_throughput.md](../../epic/gate4_throughput/gate4_throughput.md)
- Rollback: revert the fixture line in `tests/test_token_throttling_acceptance.py` and the three-line change in `tests/test_rwc_rust_cache_env.py`.

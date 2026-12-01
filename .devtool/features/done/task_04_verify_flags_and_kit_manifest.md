---
id: "task_04_verify_flags_and_kit_manifest"
status: "done"
priority: "high"
assignee: null
epic: "gate4_throughput"
dueDate: null
created: "2026-12-01T17:30:00+07:00"
modified: "2026-12-01T11:45:51Z"
completedAt: "2026-12-01T11:45:51Z"
labels: ["architecture", "quality-gate", "tooling"]
order: "a04"
review_tier: "full"
---

# Task 04: verify.sh Scope Flags and Kit Manifest Without Duplicate Suites

Epic: [gate4_throughput](../../epic/gate4_throughput/gate4_throughput.md)

## Requirement Analysis

The kit's Gate 4 runs `python3 -m pytest ... tests` serially (608 s for 1,625 tests) and then
`scripts/verify.sh`, which runs 99 of the same 115 files again, one process per file on 14 workers
(137 suites in 93 s). Give `verify.sh` two scope flags, `--static-only` (sections 1-10) and
`--suites-only` (the parallel suite scheduler), point the manifest's `test` capability at the suite
scheduler and `architecture` at the static sections, and register the 16 `tests/` files that the
scheduler does not know plus this epic's seven new suites, so every suite runs exactly once per
Gate 4 (`[SE-01]`, `[SE-02]`, `[SE-13]`).

## Files

Allowed files:
- `scripts/verify.sh`
- `.agents/quality/python-quality.json`
- `tests/test_polyglot_gate4.py`
- `tests/test_g4t_verify_flags.py` (new)

Read-only context:
- `.devtool/epic/gate4_throughput/gate4_throughput.md`
- `.devtool/epic/gate4_throughput/bdd_scenarios.md`
- `tests/test_token_throttling_acceptance.py`
- `tests/test_ohk_docs_and_acceptance.py`
- `tests/test_gfhs_semaphore_and_estimator.py`
- `tests/test_runtime_sync_and_dashboard_hardening.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- 29 test files read `scripts/verify.sh` as text (suite registration, `run_sec` lines, the
  `VERIFY_SH_ACTIVE` export), so the registry and scheduler stay inside the script.
- Under `--suites-only` the children inherit `VERIFY_SH_ACTIVE=1`, which already makes the tests
  that would start a nested live `verify.sh` skip that part.
- Registry entries whose file does not exist are ignored by the scheduler
  (`pathlib.Path(s[2]).exists()`), so this task can register the epic's later suites up front and no
  other task has to edit `verify.sh`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (610 lines): header usage comment (`L1-L7`); flag parsing (`L11-L18`);
    `run_sec` calls for sections 1-10 (`L280-L291`); cache hashing and run-mode selection
    (`L293-L340`); embedded scheduler with the `SUITES` table (`L341-L595`); cache write
    (`L597-L600`); verdict lines (`L602-L609`).
  - `.agents/quality/python-quality.json` (17 lines): `capabilities.test` and
    `capabilities.architecture`.
  - `tests/test_polyglot_gate4.py` (599 lines): `test_tto_ec_02_tail_lines_25_and_python_quiet_flags`
    (`L357-L406`), manifest loop at `L395-L405`.
  - `tests/test_g4t_verify_flags.py` (new): Tier C1 tests for the six covered scenarios.
- **Downstream Callers**: `tests/test_token_throttling_acceptance.py`
  (`_parse_verify_suites`, mini-kit runs), `tests/test_ohk_docs_and_acceptance.py`,
  `tests/test_gfhs_semaphore_and_estimator.py`
  (pins `heavy_capabilities == ["test", "architecture"]`),
  `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_runtime_sync_and_dashboard_hardening.py`
  (pins `"scripts/verify.sh" in caps["architecture"]`), `tests/test_lifecycle_runner.py`,
  `scripts/release.sh` and the `gate4-verifier` brief, which call `bash scripts/verify.sh` without
  scope flags.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: every new branch of `verify.sh` is exercised by a scenario.

### BDD SCENARIOS

Covers: G4T-HP-04, G4T-HP-05, G4T-EC-04, G4T-EC-05, G4T-ST-03, G4T-FR-02

```gherkin
Scenario: [G4T-HP-04] [Tier C - Integration] verify.sh --static-only runs the static sections and no suite
Given the repository root of this checkout
When "bash scripts/verify.sh --static-only" runs
Then the exit code is 0 and stdout contains "== 10." and "PASS — safe to publish"
And stdout contains neither "11–16" nor "test suites"

Scenario: [G4T-HP-05] [Tier C - Integration] verify.sh --suites-only runs the registered suites and no static section
Given a temporary git repository holding a copy of "scripts/verify.sh" and a passing unittest file at "scripts/test_lifecycle_signals.py", and no plugin manifest at all
When "bash scripts/verify.sh --suites-only --full" runs there
Then the exit code is 0 and stdout contains "Ran 1 test suites" and "PASS — safe to publish"
And stdout does not contain "== 1."

Scenario: [G4T-EC-04] [Tier C - Integration] verify.sh rejects the two scope flags together
Given the repository root of this checkout
When "bash scripts/verify.sh --static-only --suites-only" runs
Then the exit code is 2, stderr contains "mutually exclusive", and stdout contains no line starting with "=="

Scenario: [G4T-EC-05] [Tier C - Integration] Every test file under tests is registered in verify.sh exactly once
Given the output of "git ls-files 'tests/test_*.py'" and the text of "scripts/verify.sh"
When each listed path is counted as a quoted suite path in the SUITES table
Then every path occurs exactly once

Scenario: [G4T-ST-03] [Tier C - Integration] The kit manifest keeps its profiles and heavy capability list
Given ".agents/quality/python-quality.json" of this checkout
When it is parsed
Then "heavy_capabilities" equals ["test", "architecture"]
And profiles "pr", "epic", "release" and "scheduled" list the same capability names in the same order as before this epic

Scenario: [G4T-FR-02] [Tier C - Integration] A failing suite fails --suites-only and does not record a passing cache
Given the temporary repository of G4T-HP-05 whose "scripts/test_lifecycle_signals.py" now fails
When "bash scripts/verify.sh --suites-only --full" runs there
Then the exit code is 1, stdout contains "FAIL [§11] scripts/test_lifecycle_signals.py" and "FAILED — fix the above before publishing"
And "<git dir>/.verify_tests_tree_cache" does not exist
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_verify_flags.py::test_g4t_hp_04_static_only_runs_no_suite` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_verify_flags.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_token_throttling_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_polyglot_gate4.py tests/test_gfhs_semaphore_and_estimator.py tests/test_gfhs_end_to_end_acceptance.py tests/test_runtime_sync_and_dashboard_hardening.py tests/test_lifecycle_runner.py tests/test_plq_end_to_end_acceptance.py tests/test_slqr_end_to_end_acceptance.py tests/test_urc_end_to_end_acceptance.py` | exit 0 | — |
| V4 | REGRESSION | `bash scripts/verify.sh --suites-only --full --quiet` | exit 0; contains "PASS — safe to publish" | — |
| V5 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py && ruff format --check tests/test_polyglot_gate4.py tests/test_g4t_verify_flags.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_polyglot_gate4.py tests/test_g4t_verify_flags.py --ignore-missing-imports --follow-imports=silent && bash -n scripts/verify.sh && python3 -m json.tool .agents/quality/python-quality.json` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_verify_flags.py --junitxml=build/test-results/g4t_task_04.xml` | exit 0; results build/test-results/g4t_task_04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh` `L11-L18`)**: `FORCE_FULL=0`, `QUIET_MODE=0`, then a `for arg in "$@"`
  loop with a `case` that sets them for `--full` and `--quiet`; unknown arguments are ignored.
- **Source (`L280-L291`)**: eleven `run_sec "== <n>. ..." sec_<n>` calls (1, 2, 3, 4, 5, 5b, 6, 7,
  8, 9, 10). `tests/test_token_throttling_acceptance.py::test_tto_ec_06_verify_suite_registration`
  requires the literal text `run_sec "== <n>.` for 1-10 and `run_sec "== 5b.`, the literal
  `export VERIFY_SH_ACTIVE=1`, and parses the `SUITES` table with `_parse_verify_suites`.
- **Source (`L293-L600`)**: `RUN_MODE` is `skip`, `doc_only` or `full` from the two content hashes
  in `$GIT_DIR_PATH/.verify_tests_tree_cache`; the scheduler runs
  `(section, mode, path, weight, affects_doc_only)` tuples that exist on disk, prints
  `  ok   [§<sec>] <path> (<s>s)` or `  FAIL [§<sec>] <path> (<s>s)` and
  `Ran <n> test suites in <s>s across <w> workers.`; the cache file is written only when
  `FAILED` is 0. The script ends with `PASS — safe to publish` or
  `FAILED — fix the above before publishing` (`L605-L609`) and its exit status follows `FAILED`.
- **Source (`.agents/quality/python-quality.json`)**: `"heavy_capabilities": ["test", "architecture"]`;
  `"test": ["python3", "-m", "pytest", "-q", "--tb=short", "--maxfail=3", "tests"]`;
  `"architecture": ["bash", "scripts/verify.sh"]`; profiles `pr`, `epic`, `release`, `scheduled`.
- **New contract — flags**: add `STATIC_ONLY=0` and `SUITES_ONLY=0`, set by `--static-only` and
  `--suites-only` in the existing `case`. Directly after the loop, when both are 1, print
  `verify.sh: --static-only and --suites-only are mutually exclusive` to stderr and `exit 2` before
  any section output. Extend the usage comment at the top with both flags.
- **New contract — static sections**: wrap the block from the first `run_sec` call through the
  section 10 call (`L280-L291`, including its blank `echo`) in `if [ "$SUITES_ONLY" -eq 0 ]; then ... fi`
  without changing the `run_sec` lines themselves.
- **New contract — suite sections**: wrap the block from the hash computation through the cache
  write (`L293-L600`) in `if [ "$STATIC_ONLY" -eq 0 ]; then ... fi`. `--full` and `--quiet` keep
  their meaning inside it. The verdict lines and exit status are unchanged.
- **New contract — registry**: add the 16 files below to the `SUITES` table as
  `("33", "pytest", "<path>", <weight>, False)` under a comment
  `# 33. Previously unregistered tests/ suites`, with weight 10 for
  `tests/test_tasks_ui_enhancements.py` and `tests/test_multi_epic_governance_acceptance.py` and 3
  for the others: `tests/test_assistant_orchestrator_handoff.py`, `tests/test_check_tasks_cli.py`, `tests/test_check_tasks_e2e.py`, `tests/test_check_tasks_fsm.py`, `tests/test_check_tasks_server.py`, `tests/test_claude_quota.py`, `tests/test_execution_infra_acceptance.py`, `tests/test_gate_approval_ledger.py`, `tests/test_multi_epic_governance_acceptance.py`, `tests/test_playwright_watchdog.py`, `tests/test_smoke_checklist_generator.py`, `tests/test_task_contract_ergonomics_e2e.py`, `tests/test_tasks_ui_enhancements.py`, `tests/test_vanilla_js_checker.py`, `tests/test_web_quality_integration.py`, `tests/test_workflow_anti_rationalization.py`.
- **New contract — epic suites**: add under `# 34. Gate 4 Throughput suites` the seven entries
  `tests/test_g4t_fix_loop_granularity.py`, `tests/test_g4t_telemetry_guard.py`, `tests/test_g4t_verify_flags.py`, `tests/test_g4t_fail_fast_and_web_steps.py`, `tests/test_g4t_capability_cache.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_g4t_end_to_end_acceptance.py` as `("34", "pytest", "<path>", 15, False)`. Only
  `tests/test_g4t_verify_flags.py` exists when this task finishes; the others are registered ahead of their tasks.
- **New contract — manifest**: set `"test"` to
  `["bash", "scripts/verify.sh", "--suites-only", "--full", "--quiet"]` and `"architecture"` to
  `["bash", "scripts/verify.sh", "--static-only", "--quiet"]`. `heavy_capabilities`, `format`,
  `lint`, `type_check` and all four profiles stay byte-identical. `--quiet` keeps the token-throttling
  guarantee of `TTO-EC-02`: one summary line on a pass and at most 25 trailing lines per failing
  suite or section (`[SE-19]`).
- **Source (`tests/test_polyglot_gate4.py` `L395-L405`)**: `test_tto_ec_02_tail_lines_25_and_python_quiet_flags`
  loops over two token lists, the kit manifest's `capabilities.test` and
  `scaffold_quality_manifest.PLATFORM_CONFIGS["python"]["manifest"]["capabilities"]["test"]`, and
  asserts `-q`, `--tb=short` and `--maxfail=3` in each.
- **New contract — pinned test**: keep the three-flag assertion for the scaffolder template. For
  the kit manifest's `capabilities.test`, assert instead that the token list contains
  `"scripts/verify.sh"`, `"--suites-only"` and `"--quiet"`. Nothing else in the file changes.
- **New contract — tests**: each docstring starts with its bracketed scenario ID. `G4T-HP-04` and
  `G4T-EC-04` run the script in the repository root. `G4T-HP-05` and `G4T-FR-02` build a temporary
  git repository containing only a copy of `scripts/verify.sh` and
  `scripts/test_lifecycle_signals.py` (a one-test `unittest` file, passing or failing), commit it,
  and run the script there with `VERIFY_SH_ACTIVE` removed from the child environment. `G4T-EC-05`
  compares `git ls-files 'tests/test_*.py'` with the quoted paths found in the `SUITES` table.
  `G4T-ST-03` compares the profile lists with the literal lists `["lint", "test"]` for `pr` and
  `["format", "lint", "type_check", "test", "architecture"]` for `epic`, `release` and `scheduled`.

## Definition of Done

- [x] `--static-only` runs sections 1-10 and no suite; `--suites-only` runs the scheduler and no static section; both together exit 2 (V2, V6) — exit 0, 8 passed
- [x] A failing suite fails `--suites-only` and leaves no passing cache file (V2, V6) — exit 0, 8 passed
- [x] Every tracked `tests/test_*.py` file is registered exactly once, including the 16 previously unregistered files and the seven epic suites (V2, V6) — exit 0, 8 passed
- [x] The manifest's `test` and `architecture` commands use the two flags with `--quiet`; profiles and `heavy_capabilities` are unchanged; the pinned quiet-flags test checks `--quiet` for the kit manifest (V2, V3, V6) — exit 0, 8 passed (V2); exit 0, 89 passed (V3)
- [x] Suites that read `verify.sh` or the manifest pass (V3) — exit 0, 89 passed
- [x] The full suite scheduler passes through the new flag (V4) — exit 0, 157 suites passed, PASS — safe to publish
- [x] `ruff`, `ruff format --check`, `mypy`, `bash -n` and JSON parsing pass for the Allowed files (V5) — exit 0

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/gate4_throughput/task_01_restore_green_baseline.md).

## References & Rollback

- Reference HLD: [gate4_throughput.md](../../epic/gate4_throughput/gate4_throughput.md)
- Rollback: revert `scripts/verify.sh`, `.agents/quality/python-quality.json` and the manifest assertion in `tests/test_polyglot_gate4.py`, delete `tests/test_g4t_verify_flags.py`.

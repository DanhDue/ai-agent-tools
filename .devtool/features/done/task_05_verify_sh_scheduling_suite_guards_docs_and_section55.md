---
id: "task_05_verify_sh_scheduling_suite_guards_docs_and_section55"
status: "done"
priority: "high"
assignee: null
epic: "quality_gate_cache_coverage_and_host_load"
dueDate: null
created: "2026-12-18T10:45:00+07:00"
modified: "2026-12-18T07:01:33Z"
completedAt: "2026-12-18T07:01:33Z"
labels: ["architecture", "concurrency", "contract", "feature"]
order: "a05"
review_tier: "full"
---

# Task 05: Harden scripts/verify.sh Scheduling, Add spawns_full_suite Guards, Update Skill Documentation, and Register Section 55

Epic: [quality_gate_cache_coverage_and_host_load](../../epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md)

## Requirement Analysis

`scripts/verify.sh` currently executes `tests/test_cehm_e2e_cdp.py` (`waitFor` default `timeoutMs = 15000`) and `tests/test_vlh_host_gate_and_contract_warn_integration.py` inside the parallel worker stampede, lacks start-load telemetry and an outer `--host-load-gate`, and does not scrub outer `D3NEXUS_HOST_*` variables (`Obs 2416, 2240`); acceptance test suites that spawn full `scripts/verify.sh` lack a `spawns_full_suite` pytest marker and heavy-slot guard (`Obs 2241`); seven quality, coverage, verifier, designer, and parallel-dispatch skill/reference docs need updated contracts (`Obs 2077, 2155, 2174, 2176, 2241, 2244, 2442`); and all five `tests/test_qgcch_*_integration.py` suites must be registered under Section `"55"` isolated cleanly at the tail of `SUITES` in `scripts/verify.sh` so Stage 4 preserves ascending section order (`"54"` -> `"55"` -> `"56"`):

1. **`scripts/verify.sh` serialization, env scrubbing, start-load telemetry & outer `--host-load-gate` (`Obs 2416, 2240`)**: Capture `INHERITED_VERIFY_SH_ACTIVE="${VERIFY_SH_ACTIVE:-}"` before `export VERIFY_SH_ACTIVE=1`, scrub `D3NEXUS_HOST_MEMORY_GATE` / `D3NEXUS_HOST_LOAD_MAX` / `D3NEXUS_HOST_LOAD_WAIT` (unless `D3NEXUS_VERIFY_KEEP_HOST_GATE=1`), add `tests/test_cehm_e2e_cdp.py` (widening `waitFor` default `timeoutMs` to `30000` at `L403`) and `tests/test_vlh_host_gate_and_contract_warn_integration.py` to `TIMING_SENSITIVE_SUITES`, log `(start load <load1:.2f>/<cpus>)` in the suite summary line, and add `--host-load-gate` (`D3NEXUS_VERIFY_HOST_LOAD_MAX` / `D3NEXUS_VERIFY_HOST_LOAD_WAIT`, exiting `75` `BLOCKED: host_busy` without writing `.verify_tests_tree_cache` on outer overload while automatically bypassing and unsetting `D3NEXUS_VERIFY_HOST_LOAD_*` whenever `INHERITED_VERIFY_SH_ACTIVE == "1"` or `D3NEXUS_HEAVY_SLOT_HELD_DIR` is non-empty).
2. **`spawns_full_suite` marker & heavy-slot guard (`Obs 2241`)**: Register `spawns_full_suite` in `tests/conftest.py` and auto-tag `FULL_SUITE_SPAWNING_TESTS = ("tests/test_ohk_docs_and_acceptance.py", "tests/test_token_throttling_acceptance.py")` in `pytest_collection_modifyitems` (leaving `tests/test_token_throttling_acceptance.py` untouched for sibling `Sub-Epic C1b`), and decorate + guard `tests/test_ohk_docs_and_acceptance.py:verify_sh_full_result` with `acquire_heavy_capability_slot` when `VERIFY_SH_ACTIVE != "1"`.
3. **Skill/reference documentation & isolated tail Section `"55"` registration**: Update the 7 target markdown docs, verify `check_document.py` (`0 findings`), register all 5 `tests/test_qgcch_*_integration.py` suites under Section `"55"` isolated cleanly at the tail of `SUITES` in `scripts/verify.sh`, and run the full Level-2 epic integration test blast radius.

## Files

Allowed files:
- `scripts/verify.sh`
- `tests/conftest.py` (amend) — QGCCH-ST-04 register `spawns_full_suite` marker and auto-tag `FULL_SUITE_SPAWNING_TESTS` in `pytest_collection_modifyitems` without touching `tests/test_token_throttling_acceptance.py`
- `tests/test_ohk_docs_and_acceptance.py` (amend) — QGCCH-ST-04 decorate `spawns_full_suite` acceptance tests and wrap live `verify_sh_full_result` execution in `acquire_heavy_capability_slot` at L350-L362
- `tests/test_cehm_e2e_cdp.py` (amend) — QGCCH-HP-07 widen CDP `waitFor` default `timeoutMs` from `15000` to `30000` at L403 alongside `TIMING_SENSITIVE_SUITES` serialization
- `skills/quality_check/SKILL.md`
- `skills/quality_check/references/gate4-speed-guide.md`
- `skills/quality_check/references/executive-report-format.md`
- `skills/python-quality-check/SKILL.md`
- `skills/dev-implementation/references/gate4-semantic-integrity.md`
- `skills/dev-designer/references/design-risk-sections.md`
- `skills/dispatching-parallel-agents/SKILL.md`
- `tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py` (new)

Read-only context:
- `.devtool/epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md`
- `.devtool/epic/quality_gate_cache_coverage_and_host_load/bdd_scenarios.md`
- `tests/test_token_throttling_acceptance.py`
- `tests/test_vlh_host_gate_and_contract_warn_integration.py`
- `tests/test_gfhs_end_to_end_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:doc_quality_check`.
- Auto-tagging `FULL_SUITE_SPAWNING_TESTS` inside `tests/conftest.py:pytest_collection_modifyitems` lets `pytest -m "not spawns_full_suite"` skip both `test_ohk_docs_and_acceptance.py` and `test_token_throttling_acceptance.py` with zero edits to `test_token_throttling_acceptance.py` (preserving strict file isolation from `Sub-Epic C1b`).
- Capturing `INHERITED_VERIFY_SH_ACTIVE` before `export VERIFY_SH_ACTIVE=1` and unsetting `D3NEXUS_VERIFY_HOST_LOAD_*` immediately after reading them guarantees nested `verify.sh` invocations inside acceptance suites never re-trigger `--host-load-gate`.
- Keeping Section `"55"` isolated cleanly at the tail of `SUITES` in `scripts/verify.sh` makes Stage 4 ordering across concurrent sibling epics (`"54"` -> `"55"` -> `"56"`) deterministic and conflict-minimal.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (`863` lines): top-level `VERIFY_SH_ACTIVE` & CLI flag parsing (`L1-L75`), `SUITES` tail (`L755-L775`, appending Section `"55"` cleanly at the end of `SUITES`), `TIMING_SENSITIVE_SUITES` (`L777-L785`), and parallel/serial scheduler + final summary (`L790-L863`).
  - `tests/conftest.py` (`33` lines): `pytest_configure` / `pytest_collection_modifyitems` (`L1-L33`).
  - `tests/test_ohk_docs_and_acceptance.py` (`428` lines): `verify_sh_full_result` (`L350-L362`), `test_ohk_ar_03_verify_sh_passes` (`L405`), and `test_ohk_ar_03_integration` (`L423`).
  - `tests/test_cehm_e2e_cdp.py` (`766` lines): inline Node harness `waitFor` (`L401-L412`).
  - `skills/quality_check/references/gate4-speed-guide.md` (`218` lines): `## Reading timings and declaring speed-ups` (`L40-L75`) and `## Host load gate and worktree tokens` (`L76-L110`).
- **Downstream Callers**: `tests/test_vlh_host_gate_and_contract_warn_integration.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_fpg_governance_text.py`, `tests/test_fpg_english_only_text.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `tests/conftest.py` marker auto-tagging, `verify.sh` `--host-load-gate` / `TIMING_SENSITIVE_SUITES` / Section `"55"`, and documentation contract assertions.

### BDD SCENARIOS

Covers: QGCCH-HP-07, QGCCH-EC-06, QGCCH-ST-04, QGCCH-AR-03, QGCCH-AR-04

```gherkin
Scenario: [QGCCH-HP-07] [Tier C - Integration] scripts/verify.sh schedules CDP and host-gate suites in TIMING_SENSITIVE_SUITES, scrubs outer D3NEXUS_HOST_* overrides, and logs start load
Given the repository "scripts/verify.sh" and "tests/test_cehm_e2e_cdp.py" plus a synthetic single-suite "verify.sh" run invoked with outer "D3NEXUS_HOST_MEMORY_GATE=4" and "D3NEXUS_HOST_LOAD_MAX=0.01"
When "TIMING_SENSITIVE_SUITES" in "scripts/verify.sh" and "waitFor" in "tests/test_cehm_e2e_cdp.py" are inspected and the synthetic suite dumps its inherited environment and suite summary line
Then "TIMING_SENSITIVE_SUITES" contains both "tests/test_cehm_e2e_cdp.py" and "tests/test_vlh_host_gate_and_contract_warn_integration.py", and "waitFor" in "tests/test_cehm_e2e_cdp.py" defaults "timeoutMs" to 30000
And the synthetic suite observes "D3NEXUS_HOST_MEMORY_GATE" and "D3NEXUS_HOST_LOAD_MAX" unset in its child environment while the final summary line preserves "Ran " and "  ok   == 11–16." and includes "(start load "

Scenario: [QGCCH-EC-06] [Tier C - Integration] scripts/verify.sh --host-load-gate exits 75 without caching when overloaded and bypasses automatically under nested VERIFY_SH_ACTIVE=1 or held heavy slot
Given a synthetic "scripts/verify.sh --host-load-gate" invocation configured with "D3NEXUS_VERIFY_HOST_LOAD_MAX=0.01" and "D3NEXUS_VERIFY_HOST_LOAD_WAIT=0" on an active host
When invoked (a) as a top-level outer command with "VERIFY_SH_ACTIVE" unset and "D3NEXUS_HEAVY_SLOT_HELD_DIR" unset, (b) with inherited "VERIFY_SH_ACTIVE=1", and (c) with non-empty "D3NEXUS_HEAVY_SLOT_HELD_DIR"
Then outer invocation (a) exits with code 75, prints "BLOCKED: host_busy" to stderr, and does not write ".verify_tests_tree_cache"
And nested invocations (b) and (c) bypass the load gate, unset "D3NEXUS_VERIFY_HOST_LOAD_MAX" and "D3NEXUS_VERIFY_HOST_LOAD_WAIT" for child processes, and exit with code 0

Scenario: [QGCCH-ST-04] [Tier C - Integration] pytest spawns_full_suite marker deselects full-suite-spawning acceptance tests without editing test_token_throttling_acceptance.py and guards live OHK full-suite runs with a heavy slot
Given `tests/conftest.py` defining `FULL_SUITE_SPAWNING_TESTS` for `tests/test_ohk_docs_and_acceptance.py` and `tests/test_token_throttling_acceptance.py` and `test_ohk_docs_and_acceptance.py:verify_sh_full_result`
When `python3 -m pytest --collect-only -q -m "not spawns_full_suite" tests/test_ohk_docs_and_acceptance.py tests/test_token_throttling_acceptance.py` runs, and `verify_sh_full_result()` executes with `VERIFY_SH_ACTIVE` unset and a mocked `subprocess.run` under `D3NEXUS_LOCK_DIR` (`D3NEXUS_HEAVY_QUALITY_SLOTS=1`)
Then collection deselects the `spawns_full_suite` acceptance tests in both files while `git diff -- tests/test_token_throttling_acceptance.py` remains empty
And `verify_sh_full_result()` acquires `heavy_quality_slot_1.lock` and passes `D3NEXUS_HEAVY_SLOT_HELD_DIR` into the spawned `verify.sh` environment

Scenario: [QGCCH-AR-03] [Tier C - Integration] Updated quality, coverage, verifier, designer, and parallel-dispatch skill/reference docs codify all C2b contracts and pass check_document.py
Given `skills/quality_check/SKILL.md`, `skills/quality_check/references/gate4-speed-guide.md`, `skills/quality_check/references/executive-report-format.md`, `skills/python-quality-check/SKILL.md`, `skills/dev-implementation/references/gate4-semantic-integrity.md`, `skills/dev-designer/references/design-risk-sections.md`, and `skills/dispatching-parallel-agents/SKILL.md`
When their contents are verified for `--plan`, `--no-cache`, `--base-ref`, `required_outputs`, `--write-package-floors`, unmasked ratchet verification, `<base_ref>...HEAD` git-history failure attribution, `.devtool/state/` `quality_active.json` sentinel exclusions, and `-m "not spawns_full_suite"`, and `check_document.py` runs across all 7 files
Then every required operational rule and CLI flag is documented accurately and `check_document.py` exits with code 0 (`0 findings`)

Scenario: [QGCCH-AR-04] [Tier C - Integration] scripts/verify.sh isolates Section 55 at the tail of SUITES with all 5 QGCCH integration suites and passes --static-only
Given `scripts/verify.sh` registering Section `"55"` at the tail of `SUITES`
When `SUITES` entries for Section `"55"` are parsed and `env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` executes
Then Section `"55"` registers `tests/test_qgcch_cache_and_contract_provenance_integration.py`, `tests/test_qgcch_coverage_and_executive_report_integration.py`, `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py`, `tests/test_qgcch_polyglot_runner_integration.py`, and `tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py` (with `test_qgcch_verify_docs_and_e2e_acceptance_integration.py` smoke-eligible `"True"`) isolated cleanly at the tail of `SUITES`
And `verify.sh --static-only --quiet` exits with code 0
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py::test_qgcch_hp_07_verify_sh_timing_sensitive_suites_host_env_scrub_and_start_load` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_host_gate_and_contract_warn_integration.py tests/test_gfhs_end_to_end_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_fpg_governance_text.py tests/test_fpg_english_only_text.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/conftest.py tests/test_ohk_docs_and_acceptance.py tests/test_cehm_e2e_cdp.py tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py && ruff format --check tests/conftest.py tests/test_ohk_docs_and_acceptance.py tests/test_cehm_e2e_cdp.py tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py && mypy tests/conftest.py tests/test_ohk_docs_and_acceptance.py tests/test_cehm_e2e_cdp.py tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py --ignore-missing-imports --follow-imports=silent && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/quality_check/SKILL.md skills/quality_check/references/gate4-speed-guide.md skills/quality_check/references/executive-report-format.md skills/python-quality-check/SKILL.md skills/dev-implementation/references/gate4-semantic-integrity.md skills/dev-designer/references/design-risk-sections.md skills/dispatching-parallel-agents/SKILL.md && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/quality_gate_cache_coverage_and_host_load/bdd_scenarios.md --tasks .devtool/epic/quality_gate_cache_coverage_and_host_load/task_*.md && env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/quality-gate-cache-coverage-and-host-load.xml tests/test_qgcch_cache_and_contract_provenance_integration.py tests/test_qgcch_coverage_and_executive_report_integration.py tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py tests/test_qgcch_polyglot_runner_integration.py tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py` | exit 0; results build/test-results/quality-gate-cache-coverage-and-host-load.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh`, `tests/test_cehm_e2e_cdp.py:403`)**:
  - Save `INHERITED_VERIFY_SH_ACTIVE="${VERIFY_SH_ACTIVE:-}"` before `export VERIFY_SH_ACTIVE=1`, and `unset D3NEXUS_HOST_MEMORY_GATE D3NEXUS_HOST_LOAD_MAX D3NEXUS_HOST_LOAD_WAIT` unless `D3NEXUS_VERIFY_KEEP_HOST_GATE == "1"`.
  - Add `--host-load-gate` CLI option reading `VERIFY_HOST_LOAD_MAX="${D3NEXUS_VERIFY_HOST_LOAD_MAX:-}"` (defaulting to `"1.0"` when `--host-load-gate` flag is passed) and `VERIFY_HOST_LOAD_WAIT="${D3NEXUS_VERIFY_HOST_LOAD_WAIT:-600}"`, then `unset D3NEXUS_VERIFY_HOST_LOAD_MAX D3NEXUS_VERIFY_HOST_LOAD_WAIT` immediately so child processes never inherit them. Bypass the load gate whenever `INHERITED_VERIFY_SH_ACTIVE == "1"` or `[[ -n "${D3NEXUS_HEAVY_SLOT_HELD_DIR:-}" ]]`; otherwise poll `os.getloadavg()[0] / os.cpu_count()` every `5s` up to `VERIFY_HOST_LOAD_WAIT` before running suites, printing `BLOCKED: host_busy (load ratio ...)` to stderr and exiting `75` without touching `.verify_tests_tree_cache` if overloaded.
  - Expand `TIMING_SENSITIVE_SUITES` (`L777-L782`) to include `"tests/test_cehm_e2e_cdp.py"` and `"tests/test_vlh_host_gate_and_contract_warn_integration.py"`, widen `waitFor` default `timeoutMs = 30000` in `tests/test_cehm_e2e_cdp.py:403`, and print `(start load <load1>/<cpus>)` in the suite summary line while preserving `"Ran "` and `"  ok   == 11–16."` substrings (`tests/test_vlh_host_gate_and_contract_warn_integration.py` / `tests/test_ohk_docs_and_acceptance.py` compatibility).
  - Declare `FULL_SUITE_SPAWNING_TESTS=("tests/test_ohk_docs_and_acceptance.py" "tests/test_token_throttling_acceptance.py")` in `scripts/verify.sh` and register Section `"55"` isolated cleanly at the tail of `SUITES` with all 5 `tests/test_qgcch_*_integration.py` files (`tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py` smoke `"True"`, the other 4 `"False"`).
- **Source (`tests/conftest.py`, `tests/test_ohk_docs_and_acceptance.py:350-362, 405, 423`)**:
  - Define `FULL_SUITE_SPAWNING_TESTS = ("tests/test_ohk_docs_and_acceptance.py", "tests/test_token_throttling_acceptance.py")` in `tests/conftest.py`, register `spawns_full_suite` in `pytest_configure`, and in `pytest_collection_modifyitems` mark items in `test_ohk_docs_and_acceptance.py` (`test_ohk_ar_03_verify_sh_passes`, `test_ohk_ar_03_integration`) and `test_token_throttling_acceptance.py` (`test_full_verify_sh_passes` / items matching `verify_sh` full-suite acceptance) with `pytest.mark.spawns_full_suite` without modifying `tests/test_token_throttling_acceptance.py`.
  - In `tests/test_ohk_docs_and_acceptance.py:verify_sh_full_result()`, when `os.environ.get("VERIFY_SH_ACTIVE") != "1"`, acquire `with _host_heavy_semaphore.acquire_heavy_capability_slot(..., provider_id="pytest", capability="verify_sh_full") as slot_idx:` (`acquire_heavy_capability_slot` yields `int | None` and writes JSON metadata into `heavy_quality_slot_<slot_idx>.lock`) and export `D3NEXUS_HEAVY_SLOT_HELD_DIR=str(lock_dir.resolve())` into the spawned `verify.sh` environment when `slot_idx is not None`.
- **New contract (7 skill & reference docs)**:
  - `skills/quality_check/SKILL.md`, `skills/quality_check/references/gate4-speed-guide.md`, and `skills/quality_check/references/executive-report-format.md`: document `--plan`, `--no-cache`, `--base-ref` auto-derivation (`check_quality.json` `base_ref`), `required_outputs`, `--host-memory-gate` / `--host-load-max`, `host_low_swap_disk`, `KIT_PROVENANCE_HINT`, and `## Check Details`.
  - `skills/python-quality-check/SKILL.md`: document `--write-package-floors`, `ROUND_FLOOR` truncation, and evaluating `check_diff_coverage.py` ratchets even when `pytest` exits non-zero on base-branch checks (`#2077`).
  - `skills/dev-implementation/references/gate4-semantic-integrity.md`: require `git log` / `git diff <base_ref>...HEAD` + base-commit probe evidence before attributing any failure as `"unrelated"` / `"pre-existing"` / `"flaky"` (`#2244`).
  - `skills/dev-designer/references/design-risk-sections.md`: add a concise note that `.devtool/state/` live-store sentinel snapshots must exclude transient `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*` heartbeat files (`#2442`).
  - `skills/dispatching-parallel-agents/SKILL.md`: document `-m "not spawns_full_suite"` when running parallel ad-hoc pytest slices (`#2241`).

## Definition of Done

- [x] `scripts/verify.sh` serializes `test_cehm_e2e_cdp.py` (`timeoutMs = 30000`) and `test_vlh_host_gate_and_contract_warn_integration.py` in `TIMING_SENSITIVE_SUITES`, scrubs outer `D3NEXUS_HOST_*` overrides, logs `start load`, and enforces outer-only `--host-load-gate` (`exit 75`) with nested bypass (V2, V3) — verified via V2 GREEN & V3 REGRESSION PASS
- [x] `tests/conftest.py` registers and auto-tags `spawns_full_suite` across `FULL_SUITE_SPAWNING_TESTS` without touching `test_token_throttling_acceptance.py`, and `test_ohk_docs_and_acceptance.py:verify_sh_full_result` holds a host heavy slot (V2, V3) — verified via V2 GREEN & V3 REGRESSION PASS (`git diff -- tests/test_token_throttling_acceptance.py` empty)
- [x] All 7 skill and reference documents codify the C2b contracts and pass `check_document.py` with `0 findings` (V2, V4) — verified via V2 GREEN, V4 TIER-B PASS (`0 findings`), and 126 downstream doc-contract tests
- [x] Section `"55"` is isolated cleanly at the tail of `SUITES` in `scripts/verify.sh` with all 5 `tests/test_qgcch_*_integration.py` suites and `verify.sh --static-only` passes (V4) — verified via V2 GREEN & V4 TIER-B PASS
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across Allowed Python files (V4) — verified via V4 TIER-B PASS
- [x] All 5 QGCCH integration suites pass together with a fresh JUnit XML report at `build/test-results/quality-gate-cache-coverage-and-host-load.xml` (V5) — verified via V5 TIER-C PASS (25/25 BDD scenarios covered)
- [ ] Review charter load-bearing changes to `scripts/verify.sh` and `skills/**/*.md` and close all 13 C2b observations upon Stage 4 merge (Gate 5)

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/quality_gate_cache_coverage_and_host_load/task_01_capability_cache_required_outputs_and_schemas.md), [Task 02](../../epic/quality_gate_cache_coverage_and_host_load/task_02_diff_coverage_not_applicable_and_ratchet_truncation.md), [Task 03](../../epic/quality_gate_cache_coverage_and_host_load/task_03_host_pressure_oom_guard_and_bench_slot.md), [Task 04](../../epic/quality_gate_cache_coverage_and_host_load/task_04_polyglot_runner_base_ref_plan_nocache_and_attribution.md) (Wave 3).

## References & Rollback

- Reference HLD: [quality_gate_cache_coverage_and_host_load.md](../../epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md)
- Rollback: Revert `scripts/verify.sh`, `tests/conftest.py`, `tests/test_ohk_docs_and_acceptance.py`, `tests/test_cehm_e2e_cdp.py`, and the 7 skill/reference markdown files; delete `tests/test_qgcch_verify_docs_and_e2e_acceptance_integration.py`.

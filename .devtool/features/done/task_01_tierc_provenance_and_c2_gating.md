---
id: "task_01_tierc_provenance_and_c2_gating"
status: "done"
priority: "high"
assignee: null
epic: "tierc_provenance_done_gate_and_shift_left_replay"
dueDate: null
created: "2026-12-22T08:10:00+07:00"
modified: "2026-12-22T11:47:40Z"
completedAt: "2026-12-22T11:47:40Z"
labels: ["feature", "security", "contract"]
order: "a01"
review_tier: "full"
---

# Task 01: Tier C Provenance, Duplicate Scenario Guard, Tier A Finalize, C2 Needs & Slot Security

Epic: [tierc_provenance_done_gate_and_shift_left_replay](../../epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md)

## Requirement Analysis

Resolve eight Tier C provenance, traceability, device-bound C2 gating, and pre-merge security defects (`#0052`, `#2196`, `#2199`, `#2235`, `#2243`, `#2399`, `#2149`, and slot-diff security from `#2373`):

1. **Shared `result_reports.is_valid_integration_provenance` in `check_task_contract.py --design` (`#0052`, `#2196`, `#2235`, `#2399`)**:
   - In `skills/dev-implementation/resources/scripts/result_reports.py`, expose a helper `derive_expected_classname(path_or_stem: str, stack: str)` (pytest dotted module path, Dart file path, Rust `<crate>::<test_binary_stem>`) so both `--design` and execution-time provenance share the exact `is_valid_integration_provenance` rule.
   - In `skills/dev-implementation/resources/scripts/check_task_contract.py --design`, for every task whose `Covers:` includes a `[Tier C - Integration]` scenario:
     - Validate every `TIER-C` row's test path or Rust `cargo nextest` `--test <stem>` target through `result_reports.is_valid_integration_provenance`; fail with a clear diagnostic naming the derived classname when no integration token is present.
     - Warn when a multi-crate Rust `cargo nextest run -p crate_a -p crate_b` command specifies fewer `--test` targets than `-p` crates (`#0052`).
     - Fail when a `Covers:` scenario has no declared `TIER-C` results report or when a `TIER-C` row filters on a single existing test name lacking any `Covers:` identifier while the task allows no rename/new test (`#2235`).
2. **Duplicate scenario ID detection in `check_bdd_traceability.py` (`#2199`)**:
   - In `skills/dev-implementation/resources/scripts/check_bdd_traceability.py` (`report_results`, `L227-L249`), report a problem whenever a scenario ID appears on more than one distinct test case in the results report, and verify `[Tier C - Integration]` hits satisfy `is_valid_integration_provenance`.
3. **Result-proven `[Tier A - Unit]` acceptance & slot-diff security scan in `manage_worker_pool.py` (`#2243`, `#2373`)**:
   - In `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`_run_finalize_mechanical_gates`, `L2380-L2462`), when `check_bdd_traceability.py tests --roots ...` reports an uncovered `[Tier A - Unit]` scenario ID, check whether `evidence/<task_id>.json` already proves that `[Tier A - Unit]` ID passed in a declared `TIER-C` result report; accept it if proven.
   - Before merging a finalized slot, if `.agents/quality/*-quality.json` declares a `security` capability, run it against the slot's changed files (non-history scan) and return `MECHANICAL_GATE_FAILED` on non-zero exit so fake credentials never enter branch history (`#2373`).
4. **Device-bound Tier C2 `Needs:` allowlist across all phases (`#2149`)**:
   - In `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (`TierCTaxonomy.check_tier_c_rows`, `L2567-L2621`), inspect `RED`, `GREEN`, `REGRESSION`, and `TIER-C` rows.
   - Define `RECOGNIZED_DEVICE_NEEDS_TOKENS = frozenset({"FLUTTER_DEVICE", "ANDROID_DEVICE", "ANDROID_EMULATOR", "IOS_SIMULATOR", "PLAYWRIGHT_BROWSER", "DOCKER_LIVE", "RUST_LIVE_ENV"})`.
   - Only exempt a row matching `tier_c2_command_patterns` when its `Needs:` intersects `RECOGNIZED_DEVICE_NEEDS_TOKENS` or contains the stack's `default_needs_hint`. Emit a problem (blocking error) when a `RED` row matches a Tier C2 pattern without a recognized device/runtime `Needs:` token, and a warning for `GREEN`/`REGRESSION`/`TIER-C`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/result_reports.py`
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `skills/dev-implementation/resources/scripts/check_bdd_traceability.py`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `tests/test_stack_lifecycle_registry.py` (amend) — Role 1.0 authorized: TPDR-ST-01 (#2149) checks C2 Needs across RED/GREEN/REGRESSION/TIER-C rows; switched non-C2 skip probe row to MEASURE
- `tests/test_tpdr_provenance_and_c2_integration.py` (new)

Read-only context:
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/tierc_provenance_done_gate_and_shift_left_replay.md`
- `.devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/bdd_scenarios.md`
- `tests/test_plq_task_contract_polyglot.py`
- `tests/test_rpcph_design_gates_and_rust_grammar_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Sharing `result_reports.is_valid_integration_provenance` eliminates design-vs-execution drift across Python, Dart, and Rust.
- `TPDR-HP-01` snapshots checkout `.devtool/state/` (excluding `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, `.tmp-*`) before and after execution as the live-store sentinel.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/result_reports.py` (`355` lines): `INTEGRATION_POSITIVE_PATTERNS` (`L139-L152`), `is_valid_integration_provenance` (`L262-L274`), `verdicts` (`L306-L337`), plus new `derive_expected_classname`.
  - `skills/dev-implementation/resources/scripts/check_task_contract.py` (`5767` lines): `check_task` (`L5330-L5478`), plus new `check_tier_c_provenance`.
  - `skills/dev-implementation/resources/scripts/check_bdd_traceability.py` (`329` lines): `report_results` (`L227-L249`).
  - `skills/dev-implementation/resources/scripts/manage_worker_pool.py` (`4198` lines): `_run_finalize_mechanical_gates` (`L2380-L2462`), `finalize_slot` (`L2612-L2660`), plus new `_run_slot_security_gate`.
  - `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (`2668` lines): `check_tier_c_rows` (`L2567-L2621`), plus new `RECOGNIZED_DEVICE_NEEDS_TOKENS`.
- **Downstream Callers**: `tests/test_plq_task_contract_polyglot.py`, `tests/test_rpcph_design_gates_and_rust_grammar_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: TPDR-HP-01, TPDR-EC-01, TPDR-ST-01, TPDR-AR-01, TPDR-FR-01

```gherkin
Scenario: [TPDR-HP-01] [Tier C - Integration] Design check validates Tier C provenance across Python, Dart, and Rust nextest stems without mutating live state
Given a temporary git repository with tasks covering "[Tier C - Integration]" scenarios using "tests/test_flow_integration.py", "test/integration/flow_integration_test.dart", and "cargo nextest run -p crate_a --test flow_integration", and a pre-run snapshot of checkout ".devtool/state/" excluding "quality_active.json", ".quality_active.lock", "*.lock", "*.tmp", and ".tmp-*"
When "check_task_contract.py --design" executes on the temporary repository
Then the validator exits 0 with 0 problems after running "result_reports.is_valid_integration_provenance" on every derived classname, and the post-run ".devtool/state/" snapshot matches the pre-run snapshot byte-for-byte

Scenario: [TPDR-EC-01] [Tier C - Integration] Multi-crate Rust nextest -p warning and Tier A unit result-proven finalize-slot acceptance
Given a temporary git repository with (a) a Rust task whose "HLD Integration results" passes "-p crate_a -p crate_b" with only one "--test" binary stem, and (b) a task covering a "[Tier A - Unit]" scenario tested in-source outside "Integration test roots" whose TIER-C JUnit report recorded PASS
When "check_task_contract.py --design" evaluates (a) and "manage_worker_pool.py" "_run_finalize_mechanical_gates" evaluates (b)
Then (a) emits a multi-crate "--test" coverage warning and (b) passes finalize-slot because the declared TIER-C result report proves the "[Tier A - Unit]" scenario

Scenario: [TPDR-ST-01] [Tier C - Integration] Device-bound Tier C2 Needs heuristic inspects RED, GREEN, REGRESSION, and TIER-C rows against recognized runtime tokens
Given tasks whose RED and TIER-C rows run "fvm flutter test integration_test/app_test.dart" with (a) "Needs: SHARE_TEST_DOMAIN" (non-device env var) and (b) "Needs: FLUTTER_DEVICE" (recognized device token)
When "TierCTaxonomy.check_tier_c_rows" evaluates both tasks
Then (a) flags a problem on the RED row and a warning on the TIER-C row because "SHARE_TEST_DOMAIN" is not a recognized device/runtime token, while (b) passes with 0 problems and 0 warnings

Scenario: [TPDR-AR-01] [Tier C - Integration] finalize-slot security scan blocks a fake credential literal in the slot diff before merge commit
Given a temporary git repository with a quality manifest declaring a "security" capability that rejects "sk-live-" literals and a worker slot diff adding "API_KEY = 'sk-live-1234567890'" inside a unit test
When "manage_worker_pool.py" "_run_finalize_mechanical_gates" runs before merging the slot
Then finalize-slot rejects the slot with "MECHANICAL_GATE_FAILED" naming the security violation before any merge commit enters branch history

Scenario: [TPDR-FR-01] [Tier C - Integration] Design gate rejects Tier C test paths lacking integration tokens and check_bdd_traceability rejects duplicate scenario IDs
Given a temporary git repository with (a) a Tier C task naming "tests/test_vint_proof_workspace.py" (no integration token), (b) a Rust Tier C task naming "--test video_bdd" (no integration token), and (c) a JUnit XML report tagging "[TPDR-HP-01]" on two separate test cases
When "check_task_contract.py --design" evaluates (a) and (b) and "check_bdd_traceability.py tests --results" evaluates (c)
Then (a) and (b) both exit 1 naming the invalid integration provenance classname, and (c) exits 1 reporting the duplicate scenario ID
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_provenance_and_c2_integration.py::test_tpdr_hp_01_design_validates_tier_c_provenance_and_live_store` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_tpdr_provenance_and_c2_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_plq_task_contract_polyglot.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/result_reports.py skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/check_bdd_traceability.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_tpdr_provenance_and_c2_integration.py && ruff format --check skills/dev-implementation/resources/scripts/result_reports.py skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/check_bdd_traceability.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_tpdr_provenance_and_c2_integration.py && mypy skills/dev-implementation/resources/scripts/result_reports.py skills/dev-implementation/resources/scripts/check_task_contract.py skills/dev-implementation/resources/scripts/check_bdd_traceability.py skills/dev-implementation/resources/scripts/manage_worker_pool.py skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_tpdr_provenance_and_c2_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/tpdr-task-01.xml tests/test_tpdr_provenance_and_c2_integration.py` | exit 0; results build/test-results/tpdr-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/result_reports.py:139-152,262-274,306-337`)**:
  - Add `derive_expected_classname(target: str, stack: str) -> str`: for `python` convert `tests/a/test_foo.py` to `tests.a.test_foo`; for `rust` format `<crate>::<stem>` (or `<stem>`); for `flutter`/`dart` keep normalized path. Validate via `is_valid_integration_provenance(Case("", classname, "passed"), scenario_id)`.
- **Source (`skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py:2567-2621`)**:
  - Define `RECOGNIZED_DEVICE_NEEDS_TOKENS = frozenset({"FLUTTER_DEVICE", "ANDROID_DEVICE", "ANDROID_EMULATOR", "IOS_SIMULATOR", "PLAYWRIGHT_BROWSER", "DOCKER_LIVE", "RUST_LIVE_ENV"})`.
  - Check `row.phase in ("RED", "GREEN", "REGRESSION", "TIER-C")`; skip heuristic only when `any(tok in RECOGNIZED_DEVICE_NEEDS_TOKENS or tok == c_policy.default_needs_hint for tok in needs)`.
- **Source (`skills/dev-implementation/resources/scripts/manage_worker_pool.py:2380-2462`)**:
  - In `_run_finalize_mechanical_gates`, pass `--ids` only for scenarios NOT already proven as passing `[Tier A - Unit]` cases in `evidence/<task_id>.json`, and invoke `_run_slot_security_gate(slot_path, repo_root)` before returning `None`.

## Definition of Done

- [x] `result_reports.is_valid_integration_provenance` enforced statically in `check_task_contract.py --design` for Python, Dart, and Rust nextest stems plus multi-crate `-p` warnings (V2, V3, V5) — exit 0, 10 passed (V2/V5), 43 passed (V3)
- [x] `check_bdd_traceability.py` rejects duplicate scenario IDs across multiple test cases (V2, V5) — exit 0, 10 passed
- [x] `manage_worker_pool.py` accepts result-proven `[Tier A - Unit]` scenarios and blocks fake credentials via pre-merge slot security scan (V2, V5) — exit 0, 10 passed
- [x] `_stack_lifecycle_registry.py` enforces recognized device/runtime `Needs:` tokens across `RED`, `GREEN`, `REGRESSION`, and `TIER-C` rows (V2, V3, V5) — exit 0, 10 passed (V2/V5), 43 passed (V3)
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, 6 files clean

## Dependencies & Blockers

- Blocked by: none (Wave 1)

## References & Rollback

- Rollback: revert the Task 01 commit; no external state or schema migrations are introduced.

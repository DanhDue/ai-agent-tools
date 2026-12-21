---
id: "task_03_design_gates_manifests_and_rust_grammar"
status: "done"
priority: "high"
assignee: null
epic: "readiness_packaging_and_contract_parser_hardening"
dueDate: null
created: "2026-12-21T20:45:00+07:00"
modified: "2026-12-21T16:31:02Z"
completedAt: "2026-12-21T16:31:02Z"
labels: ["feature", "design-gates", "rust"]
order: "a03"
review_tier: "full"
---

# Task 03: Design Gates, Multi-Stack Manifests, Rust Grammar, and Verification Reference

Epic: [readiness_packaging_and_contract_parser_hardening](../../epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md)

## Requirement Analysis

Resolve six design-time contract gates and multi-stack grammar defects (`#2048`, `#2051`, `#2098`, `#2460`, `#2168`, `#2400`; `LCD-2`):

1. **Workspace lockfile and cross-package manifest warnings (`#2048`, `#2051`)**:
   - In `skills/dev-implementation/resources/scripts/check_task_contract.py` (`--design`), emit a non-blocking warning when `Allowed files` touches a workspace member manifest (`packages/*/pubspec.yaml`, `packages/*/package.json`, `crates/*/Cargo.toml`) while a tracked root lockfile (`pubspec.lock`, `pnpm-lock.yaml`, `package-lock.json`, `yarn.lock`) exists and is absent from `Allowed files` (keeping the existing hard error for `Cargo.lock`). Also warn when two parallel (non-ancestor) tasks both claim the same shared root lockfile.
   - Emit a non-blocking warning when `Allowed files` under subpackage `P` (`packages/<P>/...` or `crates/<P>/...`) pairs with `Allowed files` or `Read-only context` in sibling subpackage `Q` while `P`'s manifest exists, does not mention `Q`, and is absent from `Allowed files`.
2. **Rust `--test <stem>` downstream caller matching and Cargo `RED` `exit 101` rule (`#2098`, `#2460`, `LCD-2`)**:
   - Extend `_extract_command_target_tokens` / `_token_covers_caller_test` (`L1274-L1330`) so `cargo test ... --test <stem>` and `cargo nextest run ... --test <stem>` match Rust downstream caller test files `**/tests/<stem>.rs` (scoped to `-p <crate>` when present).
   - Add `check_cargo_red_exit_code` in `--design` to fail any `RED` row running `cargo test` or `cargo nextest run` whose `Expect` specifies `exit 1`, suggesting `exit 101; contains "test result: FAILED"`.
   - Amend the four pinned `cargo test` `RED` `exit 1` fixtures in `tests/test_phase2a_validator_parity.py` (`L617`, `L651`) and `tests/test_v142_task_contract_and_dispatch.py` (`L461`, `L502`) to `exit 101`.
   - Update `skills/dev-designer/references/verification-rows.md` (`L160`) Rust `RED` example to `exit 101; contains "test result: FAILED"` and document Cargo `--test <stem>` caller matching, per-symbol `new` prefix grammar (`#2098`), and `check_bdd_traceability.py` required flags (`#2057`).
3. **Per-task R6 `Integration results:` coverage in `--design` (`#2168`)**:
   - When `--hld` is passed to `check_task_contract.py --design`, verify that every `TIER-C` test file token matching `tc.parse_integration_test_roots(hld_text)` appears in at least one `tc.parse_integration_results(hld_text)` command.
4. **Return-shape / output-change caller warning (`#2400`)**:
   - In `--design`, when a task's `Target Files & Symbols` names an existing symbol (length `>= 5`) and the task text carries return-shape/output-change cues (`return shape`, `returns`, `signature`, `emits warning`, `output format`), scan tracked test files for `\b<symbol>\b`; if `1..25` test files match and any are absent from `Allowed files`, `Read-only context`, and `Downstream Callers`, emit a non-blocking warning listing them.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `skills/dev-designer/references/verification-rows.md`
- `tests/test_phase2a_validator_parity.py` (amend) — `#2460` updates 2 pinned cargo test RED rows from exit 1 to exit 101
- `tests/test_v142_task_contract_and_dispatch.py` (amend) — `#2460` updates 2 pinned cargo test RED rows from exit 1 to exit 101
- `tests/test_rpcph_design_gates_and_rust_grammar_integration.py` (new)

Read-only context:
- `.devtool/epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md`
- `.devtool/epic/readiness_packaging_and_contract_parser_hardening/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/test_check_task_contract.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Keeping `#2048`, `#2051`, and `#2400` as non-blocking warnings ensures zero false-positive Gate 2 halts while surfacing missing lockfiles, cross-package manifests, and unlisted test callers before Stage 3 workers run.
- Bounding `#2400` symbol scans to symbols of length `>= 5` with `1..25` matching test files avoids noisy warnings on generic identifiers and preserves `0 WARN` on existing fixtures.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/check_task_contract.py` (`4002` lines): `_token_covers_caller_test` (`L1274-L1281`), `_extract_command_target_tokens` (`L1300-L1325`), `check_task` (`L3571-L3660`), `main` (`L3895-L3960`), plus new `check_cargo_red_exit_code`, new `check_monorepo_manifest_and_lockfile`, new `check_hld_r6_coverage`, and new `check_return_shape_callers`.
  - `skills/dev-designer/references/verification-rows.md` (`202` lines): Rust section (`L156-L185`).
  - `tests/test_phase2a_validator_parity.py` (`1046` lines): `test_cargo_toml_requires_tracked_cargo_lock_unless_locked_flag` (`L600-L665`).
  - `tests/test_v142_task_contract_and_dispatch.py` (`L455-L515`): Rust integration-only RED fixture rows.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_check_task_contract.py`, `tests/test_phase2a_validator_parity.py`, `tests/test_v142_task_contract_and_dispatch.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RPCPH-HP-03, RPCPH-EC-03, RPCPH-ST-03, RPCPH-AR-03, RPCPH-FR-03

```gherkin
Scenario: [RPCPH-HP-03] [Tier C - Integration] check_task_contract matches Rust --test <stem> downstream callers and passes valid cargo test RED exit 101 rows
Given a temporary Rust workspace repository containing "crates/api/Cargo.toml", "Cargo.lock", "crates/api/src/lib.rs", and "crates/api/tests/api_flow.rs" listed under Downstream Callers, and a task whose RED row runs "cargo test -p api --test api_flow" with Expect 'exit 101; contains "test result: FAILED"' and REGRESSION row runs "cargo test -p api --lib && cargo test -p api --test api_flow"
When "check_task_contract.py --design --hld <hld> --tasks <task>" executes
Then the validator exits 0 with "Result: 0 problems — PASS" and reports 0 missing downstream caller errors

Scenario: [RPCPH-EC-03] [Tier C - Integration] check_task_contract warns on missing monorepo root lockfile, parallel lockfile collision, cross-package manifest omission, and unlisted return-shape test callers
Given a temporary monorepo with tracked root "pubspec.lock", "packages/a/pubspec.yaml", "packages/b/pubspec.yaml", and four tasks where Task 1 edits "packages/a/pubspec.yaml" without "pubspec.lock", references "packages/b/lib/port.dart" in Read-only context without depending on "b", and changes return shape of existing symbol "compute_score_matrix" referenced by unlisted "tests/test_score_caller.py", Task 2 and independent parallel Task 3 both claim "pubspec.lock" in Allowed files, and Task 4 (blocked by Task 2) also claims "pubspec.lock"
When "check_task_contract.py --design" executes across all four tasks
Then stderr emits non-blocking warnings naming "pubspec.lock" omitted in Task 1, a parallel lockfile collision between Task 2 and Task 3 (and zero collision warning between Task 2 and its dependent Task 4), "packages/a/pubspec.yaml" missing dependency on "b", and "tests/test_score_caller.py" referencing "compute_score_matrix"

Scenario: [RPCPH-ST-03] [Tier C - Integration] check_task_contract --design surfaces R6 Integration results coverage defects per task when --hld is provided
Given a temporary git repository whose HLD sets "Integration test roots: tests/integration/" and "Integration results: pytest tests/integration/test_a.py -> build/out.xml" and a task whose TIER-C row runs "tests/integration/test_b.py"
When "check_task_contract.py --design --hld <hld> --tasks <task>" runs
Then the validator exits 1 and reports that "tests/integration/test_b.py" is in no "Integration results" command

Scenario: [RPCPH-AR-03] [Tier C - Integration] verification-rows.md documents Rust RED exit 101, Cargo --test <stem>, and valid check_bdd_traceability.py flags
Given "skills/dev-designer/references/verification-rows.md" on disk
When its Rust and Python sections are inspected
Then the Rust RED row uses 'exit 101; contains "test result: FAILED"', the document explains Cargo "--test <stem>" caller matching and per-symbol "new" prefix grammar, and every "check_bdd_traceability.py" example includes required flags

Scenario: [RPCPH-FR-03] [Tier C - Integration] check_task_contract --design fails cargo test and cargo nextest RED rows expecting exit 1 with accurate exit code guidance
Given a temporary Rust repository and two tasks where Task A's RED row runs "cargo test -p api --lib parse_ok" with Expect 'exit 1; contains "FAILED"' and Task B's RED row runs "cargo nextest run -p api --test api_flow" with Expect 'exit 1; contains "FAIL"'
When "check_task_contract.py --design" executes on each task
Then Task A fails with exit 1 suggesting "exit 101" and 'test result: FAILED', and Task B fails with exit 1 suggesting "exit 100" for nextest test failures (noting 101 is build failure)
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_design_gates_and_rust_grammar_integration.py::test_rpcph_hp_03_rust_test_stem_and_exit_101` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_design_gates_and_rust_grammar_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_task_contract.py tests/test_phase2a_validator_parity.py tests/test_v142_task_contract_and_dispatch.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_phase2a_validator_parity.py tests/test_v142_task_contract_and_dispatch.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py && ruff format --check skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_phase2a_validator_parity.py tests/test_v142_task_contract_and_dispatch.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py && mypy skills/dev-implementation/resources/scripts/check_task_contract.py tests/test_phase2a_validator_parity.py tests/test_v142_task_contract_and_dispatch.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py --ignore-missing-imports --follow-imports=silent && python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc skills/dev-designer/references/verification-rows.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rpcph-task-03.xml tests/test_rpcph_design_gates_and_rust_grammar_integration.py` | exit 0; results build/test-results/rpcph-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/check_task_contract.py:1274-1330, 2645-2665`, `LCD-2`)**:
  - Resolve Cargo workspace crate directories and `[[test]]` target paths from `Cargo.toml` manifests (using `_parse_cargo_package_name` at `L2652` plus parsing `[[test]]` `name`/`path` entries) so `cargo test -p <pkg> --test <stem>` and `cargo nextest run -p <pkg> --test <stem>` map `<pkg>` to its true crate directory (supporting renamed directories like `crates/cart-core` with `name = "cart"` and custom `[[test]] path`) and disambiguate duplicate test stems across sibling crates. In `_extract_command_target_tokens`, emit synthetic token `f"__cargo_test__:{pkg}:{stem}"` and match in `_token_covers_caller_test` via manifest-resolved targets (falling back to `tests/<stem>.rs` when no `Cargo.toml` defines `<pkg>`).
  - In `check_cargo_red_exit_code`, distinguish `cargo test` vs `cargo nextest run` when a `RED` row has `row.expect.exit_code == 1`: for `cargo test`, fail with `cargo test exits 101 on test failure (not exit 1); use 'exit 101; contains "test result: FAILED"'`; for `cargo nextest run`, fail with `cargo nextest run exits 100 on test failure and 101 on build failure (not exit 1); use 'exit 100; contains "FAIL"'`.
- **Source (`skills/dev-implementation/resources/scripts/check_task_contract.py:3571-3660`)**:
  - `check_monorepo_manifest_and_lockfile`: map `pubspec.yaml -> ("pubspec.lock",)`, `package.json -> ("pnpm-lock.yaml", "package-lock.json", "yarn.lock")`; warn if member manifest is in `Allowed files` while tracked root lockfile is absent. Across tasks in `main()`, warn if two non-ancestor tasks both include the same tracked root lockfile. Also warn when subpackage `P` (`packages/<P>/...` or `crates/<P>/...`) in `Allowed files` pairs with sibling `Q` in `Allowed files` or `Read-only context` while `P`'s manifest exists on disk, lacks `Q`, and is absent from `Allowed files`.
  - `check_hld_r6_coverage`: when `design and hld_text`, parse `roots = tc.parse_integration_test_roots(hld_text)` and `results = tc.parse_integration_results(hld_text)` and report any `TIER-C` command token under `roots` not covered by any `results` command.
  - `check_return_shape_callers`: when `design` and task text mentions return-shape/output-change cues (`return shape`, `returns`, `signature`, `emits warning`, `output format`), extract existing symbol names (len `>= 5`) from `Target Files & Symbols`, scan tracked test files for `\b<sym>\b`, and warn on any unlisted caller when `1 <= len(matches) <= 25`.
- **Source (`skills/dev-designer/references/verification-rows.md:156-185`)**:
  - Update Rust `V1 | RED` Expect to `exit 101; contains "test result: FAILED"`; add concise notes for Cargo `--test <stem>` caller matching and per-symbol `new` prefix grammar (`#2098`).

## Definition of Done

- [x] `--design` emits non-blocking warnings for missing monorepo root lockfiles, parallel lockfile collisions, missing cross-package manifests, and unlisted return-shape test callers (V2, V3) — exit 0, 16 passed (V2); 87 passed (V3)
- [x] Rust `--test <stem>` matches `**/tests/<stem>.rs` downstream callers, `cargo test` `RED` rows expecting `exit 1` fail with `exit 101` guidance, and `verification-rows.md` plus the 4 pinned fixtures are updated (V2, V3) — exit 0, 16 passed (V2); 87 passed (V3)
- [x] `--design` with `--hld` reports missing R6 `Integration results:` coverage per task (V2, V3) — exit 0, 16 passed (V2); 87 passed (V3)
- [x] `ruff check`, `ruff format --check`, `mypy`, and `check_document.py` pass across all Allowed files (V4) — exit 0, ruff check/format --check/mypy clean, check_document.py 0 findings
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/rpcph-task-03.xml` (V5) — exit 0, 16 passed, build/test-results/rpcph-task-03.xml tests=16 failures=0

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/readiness_packaging_and_contract_parser_hardening/task_01_parser_builtin_and_kit_cli_flags.md)

## References & Rollback

- Reference HLD: [readiness_packaging_and_contract_parser_hardening.md](../../epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md)

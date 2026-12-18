---
id: "task_04_polyglot_impact_diff_check_and_manifest_parity"
status: "done"
priority: "high"
assignee: null
epic: "account_safety_doc_linter_and_shared_contracts"
dueDate: null
created: "2026-12-18T10:55:00+07:00"
modified: "2026-12-18T05:58:58Z"
completedAt: "2026-12-18T05:58:58Z"
labels: ["architecture", "feature"]
order: "a04"
review_tier: "full"
---

# Task 04: Extend check_code_impact.py with Polyglot and Short-Stem Pairing, NO_PAIRED_TEST_NO_REPORT, Contract Diff-Check Routing, and Workspace Manifest Parity

Epic: [account_safety_doc_linter_and_shared_contracts](../../epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md)

## Requirement Analysis

Close three polyglot impact-analysis, contract-gate routing, and workspace-manifest parity blind spots in `skills/impact-analysis/resources/scripts/check_code_impact.py` (`Obs 0037, 2322, 2323`; Guardrail #2):

1. **Polyglot callers, cross-extension / crate / inline-Rust / short-stem (`2–3` char) test discovery & `NO_PAIRED_TEST_NO_REPORT` (`Obs 0037`, Guardrail #2)**:
   - Expand `check_downstream_callers` (`L131-L165`) with extensions `(".rs", ".astro", ".tsx", ".jsx", ".mjs", ".cjs")` and `ignored_dirs` `{"target", ".venv", "venv", ".astro", ".next", "__pycache__"}`.
   - Extend `find_paired_test(root: Path, src_file: Path) -> Path | None` (`L245-L298`, preserving the exact signature imported by `design_risks.py:565-578`) with `_COMPATIBLE_TEST_EXTS` (`.astro`/`.tsx`/`.jsx`/`.ts`/`.js` -> `.ts`/`.tsx`/`.js`/`.jsx`/`.mjs`), co-located `<stem>.test<ext>` / `<stem>.spec<ext>` / `__tests__/<stem>.*`, parent/crate stem derivation when `stem in {"lib", "mod", "index", "__init__", "main"}`, short stems `len(s) >= 2` where `2 <= len(s) <= 3` checks conventional test filenames (`test_<s>.*`, `<s>_test.*`, `<s>.test.*`, `<s>.spec.*`) first and restricts in-file content fallback strictly to module/import lines (`use `, `mod `, `import `, `from `, `require(`) rather than bare `\b<s>\b` local variables, and inline Rust `#[cfg(test)]` fallback on `.rs` files.
   - In `check_test_coverage` (`L355-L392`) and `format_markdown_report` (`L465-L545`), keep numeric `"coverage_percent": 0.0` (`test_check_code_impact.py:131-141`) while setting `"coverage_state": "NO_PAIRED_TEST_NO_REPORT"` (rendering `Unknown Coverage — No Paired/Nested Test Found, No Coverage Report`) when `parsed_cov is None and test_file is None`, vs `"MEASURED"` (`0.0% Measured Coverage`) when `parsed_cov is not None`.
2. **Symbol-independent `sync_contracts.py diff-check` regression suite discovery (`Obs 2322`)**: Add `contract_gate_tests: list[str] = field(default_factory=list)` to `ImpactReport`, `_is_contract_diff_check_test(rel_path, content)`, and standalone `discover_contract_gate_tests(root: Path) -> dict[str, list[int]]` executed unconditionally in `run_impact_analysis` (independently of `symbols` and `find_paired_test`), flagging subprocess-only test suites referencing `sync_contracts.py` alongside `diff-check` and rendering `[EPIC_BOUNDARY_CONTRACT_GATE — route to final contract-ack task REGRESSION only]` in `format_markdown_report`.
3. **Workspace manifest parity test discovery (`Obs 2323`)**: Add `manifest_parity_tests: list[str] = field(default_factory=list)` to `ImpactReport`, `MANIFEST_FILENAMES = {"pubspec.yaml", "Cargo.toml", "package.json", "pnpm-workspace.yaml"}`, and `discover_manifest_parity_tests(root, manifest_files)` scanning repository test suites for literal manifest filename references paired with workspace/member parity markers (`workspace`, `members`, `packages`, `kFirstPartyPackages`, `loadYaml`, `tomllib`, `workspaces`), merging matches into `report.callers`, `report.manifest_parity_tests`, and `report.coverage` (`has_test_file = True`), and rendering `Manifest Parity Suites` in `format_markdown_report`.

## Files

Allowed files:
- `skills/impact-analysis/resources/scripts/check_code_impact.py`
- `tests/test_asdl_check_code_impact_integration.py` (new)

Read-only context:
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md`
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/bdd_scenarios.md`
- `skills/impact-analysis/resources/scripts/test_check_code_impact.py`
- `skills/dev-implementation/resources/scripts/design_risks.py`
- `tests/test_dtrp_design_risks_unit.py`
- `tests/test_dtrp_readiness_r9_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Restricting `2 <= len(s) <= 3` content matching to actual module/import lines after checking conventional test filenames first (Guardrail #2) discovers `db.rs`, `ui.ts`, `io.rs`, and `jwt.rs` suites without falsely pairing unrelated tests that declare local variables named `db` or `ui`.
- Preserving `find_paired_test(root: Path, src_file: Path) -> Path | None` and numeric `"coverage_percent": 0.0` keeps `design_risks.py` (`R9`) and `test_check_code_impact.py` 100% backward-compatible.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/impact-analysis/resources/scripts/check_code_impact.py` (`588` lines): `ImpactReport` (`L62-L75`), `check_downstream_callers` (`L131-L165`), `find_paired_test` (`L245-L298`), `check_test_coverage` (`L355-L392`), `format_markdown_report` (`L465-L545`), `run_impact_analysis` / `main` (`L548-L588`), and new `_COMPATIBLE_TEST_EXTS`, `MANIFEST_FILENAMES`, `_is_contract_diff_check_test`, `discover_contract_gate_tests`, and `discover_manifest_parity_tests`.
- **Downstream Callers**: `skills/impact-analysis/resources/scripts/test_check_code_impact.py`, `skills/dev-implementation/resources/scripts/design_risks.py`, `tests/test_dtrp_design_risks_unit.py`, `tests/test_dtrp_readiness_r9_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `find_paired_test`, `check_downstream_callers`, `check_test_coverage`, `_is_contract_diff_check_test`, `discover_manifest_parity_tests`, and `format_markdown_report`.

### BDD SCENARIOS

Covers: ASDL-HP-04, ASDL-EC-04, ASDL-ST-04, ASDL-AR-04, ASDL-FR-04

```gherkin
Scenario: [ASDL-HP-04] [Tier C - Integration] check_code_impact scans polyglot .rs, .astro, .tsx, and .jsx callers and pairs cross-extension, crate-level, and inline Rust #[cfg(test)] suites
Given a temporary polyglot repository containing "src/components/QuotaCard.astro" paired with "tests/QuotaCard.test.ts" and imported by "src/pages/Dashboard.tsx", "crates/token_meter/src/lib.rs" paired with "crates/token_meter/tests/token_meter_integration.rs" and called from "crates/cli/src/main.rs", and "crates/inline_only/src/parser.rs" containing an inline "#[cfg(test)]" module
When "check_code_impact.run_impact_analysis()" executes for those source files and their exported symbols
Then "report.callers" includes both "src/pages/Dashboard.tsx" and "crates/cli/src/main.rs", and "find_paired_test()" resolves "tests/QuotaCard.test.ts" for "QuotaCard.astro", "crates/token_meter/tests/token_meter_integration.rs" for "crates/token_meter/src/lib.rs", and "crates/inline_only/src/parser.rs" for the inline "#[cfg(test)]" module with "has_test_file == True"

Scenario: [ASDL-EC-04] [Tier C - Integration] check_code_impact pairs short 2-to-3-character stems via conventional filenames first and restricts content fallback to import statements without false local-variable matches
Given a temporary repository containing "crates/store/src/db.rs", "src/lib/ui.ts", an unrelated test "tests/test_billing.py" containing local variable "db = {'total': 1}" with no "db" import, a genuine module consumer test "crates/store/tests/store_smoke.rs" containing "use store::db;", and a filename-matched test "tests/ui.test.ts"
When "check_code_impact.find_paired_test()" runs first without any genuine "db" test, then after adding "crates/store/tests/store_smoke.rs", and on "src/lib/ui.ts"
Then without "store_smoke.rs", "find_paired_test(root, db_rs)" returns "None" (refusing to match local variable "db" inside "tests/test_billing.py"), adding "store_smoke.rs" pairs "db.rs" with "crates/store/tests/store_smoke.rs" via its "use store::db;" import line, and "src/lib/ui.ts" pairs directly with "tests/ui.test.ts"

Scenario: [ASDL-ST-04] [Tier C - Integration] check_code_impact distinguishes measured 0.0% coverage, tests-present-without-report, and NO_PAIRED_TEST_NO_REPORT in JSON and Markdown outputs
Given a temporary repository containing three modified source files: "src/measured_zero.py" (with an LCOV entry recording 0 of 10 lines hit and no paired test), "src/tested_unmeasured.py" (paired with "tests/test_tested_unmeasured.py" and no coverage report), and "src/untested_unmeasured.py" (with neither a paired test nor a coverage report)
When "check_code_impact.check_test_coverage()" and "format_markdown_report()" evaluate all three files
Then "src/measured_zero.py" reports "coverage_percent == 0.0" and "coverage_state == 'MEASURED'" ("0.0% Measured Coverage"), "src/tested_unmeasured.py" reports "coverage_state == 'TESTS_PRESENT_NO_REPORT'", and "src/untested_unmeasured.py" preserves numeric "coverage_percent == 0.0" with "coverage_state == 'NO_PAIRED_TEST_NO_REPORT'" and renders "Unknown Coverage — No Paired/Nested Test Found, No Coverage Report"

Scenario: [ASDL-AR-04] [Tier C - Integration] check_code_impact discovers sync_contracts.py diff-check contract-gate suites independently of symbol references and pairing
Given a temporary repository modifying "src/dto/user_dto.py" where "tests/test_user_dto.py" imports "UserDto", while standalone contract gate "tests/test_contract_parity.py" invokes "subprocess.run([..., 'sync_contracts.py', 'diff-check'])" with zero "UserDto" or DTO imports
When "check_code_impact.run_impact_analysis(root, ['src/dto/user_dto.py'], [], 'main')" (empty symbol list) and "run_impact_analysis(root, ['src/dto/user_dto.py'], ['UserDto'], 'main')" execute along with "format_markdown_report()"
Then both runs populate "report.contract_gate_tests == ['tests/test_contract_parity.py']" (excluding "tests/test_user_dto.py") and render "[EPIC_BOUNDARY_CONTRACT_GATE — route to final contract-ack task REGRESSION only]" for "tests/test_contract_parity.py" in Markdown

Scenario: [ASDL-FR-04] [Tier C - Integration] check_code_impact discovers workspace-manifest parity tests across pubspec.yaml, Cargo.toml, package.json, and pnpm-workspace.yaml while skipping ignored build directories
Given a temporary polyglot monorepo modifying "pubspec.yaml", "Cargo.toml", "package.json", and "pnpm-workspace.yaml", containing parity tests ("test/pubspec_packages_test.dart" reading "pubspec.yaml" + "workspace", "tests/cargo_members.rs" reading "Cargo.toml" + "members", "tests/pkg_workspaces.test.ts" reading "package.json" and "pnpm-workspace.yaml" + "packages") plus decoy files under "target/debug/" and "node_modules/"
When "check_code_impact.run_impact_analysis()" executes on the four manifest files
Then "report.manifest_parity_tests" contains all three genuine parity test paths and zero files from "target/" or "node_modules/", each manifest entry in "report.coverage" has "has_test_file == True" (preventing false "UNPROTECTED CODE" failures), and "format_markdown_report()" renders the "Manifest Parity Suites" section
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_check_code_impact_integration.py::test_asdl_hp_04_polyglot_callers_cross_ext_crate_and_inline_rust_pairing` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_check_code_impact_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/impact-analysis/resources/scripts/test_check_code_impact.py tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/impact-analysis/resources/scripts/check_code_impact.py tests/test_asdl_check_code_impact_integration.py && ruff format --check tests/test_asdl_check_code_impact_integration.py && mypy skills/impact-analysis/resources/scripts/check_code_impact.py tests/test_asdl_check_code_impact_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/asdl-task-04.xml tests/test_asdl_check_code_impact_integration.py` | exit 0; results build/test-results/asdl-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/impact-analysis/resources/scripts/check_code_impact.py`, `L62-L75`, `L131-L165`, `L245-L298`, `L355-L392`, `L465-L588`, Guardrail #2)**:
  - Keep `find_paired_test(root: Path, src_file: Path) -> Path | None` signature unchanged for `skills/dev-implementation/resources/scripts/design_risks.py:565-578`.
  - Add `contract_gate_tests: list[str] = field(default_factory=list)` and `manifest_parity_tests: list[str] = field(default_factory=list)` to `ImpactReport` (and serialize both in `--json` output if `ImpactReport` / `asdict` is emitted).
  - Expand `check_downstream_callers` (`L131-L165`) `ignored_dirs` with `{"target", ".venv", "venv", ".astro", ".next", "__pycache__"}` and scanned extensions with `(".rs", ".astro", ".tsx", ".jsx", ".mjs", ".cjs")`.
  - In `find_paired_test`:
    - Map compatible test extensions via `_COMPATIBLE_TEST_EXTS` (`.astro`, `.tsx`, `.jsx`, `.ts`, `.js`, `.mjs`, `.cjs` -> `(".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")`; other extensions -> `(ext,)`), checking co-located `<stem>.test<cext>`, `<stem>.spec<cext>`, `test_<stem><cext>`, `<stem>_test<cext>`, and `__tests__/<stem>.*`.
    - When `stem in {"lib", "mod", "index", "__init__", "main"}` and `src_file.parent != root`, derive owning module/crate stems (e.g. `crates/<crate>/src/lib.rs` -> `<crate>` and `<crate>.replace("-", "_")`, or `src_file.parent.name`).
    - Permit stems with `len(s) >= 2` across `tests/`, `test/`, `crates/*/tests/`, `packages/*/test*`, `features/*/test*`, and `src/**/__tests__/`: always check conventional test filenames (`test_<s>.*`, `<s>_test.*`, `<s>.test.*`, `<s>.spec.*`) across all candidate test files **first**; for `2 <= len(s) <= 3`, restrict in-file content fallback strictly to module/import lines (`re.search(rf"^\s*(?:pub\s+)?(?:use|mod|import|from)\b.*\b{re.escape(s)}\b|\brequire\(\s*['\"][^'\"]*\b{re.escape(s)}\b", line)`); for `len(s) >= 4`, retain symbol/word-boundary fallback.
    - For `.rs` source files with no external paired test file, return `src_file` when `re.search(r"#\s*\[\s*cfg\s*\(\s*test\s*\)\s*\]", src_text)` matches (ignoring comment-only lines if needed).
  - In `check_test_coverage` (`L374-L388`) and `format_markdown_report` (`L512-L531`): set `coverage_state = "MEASURED"` (`0.0% Measured Coverage` when `0.0`) if `parsed_cov is not None`, `"TESTS_PRESENT_NO_REPORT"` if `parsed_cov is None and test_file is not None`, and `"NO_PAIRED_TEST_NO_REPORT"` (keeping `"coverage_percent": 0.0` and rendering `Unknown Coverage — No Paired/Nested Test Found, No Coverage Report`) if `parsed_cov is None and test_file is None`.
  - Implement `_is_contract_diff_check_test(rel_path: str, content: str) -> bool` (`"sync_contracts.py" in content and "diff-check" in content` on test paths) and standalone `discover_contract_gate_tests(root: Path) -> dict[str, list[int]]` walking repository test suites independently of `symbols` and `find_paired_test` while pruning the expanded `ignored_dirs` (`{"target", ".venv", "venv", ".astro", ".next", "__pycache__", ".git", "node_modules", ".dart_tool", "build", ".build", ".gradle", "dist", ".worktrees", "coverage"}`) and filtering strictly to test paths (matching `discover_manifest_parity_tests`: `"test" in filename.lower()` or any directory segment in `{"test", "tests", "__tests__"}`), populating `report.contract_gate_tests = sorted(gate_hits.keys())`, annotating matching caller rows, and rendering `Contract Diff-Check Gate Suites` with `[EPIC_BOUNDARY_CONTRACT_GATE — route to final contract-ack task REGRESSION only]` in `format_markdown_report` strictly when `report.contract_gate_tests` is non-empty.
  - Define `MANIFEST_FILENAMES = {"pubspec.yaml", "Cargo.toml", "package.json", "pnpm-workspace.yaml"}` and `discover_manifest_parity_tests(root: Path, manifest_files: list[Path]) -> dict[str, list[int]]`, merging matches into `report.callers`, `report.manifest_parity_tests`, and `report.coverage` (`has_test_file = True`, `test_file = first_match`), and rendering `Manifest Parity Suites` in `format_markdown_report`.

## Definition of Done

- [x] `check_code_impact.py` scans `.rs`, `.astro`, `.tsx`, `.jsx`, `.mjs`, and `.cjs` callers and pairs cross-extension, crate-level, inline Rust `#[cfg(test)]`, and filename-first/import-scoped `2–3` char stem tests without false local-variable matches (V2, V3) — verified via V2 (`5 passed`) and V3 regression PASS
- [x] `check_test_coverage` and `format_markdown_report` distinguish `MEASURED` `0.0%`, `TESTS_PRESENT_NO_REPORT`, and `NO_PAIRED_TEST_NO_REPORT` while keeping `coverage_percent == 0.0` backward-compatible (V2, V3) — verified via V2 (`ASDL-ST-04`) and V3 regression PASS
- [x] `discover_contract_gate_tests` populates `contract_gate_tests` for subprocess-only `sync_contracts.py diff-check` suites independently of `symbols` and pairing, and `manifest_parity_tests` discovers workspace-manifest parity suites across `pubspec.yaml`, `Cargo.toml`, `package.json`, and `pnpm-workspace.yaml` (V2, V3) — verified via V2 (`ASDL-AR-04`, `ASDL-FR-04`) and V3 regression PASS
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — verified via V4 PASS (0 ruff/mypy issues)
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/asdl-task-04.xml` (V5) — verified via V5 PASS (`build/test-results/asdl-task-04.xml`)

## Dependencies & Blockers

- Blocked by [Task 02](../../epic/account_safety_doc_linter_and_shared_contracts/task_02_doc_linter_hardening_and_quota_hot_reload.md).

## References & Rollback

- Reference HLD: [account_safety_doc_linter_and_shared_contracts.md](../../epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md)
- Rollback: Revert `skills/impact-analysis/resources/scripts/check_code_impact.py`; delete `tests/test_asdl_check_code_impact_integration.py`.

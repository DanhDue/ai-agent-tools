---
id: "task_02_diff_coverage_not_applicable_and_ratchet_truncation"
status: "done"
priority: "high"
assignee: null
epic: "quality_gate_cache_coverage_and_host_load"
dueDate: null
created: "2026-12-18T10:45:00+07:00"
modified: "2026-12-18T05:18:22Z"
completedAt: "2026-12-18T05:18:22Z"
labels: ["architecture", "contract", "feature"]
order: "a02"
review_tier: "full"
---

# Task 02: Add Diff Coverage NOT_APPLICABLE Disclosure, Finite Decimal ROUND_FLOOR Ratchets, and Executive Report Check Details

Epic: [quality_gate_cache_coverage_and_host_load](../../epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md)

## Requirement Analysis

`skills/quality_check/resources/scripts/check_diff_coverage.py` currently fabricates `PASS: diff=100.0%` whenever `0` changed executable lines match `--source-ext` (`Obs 2219`), rounds measured coverage percentages half-up via `round(..., 2)` (`0.89026 -> 0.8903`) while formatting breach diagnostics at `:.1f%` (`Obs 2077`; `LCD-1`), and `skills/quality_check/resources/scripts/aggregate_quality_results.py` omits `cache_hit` counts, `NOT_APPLICABLE` roll-up diagnostics, and per-check failure tables (`Obs 2077, 2219, 2244, 2429`):

1. **Zero-line `NOT_APPLICABLE` & `unmeasured_source_files` (`Obs 2219`)**: Track changed non-test source files excluded by `--source-ext` / `subpackage_prefix`, set `diff_coverage_pct = None` when `diff_lf == 0`, return `status = "NOT_APPLICABLE"` (`not_applicable_reason = {"code": "scope_unmodified", ...}`, `exit 0`) on diff-only invocations (or `PASS` + `diff=n/a` when workspace/package floors were checked and passed), and amend `tests/test_check_diff_coverage.py:1001-1035` to assert `NOT_APPLICABLE:` + `diff=n/a`.
2. **Finite zero-binary-float `Decimal` `ROUND_FLOOR` truncation & `--write-package-floors` (`Obs 2077`; `LCD-1`)**: Implement `_to_exact_decimal()` converting `float` via `Decimal(str(val))` while catching `(decimal.InvalidOperation, ValueError, TypeError)` and rejecting non-finite values (`not dec.is_finite()`, e.g., `NaN`, `Infinity`) with `BlockedError` before `.quantize(...)`; compute percentages directly from integer `(covered, total)` counts in `Decimal` space with `ROUND_FLOOR` (`0.29 -> 29.0`, `0.57 -> 57.0`, `1761/1978 -> 89.02`); reject `floor > truncate(baseline)` while permitting `floor < baseline` in `--package-floors`; format breach diagnostics at `:.2f%`; and add `--write-package-floors <path>`.
3. **Executive Report `NOT_APPLICABLE` roll-up, `cache_hit` counts & `## Check Details` (`Obs 2077, 2219, 2244, 2429`)**: Verify deterministic `NOT_APPLICABLE` provider roll-up in `aggregate_quality_results.py`, enrich `FAIL` `decision_trace` with failing check IDs, format `Checks` as `N (K cache_hit)` when `K > 0`, and render `## Check Details` for all non-`PASS` and `cache_hit` checks.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/check_diff_coverage.py`
- `skills/quality_check/resources/scripts/aggregate_quality_results.py`
- `tests/test_check_diff_coverage.py` (amend) — QGCCH-HP-03 zero measurable diff lines now returns exit 0 with `NOT_APPLICABLE:` and `diff=n/a` instead of `diff=100.0%` at L1001-L1035
- `tests/test_qgcch_coverage_and_executive_report_integration.py` (new)

Read-only context:
- `.devtool/epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md`
- `.devtool/epic/quality_gate_cache_coverage_and_host_load/bdd_scenarios.md`
- `skills/quality_check/resources/scripts/test_aggregate_quality_results.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Passing IEEE-754 floats directly into `Decimal(float_val)` produces `Decimal(0.29 * 100.0) == 28.999999999999996447...`, which under `ROUND_FLOOR` drops an exact `29.00%` baseline to `28.99%` (`LCD-1`). Converting floats strictly via `Decimal(str(value))` after a finiteness guard and dividing integer `(Decimal(covered) * Decimal(100)) / Decimal(total)` directly in `Decimal` space guarantees exact decimal boundaries while eliminating upward ratchet rounding.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/check_diff_coverage.py` (`1883` lines): `BlockedError` / threshold helpers (`L175-L210`), `collect_git_diff_lines` (`L787-L900`), `_collect_explicit_diff_lines` (`L916-L992`), `_extract_floor_pct` & `_load_package_floors` (`L1085-L1178`), `EvaluationResult` & `evaluate_coverage` (`L1215-L1485`), `format_output` (`L1490-L1535`), and `parse_args` / `main` (`L1720-L1883`).
  - `skills/quality_check/resources/scripts/aggregate_quality_results.py` (`272` lines): `aggregate_results` (`L35-L168`) and `render_executive_report` (`L170-L245`).
  - `tests/test_check_diff_coverage.py` (`1060` lines): `test_zero_diff_lines_passes` (`L1001-L1035`).
- **Downstream Callers**: `tests/test_check_diff_coverage.py`, `skills/quality_check/resources/scripts/test_aggregate_quality_results.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `_to_exact_decimal`, `truncate_pct_from_counts`, `truncate_pct`, `_extract_floor_pct`, `evaluate_coverage` (`diff_lf == 0`), `--write-package-floors`, and `render_executive_report` (`## Check Details`).

### BDD SCENARIOS

Covers: QGCCH-HP-03, QGCCH-EC-02, QGCCH-EC-03, QGCCH-ST-01, QGCCH-FR-02

```gherkin
Scenario: [QGCCH-HP-03] [Tier C - Integration] check_diff_coverage returns NOT_APPLICABLE with unmeasured_source_files when 0 executable lines match --source-ext instead of PASS 100.0%
Given a temporary git repository on branch "feature" diverged from "main" whose diff modifies "scripts/helper.py" and "docs/guide.md" with zero modified ".dart" lines alongside a Dart LCOV report "coverage/lcov.info" covering "lib/main.dart" (10/10 lines)
When "check_diff_coverage.py coverage/lcov.info --diff-base main --source-ext .dart --min-diff-coverage 90" runs in "--json" and text modes without "--min-coverage", and runs in "--json" and text modes with "--min-coverage 80"
Then the diff-only invocations exit with code 0, JSON "status" equals "NOT_APPLICABLE", "diff_coverage_pct" is null, "not_applicable_reason.code" equals "scope_unmodified", "unmeasured_source_files" contains "scripts/helper.py", and text output starts with "NOT_APPLICABLE: diff=n/a" (never "diff=100.0%")
And the combined "--min-coverage 80" invocations exit with code 0, JSON "status" equals "PASS", "coverage_pct" equals 100.0, "diff_coverage_pct" is null, and text output contains "diff=n/a"

Scenario: [QGCCH-EC-02] [Tier C - Integration] Exact Decimal ROUND_FLOOR preserves 0.29 and 0.57 IEEE-754 boundaries while truncating 89.02999999999999 and 1761/1978 to 89.02% and formatting 2-decimal breach diagnostics
Given coverage line counts "(29, 100)", "(57, 100)", and "(1761, 1978)" (`89.029322...%`) plus float/string inputs `0.29` (`0..1` baseline ratio), `"57.00"`, and `89.02999999999999` evaluated by "check_diff_coverage.py" and "--write-package-floors"
When "truncate_pct_from_counts(29, 100)", "truncate_pct_from_counts(57, 100)", "truncate_pct('57.00')", "truncate_pct(89.02999999999999)", baseline scaling of float `0.29` and `0.57`, "--write-package-floors floors.json" on "(1761, 1978)", and a floor check comparing "(1761, 1978)" against floor "0.8903" execute
Then "(29, 100)" and baseline `0.29` yield exact "29.0" / "0.2900" (never "28.99"), "(57, 100)" and baseline `0.57` yield exact "57.0" / "0.5700" (never "56.99"), and both `89.02999999999999` and "(1761, 1978)" truncate to "89.02" and write "0.8902" in "floors.json" (never "89.03" or "0.8903")
And evaluating "(1761, 1978)" against a "89.03%" floor fails with a two-decimal diagnostic containing "89.02%" and "89.03%" rather than "89.0% is below floor 89.0%"

Scenario: [QGCCH-EC-03] [Tier C - Integration] --package-floors rejects rounded-up floor exceeding truncated baseline while permitting intentionally lowered floors
Given package floor JSON A declaring `{"packages": {"core": {"floor": 0.8903, "baseline": 0.89026}}}` and package floor JSON B declaring `{"packages": {"core": {"floor": 0.8800, "baseline": 0.89026}}}`
When "check_diff_coverage.py" loads JSON A and JSON B against a matching Cobertura/LCOV coverage report covering package "core" at 90.00%
Then JSON A exits with code 2 ("BlockedError") printing "exceeds truncated baseline (89.02%)"
And JSON B exits with code 0 ("PASS") enforcing floor 88.00%

Scenario: [QGCCH-ST-01] [Tier C - Integration] aggregate_quality_results rolls up NOT_APPLICABLE providers deterministically and renders cache_hit counts plus ## Check Details
Given three aggregation fixtures: (1) required provider "py" with `lint=PASS (cache_hit: reused PASS from abc1234)` and `diff_cov=NOT_APPLICABLE`, (2) required provider "dart" where every check is `NOT_APPLICABLE`, and (3) required provider "py" `PASS` alongside optional provider "rust" (`required=False`) where every check is `NOT_APPLICABLE`, plus a fourth fixture where "py" fails sub-checks `ratchet` and `type_check`
When "aggregate_quality_results.aggregate_results()" and "render_executive_report()" evaluate all four fixtures
Then fixture (1) yields overall "PASS" with Providers Summary Checks cell `"2 (1 cache_hit)"` and a "## Check Details" table listing both `lint` (`cache_hit`) and `diff_cov` (`NOT_APPLICABLE`)
And fixture (2) yields overall "BLOCKED" (`Required provider 'dart' has only NOT_APPLICABLE checks`), fixture (3) yields overall "PASS", and fixture (4) names `ratchet` and `type_check` in both `decision_trace` and "## Check Details"

Scenario: [QGCCH-FR-02] [Tier C - Integration] _to_exact_decimal rejects NaN, Infinity, and malformed floor values with BlockedError before Decimal quantize
Given `--package-floors` JSON fixtures containing `"floor": "NaN"`, `"floor": "Infinity"`, `"baseline": "-Infinity"`, and `"floor": "not-a-number"`, plus direct `_to_exact_decimal(float("nan"))` and `_to_exact_decimal(float("inf"))` calls
When `check_diff_coverage.py` evaluates each malformed fixture and `_to_exact_decimal()` is called on non-finite floats and strings
Then every case raises `BlockedError` (CLI exit code 2) with `"Invalid"` / `"non-finite"` in the message and never raises an uncaught `decimal.InvalidOperation` traceback
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_coverage_and_executive_report_integration.py::test_qgcch_hp_03_zero_line_diff_coverage_returns_not_applicable_with_unmeasured_files` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qgcch_coverage_and_executive_report_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_check_diff_coverage.py skills/quality_check/resources/scripts/test_aggregate_quality_results.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/quality_check/resources/scripts/check_diff_coverage.py skills/quality_check/resources/scripts/aggregate_quality_results.py tests/test_check_diff_coverage.py tests/test_qgcch_coverage_and_executive_report_integration.py && ruff format --check tests/test_check_diff_coverage.py tests/test_qgcch_coverage_and_executive_report_integration.py && mypy skills/quality_check/resources/scripts/check_diff_coverage.py skills/quality_check/resources/scripts/aggregate_quality_results.py tests/test_check_diff_coverage.py tests/test_qgcch_coverage_and_executive_report_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/qgcch-task-02.xml tests/test_qgcch_coverage_and_executive_report_integration.py` | exit 0; results build/test-results/qgcch-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/quality_check/resources/scripts/check_diff_coverage.py`, `LCD-1`)**:
  - Add `_to_exact_decimal(value: int | float | str | Decimal, *, label: str = "coverage value") -> Decimal`: reject `isinstance(value, bool)` with `BlockedError`; if `isinstance(value, float)`, check `math.isfinite(value)` (raising `BlockedError(f"Invalid non-finite {label}: {value!r}")` if false) and convert strictly via `Decimal(str(value))` **with zero pre-rounding** (so `Decimal(str(0.29)) * Decimal(100) == Decimal("29.00")`, `Decimal(str(0.57)) * Decimal(100) == Decimal("57.00")`, and `truncate_pct(89.02999999999999)` truncates DOWN to `89.02`, never `89.03`); for `int | str | Decimal`, wrap `Decimal(value)` in `try / except (decimal.InvalidOperation, ValueError, TypeError) as exc: raise BlockedError(f"Invalid {label}: {value!r}") from exc`, and verify `if not dec.is_finite(): raise BlockedError(f"Invalid non-finite {label}: {value!r}")` before any `.quantize(...)`.
  - Add `pct_decimal_from_counts(covered: int, total: int) -> Decimal`, `truncate_pct_from_counts(covered: int, total: int, decimals: int = 2) -> float` (`quantize(Decimal(10) ** -decimals, rounding=decimal.ROUND_FLOOR)`), and `truncate_pct(value: int | float | str | Decimal, decimals: int = 2) -> float`.
  - Evaluate all coverage comparisons from exact `Decimal` ratios against exact `Decimal` thresholds (`_normalize_threshold_decimal`: values `<= Decimal(1)` scale by `Decimal(100)` in `Decimal` space), serialize percentages via `truncate_pct_from_counts(..., 2)`, and format all floor-breach messages (`L1272, 1313, 1364, 1406, 1472`) with `:.2f%`.
  - In `_extract_floor_pct()` / `_load_package_floors()` (`L1085-L1178`), when an object entry declares `"baseline"` (or integer `"covered"` and `"total"`), compute `truncated_baseline_dec` quantized with `ROUND_FLOOR` at `Decimal("0.01")` (`%`) and raise `BlockedError(f"Ratchet floor for {label} ({floor_dec:.2f}%) exceeds truncated baseline ({truncated_baseline_dec:.2f}%); floors must round DOWN")` when `floor_dec > truncated_baseline_dec`, while permitting `floor_dec < truncated_baseline_dec`.
  - Add `--write-package-floors <output_json>` computing per-package ratios directly from integer `(covered, total)` counts (`(Decimal(covered) / Decimal(total)).quantize(Decimal("0.0001"), rounding=decimal.ROUND_FLOOR)`) and writing deterministic sorted JSON.
  - Track `unmeasured_source_files` in `collect_git_diff_lines()` and `_collect_explicit_diff_lines()` (changed non-test, non-excluded source files matching `DEFAULT_SOURCE_EXTS | _FILE_FLOOR_EXTRA_EXTS` outside `--source-ext` or `subpackage_prefix`). When `min_diff_coverage_pct is not None` and `diff_lf == 0`, set `diff_coverage_pct = None`; when `not failures` and no other workspace/package/prefix/file floors were active, set `status = "NOT_APPLICABLE"` and `not_applicable_reason = {"code": "scope_unmodified", "detail": f"0 measurable changed lines for source extensions; unmeasured_source_files={unmeasured_files or 'none'}"}` (`main()` returns `0` for both `"PASS"` and `"NOT_APPLICABLE"`). Update `tests/test_check_diff_coverage.py:1001-1035` accordingly.
- **Source (`skills/quality_check/resources/scripts/aggregate_quality_results.py`, `L35-L245`)**:
  - Preserve `FAIL > BLOCKED > PASS` provider roll-up: mixed `PASS` + `NOT_APPLICABLE` checks inside a required `PASS` provider remain `PASS`; all-`NOT_APPLICABLE` required provider demotes to `BLOCKED` (`"Required provider '<p_id>' has only NOT_APPLICABLE checks"`); all-`NOT_APPLICABLE` optional provider stays `NOT_APPLICABLE` (neutral).
  - Enrich `FAIL` `decision_trace` to list failing check IDs (`provider '<p_id>' failed checks: <ids>`), format `Checks` column in `## Providers Summary` as `f"{chk_cnt} ({hit_cnt} cache_hit)"` when `hit_cnt > 0`, and append `## Check Details` (`| Provider | Check | Status | Origin / Summary |`) whenever any check has `status != "PASS"` or `summary.startswith("cache_hit:")`.

## Definition of Done

- [x] `check_diff_coverage.py` returns `NOT_APPLICABLE` (`diff_coverage_pct = None`, `scope_unmodified`, `unmeasured_source_files`) on `0`-line diff checks and `PASS` + `diff=n/a` when combined with passing workspace/package floors (V2, V3) — V2 exit 0, 5 passed; V3 exit 0, 22 passed
- [x] `_to_exact_decimal()`, `truncate_pct_from_counts()`, `--package-floors` baseline validation, `:.2f%` diagnostics, and `--write-package-floors` enforce finite zero-binary-float `ROUND_FLOOR` semantics and reject `NaN`/`Infinity` with `BlockedError` (V2) — V2 exit 0, 5 passed
- [x] `aggregate_quality_results.py` rolls up `NOT_APPLICABLE` deterministically, enriches `FAIL` `decision_trace`, shows `cache_hit` counts in `## Providers Summary`, and renders `## Check Details` (V2) — V2 exit 0, 5 passed
- [x] Existing diff-coverage and aggregation regression suites pass without regressions (V3) — V3 exit 0, 22 passed
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across Allowed files (V4) — V4 exit 0, 0 issues across 4 files
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/qgcch-task-02.xml` (V5) — V5 exit 0, 5 passed, BDD 5/5 covered

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [quality_gate_cache_coverage_and_host_load.md](../../epic/quality_gate_cache_coverage_and_host_load/quality_gate_cache_coverage_and_host_load.md)
- Rollback: Revert `check_diff_coverage.py`, `aggregate_quality_results.py`, and `tests/test_check_diff_coverage.py`; delete `tests/test_qgcch_coverage_and_executive_report_integration.py`.

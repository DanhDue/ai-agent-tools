---
id: "task_07_rebind_allow_critic_measurement_metadata"
status: "done"
priority: "low"
assignee: null
epic: "verification_and_ledger_hardening"
dueDate: null
created: "2026-12-16T03:30:00+07:00"
modified: "2026-12-15T21:51:24Z"
completedAt: "2026-12-15T21:51:24Z"
labels: ["quality_gate", "critic", "tooling"]
order: "a07"
review_tier: "full"
---

# Task 07: Allow Critic Metadata Artifacts in Fast-Path Gate 4 Rebinding

Epic: [verification_and_ledger_hardening](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)

## Requirement Analysis

After a full Gate 4 run certifies `build/quality/gate4_receipt.json` (`--profile epic` + `--mark-gate4-complete`), committing `.devtool/epic/<slug>/critic_measurement.md`, `critic_review.json`, or `critic_design.json` (for example, recording post-review critic notes or Role 1.0's Gate 5 dispositions, `Observation 2421`) causes `verify_polyglot_registry.py --rebind-if-code-unchanged` to exit `1` with `REBIND_INELIGIBLE` (`non_metadata_paths_changed`), even though `code_tree_sha` excludes `.devtool/`. This task adds those three archival critic filenames to `REBIND_ALLOWED_METADATA_PATTERNS` and `_is_rebind_allowed_metadata_path` while keeping all contract, grading, and task-definition artifacts strictly excluded.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/test_vlh_rebind_critic_metadata_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md`
- `.devtool/epic/verification_and_ledger_hardening/bdd_scenarios.md`
- `tests/test_gfhs_fast_path_and_runner.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `critic_measurement.md`, `critic_review.json`, and `critic_design.json` are post-review/pre-Gate-2 critic audit records — identical in lifecycle role to `review_results.md`, `principal_review.md`, and `fix_plan_round*.md` — and never affect executable code, tests, BDD scenarios, or task contracts.
- Placing the new unit and integration tests in `tests/test_vlh_rebind_critic_metadata_integration.py` keeps `Allowed files` disjoint from Task `06` so all Wave 1 tasks execute concurrently without merge contention.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (3052 lines): `REBIND_ALLOWED_METADATA_PATTERNS` (`L55-L64`), `_is_rebind_allowed_metadata_path` (`L864-L894`).
  - `tests/test_vlh_rebind_critic_metadata_integration.py` (new): unit allow/deny path classification and CLI `--rebind-if-code-unchanged` integration tests across single-commit, multi-commit chaining, and mixed-contract rejection cases.
- **Downstream Callers**: `_rebind_receipt_if_code_unchanged` (`verify_polyglot_registry.py:L1460-L1545`), `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_rwc_flutter_cache_env.py`, `tests/test_polyglot_gate4.py`.
- **Cross-Platform Bridges**: `build/quality/gate4_receipt.json` JSON contract.
- **Target Coverage Threshold**: 100% branch coverage on `_is_rebind_allowed_metadata_path` for the three new filenames, path-traversal rejections, deeper subpaths, and CLI rebind outcomes.

### BDD SCENARIOS

Covers: VLH-HP-06, VLH-EC-06, VLH-ST-03, VLH-FR-04

```gherkin
Scenario: [VLH-HP-06] [Tier C - Integration] Fast-path Gate 4 rebinding succeeds when commits modify only critic_measurement.md, critic_review.json, and critic_design.json
Given a git repository with a certified Gate 4 receipt at commit SHA_1
And commit SHA_2 writes ".devtool/epic/demo/critic_design.json", ".devtool/epic/demo/critic_review.json" and ".devtool/epic/demo/critic_measurement.md" without touching any code or contract file
When "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref develop" runs at SHA_2
Then it exits with code 0 and prints JSON with "status" equal to "PASS", "rebound" equal to true, "repository_sha" equal to SHA_2, and "verified_code_sha" equal to SHA_1

Scenario: [VLH-EC-06] [Tier A - Unit] _is_rebind_allowed_metadata_path allows depth-4 critic files and rejects traversal, nested subpaths, and contract files
Given the loaded "verify_polyglot_registry" module
When "_is_rebind_allowed_metadata_path" evaluates ".devtool/epic/demo/critic_measurement.md", ".devtool/epic/demo/critic_review.json", ".devtool/epic/demo/critic_design.json"
Then it returns True for all three paths
When it evaluates ".devtool/epic/demo/sub/critic_measurement.md", ".devtool/epic/../demo/critic_review.json", "/.devtool/epic/demo/critic_design.json", ".devtool/epic/demo/critic_notes.md", ".devtool/epic/demo/handoff.md" and ".devtool/epic/demo/2026-12-16-demo-design.md"
Then it returns False for every one of those six paths

Scenario: [VLH-ST-03] [Tier C - Integration] Consecutive metadata commits touching critic_measurement.md then GATE_LEDGER.md preserve original verified_code_sha
Given a git repository with a certified Gate 4 receipt at code commit SHA_1
When commit SHA_2 updates ".devtool/epic/demo/critic_measurement.md" and "--rebind-if-code-unchanged --base-ref develop" runs
And commit SHA_3 updates ".devtool/GATE_LEDGER.md" and "--rebind-if-code-unchanged --base-ref develop" runs again
Then both rebind runs exit with code 0
And the final receipt has "repository_sha" equal to SHA_3, "verified_code_sha" equal to SHA_1, and "rebound_from_sha" equal to SHA_2

Scenario: [VLH-FR-04] [Tier C - Integration] Fast-path Gate 4 rebinding rejects commits pairing critic_measurement.md with any modified contract or task file
Given a git repository with a certified Gate 4 receipt at commit SHA_1
And commit SHA_2 modifies both ".devtool/epic/demo/critic_measurement.md" and ".devtool/epic/demo/task_01_demo.md" (content change)
When "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref develop" runs at SHA_2
Then it exits with code 1 and prints JSON with "status" equal to "REBIND_INELIGIBLE", "rebound" equal to false, and "reason" containing ".devtool/epic/demo/task_01_demo.md"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_rebind_critic_metadata_integration.py::test_vlh_hp_06_fast_path_rebind_succeeds_on_critic_metadata_commits` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_rebind_critic_metadata_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_fast_path_and_runner.py tests/test_rwc_flutter_cache_env.py tests/test_polyglot_gate4.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_vlh_rebind_critic_metadata_integration.py && ruff format --check tests/test_vlh_rebind_critic_metadata_integration.py && mypy skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_vlh_rebind_critic_metadata_integration.py --ignore-missing-imports --follow-imports=silent && mypy skills/quality_check/resources/scripts/verify_polyglot_registry.py` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vlh-task-07.xml tests/test_vlh_rebind_critic_metadata_integration.py` | exit 0; results build/test-results/vlh-task-07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`verify_polyglot_registry.py`, `REBIND_ALLOWED_METADATA_PATTERNS`, L55-L64)**: insert `".devtool/epic/<slug>/critic_measurement.md"`, `".devtool/epic/<slug>/critic_review.json"`, and `".devtool/epic/<slug>/critic_design.json"` right after `".devtool/epic/<slug>/fix_plan_round*.md"`.
- **Source (`verify_polyglot_registry.py`, `_is_rebind_allowed_metadata_path`, L887-L893)**: under `if len(parts) == 4 and parts[0] == ".devtool" and parts[1] == "epic" and parts[2]:`, update `if fname in ("review_results.md", "principal_review.md"):` to `if fname in ("review_results.md", "principal_review.md", "critic_measurement.md", "critic_review.json", "critic_design.json"):`.
- **Type-check note**: `.agents/quality/python-quality.json` runs `mypy skills/quality_check/resources/scripts/verify_polyglot_registry.py` without `--ignore-missing-imports` at Gate 4, so `V4` checks both forms.
- **Test fixtures**: build isolated git repositories inside `tmp_path` (reusing the receipt setup pattern of `tests/test_gfhs_fast_path_and_runner.py` with `D3NEXUS_HEAVY_QUALITY_SLOTS="0"`, `GIT_CONFIG_GLOBAL="/dev/null"`, and `HOME`/`REAL_HOME` inside `tmp_path`).Note that in `VLH-FR-04`, commit a real body edit to `task_01_demo.md` (not a status-only completion stamp) so `_rebind_receipt_if_code_unchanged` rejects it as `non_metadata_paths_changed`.

## Definition of Done

- [x] `REBIND_ALLOWED_METADATA_PATTERNS` and `_is_rebind_allowed_metadata_path` accept `critic_measurement.md`, `critic_review.json`, and `critic_design.json` at `.devtool/epic/<slug>/<fname>` and reject nested, traversal, and contract files (V2) — exit 0, 44 passed
- [x] `--rebind-if-code-unchanged` succeeds on commits touching only those three critic files and preserves `verified_code_sha` across consecutive metadata commits (V2) — exit 0, 44 passed
- [x] `--rebind-if-code-unchanged` fails closed with `REBIND_INELIGIBLE` when `critic_measurement.md` is committed alongside a modified `task_*.md` contract (V2) — exit 0, 44 passed
- [x] Existing Gate 4 fast-path and polyglot suites pass unchanged (V3) — exit 0, 32 passed
- [x] Lint, format, and strict `mypy` checks pass across Allowed files (V4) — exit 0, ruff check/format and mypy clean
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/vlh-task-07.xml` (V5) — exit 0, 44 passed, 4/4 BDD covered

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [verification_and_ledger_hardening.md](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)
- Rollback: Revert `skills/quality_check/resources/scripts/verify_polyglot_registry.py`; delete `tests/test_vlh_rebind_critic_metadata_integration.py`.

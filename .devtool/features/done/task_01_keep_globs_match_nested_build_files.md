---
id: "task_01_keep_globs_match_nested_build_files"
status: "done"
priority: "high"
assignee: null
epic: "verification_and_ledger_hardening"
dueDate: null
created: "2026-12-16T03:30:00+07:00"
modified: "2026-12-15T21:14:26Z"
completedAt: "2026-12-15T21:14:26Z"
labels: ["quality_gate", "negative_proof", "contract"]
order: "a01"
review_tier: "full"
---

# Task 01: Match Nested Build Files in Built-In Proof Keep Globs

Epic: [verification_and_ledger_hardening](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)

## Requirement Analysis

Built-in `proof_keep_globs` containing `/` in `_stack_lifecycle_registry.py` (`".cargo/config.toml"`, `"gradle/**"`, `"*.xcodeproj/**"`) currently match only from the repository root, causing `proof_revert.compute_revert_set` to revert nested workspace and mobile build files (`crate/.cargo/config.toml`, `android/gradle/libs.versions.toml`, `ios/Runner.xcodeproj/project.pbxproj`) and yield false `PROVEN` verdicts when the revert build breaks. This task prefixes those three built-in globs with `**/`, preserves root-anchored matching for custom manifest slash globs without `**/`, updates the pinned built-in keep-glob table in `tests/test_vint_registry_signals.py`, records the change in `CHANGELOG.md`, and adds the epic's live-store sentinel test.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`
- `CHANGELOG.md`
- `tests/test_vint_registry_signals.py` (amend) — update pinned BUILTIN_STACKS proof_keep_globs for **/.cargo/config.toml, **/gradle/**, and **/*.xcodeproj/**
- `tests/test_vlh_proof_keep_globs_integration.py` (new)

Read-only context:
- `.devtool/epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md`
- `.devtool/epic/verification_and_ledger_hardening/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/proof_revert.py`
- `tests/vint_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `_glob_to_regex` (`_stack_lifecycle_registry.py:651-654`) compiles `**/` to `(?:.*/)?`, so `**/gradle/**`, `**/.cargo/config.toml`, and `**/*.xcodeproj/**` match both zero-directory root paths and arbitrarily nested workspace paths without altering `is_proof_kept_path`.
- Keeping `is_proof_kept_path` unchanged preserves explicit root-anchored semantics when a consumer repository sets `"proof_keep_globs": ["apps/web/package.json"]` in `.agents/quality/<stack>-quality.json`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (2663 lines): `BUILTIN_STACKS` (`L433-L439` Rust, `L555` Android, `L596-L603` iOS), `_glob_to_regex` (`L646-L674`), `is_proof_kept_path` (`L2511-L2519`).
  - `tests/test_vint_registry_signals.py` (421 lines): `BUILTIN_KEEP_GLOBS` (`L40-L68`), `test_vint_ec_17_builtin_stacks_declare_their_keep_globs` (`L315-L321`), `test_vint_ec_17_keep_globs_are_the_sorted_builtin_union` (`L323-L328`).
  - `CHANGELOG.md`: Unreleased section bullet noting nested built-in `proof_keep_globs` (`**/.cargo/config.toml`, `**/gradle/**`, `**/*.xcodeproj/**`).
  - `tests/test_vlh_proof_keep_globs_integration.py` (new): scenario tests and live-store `tmp_path` isolation sentinel.
- **Downstream Callers**: `proof_revert.compute_revert_set`, `tests/test_vint_proof_revert_integration.py`, `tests/test_stack_lifecycle_registry.py`, `tests/test_slqr_registry_and_schemas.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% branch coverage on nested and root-level keep-glob matching across Rust, Android, and iOS plus custom root-anchored overrides.

### BDD SCENARIOS

Covers: VLH-HP-01, VLH-EC-01, VLH-AR-01

```gherkin
Scenario: [VLH-HP-01] [Tier C - Integration] Nested and root build files stay in kept_paths under built-in proof_keep_globs
Given a git repository whose base commit on "main" tracks "crate/.cargo/config.toml", ".cargo/config.toml", "android/gradle/libs.versions.toml", "gradle/libs.versions.toml", "ios/Runner.xcodeproj/project.pbxproj", "Runner.xcodeproj/project.pbxproj" and "src/app.py"
And a feature commit at HEAD modifies all seven files without custom ".agents/quality/*-quality.json" overrides
When "proof_revert.compute_revert_set" runs for the repository and base ref "main"
Then "plan.revert_paths" equals ("src/app.py",)
And "plan.kept_paths" contains "crate/.cargo/config.toml", ".cargo/config.toml", "android/gradle/libs.versions.toml", "gradle/libs.versions.toml", "ios/Runner.xcodeproj/project.pbxproj" and "Runner.xcodeproj/project.pbxproj"

Scenario: [VLH-EC-01] [Tier A - Unit] Custom manifest slash-containing proof_keep_globs without **/ remain root-anchored
Given the custom keep-glob tuple ("apps/web/package.json", "**/gradle/**", "Cargo.lock")
When "_stack_lifecycle_registry.is_proof_kept_path" evaluates "apps/web/package.json", "nested/apps/web/package.json", "gradle/wrapper/gradle-wrapper.properties", "mobile/android/gradle/wrapper/gradle-wrapper.properties" and "crates/core/Cargo.lock"
Then it returns True for "apps/web/package.json", "gradle/wrapper/gradle-wrapper.properties", "mobile/android/gradle/wrapper/gradle-wrapper.properties" and "crates/core/Cargo.lock"
And it returns False for "nested/apps/web/package.json"

Scenario: [VLH-AR-01] [Tier A - Unit] Epic test fixtures and git environment stay strictly isolated inside tmp_path
Given a temporary test directory "tmp_path"
When the VLH test fixture builder initializes a scratch git repository and state directory
Then the repository root and ".devtool/state" resolve strictly inside "tmp_path"
And the subprocess git environment sets "GIT_CONFIG_GLOBAL" to "/dev/null" and points "HOME" and "REAL_HOME" inside "tmp_path"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_proof_keep_globs_integration.py::test_vlh_hp_01_nested_and_root_build_files_stay_in_kept_paths_under_builtin_proof_keep_globs` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vlh_proof_keep_globs_integration.py tests/test_vint_registry_signals.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_stack_lifecycle_registry.py tests/test_vint_proof_revert_integration.py tests/test_slqr_registry_and_schemas.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_vint_registry_signals.py tests/test_vlh_proof_keep_globs_integration.py && ruff format --check tests/test_vint_registry_signals.py tests/test_vlh_proof_keep_globs_integration.py && mypy skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py tests/test_vint_registry_signals.py tests/test_vlh_proof_keep_globs_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" CHANGELOG.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vlh-task-01.xml tests/test_vlh_proof_keep_globs_integration.py` | exit 0; results build/test-results/vlh-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`_stack_lifecycle_registry.py`, `BUILTIN_STACKS`, L433-L603)**:
  - Rust `proof_keep_globs`: change `".cargo/config.toml"` to `"**/.cargo/config.toml"`.
  - Android `proof_keep_globs`: change `"gradle/**"` to `"**/gradle/**"`.
  - iOS `proof_keep_globs`: change `"*.xcodeproj/**"` to `"**/*.xcodeproj/**"`.
  - Do not modify `is_proof_kept_path` (`L2511-L2519`) or `_glob_to_regex` (`L646-L674`).
- **Source (`tests/test_vint_registry_signals.py`, `BUILTIN_KEEP_GLOBS`)**: update ONLY the three corresponding expected strings in `BUILTIN_KEEP_GLOBS` (`"**/.cargo/config.toml"`, `"**/gradle/**"`, `"**/*.xcodeproj/**"`) so `test_vint_ec_17_builtin_stacks_declare_their_keep_globs` and `test_vint_ec_17_keep_globs_are_the_sorted_builtin_union` match the updated contract.
- **New contract — `CHANGELOG.md`**: add a concise bullet under the top unreleased/next section documenting `**/.cargo/config.toml`, `**/gradle/**`, and `**/*.xcodeproj/**` in built-in `proof_keep_globs` without altering historical released headings pinned by `tests/test_pcb_docs_contract_integration.py`.
- **New contract — `tests/test_vlh_proof_keep_globs_integration.py`**: include top-level scenario tests `test_vlh_hp_01_nested_and_root_build_files_stay_in_kept_paths_under_builtin_proof_keep_globs`, `test_vlh_ec_01_custom_manifest_slash_globs_without_double_star_remain_root_anchored`, and `test_vlh_ar_01_fixtures_stay_inside_tmp_path` (each starting its docstring with `[VLH-<DIM>-<NN>] [<Tier>]`), plus a `TestVlhProofKeepGlobsIntegration` class wrapping integration verification inside `tmp_path` with `GIT_CONFIG_GLOBAL="/dev/null"` and `HOME`/`REAL_HOME` inside `tmp_path`.

## Definition of Done

- [x] Built-in `proof_keep_globs` for Rust, Android, and iOS use `**/.cargo/config.toml`, `**/gradle/**`, and `**/*.xcodeproj/**`, keeping both nested and root build files in `proof_revert.compute_revert_set` (V2) — exit 0, 125 passed
- [x] Custom slash-containing `proof_keep_globs` without `**/` remain root-anchored in `is_proof_kept_path` (V2) — exit 0, 125 passed
- [x] Fixture sentinel confirms `tmp_path` and git environment isolation, and `CHANGELOG.md` documents the three updated globs cleanly (V2, V4) — exit 0, 125 passed; 0 doc findings
- [x] Existing registry and revert-set suites pass unchanged alongside the amended `test_vint_registry_signals.py` (V2, V3) — exit 0, 125 passed (V2), 98 passed (V3)
- [x] Lint, format, type, and document checks pass on all Allowed files (V4) — exit 0, ruff/mypy/check_document clean
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/vlh-task-01.xml` (V5) — exit 0, 17 passed, 3/3 BDD covered

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [verification_and_ledger_hardening.md](../../epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`, `CHANGELOG.md`, and `tests/test_vint_registry_signals.py`; delete `tests/test_vlh_proof_keep_globs_integration.py`.

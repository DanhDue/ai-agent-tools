---
id: "task_01_charter_native_mobile_globs"
status: "done"
priority: "high"
assignee: null
epic: "kit_foundation_hygiene_and_memory"
dueDate: null
created: "2026-12-17T04:35:00+07:00"
modified: "2026-12-16T22:52:23Z"
completedAt: "2026-12-16T22:52:23Z"
labels: ["architecture", "config", "contract"]
order: "a01"
review_tier: "full"
---

# Task 01: Extend Project Charter Scaffolder with Standalone Native Android and iOS Candidate Globs

Epic: [kit_foundation_hygiene_and_memory](../../epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md)

## Requirement Analysis

Standalone Android Native repositories (Gradle Kotlin DSL, `buildSrc`, `konsist-test`, Binary Compatibility Validator `api/` dumps, ProGuard rules, `AndroidManifest.xml`) and standalone iOS Native repositories (Tuist `Project.swift`/`Workspace.swift`/`Tuist.swift`/`Tuist/**`, SwiftPM `Package.swift`, `ArchTests/**`, `App/Resources/Info.plist`, `.entitlements` files) are currently missed by `d3nexus charter init` (`Obs 2430`) because `scripts/project_charter.py` only includes Flutter-nested `android/app/build.gradle*` and `ios/Runner/Info.plist` globs. In addition, repositories storing executable agent rules in `PROJECT_RULES.md` or `.agents/rules/**` lack default `behaviour_doc_paths` detection. Extend `CANDIDATE_LOAD_BEARING_GLOBS` and `CANDIDATE_BEHAVIOUR_DOC_GLOBS` additively (`LCD-1`) while keeping `scaffold_charter()`'s matched-file filter unchanged so zero unmatched globs ever appear in Rust, Python, Flutter, or OSS kit charters.

## Files

Allowed files:
- `scripts/project_charter.py`
- `tests/test_kfhm_charter_mobile_globs_integration.py` (new)

Read-only context:
- `.devtool/epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md`
- `.devtool/epic/kit_foundation_hygiene_and_memory/bdd_scenarios.md`
- `tests/test_lfwh_charter_init_and_quota_integration.py`
- `tests/test_pcb_charter_unit.py`
- `tests/test_pcb_kit_charter_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- `path_matches()` in `scripts/project_charter.py` (`L99-L114`) translates `**/` to `(?:.*/)?`, ensuring `"**/*.entitlements"` matches both root-level and nested `.entitlements` files (`LCD-1`) while `scaffold_charter()` (`L381-L390`) filters every candidate glob against `_discover_repo_files(repo_root)`.
- Include the epic's live-store `tmp_path` sentinel (`KFHM-AR-01`) verifying charter commands never touch the checkout's `.devtool/state/` or host `REAL_HOME`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/project_charter.py` (`551` lines): `CANDIDATE_LOAD_BEARING_GLOBS` (`L38-L61`), `CANDIDATE_BEHAVIOUR_DOC_GLOBS` (`L62-L66`), `path_matches` (`L99-L114`), and `scaffold_charter` (`L362-L400`).
- **Downstream Callers**: `tests/test_lfwh_charter_init_and_quota_integration.py`, `tests/test_pcb_charter_unit.py`, `tests/test_pcb_charter_git_integration.py`, `tests/test_pcb_kit_charter_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `CANDIDATE_LOAD_BEARING_GLOBS`, `CANDIDATE_BEHAVIOUR_DOC_GLOBS`, and `scaffold_charter` across Android, iOS, Rust, Python, Flutter, and OSS fixtures.

### BDD SCENARIOS

Covers: KFHM-HP-01, KFHM-HP-02, KFHM-EC-01, KFHM-AR-01

```gherkin
Scenario: [KFHM-HP-01] [Tier C - Integration] Charter init detects standalone Android Native Gradle, Konsist, BCV, and project-rule globs
Given a temporary git repository containing tracked files "build.gradle.kts", "settings.gradle.kts", "gradle/libs.versions.toml", "buildSrc/src/main/kotlin/Build.kt", "app/build.gradle.kts", "app/proguard-rules.pro", "app/src/main/AndroidManifest.xml", "konsist-test/src/test/kotlin/ArchTest.kt", "packages/wallet/api/wallet.api", "features/pay/api/pay.api", "PROJECT_RULES.md", and ".agents/rules/mobile.md"
When "project_charter.py init --repo <repo>" executes
Then ".agents/config/charter.json" is written with "tier" equal to "client-production" and exit code 0
And "load_bearing_paths" contains "build.gradle*", "settings.gradle*", "gradle/libs.versions.toml", "buildSrc/**", "app/build.gradle*", "app/proguard-rules.pro", "app/src/main/AndroidManifest.xml", "konsist-test/**", "packages/*/api/**", and "features/*/api/**"
And "behaviour_doc_paths" contains "PROJECT_RULES.md" and ".agents/rules/**"

Scenario: [KFHM-HP-02] [Tier C - Integration] Charter init detects standalone iOS Native Tuist, SwiftPM, ArchTests, Info.plist, and entitlements globs
Given a temporary git repository containing tracked files "Project.swift", "Workspace.swift", "Tuist.swift", "Tuist/Package.swift", "Package.swift", "ArchTests/LayerTests.swift", "App/Resources/Info.plist", and "App/Signing/Wallet.entitlements"
When "project_charter.py init --repo <repo>" executes
Then ".agents/config/charter.json" is written with "tier" equal to "client-production" and exit code 0
And "load_bearing_paths" contains "Project.swift", "Workspace.swift", "Tuist.swift", "Tuist/**", "Package.swift", "ArchTests/**", "App/Resources/Info.plist", and "**/*.entitlements"

Scenario: [KFHM-EC-01] [Tier C - Integration] Charter init emits zero unmatched native Android or iOS globs on Rust, Python, Flutter, and OSS kit repositories
Given four temporary git repositories shaped purely as Rust ("Cargo.toml"), Python ("pyproject.toml"), Flutter ("pubspec.yaml", "android/app/build.gradle", "ios/Runner/Info.plist"), and OSS plugin ("plugin.json", "rules/CRITICAL_RULES.md", "skills/a/SKILL.md")
When "project_charter.scaffold_charter(repo)" runs on each of the four repositories
Then none of the four generated charters contains unmatched standalone native globs ("konsist-test/**", "Project.swift", "Tuist.swift", "ArchTests/**", "**/*.entitlements", "PROJECT_RULES.md")
And every emitted glob in "load_bearing_paths" and "behaviour_doc_paths" matches at least one tracked file in its repository

Scenario: [KFHM-AR-01] [Tier C - Integration] Charter scaffolding and test fixtures stay strictly confined to pytest tmp_path live-store sentinel boundaries
Given a temporary git repository under pytest "tmp_path" and pre-run directory snapshots of the kit checkout's ".devtool/state/" and simulated host "REAL_HOME"
When "project_charter.py init --repo <tmp_repo>", "project_charter.py validate --repo <tmp_repo>", and "project_charter.py show --repo <tmp_repo> --json" execute
Then all three commands exit with code 0, write only inside "<tmp_repo>/.agents/config/charter.json", and leave the kit checkout's ".devtool/state/" and host "REAL_HOME" snapshots unchanged
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_charter_mobile_globs_integration.py::test_kfhm_hp_01_android_native_charter_init_globs` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_kfhm_charter_mobile_globs_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_charter_init_and_quota_integration.py tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py tests/test_pcb_kit_charter_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/project_charter.py tests/test_kfhm_charter_mobile_globs_integration.py && ruff format --check scripts/project_charter.py tests/test_kfhm_charter_mobile_globs_integration.py && mypy --strict scripts/project_charter.py tests/test_kfhm_charter_mobile_globs_integration.py` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/kfhm-task-01.xml tests/test_kfhm_charter_mobile_globs_integration.py` | exit 0; results build/test-results/kfhm-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/project_charter.py`, `L38-L66`, `L99-L114`, `L362-L400`)**: `CANDIDATE_LOAD_BEARING_GLOBS` and `CANDIDATE_BEHAVIOUR_DOC_GLOBS` are public module-level `tuple[str, ...]` constants (no leading underscore). `scaffold_charter()` retains only globs satisfying `any(path_matches(glob, rel) for rel in discovered)` and validates through `parse_charter()`.
- **New contract — `CANDIDATE_LOAD_BEARING_GLOBS` additions (`Obs 2430`, `LCD-1`)**:
  - Append after `"ios/Runner/Info.plist"` in deterministic order:
    - Android Native: `"build.gradle*"`, `"settings.gradle*"`, `"gradle/libs.versions.toml"`, `"buildSrc/**"`, `"app/build.gradle*"`, `"app/proguard-rules.pro"`, `"app/src/main/AndroidManifest.xml"`, `"konsist-test/**"`, `"packages/*/api/**"`, `"features/*/api/**"`.
    - iOS Native / Tuist / SwiftPM: `"Project.swift"`, `"Workspace.swift"`, `"Tuist.swift"`, `"Tuist/**"`, `"Package.swift"`, `"ArchTests/**"`, `"App/Resources/Info.plist"`, `"**/*.entitlements"`.
- **New contract — `CANDIDATE_BEHAVIOUR_DOC_GLOBS` additions (`Obs 2430`)**:
  - Append `"PROJECT_RULES.md"` and `".agents/rules/**"` after `"AGENTS.md"`.
- **Test efficiency (`tests/test_kfhm_charter_mobile_globs_integration.py`)**: Use `@pytest.mark.parametrize` for cross-stack isolation (`KFHM-EC-01`) and strip ambient `GIT_DIR` / `GIT_WORK_TREE` / `GIT_INDEX_FILE` + set `GIT_CONFIG_GLOBAL=/dev/null` when initializing temporary git fixtures.

## Definition of Done

- [x] `CANDIDATE_LOAD_BEARING_GLOBS` and `CANDIDATE_BEHAVIOUR_DOC_GLOBS` include all standalone Android Native, iOS Native, and project-rule globs and emit 100% matched globs via `project_charter.py init` (V2) — exit 0, 8 passed
- [x] Cross-stack Rust, Python, Flutter, and OSS fixtures emit zero unmatched native mobile globs and respect the `tmp_path` live-store sentinel (V2) — exit 0, 8 passed
- [x] Existing `project_charter` unit and integration regression suites pass cleanly (V3) — exit 0, 77 passed
- [x] `ruff check`, `ruff format --check`, and `mypy --strict` pass across all Allowed files (V4) — exit 0, 0 issues across 2 files
- [x] Assigned BDD scenarios pass with a fresh JUnit XML report at `build/test-results/kfhm-task-01.xml` (V5) — exit 0, 8 passed, JUnit XML written

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [kit_foundation_hygiene_and_memory.md](../../epic/kit_foundation_hygiene_and_memory/kit_foundation_hygiene_and_memory.md)
- Rollback: Revert `scripts/project_charter.py` and delete `tests/test_kfhm_charter_mobile_globs_integration.py`.

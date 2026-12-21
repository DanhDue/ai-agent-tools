---
id: "task_02_pool_mounts_and_mobile_providers"
status: "done"
priority: "high"
assignee: null
epic: "quality_providers_bootstrap_and_stage4_integration"
dueDate: null
created: "2026-12-21T13:25:00+07:00"
modified: "2026-12-21T07:25:14Z"
completedAt: "2026-12-21T07:25:14Z"
labels: ["feature", "architecture"]
order: "a02"
review_tier: "full"
---

# Task 02: Pool Mount Symlink Guard & Mobile Quality Provider Parity

Epic: [quality_providers_bootstrap_and_stage4_integration](../../epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md)

## Requirement Analysis

Resolve pool-mount concurrency hazards and mobile quality provider parity gaps (`#2337`, `#2338`):

1. **Forbid symlink `pool_mounts` on mutable build/lock/coverage dirs (`#2337`)**: In `skills/quality_check/resources/scripts/_provider_manifest_common.py` (`validate_pool_mounts`, `L121-L195`), reject `"mode": "symlink"` whenever any path segment of `mount_path` belongs to `FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS = frozenset({".gradle", ".build", "build", ".dart_tool", "target"})`, returning finding code `"forbidden_symlink_pool_mount"` recommending `"cow_copy"` while keeping `"symlink"` legal on read-only package stores (`node_modules`, `Pods`). Do not touch `verify_polyglot_registry.py` (owned by sibling Batch 2C).
2. **Shared `< 12 GiB` disk-headroom, `*.profraw` sweep & test-closure hygiene helpers (`#2338`)**: In `_provider_manifest_common.py`, add `DEFAULT_MIN_FREE_DISK_GB = 12.0`, `check_free_disk_headroom(path, *, min_free_gb=12.0)`, `sweep_stale_profraw(root, *, min_age_seconds=30.0)` (strictly skipping symlinks and handling `OSError` safely), and `validate_mobile_test_closure_hygiene(config)` (rejecting `docs` or `.devtool` prefixes inside `capability_cache.test.closure` with code `"non_hermetic_test_closure"`).
3. **Mobile validators & scaffolder templates (`#2338`)**: Wire `validate_mobile_test_closure_hygiene(config)` and `run_preflight(repo_root, *, min_free_gb=12.0, sweep_profraw=True)` into `validate_android_quality.py`, `validate_ios_quality.py`, and `validate_flutter_quality.py` (plus disk/profraw preflight inside `validate_flutter_quality.run_capabilities()`). Add default `heavy_capabilities` for `android`, `ios`, and `flutter` and conditional `ArchTests/.build` `cow_copy` pool mount for iOS in `scaffold_quality_manifest.py`.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/_provider_manifest_common.py`
- `skills/quality_check/references/provider-registry-contract.md`
- `skills/android-quality-check/resources/scripts/validate_android_quality.py`
- `skills/ios-quality-check/resources/scripts/validate_ios_quality.py`
- `skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py`
- `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py`
- `tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py` (new)
- `skills/quality_check/resources/scripts/test_validate_quality_contract.py` (amend) — #2337 forbids symlink pool_mounts on mutable target directory; update pre-existing valid fixture to cow_copy

Read-only context:
- `.devtool/epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md`
- `.devtool/epic/quality_providers_bootstrap_and_stage4_integration/bdd_scenarios.md`
- `tests/test_awso_pool_mounts_and_bootstrap.py`
- `tests/test_plq_quality_contracts_and_scaffolder.py`
- `tests/test_v142_quality_providers.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Placing `FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS`, `check_free_disk_headroom`, `sweep_stale_profraw`, and `validate_mobile_test_closure_hygiene` in `_provider_manifest_common.py` keeps all six provider validators consistent with zero code duplication and zero edits to `verify_polyglot_registry.py`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/_provider_manifest_common.py` (`700` lines): `validate_pool_mounts` (`L121-L195`), plus new `FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS`, `DEFAULT_MIN_FREE_DISK_GB`, `check_free_disk_headroom`, `sweep_stale_profraw`, `validate_mobile_test_closure_hygiene`.
  - `skills/android-quality-check/resources/scripts/validate_android_quality.py` (`262` lines): `validate_android_config` (`L30-L190`), new `run_preflight`.
  - `skills/ios-quality-check/resources/scripts/validate_ios_quality.py` (`260` lines): `validate_ios_config` (`L30-L190`), new `run_preflight`.
  - `skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py` (`588` lines): `validate_flutter_config` (`L145-L300`), `run_capabilities` (`L303-L520`), new `run_preflight`.
  - `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py` (`1210` lines): `PLATFORM_CONFIGS` (`L99-L510`) and registry `pool_mounts` builder.
- **Downstream Callers**: `tests/test_awso_pool_mounts_and_bootstrap.py`, `tests/test_plq_quality_contracts_and_scaffolder.py`, `tests/test_v142_quality_providers.py`, `skills/android-quality-check/resources/scripts/test_validate_android_quality.py`, `skills/ios-quality-check/resources/scripts/test_validate_ios_quality.py`, `skills/flutter-quality-check/resources/scripts/test_validate_flutter_quality.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: QPBS-HP-02, QPBS-EC-02, QPBS-ST-02, QPBS-AR-02, QPBS-FR-02

```gherkin
Scenario: [QPBS-HP-02] [Tier C - Integration] validate_pool_mounts accepts cow_copy on mutable build dirs and scaffold_quality_manifest emits heavy_capabilities and iOS ArchTests cow_copy mounts
Given temporary Android, iOS (with an "ArchTests/" directory), and Flutter repositories
When "scaffold_quality_manifest.scaffold_quality_manifests()" generates ".agents/quality/" manifests and "validate_pool_mounts()", "validate_android_config()", "validate_ios_config()", and "validate_flutter_config()" validate them
Then every generated mobile manifest declares a non-empty "heavy_capabilities" list, the iOS registry includes "{'path': 'ArchTests/.build', 'mode': 'cow_copy', 'optional': True}", "validate_pool_mounts()" returns 0 findings for "cow_copy" on ".gradle", ".build", "ArchTests/.build", ".dart_tool", and "target", and all three mobile validators return "status == 'PASS'"

Scenario: [QPBS-EC-02] [Tier C - Integration] Mobile validators reject docs and .devtool paths inside capability_cache.test.closure while sweeping only aged non-symlink *.profraw files
Given a mobile manifest whose "capability_cache.test.closure" includes "docs" and ".devtool/epic", and a temporary directory containing an old regular "stale.profraw" (mtime 120s ago), a fresh "fresh.profraw" (mtime 2s ago), and a symlink "link.profraw" pointing to an outside file
When "validate_flutter_config()", "validate_android_config()", "validate_ios_config()", and "sweep_stale_profraw()" execute
Then all three validators return "status == 'BLOCKED'" with finding code "'non_hermetic_test_closure'", and "sweep_stale_profraw()" deletes only "stale.profraw" while preserving "fresh.profraw", "link.profraw", and the symlink target

Scenario: [QPBS-ST-02] [Tier C - Integration] validate_flutter_quality run_capabilities transitions from PASS to BLOCKED when explicit 12 GiB disk headroom guard is enabled and free space drops below 12 GiB
Given a temporary Flutter repository with a valid manifest and mocked "shutil.disk_usage()" returning 20 GiB free on the first run and 8 GiB free on the second run
When "validate_flutter_quality.run_capabilities(..., min_free_gb=12.0)" executes for both runs
Then the 20 GiB run executes the test capability and returns "status == 'PASS'", while the 8 GiB run halts before executing the test command and returns "status == 'BLOCKED'" with a "'low_disk_space'" blocker

Scenario: [QPBS-AR-02] [Tier C - Integration] validate_pool_mounts forbids mode symlink on mutable build, lock, and coverage directories while permitting symlink on read-only package stores
Given registry "pool_mounts" entries testing "mode: 'symlink'" on ".gradle", ".build", "ArchTests/.build", "build", "packages/*/.dart_tool", and "target" alongside "mode: 'symlink'" on "node_modules" and "Pods"
When "_provider_manifest_common.validate_pool_mounts()" runs
Then all 6 mutable build/lock/coverage entries produce finding code "'forbidden_symlink_pool_mount'" recommending "'cow_copy'", while "node_modules" and "Pods" produce 0 findings

Scenario: [QPBS-FR-02] [Tier C - Integration] Mobile preflight reports low_disk_space cleanly when disk usage is below 12 GiB and handles permission errors during profraw sweep without crashing
Given a temporary repository with mocked "shutil.disk_usage()" returning 5 GiB free and an unreadable directory inside the tree during "sweep_stale_profraw()"
When "validate_android_quality.run_preflight()" and "validate_ios_quality.run_preflight()" execute
Then both return "status == 'BLOCKED'" with finding code "'low_disk_space'" and raise no unhandled "OSError"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py::test_qpbs_ar_02_forbids_symlink_on_mutable_build_dirs` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_pool_mounts_and_bootstrap.py tests/test_plq_quality_contracts_and_scaffolder.py tests/test_v142_quality_providers.py skills/android-quality-check/resources/scripts/test_validate_android_quality.py skills/ios-quality-check/resources/scripts/test_validate_ios_quality.py skills/flutter-quality-check/resources/scripts/test_validate_flutter_quality.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/quality_check/resources/scripts/_provider_manifest_common.py skills/android-quality-check/resources/scripts/validate_android_quality.py skills/ios-quality-check/resources/scripts/validate_ios_quality.py skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py && ruff format --check skills/quality_check/resources/scripts/_provider_manifest_common.py skills/android-quality-check/resources/scripts/validate_android_quality.py skills/ios-quality-check/resources/scripts/validate_ios_quality.py skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py && mypy skills/quality_check/resources/scripts/_provider_manifest_common.py skills/android-quality-check/resources/scripts/validate_android_quality.py skills/ios-quality-check/resources/scripts/validate_ios_quality.py skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py --ignore-missing-imports --follow-imports=silent && d3nexus check-doc skills/quality_check/references/provider-registry-contract.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/qpbs-task-02.xml tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py` | exit 0; results build/test-results/qpbs-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/quality_check/resources/scripts/_provider_manifest_common.py:130-195` & `provider-registry-contract.md`)**:
  - Add `FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS = frozenset({".gradle", ".build", "build", ".dart_tool", "target"})` and document `forbidden_symlink_pool_mount` in `skills/quality_check/references/provider-registry-contract.md`. Inside `validate_pool_mounts`, when `mount_mode == "symlink"` and `is_safe_relative_path(mount_path)`, split `mount_path` via `re.split(r"[/\\]+", mount_path.strip())` and emit `_finding("forbidden_symlink_pool_mount", ..., field=f"pool_mounts[{idx}].mode")` if any segment is in `FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS`.
  - Add `DEFAULT_MIN_FREE_DISK_GB = 12.0`, `DEFAULT_PROFRAW_MIN_AGE_SECONDS = 30.0`, `check_free_disk_headroom(path: Path, *, min_free_gb: float = DEFAULT_MIN_FREE_DISK_GB) -> dict[str, Any] | None`, `sweep_stale_profraw(root: Path, *, min_age_seconds: float = DEFAULT_PROFRAW_MIN_AGE_SECONDS, search_dirs: Sequence[Path] | None = None) -> list[Path]` (using `os.walk(..., followlinks=False, onerror=...)`, pruning `.git`, `.worktrees`, `node_modules`, `target`, `build`, `.dart_tool`, `Pods`, `DerivedData` so concurrent Rust `target/llvm-cov-target/*.profraw` files are never touched, and checking `not entry.is_symlink()` and `now - st.st_mtime >= min_age_seconds`), and `validate_mobile_test_closure_hygiene(config: dict[str, Any]) -> list[dict[str, Any]]` (checking `capability_cache.test.closure` entries whose first path segment is `"docs"` or `".devtool"`).
- **Source (`validate_{android,ios,flutter}_quality.py` & `scaffold_quality_manifest.py:73, 1011-1075`)**:
  - Add `run_preflight(repo_root: Path | str, *, min_free_gb: float = DEFAULT_MIN_FREE_DISK_GB, sweep_profraw: bool = True) -> dict[str, Any]` and `--preflight [--repo-root <path>]` CLI options (defaulting `--repo-root` to the config file's repository root) to Android, iOS, and Flutter validators. (Automatic invocation from `verify_polyglot_registry.py` is tracked as a post-Batch-2C follow-up card.)
  - Add optional `min_free_gb: float | None = None` parameter to `validate_flutter_quality.run_capabilities()`, falling back to `D3NEXUS_DISK_MIN_GB` from `child_env` when `None` (so pinned `test_v142_quality_providers.py:648-760` never fails on host disk fluctuations), checking disk headroom before test/coverage capabilities and returning `status == "BLOCKED"` with the `"low_disk_space"` blocker when below threshold.
  - Widen `_STACK_POOL_MOUNTS` (`L73`) and `build_pool_mounts()` (`L1011`) type annotations to `dict[str, list[dict[str, Any]]]` / `list[dict[str, Any]]`, add `heavy_capabilities` to `PLATFORM_CONFIGS["android"]`, `PLATFORM_CONFIGS["ios"]`, and `PLATFORM_CONFIGS["flutter"]`, and append `{"path": "ArchTests/.build", "mode": "cow_copy", "optional": True}` inside `build_pool_mounts()` when `"ios"` is scaffolded on a repo with an `ArchTests/` directory.

## Definition of Done

- [x] `validate_pool_mounts` rejects `"mode": "symlink"` on `.gradle`, `.build`, `build`, `.dart_tool`, and `target` (`forbidden_symlink_pool_mount`) while permitting `node_modules` and `Pods` (V2, V3) — exit 0, 5 passed (V2) & 58 passed (V3)
- [x] Shared `< 12 GiB` disk headroom, symlink-safe `*.profraw` sweep, and `non_hermetic_test_closure` guards work across Android, iOS, and Flutter validators, and `scaffold_quality_manifest.py` emits `heavy_capabilities` and iOS `ArchTests/.build` `cow_copy` mounts (V2, V3) — exit 0, 5 passed (V2) & 58 passed (V3)
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, ruff check/format/mypy/check-doc 0 findings
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/qpbs-task-02.xml` (V5) — exit 0, 5 passed, fresh XML at build/test-results/qpbs-task-02.xml

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [quality_providers_bootstrap_and_stage4_integration.md](../../epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md)

---
id: "task_06_capability_cache"
status: "done"
priority: "high"
assignee: null
epic: "gate4_throughput"
dueDate: null
created: "2026-12-01T17:30:00+07:00"
modified: "2026-12-01T12:00:52Z"
completedAt: "2026-12-01T12:00:52Z"
labels: ["architecture", "quality-gate", "contract", "concurrency"]
order: "a06"
review_tier: "full"
---

# Task 06: Content-Addressed Capability Cache Shared Across Worktrees

Epic: [gate4_throughput](../../epic/gate4_throughput/gate4_throughput.md)

## Requirement Analysis

Only one consumer repository caches heavy capability results, through a repository-local script;
every other repository and the kit re-run every heavy capability on every Gate 4. Add a cache engine
to the kit runner: a provider manifest may declare, per capability, the paths whose content decides
the result (`closure`), the files the capability produces (`artifacts`) and optional commands whose
output joins the key (`key_commands`). A capability whose key matches a stored PASS and whose
closure is clean is not executed; its artifacts are restored. The store lives under the git common
directory so every worktree and pool slot of a repository shares it. The same declaration works for
the Python, Rust, Flutter, Android, iOS and web providers (`[SE-06]`, `[SE-10]`, `[SE-12]`).

## Files

Allowed files:
- `skills/quality_check/resources/scripts/_capability_cache.py` (new)
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/quality_check/resources/scripts/_provider_manifest_common.py`
- `skills/web-quality-check/resources/scripts/validate_web_quality.py`
- `skills/python-quality-check/resources/schemas/python-quality.schema.json`
- `skills/rust-quality-check/resources/schemas/rust-quality.schema.json`
- `skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json`
- `skills/android-quality-check/resources/schemas/android-quality.schema.json`
- `skills/ios-quality-check/resources/schemas/ios-quality.schema.json`
- `skills/web-quality-check/resources/schemas/web-quality.schema.json`
- `tests/test_g4t_capability_cache.py` (new)

Read-only context:
- `.devtool/epic/gate4_throughput/gate4_throughput.md`
- `.devtool/epic/gate4_throughput/bdd_scenarios.md`
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`
- `tests/test_gfhs_semaphore_and_estimator.py`
- `tests/test_slqr_registry_and_schemas.py`
- `tests/test_polyglot_gate4.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The declaration is a top-level additive manifest key, validated once in
  `validate_additive_provider_fields` like `heavy_capabilities`, so no per-stack validator and no
  capability parsing changes.
- Safety over hit rate: a dirty closure, a failed run, an unreadable record or a missing artifact
  always means a live run; profiles `scheduled` and `release` never read the cache.
- The engine is a separate module with two functions so both capability loops call the same code.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/_capability_cache.py` (new): `CACHE_SCHEMA_VERSION`, `CACHE_READ_PROFILES`, `cache_root`, `compute_key`,
    `lookup`, `store`.
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (2497 lines): `execute_provider` capability loop (`L1950-L2060`, as changed by Task 05);
    `_load_state_envelope` (`L79-L92`, loader pattern to mirror for the cache module).
  - `skills/web-quality-check/resources/scripts/validate_web_quality.py` (855 lines): `run_capabilities` loop (`L356-L575`, as changed by Task 05).
  - `skills/quality_check/resources/scripts/_provider_manifest_common.py` (482 lines): `validate_additive_provider_fields` (`L221-L426`; the
    `heavy_capabilities` block at `L403-L424` is the pattern to follow); `is_safe_relative_path`
    (`L69-L81`).
  - Six schema files, each gaining the top-level property `capability_cache` directly after
    `heavy_capabilities`:
    `skills/python-quality-check/resources/schemas/python-quality.schema.json` (339 lines, `heavy_capabilities` at `L38-L45`),
    `skills/rust-quality-check/resources/schemas/rust-quality.schema.json` (345 lines, `L29-L36`),
    `skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json` (305 lines, `L29-L36`),
    `skills/android-quality-check/resources/schemas/android-quality.schema.json` (305 lines, `L29-L36`),
    `skills/ios-quality-check/resources/schemas/ios-quality.schema.json` (300 lines, `L29-L36`),
    `skills/web-quality-check/resources/schemas/web-quality.schema.json` (335 lines, `L29-L36`).
  - `tests/test_g4t_capability_cache.py` (new): Tier C1 tests for the eleven covered scenarios.
- **Downstream Callers**: the five stack validators and `validate_web_quality.validate_manifest`
  (all call `validate_additive_provider_fields`); suites `tests/test_gfhs_semaphore_and_estimator.py`,
  `tests/test_slqr_registry_and_schemas.py`, `tests/test_plq_quality_contracts_and_scaffolder.py`,
  `tests/test_polyglot_gate4.py`, `tests/test_web_quality_provider.py`,
  `tests/test_g4t_fail_fast_and_web_steps.py`, and the `test_validate_<stack>_quality.py` unittest
  files of the Python, Rust, Flutter, Android and iOS providers plus
  `skills/quality_check/resources/scripts/test_quality_provider_acceptance.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of `_capability_cache.py`.

### BDD SCENARIOS

Covers: G4T-HP-09, G4T-HP-10, G4T-EC-08, G4T-EC-09, G4T-EC-10, G4T-ST-05, G4T-AR-03, G4T-AR-04, G4T-AR-05, G4T-FR-04, G4T-FR-05

```gherkin
Scenario: [G4T-HP-09] [Tier C - Integration] A capability with an unchanged closure is served from the cache
Given a fixture repository with a clean work tree whose "coverage" capability appends one line to "build/markers/coverage" and writes "build/cov.xml", and whose provider manifest declares "capability_cache": {"coverage": {"closure": ["src"], "artifacts": ["build/cov.xml"]}}
When the runner runs with profile "epic" twice and "build/cov.xml" is deleted between the runs
Then "build/markers/coverage" has exactly 1 line after the second run
And the second provider result's "coverage" check has status "PASS" and a summary starting with "cache_hit" that contains the full HEAD SHA
And "build/cov.xml" exists again with its original content

Scenario: [G4T-HP-10] [Tier C - Integration] Worktrees of one repository share the cache
Given the fixture repository of G4T-HP-09 after one "epic" run in the main checkout, and a linked worktree created with "git worktree add" at the same commit
When the runner runs with profile "epic" inside the linked worktree
Then the "coverage" command does not execute there, the check summary starts with "cache_hit", and "build/cov.xml" is restored inside the linked worktree
And exactly one record file named "<provider>__coverage.json" exists under "<git common dir>/d3nexus/quality-cache/"

Scenario: [G4T-EC-08] [Tier C - Integration] A committed change inside the closure is a cache miss
Given the fixture repository of G4T-HP-09 after one "epic" run
When a file under "src" is changed and committed and the runner runs with profile "epic" again
Then "build/markers/coverage" has exactly 2 lines, the "coverage" check summary does not start with "cache_hit", and the stored record's "head_sha" equals the new HEAD

Scenario: [G4T-EC-09] [Tier C - Integration] A change to the command or to a key command output is a cache miss
Given the fixture repository of G4T-HP-09 after one "epic" run, with the "coverage" entry of "capability_cache" also declaring "key_commands" [["python3", "-c", "print(open('toolchain.txt').read())"]] over an untracked ignored file "toolchain.txt" containing "1"
When (a) the capability command gains one extra argument and is committed outside the closure, and separately (b) "toolchain.txt" changes to "2"
Then in both cases the next "epic" run executes the command and the check summary does not start with "cache_hit"

Scenario: [G4T-EC-10] [Tier C - Integration] Capabilities without a cache entry always run live and malformed entries are rejected
Given a fixture repository with "test" and "coverage" capabilities whose provider manifest has no "capability_cache" key
When the runner runs with profile "epic" twice
Then both commands execute twice and no record exists under "<git common dir>/d3nexus/quality-cache/"
And validating a manifest whose "capability_cache" is {"coverage": {"closure": "src"}}, {"coverage": {"closure": ["/abs"]}}, {"coverage": {"closure": ["../x"]}}, {"coverage": {"closure": ["src"], "artifacts": ["../out"]}} or {"ghost": {"closure": ["src"]}} (where "ghost" is not a declared capability) with each of the Python, Rust, Flutter, Android, iOS and web validators returns a finding with code "invalid_capability_cache" for each

Scenario: [G4T-ST-05] [Tier C - Integration] Profile release never reads the cache and refreshes the record
Given the fixture repository of G4T-HP-09 after one "epic" run, with a "release" profile listing "coverage"
When the runner runs with profile "release"
Then "build/markers/coverage" has exactly 2 lines and the check summary does not start with "cache_hit"
And the record's "recorded_at" is later than before the run

Scenario: [G4T-AR-03] [Tier C - Integration] A dirty closure bypasses the cache in both directions
Given the fixture repository of G4T-HP-09 after one "epic" run
When a tracked file under "src" is edited without committing and the runner runs with profile "epic"
Then the command executes and the check summary does not start with "cache_hit" and contains "cache_skipped: dirty_closure"
And the stored record is byte-identical to before the run

Scenario: [G4T-AR-04] [Tier C - Integration] Only a passing live run is stored
Given a fixture repository whose "coverage" capability has a "capability_cache" entry and exits 1
When the runner runs with profile "epic" twice
Then the command executes twice and no record for "coverage" exists

Scenario: [G4T-AR-05] [Tier C - Integration] The cache engine never reads or writes outside the repository and its git common directory
Given a fixture repository and a cache entry {"closure": ["src"], "artifacts": ["../escape.txt"]} that bypassed manifest validation
When _capability_cache.lookup and _capability_cache.store are called directly with that entry
Then both return without touching "../escape.txt" and store returns a result whose "stored" is false with reason "unsafe_artifact_path"

Scenario: [G4T-FR-04] [Tier C - Integration] A corrupt cache record falls back to a live run
Given the fixture repository of G4T-HP-09 after one "epic" run, with the record file overwritten by the bytes "{not json"
When the runner runs with profile "epic"
Then the command executes, the check has status "PASS" and a summary that does not start with "cache_hit", and the record file parses as JSON with a "key" field of 64 hexadecimal characters

Scenario: [G4T-FR-05] [Tier C - Integration] A record whose stored artifact is missing is ignored
Given the fixture repository of G4T-HP-09 after one "epic" run, with the stored copy of "build/cov.xml" deleted from the cache
When the runner runs with profile "epic"
Then the command executes and the check summary does not start with "cache_hit"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_capability_cache.py::test_g4t_hp_09_unchanged_closure_is_served_from_cache` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_capability_cache.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest skills/quality_check/resources/scripts/test_quality_provider_acceptance.py skills/python-quality-check/resources/scripts/test_validate_python_quality.py skills/rust-quality-check/resources/scripts/test_validate_rust_quality.py skills/flutter-quality-check/resources/scripts/test_validate_flutter_quality.py skills/android-quality-check/resources/scripts/test_validate_android_quality.py skills/ios-quality-check/resources/scripts/test_validate_ios_quality.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_fail_fast_and_web_steps.py tests/test_gfhs_semaphore_and_estimator.py tests/test_slqr_registry_and_schemas.py tests/test_plq_quality_contracts_and_scaffolder.py tests/test_polyglot_gate4.py tests/test_web_quality_provider.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/quality_check/resources/scripts/_capability_cache.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/_provider_manifest_common.py && ruff format --check skills/quality_check/resources/scripts/_capability_cache.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/_provider_manifest_common.py skills/web-quality-check/resources/scripts/validate_web_quality.py tests/test_g4t_capability_cache.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/quality_check/resources/scripts/_capability_cache.py skills/quality_check/resources/scripts/_provider_manifest_common.py tests/test_g4t_capability_cache.py --ignore-missing-imports --follow-imports=silent && python3 -m json.tool skills/python-quality-check/resources/schemas/python-quality.schema.json && python3 -m json.tool skills/rust-quality-check/resources/schemas/rust-quality.schema.json && python3 -m json.tool skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json && python3 -m json.tool skills/android-quality-check/resources/schemas/android-quality.schema.json && python3 -m json.tool skills/ios-quality-check/resources/schemas/ios-quality.schema.json && python3 -m json.tool skills/web-quality-check/resources/schemas/web-quality.schema.json` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_capability_cache.py --junitxml=build/test-results/g4t_task_06.xml` | exit 0; results build/test-results/g4t_task_06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/quality_check/resources/scripts/_provider_manifest_common.py` `L221-L426`)**: `validate_additive_provider_fields(config)` returns a list of
  findings built with `_finding(code, message, **extra)`; the `heavy_capabilities` block
  (`L403-L424`) reports `invalid_heavy_capabilities` with a `field` extra. `is_safe_relative_path(raw)`
  (`L69-L81`) accepts a non-empty relative path without `..` traversal.
- **Source (schemas)**: each `*-quality.schema.json` lists `heavy_capabilities` under top-level
  `properties`; `tests/test_gfhs_semaphore_and_estimator.py` (`L379-L386`) checks that property for
  every stack.
- **Source (capability loops)**: after Task 05, both loops evaluate `should_skip_after_failure`
  before starting a capability and build one check dict per capability. Both substitute
  `{base_ref}` and `{skills_dir}` into the command before running it
  (`verify_polyglot_registry.py` `L1973-L1978`, `validate_web_quality.py` `L363-L368`).
- **Source (`skills/quality_check/resources/schemas/provider-result.schema.json`)**: check items
  allow only `id`, `category`, `status`, `source`, `duration`, `summary`, `evidence_refs` and
  `not_applicable_reason`.
- **New contract — manifest**: optional top-level
  `"capability_cache": {"<capability>": {"closure": [...], "artifacts": [...], "key_commands": [[...], ...]}}`.
  `closure` is required and non-empty; every `closure` and `artifacts` entry must satisfy
  `is_safe_relative_path`; `key_commands` is a list of non-empty lists of strings; every key must
  name an entry of `capabilities`. Each violation yields
  `_finding("invalid_capability_cache", <message>, field="capability_cache.<capability>...")`.
  The six schemas gain the matching optional property (object of objects with those three keys,
  `additionalProperties: false` at the entry level).
- **New contract — engine** (`skills/quality_check/resources/scripts/_capability_cache.py`, stdlib only):
  - `CACHE_SCHEMA_VERSION = 1`; `CACHE_READ_PROFILES = frozenset({"pr", "epic"})`.
  - `cache_root(repo_root: Path) -> Path | None`: `<git common dir>/d3nexus/quality-cache`, where
    the common directory comes from `git -C <repo_root> rev-parse --git-common-dir` resolved against
    `repo_root`; `None` when git fails.
  - `compute_key(repo_root, entry, command, base_ref, *, uses_base_ref: bool) -> str | None`:
    SHA-256 hex over, in order, `CACHE_SCHEMA_VERSION`; each closure path with the output of
    `git rev-parse HEAD:<path>` (the literal `missing` when that fails); the substituted command
    list joined with NUL; the output of `git rev-parse <base_ref>` when `uses_base_ref` is true;
    and the stdout of each `key_commands` entry run in `repo_root` with a 30 s timeout. A
    `key_commands` entry that exits non-zero, times out or raises `OSError` or
    `subprocess.SubprocessError` makes the function return `None`. Callers compute
    `uses_base_ref = any("{base_ref}" in arg for arg in <manifest command before substitution>)`.
  - `lookup(repo_root, provider_id, capability, entry, command, base_ref, profile, *, uses_base_ref: bool) -> dict[str, Any]`
    returning `{"hit": bool, "reason": str, "head_sha": str, "duration": float}`. Checks run in
    this order and the first that applies decides the reason: `profile_bypass` (profile not in
    `CACHE_READ_PROFILES`), `unsafe_artifact_path`, `no_git`, `dirty_closure`
    (`git status --porcelain -uall -- <closure>` non-empty), `key_unavailable`, `no_record`,
    `corrupt_record`, `key_mismatch`, `artifact_missing`, `hit`. On `hit` it copies every stored
    artifact back to `repo_root / <artifact>` (parents created, mtime now) and returns the record's
    `head_sha`.
  - `store(repo_root, provider_id, capability, entry, command, base_ref, duration, *, uses_base_ref: bool) -> dict[str, Any]`
    returning `{"stored": bool, "reason": str}`; it checks `unsafe_artifact_path` first, then refuses with `dirty_closure`,
    `key_unavailable`, `no_git` or `artifact_missing`, otherwise copies the
    artifacts to `<cache_root>/artifacts/<provider_id>__<capability>/<artifact>` and writes the
    record `<cache_root>/<provider_id>__<capability>.json` with `schema_version`, `key`, `head_sha`,
    `recorded_at` (UTC ISO 8601), `duration`, `command` and `artifacts`, using `fcntl.flock` on
    `<cache_root>/.lock`, a temporary file in the same directory and `os.replace`.
  - An artifact path is unsafe when it fails `is_safe_relative_path` or when its resolved location
    is not inside `repo_root.resolve()`; unsafe paths are never read or written.
- **New contract — loops**: in both loops, for a capability that is not being skipped and that has a
  `capability_cache` entry: call `lookup`; on `hit` do not start the subprocess, report the step as
  passed with the stored duration as `elapsed_sec`, and build the check with `"status": "PASS"` and
  the summary `cache_hit: reused PASS from <head_sha>` (full 40-character SHA). No field is added
  to the check dict, because `provider-result.schema.json` sets `additionalProperties: false` on
  check items (`[SE-14]`). The web loop also writes `log_file` with the two lines `$ <command>` and
  `CACHE HIT: reused PASS from <head_sha>` so the check's evidence reference resolves; the generic
  loop already tolerates a missing log file. On a miss run the capability
  as today; when it exits 0 call `store`; when the miss reason was `dirty_closure` append
  ` cache_skipped: dirty_closure` to the check summary. Profiles outside `CACHE_READ_PROFILES` still
  call `store` after a passing run. The runner loads the module by path from
  `KIT_ROOT / "skills" / "quality_check" / "resources" / "scripts"` and treats a load failure as
  "no cache".
- **New contract — tests**: each docstring starts with its bracketed scenario ID. Fixture
  repositories follow Task 05's shape (manifests that pass their stack validator, `coverage` as
  `{"command": [...], "threshold": 0.0}`) with `src/` tracked, `build/` git-ignored, and a
  `coverage` command that appends a line to `build/markers/coverage` and writes `build/cov.xml`.
  `G4T-HP-10` uses `git worktree add`. `G4T-EC-10` calls the Python, Rust, Flutter, Android, iOS and
  web validators through `pytest.mark.parametrize`. `G4T-AR-05` calls `lookup` and `store` directly.

## Definition of Done

- [x] An unchanged, clean closure is served from the cache with artifacts restored, in the generic loop and across worktrees (V2, V5) — exit 0, 35 passed
- [x] Closure, command and key-command changes miss; dirty closures, failed runs, corrupt records and missing artifacts fall back to a live run (V2, V5) — exit 0, 35 passed
- [x] Profile `release` never reads the cache and refreshes the record (V2, V5) — exit 0, 35 passed
- [x] `capability_cache` is validated for all six stacks and present in all six schemas (V2, V4, V5) — exit 0, 6 stack cases passed, 6 schemas parse
- [x] The engine never touches a path outside the repository and its git common directory (V2, V5) — exit 0, 35 passed
- [x] All eleven assigned scenarios pass with JUnit XML at `build/test-results/g4t_task_06.xml` (V5) — exit 0, 35 passed, 0 failed
- [x] Validator, schema, runner and Task 05 suites pass (V3) — exit 0
- [x] `ruff`, `ruff format --check`, `mypy` and JSON parsing pass for the Allowed files (V4) — exit 0

## Dependencies & Blockers

- Blocked by [Task 05](../../epic/gate4_throughput/task_05_fail_fast_and_web_capability_steps.md) (same capability loops).

## References & Rollback

- Reference HLD: [gate4_throughput.md](../../epic/gate4_throughput/gate4_throughput.md)
- Rollback: revert `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `skills/quality_check/resources/scripts/_provider_manifest_common.py`, `skills/web-quality-check/resources/scripts/validate_web_quality.py` and the six schema files, delete `skills/quality_check/resources/scripts/_capability_cache.py` and `tests/test_g4t_capability_cache.py`; delete `<git common dir>/d3nexus/quality-cache/`.

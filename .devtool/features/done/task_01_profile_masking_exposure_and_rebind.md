---
id: "task_01_profile_masking_exposure_and_rebind"
status: "done"
priority: "high"
assignee: null
epic: "obs_batch3_code_fixes"
dueDate: null
created: "2026-12-29T08:35:00+07:00"
modified: "2026-12-29T02:10:29Z"
completedAt: "2026-12-29T02:10:29Z"
labels: ["security", "privacy", "quality-gate"]
order: "01"
review_tier: "full"
---

# Task 01: Exposure Profile Masking and Receipt Rebind

## Epic Reference

- **HLD**: [obs_batch3_code_fixes.md](../../epic/obs_batch3_code_fixes/obs_batch3_code_fixes.md)
- **Source Spec**: [2026-12-28-obs-batch3-code-fixes-design.md](../../epic/obs_batch3_code_fixes/2026-12-28-obs-batch3-code-fixes-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/obs_batch3_code_fixes/bdd_scenarios.md)
- **Observations**: `#2613`, `#2632`

## Requirement Analysis

1. **`#2613` — Mask host profile names in `run_task_checks.py` `output_tail`:**
   - Replace any host profile folder name under `REAL_HOME/antigravity_homes/` (via `check_exposure.profile_pattern()`) with `<profile>` before storing `output_tail` in evidence JSON.
   - Keep `output_sha256` computed on the raw command output bytes (verified no test compares `sha256(output_tail)` to `output_sha256`).
2. **`#2613` — Diff-scoped `E3` failure in `scripts/check_exposure.py`:**
   - Preserve existing default behaviour on unchanged historical tracked files (`WARN E3 <count> tracked files name a host profile directory`, exit `0` when no other findings exist, keeping `tests/test_aeh_check_exposure_integration.py` green).
   - Support `--staged` and `--base <ref>` diff-scoped checks: parse unified diff hunk headers (`@@ ... @@`) so file-header `+++ b/...` lines outside a hunk are ignored while actual added source lines inside a hunk (including lines starting with `++ ` that render as `+++ ` in unified diff) ARE scanned; when any added line matches `profile_pattern()`, emit an `E3` finding (`<path>:<line> E3`) and exit `1`.
   - *(Note: persisted dispatch log masking in `scripts/agy_dispatch.py` is owned by Task 03 alongside its other `agy_dispatch.py` changes to avoid hot-file collisions.)*
3. **`#2632` — Allow `review_observation_dispositions.jsonl` in Gate 4 receipt rebind:**
   - Add `".devtool/epic/<slug>/review_observation_dispositions.jsonl"` to `REBIND_ALLOWED_METADATA_PATTERNS` and the runtime metadata matcher in `skills/quality_check/resources/scripts/verify_polyglot_registry.py`.

## Impact Analysis & Blast Radius

- `scripts/check_exposure.py` (L134-L212: `profile_pattern`, `main`, add `--staged` / `--base` diff-scoped E3 scan)
- `skills/dev-implementation/resources/scripts/run_task_checks.py` (L645-L685: `run_row` `output_tail` profile masking while keeping `output_sha256` on raw `output`)
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (L197-L209: `REBIND_ALLOWED_METADATA_PATTERNS`; L1194-L1210: metadata filename check)
- Downstream regression suites: `tests/test_aeh_check_exposure_integration.py`, `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `tests/test_dtrp_rebind_integration.py` (if present; check via `test_run_task_checks.py` and `test_aeh_check_exposure_integration.py`).

## Files

Allowed files:
- `scripts/check_exposure.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/test_ob3_exposure_and_rebind_integration.py` (new)

Read-only context:
- `tests/test_aeh_check_exposure_integration.py`
- `skills/dev-implementation/resources/scripts/test_run_task_checks.py`
- `evals/claim-evidence-rules/run_scenarios.py`

## Decisions Already Made

- **Source (`scripts/check_exposure.py:134-145`)**: `profile_pattern()` reads directory entries of `Path(keychain_secret.real_home()) / "antigravity_homes"` with length `>= _MIN_PROFILE_NAME` excluding `"default"` and builds a whole-word regex. Reuse this exact helper (imported cleanly without leaving temporary `sys.path` entries) to mask `output_tail` lines in `run_task_checks.py`.
- **New contract (`#2613`)**: `output_sha256` hashes raw `output` bytes (`hashlib.sha256(output).hexdigest()`); only `output_tail` entries are redacted by replacing matches of `profile_pattern()` with `"<profile>"`.
- **New contract (`#2613` E3, `LCD-1`)**: Default `check_exposure.py` without `--staged`/`--base` keeps `WARN E3` with exit `0` on unchanged tracked files. When `--staged` or `--base <ref>` is supplied, parse `git diff --cached -U0` / `git diff -U0 <ref>...HEAD` using hunk state (`@@ ... @@` enters a hunk, `diff --git` exits it) so file headers `+++ b/...` are skipped while added content lines starting with `+` inside a hunk (including `+++ <profile>` from source `++ <profile>`) emit `<path>:<line> E3` and fail with exit `1`.
- **Source (`skills/quality_check/resources/scripts/verify_polyglot_registry.py:197-209,1197-1209`)**: Add `"review_observation_dispositions.jsonl"` to both `REBIND_ALLOWED_METADATA_PATTERNS` (as `".devtool/epic/<slug>/review_observation_dispositions.jsonl"`) and the runtime `fname in (...)` tuple at L1199-L1205.

### BDD SCENARIOS

Covers: OB3-HP-01, OB3-EC-01

```gherkin
Scenario: [OB3-HP-01] [Tier C - Integration] Evidence output_tail masks host profile names while output_sha256 hashes raw bytes and rebind accepts disposition records
  Given a temporary git repository with a synthetic host profile folder under REAL_HOME/antigravity_homes/
  When run_task_checks.py records a verification row whose command prints a path containing that profile folder name
  Then the saved evidence JSON masks the profile folder name to <profile> inside output_tail while output_sha256 equals the SHA-256 of the raw command output bytes
  And committing only .devtool/epic/<slug>/review_observation_dispositions.jsonl after a passing Gate 4 receipt returns rebound=true from verify_polyglot_registry.py --rebind-if-code-unchanged

Scenario: [OB3-EC-01] [Tier C - Integration] check_exposure.py keeps pre-existing baseline E3 as WARN while failing on newly added diff or staged lines including ++ prefixes
  Given a git repository with a pre-existing committed file containing a synthetic host profile folder name
  When check_exposure.py runs on unchanged files it emits WARN E3 and exits 0
  And when a new staged or branch-diff hunk line (including a source line starting with "++ " rendered as "+++ ") introduces that profile folder name check_exposure.py --staged or --base emits an E3 finding and exits 1
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_exposure_and_rebind_integration.py::test_ob3_hp_01_output_tail_masking_and_disposition_rebind` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_ob3_exposure_and_rebind_integration.py::test_ob3_ec_01_check_exposure_diff_scoped_e3` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short tests/test_ob3_exposure_and_rebind_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_aeh_check_exposure_integration.py skills/dev-implementation/resources/scripts/test_run_task_checks.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff format --check scripts/check_exposure.py skills/dev-implementation/resources/scripts/run_task_checks.py skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_ob3_exposure_and_rebind_integration.py && ruff check scripts/check_exposure.py skills/dev-implementation/resources/scripts/run_task_checks.py skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_ob3_exposure_and_rebind_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py scripts/check_exposure.py skills/dev-implementation/resources/scripts/run_task_checks.py tests/test_ob3_exposure_and_rebind_integration.py --ignore-missing-imports` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ob3_exposure_and_rebind_integration.py --junitxml=build/test-results/task_01_ob3.xml` | exit 0; results build/test-results/task_01_ob3.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- Any pre-existing test fails for a reason outside this task's scope.
- `run_task_checks.py` or `verify_polyglot_registry.py` behaves differently from the cited `Decisions Already Made` lines.
- A secret, host profile name, or real account address appears in any test fixture or output.
- Verification requires raising a size cap or weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: None (Wave 1)

## Definition of Done

- [x] `run_task_checks.py` masks host profile folder names in `output_tail` while preserving raw `output_sha256` (V1, V3, V6) — V1 RED exit 1; V3 exit 0, 2 passed; V6 exit 0, 2 passed (`build/test-results/task_01_ob3.xml`)
- [x] `scripts/check_exposure.py` fails on newly added E3 matches under `--staged` / `--base` while keeping unchanged baseline E3 as `WARN` (V2, V3, V4, V6) — V2 RED exit 1; V3 exit 0, 2 passed; V4 exit 0, 60 passed, 26 subtests passed; V6 exit 0, 2 passed
- [x] `verify_polyglot_registry.py` accepts `review_observation_dispositions.jsonl` in `REBIND_ALLOWED_METADATA_PATTERNS` and runtime rebind matching (V1, V3, V6) — V1 RED exit 1; V3 exit 0, 2 passed; V6 exit 0, 2 passed; extra `test_vlh_rebind_critic_metadata_integration.py` exit 0, 44 passed
- [x] Regression suites and `ruff`/`mypy` TIER-B checks pass cleanly (V4, V5) — V4 exit 0, 60 passed, 26 subtests passed; V5 exit 0, 4 formatted, ruff clean, mypy 16 source files clean
- [ ] Human review of Batch 3 code fixes completes (Gate 5)

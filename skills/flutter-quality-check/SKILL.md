---
name: flutter-quality-check
description: Read-only Flutter quality assurance provider implementing the common quality contract. Executes project-configured Melos, FVM, and Dart capabilities from .agents/quality/flutter-quality.json, enforces module boundaries and license headers, and outputs structured results bound to repository SHA.
---

# Flutter Quality Assurance Provider

## Overview

You are the Flutter Quality Provider (`d3nexus:flutter-quality-check`). When invoked by `quality_check`, you execute read-only quality verification against the active repository according to the requested quality profile.

You do not guess commands from file layouts. You load capabilities from `.agents/quality/flutter-quality.json`, execute the project-declared command arrays, collect evidence, and output a validated result document adhering to the shared [Provider Result Contract](../quality_check/references/provider-result-contract.md).

## Workflow

```mermaid
flowchart TD
    INVOKE["Invoked with normalized request payload"] --> LOAD["Step 1: Load .agents/quality/flutter-quality.json"]
    LOAD --> VALIDATE["Step 2: Validate capability configuration and profile completeness"]
    VALIDATE --> PLAN["Step 3: Resolve execution plan for requested profile"]
    PLAN --> EXEC["Step 4: Execute read-only commands without shell interpolation"]
    EXEC --> COLLECT["Step 5: Collect check records, coverage, and evidence files"]
    COLLECT --> RESULT["Step 6: Emit validated result document bound to repository SHA"]
```

### Step 1: Configuration Loading and Validation

Load the project capability manifest `.agents/quality/flutter-quality.json` from the repository root:

```bash
python3 skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py .agents/quality/flutter-quality.json --profile "<profile>"
```

- Emits a compact 1-line `PASS:` summary by default (`--verbose` / `--json` opt-in). Supports all 4 profiles (`pr`, `epic`, `scheduled`, `release`; `pr`/`epic` required for legacy v1), unified capabilities (`anti_stub`, `security`, `security_deps`, `pr_diff_audit`, `workspace_audit`, `pr_impact`, `workspace_impact`, `license`), an optional `codegen` capability (the project's code-generation command, run in the main checkout by `_worktree_storage.py warm-base --stack dart`), dual-floor `coverage` (`min_package_coverage`, `exclude_package_floor`, `min_diff_coverage`, `diff_base` via `{skills_dir}/quality_check/resources/scripts/check_diff_coverage.py`), `standards_catalog` (`.agents/quality/standards_catalog.json`), `extensions`, `task_tier_b`, and `triage_surfaces`. Shared registry/manifest keys (`pool_mounts`, `test_state_isolation`, `verification_integrity`, `heavy_capabilities`, `capability_cache`, `proof_keep_globs`, plus `host_busy`, `skipped_after_failure`, and `fail-fast` semantics) are governed by [Provider Registry Contract](../quality_check/references/provider-registry-contract.md).
- If `.agents/quality/flutter-quality.json` is missing or invalid: emit status `BLOCKED`.
- If the requested profile is not configured: emit status `BLOCKED`.
- For profile `epic`: if `boundaries`, `test`, or `coverage` capabilities are missing: emit status `BLOCKED`.
- Before releasing a new `BLOCKED` manifest rule such as `non_hermetic_test_closure` (`docs` or `.devtool` in `capability_cache.test.closure`), run `validate_flutter_quality.py` against known Satellite manifests, or read the open migration cards of the affected Satellites, and state how a Satellite resolves a rule that contradicts its own document-reading tests or closure guards ([checklist](../quality_check/references/provider-registry-contract.md#releasing-a-new-blocked-manifest-rule)).

### Step 2: Read-Only Command Execution

Execute commands declared in `capabilities` for the target profile:
1. Commands are executed as structured argument arrays (no shell interpolation).
   - An argument beginning with `{skills_dir}` is resolved to the directory containing this plugin's `skills/` folders (the parent of `flutter-quality-check/`), so manifests can call sibling skill scripts without machine-specific paths (e.g. `["python3", "{skills_dir}/sync-shared-contracts/resources/scripts/sync_contracts.py", "diff-check", "--base-ref", "{base_ref}"]`).
   - An argument containing `{base_ref}` is substituted with the normalized `base_ref` invocation parameter from `quality_check` (falling back to `develop` or the repository default only when `base_ref` was not supplied).
2. All commands run from the resolved repository root.
3. If an executable is missing or cannot be spawned: record check status as `BLOCKED`.
4. If a command runs and reports defects (nonzero exit code):
   - For governance and contract capabilities (`contracts`, `contracts_<domain>`, and `contract_diff`): exit code `0` records `PASS`, exit code `2` (or JSON `"status": "BLOCKED"`) records `BLOCKED`, and any other nonzero exit code (such as `1`) records `FAIL`.
   - For all other capabilities: nonzero exit code records `FAIL`.
5. If a command succeeds (zero exit code): record check status as `PASS`.
6. **Bounded Isolate Concurrency & `PGID` Sandbox**: Never run `flutter test` or `dart test` with `--concurrency > 4` or `--timeout=none`. Execute test runners via `d3nexus safe-run --profile flutter` (or a `start_new_session=True` + `finally: os.killpg(pgid, signal.SIGKILL)` supervisor) leasing slots from `/tmp/d3nexus-test-slots-<uid>/` so timed-out or canceled `flutter_tester` and `dartvm` workers never escape to `PPID = 1`.

Standard capabilities modeled after `bloc_digital_wallet`:
- **Format**: `./scripts/dartfmt.sh --set-exit-if-changed -o none` (or `fvm dart format --set-exit-if-changed -o none -l 99`); never bare `dart format`, which rewrites files and exits `0`
- **Analyze**: `fvm flutter analyze` with strict `analysis_options.yaml`
- **Boundaries**: `./scripts/check_module_boundaries.sh` (with `scripts/module_boundary_whitelist.txt`)
- **License**: `./scripts/check_license_header.sh` (`addlicense` with `header_template.txt`)
- **Unit & Feature Tests**: `melos run test` (keep fixture reads CWD-invariant across repo-root vs package-root invocations by resolving paths from package root / `Platform.script` or running scoped package directories)
- **Coverage**: `./scripts/testWithCoverage.sh` (parses `coverage_report/lcov.info`)

### Step 3: Semantic Audits

Execute specialist audits as configured:
- **Architecture Gate**: Evaluates Clean Architecture feature-layer isolation, BLoC immutability, and boundary whitelisting.
- **Coverage Gate**: Parses `coverage_report/lcov.info` and evaluates against configured threshold.
- **Specialist Audits**: Dispatches `@security-audit`, `@architecture-audit`, `@flutter-ui-audit`, and `@code-health-audit`.
  - **Scope-Aware UI Audit (`scope_unmodified`)**: Before dispatching `@flutter-ui-audit`, inspect `git diff --name-only <base_ref>...HEAD`. If zero UI/presentation `.dart` files (`**/presentation/**`, `**/ui/**`, `**/widgets/**`, `**/screens/**`, `**/pages/**`, `**/views/**`) were modified, skip `@flutter-ui-audit` and record the check as `status: "NOT_APPLICABLE"` with `not_applicable_reason: {"code": "scope_unmodified", "detail": "No Flutter UI/presentation files modified against base_ref"}`.

### Step 4: Result Assembly and Contract Emission

Assemble the result document matching [provider-result.schema.json](../quality_check/resources/schemas/provider-result.schema.json):

- `provider_id`: `"flutter-core"` (or matching invocation identifier)
- `contract_version`: `1`
- `profile`: `<profile>`
- `repository_sha`: Verified commit SHA matching invocation
- `status`: Aggregated provider status (`FAIL` if any check failed, `BLOCKED` if any check blocked, else `PASS`)
- `started_head` and `finished_head`: Git SHA recorded before and after execution
- `checks`, `coverage`, `evidence`, `blockers`, `warnings`

Return the result document to the orchestrator.

## References & Resources

- [Capability Schema](resources/schemas/flutter-quality.schema.json): Machine-readable JSON Schema for Flutter capability manifests.
- [Capability Validator](resources/scripts/validate_flutter_quality.py): Script and CLI validator for Flutter capability files.
- [Shared Manifest Helper](../quality_check/resources/scripts/_provider_manifest_common.py): Shared additive v1 validator and compact CLI output helper.
- [Portable Diff-Coverage Engine](../quality_check/resources/scripts/check_diff_coverage.py): Multi-format dual-floor and hunk diff-coverage verifier.
- [Valid Fixture](resources/fixtures/valid_flutter_quality.json): Reference valid capability configuration fixture modeled on `bloc_digital_wallet`.

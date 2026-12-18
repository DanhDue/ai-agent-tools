---
name: python-quality-check
description: Read-only Python quality assurance provider implementing the common quality contract. Executes project-configured capabilities from .agents/quality/python-quality.json, enforces architecture policies via import-linter, and outputs structured results bound to repository SHA.
---

# Python Quality Assurance Provider

## Overview

You are the Python Quality Provider (`d3nexus:python-quality-check`). When invoked by `quality_check`, you execute
read-only quality verification against the active repository according to the requested quality profile.

You do not guess commands from file layouts. You load capabilities from `.agents/quality/python-quality.json`, execute
the project-declared command arrays, collect evidence, and output a validated result document adhering to the shared
[Provider Result Contract](../quality_check/references/provider-result-contract.md).

## Workflow

```mermaid
flowchart TD
    INVOKE["Invoked with normalized request payload"] --> LOAD["Step 1: Load .agents/quality/python-quality.json"]
    LOAD --> VALIDATE["Step 2: Validate capability configuration and profile completeness"]
    VALIDATE --> PLAN["Step 3: Resolve execution plan for requested profile"]
    PLAN --> EXEC["Step 4: Execute read-only commands without shell interpolation"]
    EXEC --> COLLECT["Step 5: Collect check records, coverage, and evidence files"]
    COLLECT --> RESULT["Step 6: Emit validated result document bound to repository SHA"]
```

### Step 1: Configuration Loading and Validation

Load the project capability manifest `.agents/quality/python-quality.json` from the repository root:

```bash
python3 skills/python-quality-check/resources/scripts/validate_python_quality.py .agents/quality/python-quality.json --profile "<profile>"
```

- Emits a compact 1-line `PASS:` summary by default (`--verbose` / `--json` opt-in). Supports all 4 profiles (`pr`, `epic`, `scheduled`, `release`; `pr`/`epic` required for legacy v1), unified capabilities (`anti_stub`, `security`, `security_deps`, `pr_diff_audit`, `workspace_audit`, `pr_impact`, `workspace_impact`, `license`), dual-floor `coverage` (`min_package_coverage`, `exclude_package_floor`, `min_diff_coverage`, `diff_base` via `{skills_dir}/quality_check/resources/scripts/check_diff_coverage.py`), `standards_catalog` (`.agents/quality/standards_catalog.json`), `extensions`, `task_tier_b`, and `triage_surfaces`. Shared registry/manifest keys (`pool_mounts`, `test_state_isolation`, `verification_integrity`, `heavy_capabilities`, `capability_cache`, `proof_keep_globs`, plus `host_busy`, `skipped_after_failure`, and `fail-fast` semantics) are governed by [Provider Registry Contract](../quality_check/references/provider-registry-contract.md).
- If `.agents/quality/python-quality.json` is missing or invalid: emit status `BLOCKED`.
- If the requested profile is not configured: emit status `BLOCKED`.
- For profile `epic`: if the `architecture` (or `boundaries`) capability is missing: emit status `BLOCKED`.

### Step 2: Read-Only Command Execution

Execute commands declared in `capabilities` for the target profile:
1. Commands are executed as structured argument arrays (no shell interpolation).
   - An argument beginning with `{skills_dir}` is resolved to the directory containing this plugin's `skills/` folders (the parent of `python-quality-check/`), so manifests can call sibling skill scripts without machine-specific paths (e.g. `["python3", "{skills_dir}/sync-shared-contracts/resources/scripts/sync_contracts.py", "diff-check", "--base-ref", "{base_ref}"]`).
   - An argument containing `{base_ref}` is substituted with the normalized `base_ref` invocation parameter from `quality_check` (falling back to `develop` or the repository default only when `base_ref` was not supplied).
2. All commands run from the resolved repository root.
3. If an executable is missing or cannot be spawned: record check status as `BLOCKED`.
4. If a command runs and reports defects (nonzero exit code):
   - For governance and contract capabilities (`contracts`, `contracts_<domain>`, and `contract_diff`): exit code `0` records `PASS`, exit code `2` (or JSON `"status": "BLOCKED"`) records `BLOCKED`, and any other nonzero exit code (such as `1`) records `FAIL`.
   - For all other capabilities: nonzero exit code records `FAIL`.
5. If a command succeeds (zero exit code): record check status as `PASS`.
6. **Preserving `uv` Optional Extras**: Worktrees bootstrapped via `bootstrap_worktree.sh` install `[project.optional-dependencies]` with `uv sync --all-extras` (and `--group dev` when declared). When executing `uv run` capabilities, `verify_polyglot_registry.py` defaults `UV_NO_SYNC=1` in the child process environment (respecting any explicit caller override) so read-only Gate 4 runs never silently prune optional extras from `.venv`. For every capability of a provider whose skill is `d3nexus:python-quality-check` (including `uv --directory <dir>` subprojects and `python3 scripts/...` wrappers), `verify_polyglot_registry.py` applies `build_isolated_python_env()`.
7. **Bounded `pytest` Concurrency & `PGID` Sandbox**: Never invoke `pytest -n auto`, `-n logical`, `-n > 4`, or `--timeout=0`. Execute `pytest` suites through `d3nexus safe-run --profile pytest` (or a `start_new_session=True` + `finally: os.killpg(pgid, signal.SIGKILL)` wrapper), clamping xdist workers to `<= 4` against the shared host 8-slot `flock` pool (`/tmp/d3nexus-test-slots-<uid>/`), preserving `-n 0` for serial `wallclock` passes, and failing fast on XNU memory/active-swap pressure (`Exit 75` -> `BLOCKED`).

Independent commands (e.g. `format`, `lint`, `type_check`, `test`) may run concurrently.

### Step 3: Semantic Audits

Execute specialist audits as configured:
- **Architecture Gate**: Authoritative `lint-imports` or AST-based check evaluates package boundaries, Clean Architecture layer inversion, and forbidden imports.
- **Coverage Gate**: Evaluates `pytest-cov` or `check_diff_coverage.py` against configured thresholds:
  - When `0` measurable changed lines match `--source-ext`, diff-only checks emit `NOT_APPLICABLE` (`scope_unmodified`, `diff_coverage_pct: null`, disclosing `unmeasured_source_files`) instead of `PASS: diff=100.0%` and are never cached as `PASS`.
  - Measured coverage percentages and `--write-package-floors <output_json>` baselines truncate downward in exact `Decimal` space using `ROUND_FLOOR` (4-decimal `0..1` ratios); `--package-floors` rejects rounded-up floors exceeding `truncate(baseline)` with `BlockedError` while allowing intentionally lowered floors.
  - **Unmasked Ratchet Verification**: Never assume coverage ratchets passed when `pytest` exited non-zero on base-branch or local runs; once coverage output is produced, evaluate `check_diff_coverage.py` ratchets explicitly so failing `pytest` runs never mask rounded-up or breached floors.
- **Security Policy**: Evaluates `bandit` or `pip-audit` for scheduled and release profiles.

### Step 4: Result Assembly and Contract Emission

Assemble the result document matching [provider-result.schema.json](../quality_check/resources/schemas/provider-result.schema.json):

- `provider_id`: `"python-core"` (or matching invocation identifier)
- `contract_version`: `1`
- `profile`: `<profile>`
- `repository_sha`: Verified commit SHA matching invocation
- `status`: Aggregated provider status (`FAIL` if any check failed, `BLOCKED` if any check blocked, else `PASS`)
- `started_head` and `finished_head`: Git SHA recorded before and after execution
- `checks`, `coverage`, `evidence`, `blockers`, `warnings`

Return the result document to the orchestrator.

## References & Resources

- [Python Capability Contract](references/python-capability-contract.md): Format and rules for `.agents/quality/python-quality.json`.
- [Python Architecture Governance](references/python-architecture-governance.md): Architecture policies via `import-linter` and Clean Architecture boundaries.
- [Python Tool Mapping](references/python-tool-mapping.md): Mapping mobile quality concepts to Python ecosystem equivalents.
- [Capability Schema](resources/schemas/python-quality.schema.json): Machine-readable JSON Schema for Python capability manifests.
- [Capability Validator](resources/scripts/validate_python_quality.py): Script and CLI validator for Python capability files.
- [Shared Manifest Helper](../quality_check/resources/scripts/_provider_manifest_common.py): Shared additive v1 validator and compact CLI output helper.
- [Portable Diff-Coverage Engine](../quality_check/resources/scripts/check_diff_coverage.py): Multi-format dual-floor and hunk diff-coverage verifier.
- [Valid Fixture](resources/fixtures/valid_python_quality.json): Reference valid capability configuration fixture.

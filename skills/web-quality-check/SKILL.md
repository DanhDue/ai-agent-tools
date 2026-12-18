---
name: web-quality-check
description: Read-only Web quality assurance provider implementing the common quality contract. Executes project-configured capabilities from .agents/quality/web-quality.json for Astro TypeScript and Vanilla JavaScript projects, and outputs structured results bound to repository SHA.
---

# Web Quality Assurance Provider

## Table of Contents

- [Overview](#overview)
- [Workflow](#workflow)
  - [Step 1: Configuration Loading and Validation](#step-1-configuration-loading-and-validation)
  - [Step 2: Read-Only Command Execution](#step-2-read-only-command-execution)
  - [Step 3: UI Review and Watchdog Verification](#step-3-ui-review-and-watchdog-verification)
  - [Step 4: Result Assembly and Contract Emission](#step-4-result-assembly-and-contract-emission)
- [Profile Capability Matrix](#profile-capability-matrix)
- [References and Resources](#references-and-resources)

## Overview

You are the Web Quality Provider (`d3nexus:web-quality-check`). When invoked by `quality_check`, you execute read-only quality verification against the active repository according to the requested quality profile.

You do not guess commands from file layouts. You load capabilities from `.agents/quality/web-quality.json`, execute the project-declared command arrays, collect evidence, and output a validated result document adhering to the shared [Provider Result Contract](../quality_check/references/provider-result-contract.md).

## Workflow

```mermaid
flowchart TD
    INVOKE["Invoked with normalized request payload"] --> LOAD["Step 1: Load .agents/quality/web-quality.json"]
    LOAD --> VALIDATE["Step 2: Validate capability configuration and profile completeness"]
    VALIDATE --> PLAN["Step 3: Resolve execution plan for requested profile"]
    PLAN --> EXEC["Step 4: Execute read-only commands without shell interpolation"]
    EXEC --> WATCHDOG["Step 5: Verify Playwright Zero-Console-And-Layout-Defect Watchdog"]
    WATCHDOG --> RESULT["Step 6: Emit validated result document bound to repository SHA"]
```

### Step 1: Configuration Loading and Validation

Load the project capability manifest `.agents/quality/web-quality.json` from the repository root:

```bash
python3 skills/web-quality-check/resources/scripts/validate_web_quality.py .agents/quality/web-quality.json --profile "<profile>"
```

- Emits a compact 1-line `PASS:` summary by default (`--verbose` / `--json` opt-in). Supports all 4 profiles (`pr`, `epic`, `scheduled`, `release`; `pr`/`epic` required for legacy v1), unified capabilities (`anti_stub`, `security`, `security_deps`, `pr_diff_audit`, `workspace_audit`, `pr_impact`, `workspace_impact`, `license`), dual-floor `coverage` (`min_package_coverage`, `exclude_package_floor`, `min_diff_coverage`, `diff_base` via `{skills_dir}/quality_check/resources/scripts/check_diff_coverage.py`), `standards_catalog` (`.agents/quality/standards_catalog.json`), `extensions`, `task_tier_b`, and `triage_surfaces`. Shared registry/manifest keys (`pool_mounts`, `test_state_isolation`, `verification_integrity`, `heavy_capabilities`, `capability_cache`, `proof_keep_globs`, plus `host_busy`, `skipped_after_failure`, and `fail-fast` semantics) are governed by [Provider Registry Contract](../quality_check/references/provider-registry-contract.md).
- If `.agents/quality/web-quality.json` is missing or invalid: emit status `BLOCKED`.
- If the requested profile is not configured: emit status `BLOCKED`.
- For profile `pr`: if `type_check`, `lint`, or `test_unit` is missing: emit status `BLOCKED`.
- For profile `epic` or `release`: if `test_e2e` is missing: emit status `BLOCKED`.

### Step 2: Read-Only Command Execution

Execute commands declared in `capabilities` for the target profile:
1. Commands are executed as structured argument arrays (no shell interpolation).
   - An argument beginning with `{skills_dir}` is resolved to the directory containing this plugin's `skills/` folders (the parent of `web-quality-check/`), so manifests can call sibling skill scripts without machine-specific paths (e.g. `["python3", "{skills_dir}/sync-shared-contracts/resources/scripts/sync_contracts.py", "diff-check", "--base-ref", "{base_ref}"]`).
   - An argument containing `{base_ref}` is substituted with the normalized `base_ref` invocation parameter from `quality_check` (falling back to `main` or `develop` as appropriate).
2. All commands run from the resolved repository root.
3. If an executable is missing or cannot be spawned: record check status as `BLOCKED`.
4. If a command runs and reports defects (nonzero exit code):
   - For governance and contract capabilities (`contracts`, `contracts_<domain>`, and `contract_diff`): exit code `0` records `PASS`, exit code `2` (or JSON `"status": "BLOCKED"`) records `BLOCKED`, and any other nonzero exit code records `FAIL`.
   - For all other capabilities: nonzero exit code records `FAIL`.
5. If a command succeeds (zero exit code): record check status as `PASS`.
6. **Memory & Process-Group Isolation (`PGID` Sandbox & Cyclic DOM Mock Hygiene)**:
   - Node.js unit and coverage runs MUST execute via `{skills_dir}/web-quality-check/resources/scripts/run_safe_node_test.py` (or `d3nexus safe-run --profile node`), which enforces the XNU pre-flight RAM and low-disk gate (`Exit 75`), leases bounded concurrency (`<= 4` workers) from the host-wide 8-slot `flock` pool (`/tmp/d3nexus-test-slots-<uid>/`), auto-detects TypeScript vs Vanilla `.js`/`.mjs` targets, preserves byte-clean `stdout` for `--test-reporter=lcov` / `--test-reporter-destination`, and reaps the entire child `PGID` via `os.killpg(pgid, signal.SIGKILL)` on timeout, RSS cap breach, or cancellation.
   - Playwright runs MUST bound `--workers` (`--workers=2`, max `4`) and never set `--timeout=0`.
   - Custom DOM or graph mocks in `tests/**` with bidirectional parent/child references (`parentNode`/`parentElement` + `children`/`childNodes`) or self-referential globals (`globalThis.window = globalThis`) MUST mark cyclic back-edges `enumerable: false` via `Object.defineProperty` (checked statically by `{skills_dir}/web-quality-check/resources/scripts/check_test_memory_hygiene.py`) so Node's `AssertionError` constructor (`inspect(..., { customInspect: false, depth: Infinity })`) cannot trigger a V8 heap explosion on RED assertions.

Independent commands (e.g. `type_check`, `lint`, `test_unit`) may run concurrently.

### Step 3: UI Review and Watchdog Verification

For `epic`, `release`, and `scheduled` profiles:
1. **Headless Playwright Execution**: Mandates headless Playwright test execution with the Zero-Console-And-Layout-Defect watchdog fixture (preflight any configured backend URL before launching live-backend specs). The provider verifies that `build/test-results/playwright.xml` exists and records zero console errors and zero layout leaks. E2E suites covering interactive pages should verify:
   - **Overflow & scroll geometry**: `scrollHeight <= clientHeight + 1` on `overflow: hidden` panes and real `mouse.wheel` scrolling across axes.
   - **Overlay occlusion**: `elementFromPoint` / real-click hit-tests across desktop, tablet, and mobile viewports with screenshots.
   - **Transient flicker**: `requestAnimationFrame` stability under 100–200 ms mocked latency during navigation/transitions.
   - **Async & transport fidelity**: settled async state before negative assertions, `keepalive`/`sendBeacon` unload transport, explicit media playback and player-instance reuse, and transparent/reflection surface visibility.
   - **Assertion-level baseline parity**: compare individual test assertions (not just total passed counts) when diagnosing regressions, and run new browser specs with `--repeat-each` to catch flakes.
2. **UI State and Styles Audit (`ui_review`)**: Executes `audit_ui_state_and_styles.py --base-ref {base_ref}` to enforce 4 concrete UI/UX invariants (automatically short-circuiting with `status: "NOT_APPLICABLE"` and `code: "scope_unmodified"` when git diff against `{base_ref}` modifies zero UI/frontend files):
   - **Cache-Bust Verification**: If git diff against `{base_ref}` modifies any static `.js` or `.css` file served by HTML templates, verifies that the cache-bust query parameter (`?v=...`) in referencing templates is updated.
   - **Orphaned Class & Computed Style Check**: Verifies that all CSS classes referenced in modified HTML templates or JS DOM builders exist in loaded stylesheets, and no card/drawer/badge renders with unstyled default geometry.
   - **Text Truncation & Overflow Guard**: Verifies in flex rows that left-aligned text is not clipped at start-of-string, and text is not rendered twice consecutively (e.g. "Tiến độ Tiến độ").
   - **UI State Machine Consistency**: Asserts that terminal states (`FAILED` / `COMPLETED`) do not coexist with active running prefixes (`Đang chạy:`), a `FAILED` job with all steps in `PENDING` (`CHỜ`) does not display 100% progress, and Live SSE EventSource connections cleanly close on terminal states instead of looping in reconnection.


### Step 4: Result Assembly and Contract Emission

Assemble the result document matching the Provider Result Contract schema:

- `provider_id`: `"web-quality"` (or matching invocation identifier)
- `contract_version`: `1`
- `profile`: `<profile>`
- `repository_sha`: Verified commit SHA matching invocation
- `status`: Aggregated provider status (`FAIL` if any check failed, `BLOCKED` if any check blocked, else `PASS`)
- `started_head` and `finished_head`: Git SHA recorded before and after execution
- `checks`, `coverage`, `evidence`, `blockers`, `warnings`

Return the result document to the orchestrator.

## Profile Capability Matrix

| Profile | Required Capabilities | Verification Standard |
| :--- | :--- | :--- |
| `pr` | `type_check`, `lint`, `test_unit` | Fast verification of static types and unit invariants |
| `epic` | `type_check`, `lint`, `test_unit`, `test_e2e` | Strict end-to-end certification with Playwright watchdog evidence |
| `release` | `type_check`, `lint`, `test_unit`, `test_e2e` | Strict release sign-off with watchdog evidence |
| `scheduled` | Configured periodic capabilities | Continuous monitoring and health audits |

## References and Resources

- [Provider Result Contract](../quality_check/references/provider-result-contract.md): Shared schema specification for quality provider results.
- [Capability Schema](resources/schemas/web-quality.schema.json): Machine-readable draft 2020-12 JSON Schema for Web capability manifests.
- [Capability Validator](resources/scripts/validate_web_quality.py): Script and CLI validator for Web capability configuration files.
- [Shared Manifest Helper](../quality_check/resources/scripts/_provider_manifest_common.py): Shared additive v1 validator and compact CLI output helper.
- [Portable Diff-Coverage Engine](../quality_check/resources/scripts/check_diff_coverage.py): Multi-format dual-floor and hunk diff-coverage verifier.
- [Safe Node Test Runner](resources/scripts/run_safe_node_test.py): Cross-repo `flock`-governed, `PGID`-isolated Node test runner supporting TypeScript and Vanilla `.js`/`.mjs`.
- [Test Memory & Process Hygiene Linter](resources/scripts/check_test_memory_hygiene.py): Shift-left static detector for enumerable cyclic DOM mocks (`HLT-DOM-MOCK-ENUM`) and ungrouped multi-process runner subprocesses (`HLT-SUBPROC-PGID`).

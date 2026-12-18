---
id: "task_05_verify_section56_and_e2e_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "account_safety_doc_linter_and_shared_contracts"
dueDate: null
created: "2026-12-18T10:55:00+07:00"
modified: "2026-12-18T06:17:56Z"
completedAt: "2026-12-18T06:17:56Z"
labels: ["architecture", "contract", "feature"]
order: "a05"
review_tier: "full"
---

# Task 05: Register Section 56 in scripts/verify.sh and Implement Cross-Subsystem Tier C End-to-End Acceptance

Epic: [account_safety_doc_linter_and_shared_contracts](../../epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md)

## Requirement Analysis

Converge all six Wave C3a+C4c subsystems under Section `"56"` of `scripts/verify.sh` and validate end-to-end Tier C acceptance across all `20` observation contracts (`Obs 0037, 0040, 0047, 0051, 2032, 2034, 2061, 2062, 2075, 2175, 2211, 2224, 2316, 2322, 2323, 2358, 2364, 2397, 2425, 2437`):

1. **Section `"56"` suite registration (`scripts/verify.sh`, `L760-L768`)**: Register all five `tests/test_asdl_*_integration.py` integration suites under Section `"56"` (`# 56. Account Safety, Document Linter, Quota Hot-Reload, Shared Contracts, and Impact Analysis suites`) with `tests/test_asdl_e2e_acceptance_integration.py` marked fast-smoke-eligible (`True`), preserving clean bash syntax and static governance verification (`verify.sh --static-only`).
2. **Cross-subsystem Tier C end-to-end acceptance (`tests/test_asdl_e2e_acceptance_integration.py`)**:
   - Exercise a full Hub + symlinked Satellite workflow (`sync_contracts.py brief` -> committed-Hub `ack` -> `diff-check` -> `check_code_impact.py` polyglot + `pubspec.yaml` manifest parity + `contract_gate_tests` -> `check_document.py --require-toc --check-tracked-links`).
   - Exercise an isolated C-B3-14 runtime workflow (`audit_account_block.py` native `.pb` + `signedOut` sentinel + narrow binary allowlist, `start-server.sh` `ANTIGRAVITY_AGENT=1` foreground `BRAINSTORM_OWNER_PID=""`, and `agy_quota._load_sibling_module` hot-reload).
   - Exercise deterministic `open -> actioned` archival preservation on isolated `tmp_path` fixtures via `observation_log_tools.close_observations()`, resolve the primary checkout's gitignored observation store across linked worktrees via `observation_log_tools.resolve_log_dir(cwd=REPO_ROOT, allow_pinned_fallback=False)` (skipping cleanly when the directory is absent on fresh clones/CI, and validating per-present tracked ID that active entries use `observation_log_tools.ACTIVE_ROOT_STATUSES` and `archive/` entries use `observation_log_tools.VALID_STATUSES`, requiring non-empty resolution metadata when `status == "actioned"`), verify `#2437` `_merge_field_types` / `extract_json_fields` invariants, and verify `check_document.py` reports `0` findings on `skills/audit-account-block/references/profile-isolation-and-remediation.md` and `skills/dev-brainstorming/visual-companion.md`.

## Files

Allowed files:
- `scripts/verify.sh`
- `tests/test_asdl_e2e_acceptance_integration.py` (new)

Read-only context:
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md`
- `.devtool/epic/account_safety_doc_linter_and_shared_contracts/bdd_scenarios.md`
- `skills/audit-account-block/resources/scripts/audit_account_block.py`
- `skills/audit-account-block/references/profile-isolation-and-remediation.md`
- `skills/dev-brainstorming/scripts/start-server.sh`
- `skills/dev-brainstorming/visual-companion.md`
- `skills/doc_quality_check/resources/scripts/check_document.py`
- `scripts/agy_quota.py`
- `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`
- `skills/impact-analysis/resources/scripts/check_code_impact.py`
- `scripts/observation_log_tools.py`
- `tests/test_fpg_english_only_and_ownership.py`
- `tests/test_pcb_readiness_r10_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:verification-before-completion`.
- Targeting `test_asdl_ar_05_verify_sh_section_56_registers_all_five_asdl_suites_and_docs_pass_lint` in `V1 | RED` guarantees a genuine negative proof both before `task_05` edits `scripts/verify.sh` and when Gate 4 `d3nexus prove-tests` reverts `scripts/verify.sh` to the merge base.
- Deferring `./bin/d3nexus obs-close` across all `20` observations to Stage 4 post-merge on `main` prevents dangling feature-branch SHAs if `scripts/verify.sh` rebases after sibling Sections `"54"` and `"55"` land.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh` (`863` lines): `SUITES` list (`L760-L768`, appending Section `"56"` entries).
- **Downstream Callers**: `tests/test_fpg_english_only_and_ownership.py`, `tests/test_pcb_readiness_r10_integration.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of Section `"56"` suite entries registered and all 25 epic BDD scenarios passing in `build/test-results/account-safety-doc-linter-and-shared-contracts.xml`.

### BDD SCENARIOS

Covers: ASDL-HP-05, ASDL-EC-05, ASDL-ST-05, ASDL-AR-05, ASDL-FR-05

```gherkin
Scenario: [ASDL-HP-05] [Tier C - Integration] End-to-end Hub and symlinked Satellite workflow coordinates committed-Hub ack, polyglot manifest impact analysis, and tracked-link document validation
Given an isolated "tmp_path" git Hub repository ("shared-contracts/nexus/") and a git Satellite repository linking "shared-contracts" via relative symlink, modifying "pubspec.yaml" (covered by "test/workspace_manifest_parity_test.dart"), "src/ui/Badge.tsx" (paired with "tests/Badge.spec.ts"), and "tests/test_contract_gate.py" (invoking "sync_contracts.py diff-check"), plus a tracked design doc linking only to git-tracked files
When "sync_contracts.py brief", committed-Hub "sync_contracts.py ack --domain nexus --epics EPIC-1", "sync_contracts.py diff-check", "check_code_impact.run_impact_analysis()", and "check_document.check_file(..., require_toc=True, check_tracked_links=True)" execute end-to-end
Then "brief", "ack", and "diff-check" exit 0 with zero "UNREPRODUCIBLE_HUB_PROOF" warnings, "check_code_impact" discovers "test/workspace_manifest_parity_test.dart" in "manifest_parity_tests" and flags "tests/test_contract_gate.py" in "contract_gate_tests", and "check_document.check_file()" returns 0 findings

Scenario: [ASDL-EC-05] [Tier C - Integration] Cross-subsystem C-B3-14 acceptance verifies native .pb preservation, narrow process allowlist, ANTIGRAVITY_AGENT Visual Companion foreground env, and agy_quota sibling reload together
Given isolated "tmp_path" profile fixtures, a fake "node" shim capturing "start-server.sh" environment variables under "ANTIGRAVITY_AGENT=1", and an isolated copy of stateless sibling helper module "_process_safety.py" loaded through "agy_quota._load_sibling_module()"
When "audit_account_block.audit_profile()", "is_antigravity_profile_process()", "start-server.sh --project-dir <tmp_dir>", and "agy_quota._load_sibling_module()" (before and after mutating the isolated helper file's bytes and mtime) execute in sequence
Then ".pb" trajectories remain clean, third-party "yaml-language-server" and Docker processes return "False" on "is_antigravity_profile_process()", "start-server.sh" runs in foreground with "BRAINSTORM_OWNER_PID == ''", and "_load_sibling_module()" returns the updated module attributes immediately on "(st_mtime_ns, st_size)" change

Scenario: [ASDL-ST-05] [Tier C - Integration] Isolated obs-close fixtures verify open-to-actioned archival preservation, worktree-safe resolve_log_dir checks active or archived entries when present, and #2437 code invariants hold
Given an isolated "tmp_path" observation-log fixture containing open observation entries exercised before and after "observation_log_tools.close_observations()", "observation_log_tools.resolve_log_dir(cwd=REPO_ROOT, allow_pinned_fallback=False)" resolving the primary checkout's gitignored observation store across linked worktrees for the 20 tracked IDs ("0037", "0040", "0047", "0051", "2032", "2034", "2061", "2062", "2075", "2175", "2211", "2224", "2316", "2322", "2323", "2358", "2364", "2397", "2425", "2437"), and "sync_contracts._merge_field_types"
When the isolated "tmp_path" archival transition, "sync_contracts.extract_json_fields()", and the optional common-dir observation-log check execute
Then the isolated "tmp_path" fixture transitions deterministically from "status: open" in "observation-log/" to "status: actioned" in "observation-log/archive/" with non-empty resolution metadata, "extract_json_fields()" preserves concrete field types across mixed concrete-and-"null" JSON array rows per commit "5766aff2", and when the local observation store is present (skipping cleanly when the directory is absent) each present tracked ID holds a valid "observation_log_tools.ACTIVE_ROOT_STATUSES" status in "observation-log/" or "observation_log_tools.VALID_STATUSES" status in "observation-log/archive/" (requiring non-empty resolution metadata when "status == 'actioned'")

Scenario: [ASDL-AR-05] [Tier C - Integration] scripts/verify.sh Section 56 registers all 5 ASDL integration suites and updated remediation and Visual Companion docs pass check_document.py
Given the repository's "scripts/verify.sh", "skills/audit-account-block/references/profile-isolation-and-remediation.md", and "skills/dev-brainstorming/visual-companion.md"
When "scripts/verify.sh" Section "56" entries are parsed and "check_document.check_file()" runs against both updated Markdown reference documents
Then Section "56" registers "tests/test_asdl_account_block_and_companion_integration.py", "tests/test_asdl_check_document_and_quota_reload_integration.py", "tests/test_asdl_sync_contracts_integration.py", "tests/test_asdl_check_code_impact_integration.py", and "tests/test_asdl_e2e_acceptance_integration.py" with "tests/test_asdl_e2e_acceptance_integration.py" marked smoke-eligible ("True"), and "check_document.check_file()" returns 0 findings on both reference documents

Scenario: [ASDL-FR-05] [Tier C - Integration] scripts/verify.sh passes bash -n syntax validation and verify.sh --static-only exits 0 with Section 56 registered
Given the repository's updated "scripts/verify.sh" with Section "56" appended to the "SUITES" registry
When "bash -n scripts/verify.sh" and "env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet" execute
Then both commands exit with code 0 with zero syntax errors, duplicate suite collisions, or static governance violations
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_e2e_acceptance_integration.py::test_asdl_ar_05_verify_sh_section_56_registers_all_five_asdl_suites_and_docs_pass_lint` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_asdl_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_english_only_and_ownership.py tests/test_pcb_readiness_r10_integration.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py tests/test_asdl_e2e_acceptance_integration.py && ruff format --check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py tests/test_asdl_e2e_acceptance_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py tests/test_asdl_e2e_acceptance_integration.py --ignore-missing-imports --follow-imports=silent && bash -n scripts/verify.sh && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/account_safety_doc_linter_and_shared_contracts/bdd_scenarios.md --tasks .devtool/epic/account_safety_doc_linter_and_shared_contracts/task_*.md && env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/account-safety-doc-linter-and-shared-contracts.xml tests/test_asdl_account_block_and_companion_integration.py tests/test_asdl_check_document_and_quota_reload_integration.py tests/test_asdl_sync_contracts_integration.py tests/test_asdl_check_code_impact_integration.py tests/test_asdl_e2e_acceptance_integration.py` | exit 0; results build/test-results/account-safety-doc-linter-and-shared-contracts.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh`, `L760-L768`)**:
  - Append Section `"56"` at the tail of `SUITES` in `scripts/verify.sh` under `# 56. Account Safety, Document Linter, Quota Hot-Reload, Shared Contracts, and Impact Analysis suites`:
    - `("56", "pytest", "tests/test_asdl_account_block_and_companion_integration.py", 20, False),`
    - `("56", "pytest", "tests/test_asdl_check_document_and_quota_reload_integration.py", 20, False),`
    - `("56", "pytest", "tests/test_asdl_sync_contracts_integration.py", 25, False),`
    - `("56", "pytest", "tests/test_asdl_check_code_impact_integration.py", 20, False),`
    - `("56", "pytest", "tests/test_asdl_e2e_acceptance_integration.py", 20, True),`
- **New contract (`tests/test_asdl_e2e_acceptance_integration.py`)**:
  - Exclude `("quality_active.json", ".quality_active.lock", "*.lock", "*.tmp")` whenever snapshotting `.devtool/state/`.
  - Keep the live observation log read-only during Stage 3 (`ASDL-ST-05`): exercise deterministic `open -> actioned` archival transitions exclusively on isolated `tmp_path` fixtures via `observation_log_tools.close_observations()`, and resolve the repository's gitignored observation store via `observation_log_tools.resolve_log_dir(cwd=REPO_ROOT, allow_pinned_fallback=False)` (clearing or overriding `D3NEXUS_OBS_LOG` in the sub-check so it inspects the repository common dir), skipping the live-store check cleanly when the directory is absent on fresh clones/CI, and validating for each present ID among the `20` tracked IDs (`0037, 0040, 0047, 0051, 2032, 2034, 2061, 2062, 2075, 2175, 2211, 2224, 2316, 2322, 2323, 2358, 2364, 2397, 2425, 2437`) that active entries hold a status in `observation_log_tools.ACTIVE_ROOT_STATUSES` and `archive/` entries hold a status in `observation_log_tools.VALID_STATUSES` (requiring non-empty resolution metadata only when `status == "actioned"`).
  - Validate `check_document.check_file()` programmatically on `skills/audit-account-block/references/profile-isolation-and-remediation.md` and `skills/dev-brainstorming/visual-companion.md` inside `test_asdl_ar_05_verify_sh_section_56_registers_all_five_asdl_suites_and_docs_pass_lint` (`0` findings).

## Definition of Done

- [x] `scripts/verify.sh` Section `"56"` registers all five `tests/test_asdl_*_integration.py` suites with `tests/test_asdl_e2e_acceptance_integration.py` marked fast-smoke-eligible (`True`) (V2, V4) — PASS (V2/V4 exit 0; 5 suites registered under Section 56 with E2E smoke flag `True`)
- [x] Cross-subsystem Hub/Satellite shared-contract + polyglot impact + tracked-link workflow (`ASDL-HP-05`) and account-safety + Visual Companion + `agy_quota` sibling hot-reload workflow (`ASDL-EC-05`) pass end-to-end (V2, V5) — PASS (V2/V5 exit 0; `ASDL-HP-05` and `ASDL-EC-05` verified end-to-end)
- [x] Isolated `tmp_path` `obs-close` fixtures verify `open -> actioned` archival preservation, worktree-safe `resolve_log_dir(cwd=REPO_ROOT, allow_pinned_fallback=False)` validates each present tracked ID against `ACTIVE_ROOT_STATUSES` / `VALID_STATUSES` (skipping cleanly when the local store is absent), `#2437` `_merge_field_types` parity holds, and `check_document.check_file()` reports `0` findings on both updated reference docs (V2, V3) — PASS (V2/V3 exit 0; `ASDL-ST-05` and `ASDL-AR-05` clean)
- [x] `ruff check`, `ruff format --check`, `mypy`, `bash -n scripts/verify.sh`, `check_bdd_traceability.py plan`, and `verify.sh --static-only` pass (V4) — PASS (V4 TIER-B exit 0)
- [x] All 25 epic BDD scenarios pass with a fresh JUnit XML report at `build/test-results/account-safety-doc-linter-and-shared-contracts.xml` (V5) — PASS (V5 TIER-C exit 0; JUnit XML generated)

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/account_safety_doc_linter_and_shared_contracts/task_01_account_block_safety_and_visual_companion.md), [Task 02](../../epic/account_safety_doc_linter_and_shared_contracts/task_02_doc_linter_hardening_and_quota_hot_reload.md), [Task 03](../../epic/account_safety_doc_linter_and_shared_contracts/task_03_shared_contracts_hub_guard_fast_scan_and_pin_audit.md), and [Task 04](../../epic/account_safety_doc_linter_and_shared_contracts/task_04_polyglot_impact_diff_check_and_manifest_parity.md).

## References & Rollback

- Reference HLD: [account_safety_doc_linter_and_shared_contracts.md](../../epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md)
- Rollback: Revert `scripts/verify.sh`; delete `tests/test_asdl_e2e_acceptance_integration.py`.

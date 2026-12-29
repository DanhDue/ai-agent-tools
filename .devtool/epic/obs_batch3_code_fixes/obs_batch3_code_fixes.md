# Batch 3 Observations: Targeted Code Fixes — High-Level Design

## Meta Data

- **Epic**: `obs_batch3_code_fixes`
- **Status**: In Progress
- **PIC**: role-2.1-architect (host profile identifier omitted per session privacy rules)
- **Change kind**: feature
- **Design model**: gemini-4-neon-medium
- **Platform**: Python (agent kit tooling, Node visual companion helper, Bash verification gate)
- **Depends on epic**: None
- **Source Spec**: [2026-12-28-obs-batch3-code-fixes-design.md](2026-12-28-obs-batch3-code-fixes-design.md)
- **BDD Suite**: [bdd_scenarios.md](bdd_scenarios.md)

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture, Feature Map and Technical Design](#architecture-feature-map-and-technical-design)
- [Least-Confident Decisions](#least-confident-decisions)
- [Shared Contract Impact](#shared-contract-impact)
- [Observations Addressed](#observations-addressed)
- [Integration Test Plan](#integration-test-plan)
- [Verification Environment](#verification-environment)
- [Rollout Strategy](#rollout-strategy)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Background

Batch 3 resolves 15 targeted code reliability, security, and test-isolation observations from the kit backlog (`2613`, `2624`, `2632`, `2625`, `2626`, `2592`, `2539`, `2607`, `2609`, `2553`, `2622`, `2611`, `2586`, `2559`, `2546`) plus the 3 code remainders handed off from Batch 2 (`2544`, `2617`, `2631`). Priority items `2613`, `2624`, and `2632` land first in Wave 1.

## Goals and Non-Goals

### Goals

- Eliminate host profile name leaks in `run_task_checks.py` evidence tails and enforce diff/staged `E3` failure in `scripts/check_exposure.py` without breaking unchanged baseline files (`2613`).
- Preserve Round 1 review findings and decisions when diffs exceed `--diff-limit`, exclude `MEASURE` rows from review `Needs` pre-checks, strip `NODE_OPTIONS` preloads in sandboxed reviewers with stderr tail reporting, and guide shared dirty checkouts to a clean linked worktree (`2624`, `2625`, `2592`, `2539`).
- Allow `review_observation_dispositions.jsonl` in Gate 4 receipt rebind (`2632`).
- Classify CLI auth expiration separately from `task_failure` as `auth_expired`, forbid silent in-session subagent fallback, and disable Claude auto-memory via `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` (`2626`, `2546`).
- Fix visual companion `choice()` event persistence, prerequisite-epic `(new)` path grounding, `back_pressure.py` Gate 5 landed detection, thread-safe `lifecycle_runner.py` quota gate, `sys.path` isolation, shared `CHANGELOG.md` test lookup, deterministic root `ruff.toml` + scaffold warning, Condition 5 + `red --hold-back` + `fix-planner` standing questions + `strict=False` JSON parsing, cross-file `path.md#anchor` checks in `scripts/verify.sh`, and out-of-task commit headers in `sweep-observations --list` (`2607`, `2609`, `2553`, `2622`, `2611`, `2586`, `2559`, `2544`, `2617`, `2631`).

### Non-Goals

- No changes to host `~/.zshrc`, `ag_run`, or the 644 pre-existing tracked files carrying the baseline E3 identifier (tracked separately by `.devtool/features/task_01_replace_host_profile_names_in_tracked_files.md`).
- No edits to `rules/CRITICAL_RULES.md`, `.vscode/settings.json`, `*.vi.md`, `#2522`, `#2528`, or any word/byte cap limits in existing skill tests.

## Architecture, Feature Map and Technical Design

Each hot file (`run_external_review.py`, `persona_config.py`, `scripts/verify.sh`) is owned by a single task, and the only file shared across waves (`run_task_checks.py`) is strictly serialized (`task_05` blocked by `task_01`).

```mermaid
flowchart TD
    T1["Task 01: Exposure Masking & Receipt Rebind (2613, 2632)"] --> T5["Task 05: RED Hold-Back, Condition 5, Brief & Sweep (2544, 2631, 2611)"]
    T3["Task 03: Dispatch Auth Classification & Auto-Memory Off (2626, 2546, 2613 logs)"] --> T4["Task 04: Companion, Contract Prereqs, Back-Pressure & Quota Gate (2607, 2609, 2553, 2622, 2626 runner)"]
    T4 --> T6["Task 06: Ruff Config, Changelog Helper & Verify Anchors (2559, 2586, 2617)"]
    T2["Task 02: Review Runner Delta, Needs, Sandbox & Dirty Guidance (2624, 2625, 2592, 2539)"] --> T6
    T1 --> T6
    T5 --> T6
```

### Feature Maintenance Map

| Area | Entry Points | Tasks |
|---|---|---|
| Exposure & Rebind | `scripts/check_exposure.py`, `skills/dev-implementation/resources/scripts/run_task_checks.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py` | Task 01 |
| Review Runner & Sandbox | `skills/dev-implementation/resources/scripts/run_external_review.py`, `scripts/reviewer_sandbox.py`, `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, `skills/dev-lifecycle/references/principal-review.md` | Task 02 |
| Dispatch Auth & Memory | `scripts/persona_config.py`, `scripts/agy_dispatch.py`, `skills/dev-implementation/SKILL.md`, `skills/dev-implementation/references/worker-execution-rules.md`, `skills/dev-config/SKILL.md` | Task 03 |
| Companion, Contracts & Runner | `skills/dev-brainstorming/scripts/helper.js`, `skills/dev-brainstorming/scripts/server.cjs`, `skills/dev-implementation/resources/scripts/check_task_contract.py`, `scripts/back_pressure.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | Task 04 |
| Done Gate, Briefs & Sweep | `skills/dev-implementation/resources/scripts/task_contract.py`, `skills/dev-implementation/resources/scripts/run_task_checks.py`, `scripts/resume_context.py`, `skills/dev-implementation/resources/scripts/manage_worker_pool.py`, `skills/dev-implementation/resources/scripts/audit_epic.py`, `skills/dev-implementation/resources/scripts/prove_epic_tests.py`, `skills/dev-implementation/resources/scripts/sync_task_status.py`, `evals/claim-evidence-rules/run_scenarios.py` | Task 05 |
| Lint Config, Changelog & Verify | `ruff.toml`, `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py`, `skills/setup_quality_check/SKILL.md`, `tests/_changelog_helper.py`, `scripts/verify.sh` | Task 06 |

## Least-Confident Decisions

### LCD-1: Diff-scoped E3 detection in `scripts/check_exposure.py` without breaking 644 baseline files

- **Assumption**: Scanning added lines (`+` lines excluding `+++`) under `--staged` and `--base <ref>` in `scripts/check_exposure.py` fails with exit `1` on newly introduced host profile names while leaving default scans of the 644 pre-existing tracked files as `WARN E3` (exit `0`), keeping `tests/test_aeh_check_exposure_integration.py` green.
- **If wrong**: Either `test_aeh_check_exposure_integration.py` fails or a new E3 leak slips through default invocation; fix must adjust diff parsing or CLI flag handling in `scripts/check_exposure.py`.
- **Tasks**: `task_01_profile_masking_exposure_and_rebind.md`

### LCD-2: Disabling Claude auto-memory via `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` in `_apply_headless_cli_env_defaults`

- **Assumption**: Exporting `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` in `_HEADLESS_CLI_ENV_DEFAULTS` (`scripts/agy_dispatch.py:93-112`, exempt from `D3NEXUS_PAGER_GUARD=0`) suppresses Claude Code auto-memory writes cleanly without touching `build_dispatch_argv` or `personas.default.json` `headless_flags`, keeping `tests/test_lte_headless_flags.py:328,358` untouched and green.
- **If wrong**: If a Claude CLI version ignores `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` and requires `--settings '{"autoMemoryEnabled": false}'`, `task_03` must merge `--settings` safely only when no conflicting `--settings <path>` is already supplied and update `test_lte_headless_flags.py` with an explicit `(amend)`.
- **Tasks**: `task_03_dispatch_auth_expired_and_auto_memory.md`

### LCD-3: Safely holding back tracked-modified, partially staged, and untracked files in `run_task_checks.py red --hold-back`

- **Assumption**: Persisting recoverable backups and a JSON recovery manifest (`manifest.json` storing original path, mode, SHA-256, and tracked/untracked state) outside the worktree, replacing only worktree bytes (`git show HEAD:<p>`) without altering the git index, installing `SIGTERM`/`SIGINT` handlers to restore before exit, and retaining the backup directory until every file restores with a matching SHA-256 preserves uncommitted edits across normal runs, failures, and signal termination.
- **If wrong**: A partial restoration failure or `SIGTERM` could leave a file missing or index corrupted; `task_05` verifies partially staged files, staged additions, `SIGTERM` recovery, and retained-backup failure paths in `OB3-EC-04`.
- **Tasks**: `task_05_red_holdback_condition5_brief_and_sweep.md`

## Shared Contract Impact

None — self-contained feature (`shared-contracts/` and `.agents/contract_map.json` are absent in this repository).

## Observations Addressed

| Observation | Outcome | Still open |
|---|---|---|
| 2613 | resolved | |
| 2624 | resolved | |
| 2632 | resolved | |
| 2625 | resolved | |
| 2626 | resolved | |
| 2592 | resolved | |
| 2539 | resolved | |
| 2607 | resolved | |
| 2609 | resolved | |
| 2553 | resolved | |
| 2622 | resolved | |
| 2611 | resolved | |
| 2586 | resolved | |
| 2559 | resolved | |
| 2546 | resolved | |
| 2544 | resolved | |
| 2617 | resolved | |
| 2631 | resolved | |

## Integration Test Plan

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/obs_batch3_code_fixes/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 tests/test_ob3_exposure_and_rebind_integration.py tests/test_ob3_review_runner_integration.py tests/test_ob3_dispatch_auth_and_memory_integration.py tests/test_ob3_lifecycle_and_companion_integration.py tests/test_ob3_task_checks_and_sweep_integration.py tests/test_ob3_quality_and_changelog_integration.py --junitxml=build/test-results/ob3_integration.xml -> build/test-results/ob3_integration.xml

All 17 BDD scenarios in [bdd_scenarios.md](bdd_scenarios.md) (`OB3-HP-01`..`OB3-FR-03`) are fast host-local Tier C1 integration tests (no network, no paid LLM calls, no live device required) registered under section 73 in `scripts/verify.sh` by Task 06.

## Verification Environment

- **Isolation**: Every test operates inside `tmp_path` with isolated `HOME`/`REAL_HOME`, synthetic git repos, and fake profile folders — never reading or mutating host `~/.zshrc`, keychains, or live profile directories.
- **Node runtime**: Task 04 visual companion test invokes local `node` on `skills/dev-brainstorming/scripts/server.cjs` and `helper.js` against an ephemeral localhost port with explicit server teardown.
- **Needs**: None (all 18 scenarios run offline with zero external credentials).

## Rollout Strategy

1. Execute Wave 1 (`task_01` || `task_02`), Wave 2 (`task_03` || `task_04`), Wave 3 (`task_05`), and Wave 4 (`task_06`) in the epic worktree with strict TDD (`RED -> GREEN -> REGRESSION -> TIER-B -> TIER-C`) and `review_tier: "full"`.
2. Run Pre-Review Gate, cross-family `/cross-model-review` (`codex`), Gate 4 (`VERIFY_SH_WORKERS=3`), Gate 5 human review, local merge to `main`, and `./bin/d3nexus obs-close-epic obs_batch3_code_fixes --base main`.

## Kanban Tasks Breakdown

1. [Task 01: Exposure Profile Masking and Receipt Rebind](task_01_profile_masking_exposure_and_rebind.md) — `2613`, `2632` (`OB3-HP-01`, `OB3-EC-01`)
2. [Task 02: External Review Delta, Needs, Sandbox and Dirty Guidance](task_02_external_review_delta_needs_sandbox_and_dirty.md) — `2624`, `2625`, `2592`, `2539` (`OB3-HP-02`, `OB3-EC-02`, `OB3-ST-01`, `OB3-FR-01`)
3. [Task 03: Dispatch Auth Expired Classification and Auto-Memory Off](task_03_dispatch_auth_expired_and_auto_memory.md) — `2626`, `2546` (`OB3-HP-03`, `OB3-FR-02`)
4. [Task 04: Visual Companion, Prereq Grounding, Back-Pressure and Quota Gate](task_04_companion_contracts_backpressure_and_runner_quota.md) — `2607`, `2609`, `2553`, `2622` (`OB3-HP-04`, `OB3-EC-03`, `OB3-ST-02`)
5. [Task 05: RED Hold-Back, Condition 5, Fix-Planner Brief, Sweep and sys.path Isolation](task_05_red_holdback_condition5_brief_and_sweep.md) — `2544`, `2631`, `2611` (`OB3-HP-05`, `OB3-EC-04`, `OB3-AR-01`)
6. [Task 06: Root Ruff Config, Changelog Helper and Cross-File Verify Anchors](task_06_ruff_config_changelog_helper_and_verify_anchors.md) — `2559`, `2586`, `2617` (`OB3-HP-06`, `OB3-AR-02`, `OB3-FR-03`)

## Spec Errata

- **[SE-01] Condition 5 Pre-Existing Test Alignment**: Authorized narrow (amend) updates to tests/test_tpdr_done_gate_and_scope_integration.py (L871-L892) and tests/test_gpr_evidence_rules_integration.py (L174) so their Condition 5 rejection cases touch task Allowed files under the #2544 / OB3-HP-05 ancestor exemption rule.

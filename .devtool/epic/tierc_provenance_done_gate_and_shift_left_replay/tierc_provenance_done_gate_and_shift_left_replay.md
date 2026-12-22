# Tier C Provenance, Done-Gate Integrity & Shift-Left Replay Hardening — HLD

## Table of Contents

- [Meta Data](#meta-data)
- [Background and Problem Statement](#background-and-problem-statement)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Verification Environment](#verification-environment)
- [Shared Contract Impact](#shared-contract-impact)
- [Least-Confident Decisions](#least-confident-decisions)
- [Rollout Strategy](#rollout-strategy)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

---

## Meta Data

- **Epic Slug**: `tierc_provenance_done_gate_and_shift_left_replay`
- **Status**: Packaged (2026-12-22)
- **PIC**: `lixitet`
- **Change kind**: `feature`
- **Design model**: `gemini-4-carbon-medium`
- **Platform**: Python
- **Depends on epic**: `readiness_packaging_and_contract_parser_hardening`
- **Source Spec**: [2026-12-22-tierc-provenance-done-gate-and-shift-left-replay-design.md](2026-12-22-tierc-provenance-done-gate-and-shift-left-replay-design.md)
- **Reserved `scripts/verify.sh` Section**: `"60"`

---

## Background and Problem Statement

Across recent Stage 2 and Stage 3 runs in polyglot repositories, 27 open observations (`#0052`, `#2196`, `#2199`, `#2235`, `#2243`, `#2399`, `#2149`, `#2191`, `#2203`, `#2362`, `#2374`, `#2115`, `#2401`, `#2111`, `#2471`, `#2054`, `#2350`, `#2117`, `#2153`, `#2159`, `#2373`, `#2274`, `#2470`, `#2076`, `#2099`, `#2134`, `#2137`) revealed deterministic late-stage traps where design-time checks (`check_task_contract.py --design`, `check_epic_readiness.py`, `resolve_task_quality_plan.py`, `replay_task_text.py`) passed contracts that subsequently failed Stage 3 done gates (`evaluate_done_gate`, `finalize-slot`, `SCOPE`, Pre-Review Gate, or Gate 4).

This epic aligns design-time validators, mid-Stage-3 revision tooling, done-gate evidence rules, shift-left quality resolution, Pre-Review static/downstream gates, and the design-time replay engine into one consistent contract.

---

## Goals and Non-Goals

### Goals

1. Share `result_reports.is_valid_integration_provenance` across `check_task_contract.py --design` (pytest, Dart, Rust `cargo nextest` `--test` stems), flag duplicate scenario IDs in `check_bdd_traceability.py`, and align `manage_worker_pool.py` `finalize-slot` for `[Tier A - Unit]` result-proven tests (`#0052`, `#2196`, `#2199`, `#2235`, `#2243`, `#2399`).
2. Restrict device-bound Tier C2 `Needs:` heuristic exemptions in `_stack_lifecycle_registry.py` to recognized device/runtime env tokens across `RED`, `GREEN`, `REGRESSION`, and `TIER-C` rows (`#2149`).
3. Harden mid-Stage-3 revisions: preserve Stage 3 heartbeat in `package_epic.py --revise`, add `--check-only`, exempt `done` tasks from `check_surgical_anchors`, fix paragraph-scoped backtick link rewriting in `sync_task_status.py`, and allow `.devtool/`-only ancestor commits (`<= 20`) between `red.head` and `verify.head` (`#2191`, `#2203`, `#2362`, `#2374`).
4. Support `(derived)` `Evidence files:` and measurement-only tasks (`patch_id is None` with valid `MEASURE` + `Evidence files:`), record `rerun_after_failure: true` + shared-test-state diagnostics, and exempt same-epic `(new)` test files from `SCOPE` `(amend)` errors when listed in `Allowed files` (`#2115`, `#2401`, `#2111`, `#2471`).
5. Fix out-of-wrapper `posixpath.relpath` in `resolve_task_quality_plan.py`, warn on whole-package `dart analyze` directories with gitignored codegen, intersect `Allowed files` with `contract_map.json`, `pr_impact`, repo-wide source audits, and `security`, and add fast static `epic`-only + downstream unfiltered test discovery to Pre-Review Gate (`#2054`, `#2350`, `#2117`, `#2153`, `#2159`, `#2373`, `#2274`, `#2470`).
6. Harden `replay_task_text.py` with worktree bootstrap / `--replay-worktree` / `R8 SKIP (environment)`, `Run:` command directives + distinct exit code `3` (`SKIPPED:`) on standalone `--run-rows`, Hub `task_01` contract-ack guidance, and SHA-bound `replay_proof.json` staleness checks at packaging (`#2076`, `#2099`, `#2134`, `#2137`).

### Non-Goals

- Editing `.vscode/settings.json`, `skills/check-quota/resources/dashboard/quota_dashboard.html`, or any `*.vi.md` file.
- Executing live device/emulator/browser suites during static `--design` checks.
- Weakening pre-epic existing-test lock enforcement (`VINT-AR-04`).
- Modifying per-repository test fixtures outside `ai-agent-tools`.

---

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1["Wave 1: Provenance, C2 Gating & Done-Gate Integrity"]
        T1["Task 01: result_reports + check_task_contract\n+ check_bdd_traceability + manage_worker_pool\n+ _stack_lifecycle_registry"]
        T2["Task 02: task_contract + run_task_checks + audit_epic\n(Cond. 4/5/8, MEASURE derived, rerun, same-epic SCOPE)"]
    end

    subgraph W2["Wave 2: Stage 3 Revise, Shift-Left Resolver & Pre-Review"]
        T3["Task 03: package_epic + sync_task_status\n+ check_task_contract + check_epic_readiness"]
        T4["Task 04: resolve_task_quality_plan\n+ verify_polyglot_registry"]
    end

    subgraph W3["Wave 3: Replay Engine, Skill Docs & Section 60"]
        T5["Task 05: replay_task_text + check_epic_readiness\n+ dev-designer & dev-implementation docs"]
        T6["Task 06: scripts/verify.sh (Section 60)\n+ test_tpdr_e2e_acceptance_integration.py"]
    end

    T1 --> T3
    T2 --> T3
    T1 --> T4
    T3 --> T5
    T4 --> T5
    T5 --> T6
```

---

## Feature Maintenance Map

| Surface | Entry Point | Responsibility |
|---|---|---|
| Tier C Provenance & C2 Gating | `skills/dev-implementation/resources/scripts/result_reports.py`, `check_task_contract.py`, `check_bdd_traceability.py`, `manage_worker_pool.py`, `_stack_lifecycle_registry.py` | Shared classname provenance, duplicate scenario ID guard, Tier A result-proven finalize, device-bound `Needs:` allowlist, slot-diff security scan |
| Done-Gate & Scope Integrity | `skills/dev-implementation/resources/scripts/task_contract.py`, `run_task_checks.py`, `audit_epic.py` | `.devtool/`-only Condition 5 ancestor walk, `(derived)` `Evidence files:`, measurement-only `patch_id is None`, `rerun_after_failure`, same-epic `(new)` `SCOPE` |
| Stage 3 Revise, Links & Readiness | `skills/dev-implementation/resources/scripts/package_epic.py`, `sync_task_status.py`, `check_epic_readiness.py` | Stage 3 heartbeat preservation, `--check-only`, `replay_proof.json` staleness check, paragraph-scoped inline code protection, `done` anchor exemption, `contract_map`/`pr_impact` readiness |
| Shift-Left Resolver & Pre-Review | `skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py` | Out-of-wrapper `posixpath.relpath`, `contract_map`/`pr_impact`/source-audit/`security` emission, fast static `epic`-only + downstream unfiltered Pre-Review checks |
| Replay Engine & Authoring Docs | `skills/dev-implementation/resources/scripts/replay_task_text.py`, `skills/dev-designer/SKILL.md`, `skills/dev-designer/references/verification-rows.md`, `skills/dev-implementation/SKILL.md`, `skills/dev-implementation/references/worker-execution-rules.md` | Worktree bootstrap, `R8 SKIP (environment)`, `Run:` directive, exit `3` (`SKIPPED:`), `replay_proof.json`, Hub `task_01` ack placement & resume guidance |
| Verification Registry | `scripts/verify.sh` (Section `"60"`) | Registers all six `tests/test_tpdr_*_integration.py` suites |

---

## Verification Environment

- **Data isolation**: Every test constructs isolated temporary git repositories under `tmp_path` (`pytest`) and overrides `HOME` / `XDG_CONFIG_HOME`; no test writes to checkout `.devtool/state/`, `$REAL_HOME/.d3nexus/`, `.vscode/settings.json`, or `quota_dashboard.html`.
- **Forbidden live stores**: Checkout `.devtool/state/` (excluding transient `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, `.tmp-*`), `$REAL_HOME/.d3nexus/`. `TPDR-HP-01` asserts a byte-for-byte pre/post snapshot sentinel of checkout `.devtool/state/`.
- **Needs variables**: None (`Needs: —` for all Tier C1 suites; no external network, emulator, or browser required).

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/tpdr-integration.xml tests/test_tpdr_provenance_and_c2_integration.py tests/test_tpdr_done_gate_and_scope_integration.py tests/test_tpdr_revise_links_and_readiness_integration.py tests/test_tpdr_resolver_and_prereview_integration.py tests/test_tpdr_replay_engine_integration.py tests/test_tpdr_e2e_acceptance_integration.py -> build/test-results/tpdr-integration.xml

---

## Shared Contract Impact

None — self-contained feature (`shared-contracts/` is absent in `ai-agent-tools`).

---

## Least-Confident Decisions

### LCD-1: Standalone `replay_task_text.py --run-rows` exit code `3` vs. `check_epic_readiness.py --replay` exit `0`

- **Assumption**: Returning `EXIT_SKIPPED = 3` (`SKIPPED:`) on standalone `replay_task_text.py --run-rows` prevents shell loops from treating unproven command-driven tasks as passes (`#2134`), while `replay_epic_in_worktree` maps exit `3` to `R8 SKIP` (`exit 0`) to preserve `tests/test_ohk_revise_and_replay.py` (`OHK-EC-02`).
- **If wrong**: Callers expecting exit `1` on standalone skipped runs would still fail non-zero, or a downstream script expecting exit `0` on standalone skip would break; shows first in `task_05` tests and `test_ohk_revise_and_replay.py`.
- **Tasks**: `task_05_replay_engine_bootstrap_run_and_skill_docs.md`

### LCD-2: Same-epic `(new)` test file detection in `run_task_checks.py` `SCOPE`

- **Assumption**: Passing `current_task_stem` explicitly into `scope_row()` and restricting same-epic `(new)` exemption (`#2471`) to completed (`status: "done"`) predecessor tasks with committed creation evidence (`evidence/<pred_stem>.json`) lets `scope_row()` exempt same-epic test extensions without a git base-ref argument while rejecting future-task declarations and pre-epic files matched by broad globs (`VINT-AR-04`).
- **If wrong**: A test file created by a predecessor task without a recorded evidence file or via an unmatched glob would still require `(amend)`; shows first in `task_02` tests and `test_vint_task_checks_integration.py`.
- **Tasks**: `task_02_done_gate_measure_rerun_and_same_epic_scope.md`

### LCD-3: Pre-Review Gate fast static `epic`-only capability selection

- **Assumption**: Enabling fast static `epic`-only expansion by default on `--profile pr` (opt-out via `--no-fast-epic-static`) through one shared `_effective_profile_capabilities()` helper — selecting top-level manifest `"run_before_review": [...]` entries plus `FAST_STATIC_EPIC_CAPABILITIES` (`format`, `type_check`, `ui_audit`, `style_audit`, `divergence`, `license`, `anti_stub`, `boundaries`, `security`, `pr_diff_audit`, `contract_diff`) minus `heavy_capabilities` — catches static defects before Cross-Model Review while remaining compatible with existing provider manifest validators (`validate_python_quality.py`).
- **If wrong**: A repository whose `epic`-only `format` or `type_check` is unexpectedly slow can opt out via `--no-fast-epic-static` or list it in `heavy_capabilities`; shows first in `task_04` tests.
- **Tasks**: `task_04_shift_left_resolver_and_pre_review_gates.md`

---

## Rollout Strategy

- Land through 3 parallel-safe waves in isolated worker pool slots, verified by `python3 -m pytest` Level 1/2 suites, `ruff`, `mypy`, `check_bdd_traceability.py`, `audit_epic.py --require-proof`, Cross-Model Review, and Gate 4 (`--profile epic`).
- Register all 6 new integration test suites under Section `"60"` of `scripts/verify.sh` in `task_06`.

---

## Kanban Tasks Breakdown

| Task | Wave | Scope | `Covers:` | `review_tier` |
|---|---|---|---|---|
| [Task 01](task_01_tierc_provenance_and_c2_gating.md) | 1 | Shared Tier C provenance, duplicate scenario ID guard, Tier A finalize, C2 `Needs:` allowlist, slot-diff security | `TPDR-HP-01`, `TPDR-EC-01`, `TPDR-ST-01`, `TPDR-AR-01`, `TPDR-FR-01` | `full` |
| [Task 02](task_02_done_gate_measure_rerun_and_same_epic_scope.md) | 1 | `.devtool/`-only Condition 5, `(derived)` `Evidence files:`, measurement-only `patch_id`, `rerun_after_failure`, same-epic `SCOPE` | `TPDR-HP-02`, `TPDR-EC-02`, `TPDR-ST-02`, `TPDR-AR-02`, `TPDR-FR-02` | `full` |
| [Task 03](task_03_stage3_revise_links_and_readiness_gates.md) | 2 | Stage 3 heartbeat preserve, `--check-only`, `replay_proof.json` staleness, paragraph-scoped inline code, `done` anchor exemption, `dart analyze` dir warn, `contract_map`/`pr_impact` readiness | `TPDR-HP-03`, `TPDR-EC-03`, `TPDR-ST-03`, `TPDR-AR-03`, `TPDR-FR-03` | `full` |
| [Task 04](task_04_shift_left_resolver_and_pre_review_gates.md) | 2 | Out-of-wrapper `posixpath.relpath`, `contract_map`/`pr_impact`/source-audits/`security` resolver, Pre-Review fast static `epic`-only + downstream unfiltered test discovery | `TPDR-HP-04`, `TPDR-EC-04`, `TPDR-ST-04`, `TPDR-AR-04`, `TPDR-FR-04` | `full` |
| [Task 05](task_05_replay_engine_bootstrap_run_and_skill_docs.md) | 3 | Replay worktree bootstrap + `R8 SKIP (environment)`, `Run:` directive + exit `3`, `replay_proof.json` writer, skill docs | `TPDR-HP-05`, `TPDR-EC-05`, `TPDR-ST-05`, `TPDR-AR-05`, `TPDR-FR-05` | `full` |
| [Task 06](task_06_verify_section60_and_e2e_acceptance.md) | 3 | `scripts/verify.sh` Section `"60"` registration and full E2E acceptance suite across all 27 observations | `TPDR-HP-06`, `TPDR-EC-06`, `TPDR-ST-06`, `TPDR-AR-06`, `TPDR-FR-06` | `full` |

---

## Spec Errata

None.

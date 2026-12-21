# Tier C Provenance, Done-Gate Integrity & Shift-Left Replay Hardening — Design Spec

- **Epic Slug**: `tierc_provenance_done_gate_and_shift_left_replay`
- **Batch**: Batch 2A-2 (`C-B3-02` + `C-B3-03` + Replay `C-B3-07` + `#2470`, `#2471`)
- **Date**: 2026-12-22
- **PIC**: `lixitet`
- **Status**: Draft (Awaiting Gate 1 Approval)
- **Reserved `scripts/verify.sh` Section**: `"60"`
- **Prerequisites**: `Batch 2A-1` (`readiness_packaging_and_contract_parser_hardening`, Section `"57"`, merged at `9b14612e`) and `Sub-Epic C1b` (`dispatch_supervision_pool_and_full_auto_safety`, Section `"54"`, merged at `e410deee`).

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Scope & Observation Coverage](#scope--observation-coverage)
- [Architecture & Component Design](#architecture--component-design)
- [Pinned Existing-Test Audit](#pinned-existing-test-audit)
- [Wave & Task Decomposition Plan](#wave--task-decomposition-plan)
- [Concurrency, Safety & Numeric Bounds](#concurrency-safety--numeric-bounds)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

---

## Premises Checked Against the Repository

| Premise | Repository Shows | Consequence |
|---|---|---|
| `Batch 2A-1` (Section `"57"`) and `Sub-Epic C1b` (Section `"54"`) are merged on `main` | `git log -n 1` is `9b14612e` (`Batch 2A-1` merge); `scripts/verify.sh:841-878` contains Sections `"54"`, `"57"`, `"58"`, and `"59"` | Prerequisites satisfied; Section `"60"` is free and reserved for this epic |
| `Batch 2A-1` HLD has no conflicting `Spec Errata` or overlapping changes | `.devtool/epic/readiness_packaging_and_contract_parser_hardening/readiness_packaging_and_contract_parser_hardening.md` lists `Spec Errata: None` and explicitly puts `sync_task_status.py` and `verify_polyglot_registry.py` in `Non-Goals` | Clean handoff with zero merge conflicts against `Batch 2A-1` |
| `#2054`: both `resolve_task_quality_plan.py` and `check_task_contract.py` lack POSIX `relpath`/`normpath` | `check_task_contract.py:2028-2046` (`_resolve_target_with_wrapper_dir`) ALREADY applies `posixpath.normpath(f"{norm_wrapper}/{clean}")`; `resolve_task_quality_plan.py:619-627` (`_rewrite_for_wrapper_dir`) STILL returns out-of-wrapper paths unchanged | Only `resolve_task_quality_plan.py::_rewrite_for_wrapper_dir` requires `posixpath.relpath(path, wrapper_dir)` plus regression test coverage |
| `#2374`: `done` tasks fail `(new)` and `check_surgical_anchors` during Stage 3 `--revise`, and mirror link rewriting corrupts code spans | `check_epic_readiness.py:213` ALREADY passes `--allow-existing-done-new` and `check_task_contract.py:550,607,5340` ALREADY exempts `done` tasks from `(new)`; however, `check_task_contract.py:5465-5466` STILL runs `check_surgical_anchors` unconditionally on `done` tasks, and `sync_task_status.py:142-151` (`_transform_outside_inline_spans`) matches `` (`+)([\s\S]*?)\1 `` across multi-paragraph chunks | Exempt `done` (`allow_hist`) tasks from `check_surgical_anchors`, and scope `_transform_outside_inline_spans` to single paragraphs (never matching across `\n\n`) |
| `#2191`, `#2203`, `#2362`: `package_epic.py --revise` rewinds heartbeat and lacks `--check-only`; Condition 5 rejects `.devtool/`-only ancestor commits | `package_epic.py:797-804` unconditionally writes `stage="Stage 2: Packaged & Ready"` even when `stage3_post_design` is `True`; `--check-only` does not exist (`package_epic.py:809-840`); `task_contract.py:1537-1539` enforces strict `red.get("head") == verify.get("head")` | Preserve active Stage 3 heartbeat stage/slots in `package_epic.py --revise`, add `--check-only`, and allow `.devtool/`-only ancestor commits between `red.head` and `verify.head` when the RED command and expectation are unchanged |
| `#0052`, `#2196`, `#2199`, `#2235`, `#2243`, `#2399`: design gates do not share `result_reports.is_valid_integration_provenance`, traceability allows duplicate IDs, and `finalize-slot` rejects in-source Tier A tests | `check_task_contract.py` has 0 references to `is_valid_integration_provenance`; `check_bdd_traceability.py:227-249` does not flag duplicate scenario ID hits across multiple tests; `manage_worker_pool.py:2409-2459` calls `check_bdd_traceability.py tests --roots ... --ids ...` without `--results` | Share `result_reports.is_valid_integration_provenance` across `check_task_contract.py --design`, flag duplicate scenario IDs in `check_bdd_traceability.py`, and allow `finalize-slot` to accept declared `TIER-C` result-proven `[Tier A - Unit]` scenarios |
| `#2149`: `_stack_lifecycle_registry.py` skips Tier C2 heuristic when any `Needs:` is set and only checks `TIER-C` | `_stack_lifecycle_registry.py:2590-2620` executes `if phase != "TIER-C": continue` and `if needs: continue` before matching `tier_c2_command_patterns` | Restrict exemption to recognized device/runtime env tokens (`FLUTTER_DEVICE`, `ANDROID_DEVICE`, `ANDROID_EMULATOR`, `IOS_SIMULATOR`, `PLAYWRIGHT_BROWSER`, `DOCKER_LIVE`, `RUST_LIVE_ENV`) and check `RED`, `GREEN`, `REGRESSION`, and `TIER-C` rows |
| `#2115`, `#2401`, `#2111`, `#2471`: `evaluate_done_gate`, `run_task_checks.py`, and `audit_epic.py` lack `(derived)` evidence, measurement-only exemption, rerun diagnostics, and same-epic test awareness | `task_contract.py:1522-1534,1566-1579` fails `patch_id is None` and requires all `Evidence files:` digests to match `measure`; `audit_epic.py:186` enforces `patch_id`; `run_task_checks.py:755-759` treats every tracked test at `HEAD` as pre-existing and records no rerun flag | Support `(derived)` `Evidence files:` markers, measurement-only `patch_id is None` exemption when `MEASURE` + valid `Evidence files:` exist, `rerun_after_failure: true` + shared-state diagnostics, and same-epic `(new)` test exemption in `SCOPE` |
| `#2350`, `#2117`, `#2153`, `#2159`, `#2373`, `#2274`, `#2470`: shift-left resolver, readiness, and Pre-Review Gate omit directory-scope warnings, `contract_map`, `pr_impact`, source audits, `security`, and fast `epic`-only / downstream tests | `resolve_task_quality_plan.py` has 0 hits for `contract_map`, `pr_impact`, `pr_diff_audit`, `anti_stub`, `license`, `security`; `check_epic_readiness.py` has 0 hits for `contract_map` or `pr_impact`; `skills/quality_check/resources/scripts/verify_polyglot_registry.py` runs only `profiles["pr"]` during Pre-Review Gate | Add whole-package `dart analyze` warning, intersect `Allowed files` with `contract_map.json`, `pr_impact`, source audits, and `security`, and extend Pre-Review Gate with fast static `epic`-only capabilities and changed-rule unfiltered downstream test discovery |
| `#2076`, `#2099`, `#2134`, `#2137`: `replay_task_text.py` lacks worktree bootstrap, `Run:` directive, distinct skip exit code, and `replay_proof.json` staleness check | `replay_task_text.py:294-445` creates a bare detached worktree, has no `Run:` parser, exits `0` on `SKIP:`, and writes no `replay_proof.json` | Add worktree bootstrap / `--replay-worktree` / `R8 SKIP (environment)`, `Run:` directive + distinct exit code `3` on standalone `--run-rows` skip, Hub `task_01` ack guidance, and SHA-bound `replay_proof.json` staleness check in `package_epic.py` |
| Brief named `tests/test_check_task_contract.py` and `tests/test_check_epic_readiness.py` | Neither filename exists in `tests/`; actual coverage lives in `tests/test_vint_*.py`, `tests/test_ohk_revise_and_replay.py`, `tests/test_plq_task_contract_polyglot.py`, `tests/test_slqr_*.py`, `tests/test_rpcph_*.py`, and `tests/test_v142_task_contract_and_dispatch.py` | Pinned Existing-Test Audit conducted against all actual suites on `main` |

---

## Scope & Observation Coverage

This epic resolves **27 open observations** grouped into two cohesive tracks:

### Track A — Tier C Provenance, Done-Gate (`MEASURE`/RED) & Mid-Stage-3 Revision Integrity (`15` observations)

- **Tier C Provenance & Traceability (`#0052`, `#2196`, `#2199`, `#2235`, `#2243`, `#2399`)**:
  - Derive the expected JUnit/runner classname statically in `check_task_contract.py --design` for every `TIER-C` row of a task covering `[Tier C - Integration]` scenarios (pytest dotted module path, Dart file/test path, Rust `cargo nextest` `--test <binary_stem>`), and validate via `result_reports.is_valid_integration_provenance`.
  - Warn when a multi-crate Rust `cargo nextest run -p crate_a -p crate_b` command specifies fewer `--test` binary targets than covered crates (`#0052`), and fail when a `Covers:` scenario has no declared results report for its language (`#2235`) or filters on a single existing test name lacking any `Covers:` identifier when no rename/new test is allowed (`#2235` recurrence).
  - Detect duplicate scenario IDs tagged on more than one test case in `check_bdd_traceability.py` (`#2199`) and ensure `[Tier C - Integration]` hits come from an integration-proven runner.
  - Update `manage_worker_pool.py` `finalize-slot` (`L2409-L2459`) so `[Tier A - Unit]` scenarios proven by a declared `TIER-C` result report in `evidence/<task_id>.json` pass even when the unit test lives in-source outside `Integration test roots` (`#2243`).
  - Document Phase 0 open-observation replay check in `dev-implementation/SKILL.md` (`#2196`) and the Tier C classname provenance rule in `dev-designer/SKILL.md` and `verification-rows.md` (`#0052`, `#2399`).
- **Device-Bound Tier C2 `Needs:` Heuristic (`#2149`)**:
  - In `_stack_lifecycle_registry.py` (`TierCTaxonomy.check_tier_c_rows`, `L2590-L2620`), inspect `RED`, `GREEN`, `REGRESSION`, and `TIER-C` rows.
  - Only exempt a row matching `tier_c2_command_patterns` when its `Needs:` contains a recognized device/runtime env token (`FLUTTER_DEVICE`, `ANDROID_DEVICE`, `ANDROID_EMULATOR`, `IOS_SIMULATOR`, `PLAYWRIGHT_BROWSER`, `DOCKER_LIVE`, `RUST_LIVE_ENV`, or the stack's `default_needs_hint`).
  - Emit a hard problem when a `RED` row matches a device-bound Tier C2 pattern without a recognized device/runtime `Needs:` token (since `exit non-zero` without a device proves nothing).
- **Mid-Stage-3 Revision, Packaging & Mirror Integrity (`#2191`, `#2203`, `#2362`, `#2374`)**:
  - `package_epic.py`: add `--check-only` (runs full readiness + errata heading validation without mutating `handoff.md`, HLD, or heartbeat, exiting non-zero on failure, `#2203`); when `stage3_post_design` is `True` during `--revise`, preserve the active Stage 3 heartbeat stage and slot records instead of overwriting with `"Stage 2: Packaged & Ready"` (`#2191`).
  - `check_task_contract.py`: exempt `done` (`allow_hist`) tasks from `check_surgical_anchors` (`L5465-L5466`) alongside `(new)` (`#2374`).
  - `sync_task_status.py`: fix `_transform_outside_inline_spans` (`L142-L151`) to operate paragraph-by-paragraph (splitting on blank lines `\n\n` so an unclosed backtick in one paragraph can never pair across paragraphs and corrupt inline code like `` `routers[action](call)` ``, `#2374`).
  - `task_contract.py` (`evaluate_done_gate` Condition 5, `L1537-L1539`): accept `red.head != verify.head` when `red.head` is a git ancestor of `verify.head`, every commit in `red.head..verify.head` modifies ONLY `.devtool/` paths, and the `RED` row command and expectation are unchanged (`#2191`, `#2362`). Document the resume-after-amendment procedure in `dev-implementation/SKILL.md`.
- **`MEASURE` Interleaving, Measurement-Only Tasks, Rerun Diagnostics & Same-Epic Scope (`#2115`, `#2401`, `#2111`, `#2471`)**:
  - Support `(derived)` suffix on `Evidence files:` entries in `task_contract.py` (`parse_evidence_files`, `evaluate_done_gate` Condition 8): non-derived entries remain bound to `measure` run SHA-256 digests, while `(derived)` entries are verified for existence/non-emptiness and bound to `verify` run SHA-256 digests (`#2115`). Add a design-time check in `check_task_contract.py` flagging a `MEASURE` row whose command reads an `Evidence files:` path not written by an earlier row and not tracked at `HEAD`.
  - Allow measurement-only tasks (`verify.get("patch_id") is None`) to pass `evaluate_done_gate` Condition 4 and `audit_epic.py` when the task has at least one passing `MEASURE` row and non-empty declared `Evidence files:` (`#2401`).
  - In `run_task_checks.py` (`verify`), record `rerun_after_failure: true` and prior failed row IDs in `evidence/<task_id>.json` whenever a row passes after an earlier failed attempt in the same evidence file, plus emit shared-test-state serialization diagnostics when `D3NEXUS_SLOT` is active (`#2111`). Document the rerun-and-classify rule in `worker-execution-rules.md`.
  - In `run_task_checks.py` (`scope_row`, `L755-L759`), exempt a tracked test file from `existing test modified without (amend)` ONLY when (a) it is explicitly listed in the task's `Allowed files` AND (b) it was created `(new)` by an earlier task in the same epic (verified against earlier epic task contracts in `.devtool/epic/<epic_dir>/task_*.md`, `#2471`). Pre-epic tracked test files remain strictly locked unless `(amend)` is declared.

### Track B — Shift-Left Quality Resolver, Pre-Review Fast Gates & Replay Engine (`12` observations)

- **Monorepo Wrapper Relpath & Whole-Package `dart analyze` Guard (`#2054`, `#2350`)**:
  - `resolve_task_quality_plan.py::_rewrite_for_wrapper_dir` (`L619-L627`): return `posixpath.relpath(path, wrapper_dir.rstrip("/"))` when `path` is outside `wrapper_dir`.
  - `check_task_contract.py --design` (`TierBContractAdapter`): warn when a `TIER-B` static-analysis command (`dart analyze`, `ruff`, `mypy`, etc.) targets a package/root directory whose `Allowed files` cover only a strict subset of files inside it, especially when `git check-ignore` finds gitignored generated paths under that directory (`#2350`).
- **Shift-Left `contract_map`, `pr_impact`, Source Audits & `security` (`#2117`, `#2153`, `#2159`, `#2373`)**:
  - `resolve_task_quality_plan.py`:
    - Intersect `Allowed files` with `.agents/contract_map.json` domains and surface required contract ack/waiver guidance (`#2117`).
    - Detect `pr_impact` lockstep rules from `.agents/quality/*-quality.json` / `standards_catalog.json` and emit matching co-change warnings or rows (`#2153`).
    - Emit task-scoped `TIER-B` rows for manifest-declared repo-wide source audits (`pr_diff_audit`, `anti_stub`, `license`) when `Allowed files` fall under scanned roots (`#2159`).
    - Emit a task-scoped `security` `TIER-B` row (scanning `Allowed files` without branch history) when the quality manifest declares a `security` capability (`#2373`).
  - `check_epic_readiness.py`:
    - In R1 / `--baseline`, intersect all task `Allowed files` with `.agents/contract_map.json` (failing unless a task owns the ack/waiver carrier or HLD declares the exemption) and flag `pr_impact` lockstep triggers whose counterpart path is absent or listed in `Non-Goals` (`#2117`, `#2153`).
    - In `manage_worker_pool.py` `finalize-slot`, run the manifest's `security` capability (if configured) on the slot diff before creating the merge commit so fake keys never enter branch history (`#2373`). Document runtime key construction in `worker-execution-rules.md`.
- **Pre-Review Gate Fast `epic`-Only Capabilities & Changed-Rule Downstream Tests (`#2274`, `#2470`)**:
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py`:
    - Support an opt-in `--include-fast-epic-static` flag (default enabled for Pre-Review Gate invocations) and/or manifest capability flag `"run_before_review": true` so fast static capabilities declared only in `epic` (e.g., UI style audit, divergence check, static linters) execute during the `pr` Pre-Review Gate before `/cross-model-review` (`#2274`).
    - Add a changed-rule downstream test discovery helper that, given `base_ref..HEAD` changed source files, identifies unfiltered test files/binaries covering those modules so the Pre-Review Gate runs the full test binary rather than a narrow `-k`/name filter (`#2470`).
- **Replay Engine Bootstrap, `Run:` Directive, Skip Semantics & `replay_proof.json` (`#2076`, `#2099`, `#2134`, `#2137`)**:
  - `replay_task_text.py`:
    - Accept `--replay-worktree <path>` and, inside `replay_epic_in_worktree`, bootstrap temp worktrees via project `bootstrap_worktree.sh` or manifest `bootstrap` commands; when a row is `BLOCKED` by a missing toolchain/dependency in an unbootstrapped environment, classify as `R8 SKIP (environment)` rather than `R8 FAIL` (`#2076`).
    - Parse `Run:` / `Run after edits:` fenced shell blocks as executable replay directives (running after test directives + `RED` rows and before `GREEN` rows, `#2099`, `#2134`).
    - Make standalone `replay_task_text.py --run-rows` print a distinct `SKIPPED:` summary line and exit `3` when a task has zero executable patch or `Run:` directives (`#2134`), while `check_epic_readiness.py --replay` interprets exit `3` as `R8 SKIP` (preserving `OHK-EC-02`).
    - Write a SHA-bound `.devtool/epic/<epic_dir>/replay_proof.json` recording `base_commit`, `replayed_tasks`, `skipped_tasks`, and `allowed_files_sha` (`#2137`).
  - `package_epic.py`: check `replay_proof.json` (or HLD `Replay base commit:`) at packaging; warn (or fail under `--strict-replay-proof`) when `base_commit` is not an ancestor-equal of `HEAD` for any file in the epic's `Allowed files` (`#2137`).
  - `dev-designer/SKILL.md`: update Hub Mode `task_01` template to own `.agents/contract_sync.json` ack and remove it from the final Tier C task's default `Allowed files` (`#2099`).

---

## Architecture & Component Design

```mermaid
flowchart TD
    subgraph W1["Wave 1 (Parallel)"]
        T1["Task 01: Tier C Provenance & C2 Gating\n(check_task_contract, check_bdd_traceability,\nmanage_worker_pool, _stack_lifecycle_registry)"]
        T2["Task 02: Done-Gate MEASURE, Rerun & Scope\n(task_contract, run_task_checks, audit_epic)"]
    end

    subgraph W2["Wave 2 (Parallel)"]
        T3["Task 03: Stage 3 Revise, Links & Readiness\n(package_epic, sync_task_status,\ncheck_task_contract, check_epic_readiness)"]
        T4["Task 04: Shift-Left Resolver & Pre-Review\n(resolve_task_quality_plan,\nverify_polyglot_registry)"]
    end

    subgraph W3["Wave 3 (Sequential)"]
        T5["Task 05: Replay Engine & Skill Docs\n(replay_task_text, check_epic_readiness,\ndev-designer & dev-implementation docs)"]
        T6["Task 06: Section 60 & E2E Acceptance\n(scripts/verify.sh, test_tpdr_e2e_acceptance_integration.py)"]
    end

    T1 --> T3
    T2 --> T3
    T1 --> T4
    T3 --> T5
    T4 --> T5
    T5 --> T6
```

---

## Pinned Existing-Test Audit

Audited against live `main` across `tests/test_vint_*.py`, `tests/test_ohk_revise_and_replay.py`, `tests/test_plq_task_contract_polyglot.py`, `tests/test_slqr_*.py`, `tests/test_rpcph_*.py`, and `tests/test_v142_task_contract_and_dispatch.py`:

| Test File & Function | Pinned Assertion | Impact & Compatibility Plan |
|---|---|---|
| `tests/test_vint_task_checks_integration.py:183,215,234` (`VINT-AR-04`) | Modifying a tracked pre-existing test without `(amend)` MUST fail `SCOPE` in `enforce` mode and disclose in `report` mode | **Preserved**: same-epic exemption (`#2471`) applies ONLY when an earlier task in `.devtool/epic/<epic_dir>/task_*.md` declared the path `(new)` AND the current task declares it in `Allowed files` |
| `tests/test_vint_amend_and_test_lock_integration.py:363-560` (`VINT-EC-10`, `VINT-EC-15`) | `(amend)` bullet parsing and Rust unsplittable test lock | **Preserved**: no change to `(amend)` grammar or Rust lock rules |
| `tests/test_ohk_revise_and_replay.py:182,355` (`OHK-EC-02`, mixed epic) | `check_epic_readiness.py demo_epic --replay` exits `0` with `R8 SKIP` when tasks have no literal directives | **Preserved**: standalone `replay_task_text.py --run-rows` exits `3` with `SKIPPED:` (`#2134`), while `replay_epic_in_worktree` / `check_epic_readiness.py --replay` maps exit `3` to `R8 SKIP` with exit `0` |
| `tests/test_ohk_revise_and_replay.py:88` (`OHK-HP-02`) | `package_epic.py --revise` re-anchors `handoff.md` after rebase | **Preserved**: Stage 3 heartbeat preservation triggers ONLY when `stage3_post_design` is `True` (active Stage 3 slots) |
| `tests/test_plq_task_contract_polyglot.py:450` (`PLQ-ST-02`) | Tier C2 explicit `# tier: C2` and heuristic warning for `Needs:` | **Verified / Updated if needed**: confirm fixture `Needs:` values use recognized device/runtime env tokens (`FLUTTER_DEVICE`, etc.) |
| `tests/test_slqr_quality_plan_resolver.py:912` (`test_scoped_tier_b_monorepo_directory_rewriting`) | `_rewrite_for_wrapper_dir` behavior for monorepo `--directory` | **Updated if needed**: assert `posixpath.relpath` for out-of-wrapper sibling paths (`#2054`) while keeping in-wrapper stripping identical |
| `tests/test_v142_task_contract_and_dispatch.py:295` (`test_obs2330_python_tier_b_uv_project_root_targets_and_directory_dotdot_normpath`) | `_resolve_target_with_wrapper_dir` normalizes `..` | **Preserved**: already matches `#2054` |

---

## Wave & Task Decomposition Plan

| Wave | Task | Primary `Allowed files` (Disjoint within Wave) | Observations Covered |
|---|---|---|---|
| **Wave 1** | `task_01_tierc_provenance_and_c2_gating` | `result_reports.py`, `check_task_contract.py`, `check_bdd_traceability.py`, `manage_worker_pool.py`, `_stack_lifecycle_registry.py`, `tests/test_tpdr_provenance_and_c2_integration.py` (new) | `#0052`, `#2196`, `#2199`, `#2235`, `#2243`, `#2399`, `#2149`, `#2373` (slot-diff security) |
| **Wave 1** | `task_02_done_gate_measure_rerun_and_same_epic_scope` | `task_contract.py`, `run_task_checks.py`, `audit_epic.py`, `tests/test_tpdr_done_gate_and_scope_integration.py` (new) | `#2191` (Condition 5), `#2362`, `#2115`, `#2401`, `#2111`, `#2471` |
| **Wave 2** | `task_03_stage3_revise_links_and_readiness_gates` | `package_epic.py`, `sync_task_status.py`, `check_task_contract.py`, `check_epic_readiness.py`, `tests/test_tpdr_revise_links_and_readiness_integration.py` (new) | `#2191` (heartbeat), `#2203`, `#2374`, `#2350`, `#2117`, `#2153`, `#2137` (packaging check) |
| **Wave 2** | `task_04_shift_left_resolver_and_pre_review_gates` | `resolve_task_quality_plan.py`, `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `tests/test_tpdr_resolver_and_prereview_integration.py` (new) | `#2054`, `#2117`, `#2153`, `#2159`, `#2373`, `#2274`, `#2470` |
| **Wave 3** | `task_05_replay_engine_bootstrap_run_and_skill_docs` | `replay_task_text.py`, `check_epic_readiness.py`, `skills/dev-designer/SKILL.md`, `skills/dev-designer/references/verification-rows.md`, `skills/dev-implementation/SKILL.md`, `skills/dev-implementation/references/worker-execution-rules.md`, `tests/test_tpdr_replay_engine_integration.py` (new) | `#2076`, `#2099`, `#2134`, `#2137` (proof writer), plus doc updates for `#0052`, `#2111`, `#2115`, `#2149`, `#2191`, `#2196`, `#2199`, `#2203`, `#2350`, `#2362`, `#2373`, `#2374`, `#2399`, `#2401`, `#2471` |
| **Wave 3** | `task_06_verify_section60_and_e2e_acceptance` | `scripts/verify.sh`, `tests/test_tpdr_e2e_acceptance_integration.py` (new) | Section `"60"` registration + E2E acceptance across all 27 observations |

---

## Concurrency, Safety & Numeric Bounds

1. **Heartbeat & Slot Isolation (`package_epic.py --revise`)**: When `stage3_post_design` is `True`, `package_epic.py` reads the existing heartbeat under `_state_envelope` atomic file locking and updates only `last_event` / `sub_step_detail`, never mutating `stage` or active slot leases. Zero check-then-act race with `manage_worker_pool.py` because both serialize on the same state lock.
2. **Condition 5 Ancestor Walk Bound**: The git log walk between `red.head` and `verify.head` is bounded to `<= 20` commits (`git rev-list --max-count=21 <red_head>..<verify_head>`); if more than 20 commits intervene or any commit touches a path outside `.devtool/`, Condition 5 fails closed.
3. **Replay Worktree Cleanup**: `replay_epic_in_worktree` always cleans up its temporary detached worktree inside `finally:` unless an external `--replay-worktree <path>` was explicitly supplied by the caller (in which case the caller's worktree is never removed).
4. **Protected Files**: `.vscode/settings.json` and `skills/check-quota/resources/dashboard/quota_dashboard.html` are never touched by any task.

---

## Shared Contract Warnings

`shared-contracts/` is absent in `/Users/danhdueexoictif/AllProjects/ai-agent-tools` (standalone kit repository). No shared contract drift or pending contract warnings exist.

---

## Non-Goals

- Modifying `.vscode/settings.json`, `skills/check-quota/resources/dashboard/quota_dashboard.html`, or any `*.vi.md` file.
- Executing third-party cloud/device test runners (Android emulators, iOS simulators, Playwright browsers, live Docker stacks) during static `--design` validation.
- Retroactively rewriting historical archived epics under `.devtool/epic/` or loosening pre-epic test-lock enforcement (`VINT-AR-04`).
- Modifying per-repository test fixtures outside `ai-agent-tools` (only kit-level env token injection, rerun evidence, and diagnostic guidance are in scope for `#2111`).

---

## Shipped Announcement

This release hardens design-time contract validation, execution-time done-gate integrity, and shift-left quality verification across the epic lifecycle. Tier C integration provenance, duplicate scenario tags, and device-bound runtime prerequisites are now enforced before any worker is dispatched, eliminating deterministic Stage 3 blocks. Mid-Stage-3 contract revisions preserve active execution state, protect inline code spans during mirror syncing, and keep valid RED evidence intact across documentation-only amendment commits. Measurement tasks now support derived artefacts and measurement-only completion, parallel worker runs record rerun diagnostics, and same-epic test extensions work cleanly without weakening pre-existing test locks. Finally, shift-left quality planning, Pre-Review static and downstream test gates, and the design-time replay engine now catch contract-map, lockstep, security, and stale-proof issues before external review begins.

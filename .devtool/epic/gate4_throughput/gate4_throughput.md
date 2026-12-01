# Gate 4 Throughput

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and CLI Interfaces](#module-contracts-and-cli-interfaces)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `gate4_throughput`
- **Status**: In Progress
- **PIC**: `huynhminhtien0510`
- **Target release**: Next `d3nexus` plugin release
- **Platform**: Python 3 stdlib CLI tooling, Bash, JSON manifests and Markdown skills (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Gate 4 Throughput Design Spec](2026-12-01-gate4-throughput-design.md) (Gate 1 approved 2026-12-01)

## Background

Gate 4 is the slowest mechanical step of the epic lifecycle and runs more often than needed. The
source spec measured six causes on 2026-12-01: the kit's `test` capability is serial and largely
repeated by `architecture`; full Gate 4 runs before a cross-model review that changes the SHA in 7
of 9 epics; the runner keeps executing heavy capabilities after a cheap failure; only one consumer
repository has a capability cache; the `FIX_LOOP` breaker matches on file path; and tests leak
fixture runs into live telemetry while the web provider reports one coarse step. In addition,
`main` has failed `tests/test_token_throttling_acceptance.py` since `d2e5773b`.

Five consumer repositories run Gate 4 through the kit: `D3Nexus` (Rust, web, Python), `lyrics-sync`
(Python, web), `nexus` (Flutter), `android_digital_wallet` (Android native) and
`ios_digital_wallet` (iOS native). Role 1.0 added the last two on 2026-12-01 (`[SE-10]`), so every
runner change in this epic must hold for all six stack providers.

## Goals and Non-Goals

### Goals

- Kit Gate 4 (`epic` profile) completes in under 180 s on the 14-core reference host.
- A provider stops before its first heavy capability once an earlier capability failed (profiles
  `pr` and `epic`).
- A capability with a declared, unchanged closure is served from a cache shared by all worktrees
  (`capability_cache`).
- Cross-model review starts only on a SHA with a `pr` or `epic` PASS receipt; the `epic` profile
  runs once on the converged SHA.
- `FIX_LOOP` halts only on a tagged repeat at a path fixed in the previous round.
- Tests never write telemetry into the kit's own `.devtool`; web capabilities are reported one by one.
- Fail-fast and `capability_cache` behave identically for the Python, Rust, Flutter, Android, iOS and
  web providers.
- `main` is green again before any other task starts.

### Non-Goals

- Token-cost work (session boundaries, lean headless reviewers, skill splitting): queued epic
  `lifecycle_token_economy`.
- Changes inside `D3Nexus`, `lyrics-sync`, `nexus`, `android_digital_wallet` or
  `ios_digital_wallet`. Their recommended manifest changes are published as a kit reference
  document only (Rule 7).
- A new quality contract status. Skipped capabilities reuse `BLOCKED`.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph STAGE3["Stage 3 order after this epic"]
        T["Tasks merged"] --> PRE["Pre-Review Gate:<br>audit_epic + BDD traceability + profile pr"]
        PRE --> REV["Cross-model review loop"]
        REV --> G4["Gate 4:<br>audit_epic + BDD traceability + profile epic"]
        G4 --> MARK["mark-gate4-complete (profile epic only)"]
    end

    subgraph RUNNER["verify_polyglot_registry.py"]
        PLAN["Plan steps per capability<br>(web included)"] --> LOOP["Capability loop<br>(declared order)"]
        LOOP --> FF{"Heavy capability and<br>earlier failure?"}
        FF -->|yes| SKIP["BLOCKED: skipped_after_failure<br>for the rest of the provider"]
        FF -->|no| CACHE{"cache declared,<br>closure clean, record matches?"}
        CACHE -->|hit| RESTORE["Restore artifacts,<br>PASS with cached_from_sha"]
        CACHE -->|miss| LIVE["Run live, store on exit 0"]
    end

    subgraph KIT["Kit self-checks"]
        VS["scripts/verify.sh"] --> ST["--static-only: sections 1-10"]
        VS --> SU["--suites-only: parallel suites"]
        MAN[".agents/quality/python-quality.json"] --> ST
        MAN --> SU
    end

    subgraph STATE["scripts/_state_envelope.py"]
        GUARD{"Test harness active and<br>target is the kit's own .devtool?"}
        GUARD -->|yes| DROP["Write nothing"]
        GUARD -->|no| WRITE["Write state, prune runs > 14 days"]
    end

    PRE --> RUNNER
    G4 --> RUNNER
    LOOP --> STATE
```

Design decisions that differ from the source spec are listed in [Spec Errata](#spec-errata).

## Feature Maintenance Map

- **Canonical source paths and entry points**:
  - Runner: `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
    (`execute_provider`, `_execute_web_provider`, `_collect_planned_steps`,
    `mark_gate4_complete_on_receipt`).
  - Shared provider helpers: `skills/quality_check/resources/scripts/_provider_manifest_common.py`;
    cache engine: `skills/quality_check/resources/scripts/_capability_cache.py` (new).
  - Web provider loop: `skills/web-quality-check/resources/scripts/validate_web_quality.py`
    (`run_capabilities`).
  - Telemetry: `scripts/_state_envelope.py`.
  - Kit self-check: `scripts/verify.sh`, `.agents/quality/python-quality.json`.
  - Review triage: `skills/dev-implementation/resources/scripts/run_external_review.py`
    (`auto_triage_section`, `run` mode).
  - Lifecycle order: `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`run`,
    `run_gate4`, `_build_gate4_verifier_prompt`, `_complete_post_review_gate4`).
- **Core invariants**:
  - Capability order inside a provider is never changed; fail-fast only truncates it.
  - A cached PASS requires a clean closure and an identical key; profiles `scheduled` and `release`
    never read the cache.
  - Only an `epic` receipt can be marked `gate4_complete`.
  - Under `PYTEST_CURRENT_TEST` or `VERIFY_SH_ACTIVE=1`, nothing is written to the `.devtool` of the
    checkout family that hosts `_state_envelope.py`.
- **Config knobs**: `--no-fail-fast`; top-level `capability_cache` map in provider manifests;
  `verify.sh --static-only | --suites-only`; `run_external_review.py run --no-receipt-check`;
  `QUALITY_RUN_RETENTION_DAYS` (14).
- **Troubleshooting**:
  - A capability shows `BLOCKED` with `skipped_after_failure`: fix the capability it names, or rerun
    with `--no-fail-fast` to see every failure.
  - A cache hit is suspected stale: delete `<git common dir>/d3nexus/quality-cache/` or run the
    `release` profile.
  - Review refuses to start: run the `pr` profile on HEAD, or pass `--no-receipt-check` for a
    review outside the lifecycle.

## Module Contracts and CLI Interfaces

| Interface | Contract |
|---|---|
| `_state_envelope.is_kit_telemetry_suppressed(devtool_dir, env=None) -> bool` | True when `env` has `PYTEST_CURRENT_TEST` or `VERIFY_SH_ACTIVE == "1"` and `devtool_dir` belongs to the checkout family of `KIT_ROOT`: it is `KIT_ROOT/.devtool`, or its repository has the same git common directory as `KIT_ROOT` (primary checkout and every linked worktree) |
| `_state_envelope.QUALITY_RUN_RETENTION_DAYS` | `14`; `run_state_transaction` drops finished runs older than this on every write of `quality_active.json`, except runs added or changed by the current transaction |
| `scripts/verify.sh --static-only` | Runs sections 1-10 only |
| `scripts/verify.sh --suites-only [--full] [--quiet]` | Runs the suite scheduler only; both flags together exit 2 |
| `verify_polyglot_registry.py --no-fail-fast` | Disables skip-after-failure for any profile |
| Skipped check | `status: "BLOCKED"`, provider blocker dict with `code: "skipped_after_failure"`, `capability`, `message` naming the first failed capability (same shape in the generic and the web loop) |
| `proc_hooks["on_capability_start"](name)` and `proc_hooks["on_capability_complete"](name, status, elapsed_sec)` | Called by `validate_web_quality.run_capabilities` around every capability when present |
| Manifest `capability_cache` | Optional top-level map `{"<capability>": {"closure": [repo-relative paths], "artifacts": [repo-relative paths], "key_commands": [[argv], ...]}}`; `artifacts` and `key_commands` optional; every key must name a declared capability; violations yield finding code `invalid_capability_cache` |
| Triage output | `auto_triage_section` adds the line `- **Fix-loop findings**: #<n> (<path>), ...` when it halts on `FIX_LOOP` |
| Cache record | `<git common dir>/d3nexus/quality-cache/<provider>__<capability>.json` and `artifacts/<provider>__<capability>/` |
| Cache-hit check | `status: "PASS"` and a summary `cache_hit: reused PASS from <40-character sha>`; no new check field, so `provider-result.schema.json` is unchanged |
| `verify_polyglot_execution` receipt | A passing `pr` run writes `gate4_receipt.json` with `profile: "pr"` and `gate4_complete: false` unless a `PASS` `epic` or `release` receipt for the same SHA exists; a non-passing `pr` run removes only a `pr` receipt |
| `mark_gate4_complete_on_receipt` | Returns `reason: "receipt_profile_not_epic"` unless the receipt `profile` is `epic` |
| `run_external_review.py run --kind code` | At round 1 entry (no completed code round recorded for the epic), exits 2 unless `build/quality/gate4_receipt.json` is `PASS`, bound to HEAD and of profile `pr` or `epic`; later rounds are not checked because Fix commits change HEAD; `--no-receipt-check` bypasses |
| `LifecycleRunner.run_gate4(profile="epic")` | `profile="pr"` is the Pre-Review Gate: same verifier flow, no Gate 4 ledger row, `state.last_verdict = "Pre-Review Gate PASS (<sha7>)"` |
| `LifecycleRunner.step_cross_model_review` | Halts with `last_error` when `run_external_review.py run` exits non-zero without recording a new round |

## Impact Analysis

- **Check 1** (`check_code_impact.py --base-ref main`): clean against `main`, no bridge contracts.
  `resolve_task_quality_plan.py` reports the Python stack with the registered `lint` and
  `type_check` prefixes, which every task `TIER-B` row adopts.
- **Tests that read `scripts/verify.sh` as text**: 29 files. The suite registry therefore stays
  inside `verify.sh` (`[SE-01]`).
- **Second capability loop**: the web provider runs its own loop in `validate_web_quality.py`
  (`run_capabilities`, loop at `L356`), so fail-fast and cache logic live in shared helpers used by
  both loops.
- **Unregistered test files**: 16 files under `tests/` are absent from the `verify.sh` registry; all
  pass per file under `VERIFY_SH_ACTIVE=1` in 11 s wall time (measured 2026-12-01).
- **Stack coverage**: the Python, Rust, Flutter, Android and iOS validators and the web validator all
  call `_provider_manifest_common.validate_additive_provider_fields`, so `capability_cache` is
  validated once there; the six `*-quality.schema.json` files gain the same top-level property. Android and iOS run through the generic `execute_provider` loop.
- **Android and iOS manifests**: neither declares `heavy_capabilities`, so only `test`, `coverage`,
  `diff_coverage` and `acceptance` are heavy by default. Android runs `spotlessCheck`, `detekt`,
  `apiCheck` and `:konsist-test:test` as four separate Gradle invocations before `test`; iOS runs
  `swift test --package-path ArchTests` (its slowest recorded capability) as non-heavy
  `architecture`. Their recorded telemetry (3 and 27 runs on one day, all under 25 s) is too thin to
  rank bottlenecks.
- **Bounded-read anchors (files over 200 lines)** are given per task under
  `Impact Analysis & Blast Radius`.

## Shared Contract Impact

None — self-contained feature. `shared-contracts/` is absent in this repository.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/check_quality.json, .devtool/epic/gate4_throughput/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gate4-throughput.xml tests/test_g4t_fix_loop_granularity.py tests/test_g4t_telemetry_guard.py tests/test_g4t_verify_flags.py tests/test_g4t_fail_fast_and_web_steps.py tests/test_g4t_capability_cache.py tests/test_g4t_pre_review_gate.py tests/test_g4t_end_to_end_acceptance.py -> build/test-results/gate4-throughput.xml

| Boundary | Proven by |
|---|---|
| Triage output of `run_external_review.py` | `tests/test_g4t_fix_loop_granularity.py` |
| State envelope writes versus the hosting checkout | `tests/test_g4t_telemetry_guard.py` |
| `verify.sh` flags and the kit manifest | `tests/test_g4t_verify_flags.py` |
| Runner and web provider capability loops, event stream | `tests/test_g4t_fail_fast_and_web_steps.py` |
| Cache across worktrees | `tests/test_g4t_capability_cache.py` |
| Runner stage order, receipts, review precondition, skill text | `tests/test_g4t_pre_review_gate.py` |
| Whole-epic acceptance and documentation | `tests/test_g4t_end_to_end_acceptance.py` |

## Verification Environment

- **Data isolation**: every test builds its repositories, worktrees, manifests and receipts under
  pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null` and a fixed author identity. Tests that need
  a "kit" checkout create a temporary git repository and patch `_state_envelope.KIT_ROOT` to it.
- **Forbidden live stores**: the real `.devtool/` of this checkout and of its primary repository,
  `<git common dir>/d3nexus/quality-cache/` of this repository, and any consumer repository.
- **Read-only use of the real checkout**: `bash scripts/verify.sh --static-only` may run against the
  repository root; it performs no writes outside `mktemp` files.
- **Required `Needs` variables**: none. Every scenario is hermetic Tier C1; there is no Tier C2.

## Comprehensive BDD Scenario Coverage

The adversarial suite is in [bdd_scenarios.md](bdd_scenarios.md): 47 scenarios with prefix `G4T`
across the `HP`, `EC`, `ST`, `AR` and `FR` dimensions, each proven by one integration test under
`tests/`.

## Rollout Strategy and Mitigation

- **Order**: Task 01 restores the baseline. Tasks 02-05 touch disjoint files and run in parallel.
  Task 06 follows Task 05 (same runner files). Task 07 follows Tasks 02 and 06. Task 08 closes.
- **Self-hosting**: this epic's own Stage 3 follows the current order (full Gate 4 before review)
  because the orchestrating session loads the released skills; the new order is exercised by tests
  here and by the next epic in practice.
- **Backward compatibility**: manifests without `capability_cache` behave as today; `verify.sh` without flags
  is unchanged; `--no-fail-fast` and `--no-receipt-check` restore previous behaviour.
- **Consumer guidance**: `skills/quality_check/references/gate4-speed-guide.md` gives measured or
  configuration-based recommendations for all five consumer repositories.
- **Consumer note**: repository-local strict manifest key whitelists must accept `capability_cache` before a
  consumer declares it (observation 2053); stated in the release notes.
- **Rollback**: revert the epic merge commit; cache records are inert files under the git common
  directory and can be deleted.

## Kanban Tasks Breakdown

- **Wave 1**:
  - [Task 01](task_01_restore_green_baseline.md)
- **Wave 2 (parallel, disjoint files; each blocked by Task 01)**:
  - [Task 02](task_02_fix_loop_granularity.md)
  - [Task 03](task_03_telemetry_guard_and_run_retention.md)
  - [Task 04](task_04_verify_flags_and_kit_manifest.md)
  - [Task 05](task_05_fail_fast_and_web_capability_steps.md)
- **Wave 3 (blocked by Task 05)**:
  - [Task 06](task_06_capability_cache.md)
- **Wave 4 (blocked by Tasks 02 and 06)**:
  - [Task 07](task_07_pre_review_gate_order.md)
- **Wave 5 (blocked by Tasks 03, 04 and 07)**:
  - [Task 08](task_08_docs_registry_and_acceptance.md)

## Spec Errata

- **[SE-01] Suite scheduler stays in `verify.sh`**: (spec section 5 C2) 29 test files read
  `scripts/verify.sh` as text to assert suite registration. Instead of a new
  `scripts/run_test_suites.py`, `verify.sh` gains `--static-only` and `--suites-only`; the manifest
  uses `bash scripts/verify.sh --suites-only --full --quiet` for `test` and
  `bash scripts/verify.sh --static-only --quiet` for `architecture` (see `[SE-19]`). The 16 unregistered `tests/` files are
  added to the registry and a completeness test replaces glob discovery.
- **[SE-02] Nested-verify tests are not rewritten**: (spec section 5 C2) under `--suites-only` the
  suites run with `VERIFY_SH_ACTIVE=1`, which already makes those tests skip the real-repository
  run. The 15 s per-test budget is dropped; the 180 s Gate 4 goal is unchanged.
- **[SE-03] Skipped capabilities are `BLOCKED`**: (spec section 5 C3) the quality contract accepts
  `PASS`, `FAIL`, `BLOCKED` and `NOT_APPLICABLE` only, so no `SKIPPED` status is introduced.
- **[SE-04] Telemetry guard is scoped to the kit checkout family**: (spec section 5 C1) there is
  no override variable; a blanket rule would break tests that assert telemetry in temporary
  repositories, and a single override directory would merge their outputs. `D3NEXUS_TELEMETRY_DIR`
  and the `tests/conftest.py` fixture are dropped.
- **[SE-05] One receipt file**: (spec section 5 C6) the `pr` run writes the existing
  `build/quality/gate4_receipt.json` with `profile: "pr"`; no `pre_review_receipt.json`. Today
  `verify_polyglot_execution` writes a receipt for `epic` and `release` only, so Task 07 adds the
  `pr` write without letting a `pr` run replace or delete an `epic` receipt.
  `integrate_branch.py` does not read the receipt and is unchanged; the profile rule is enforced in
  `mark_gate4_complete_on_receipt`, and `rebind_gate4_receipt_if_code_unchanged` already checks it.
- **[SE-06] Toolchain part of the cache key is declared**: (spec section 5 C5) the runner cannot
  know provider toolchains, so the manifest may list `key_commands` whose stdout is hashed.
- **[SE-07] Baseline fix is Task 01**: (spec section 8) Role 2.1 does not edit `tests/`, and Task 04
  needs a green baseline for its regression rows.
- **[SE-08] Fail-fast and web steps share a task**: (spec section 8) both change the same two
  capability loops; Task 05 carries C3 and C4.
- **[SE-09] Review receipt check has an opt-out**: (spec section 5 C6) `--no-receipt-check` keeps
  `run_external_review.py` usable for reviews outside the lifecycle.
- **[SE-10] Android and iOS repositories join the scope**: (Role 1.0, 2026-12-01)
  `android_digital_wallet` and `ios_digital_wallet` are evaluated with the other three
  repositories. In the kit this adds stack-parametrized validation tests, one fail-fast scenario on
  Android- and iOS-shaped manifests (`G4T-EC-13`), and two sections in the speed guide. Their
  manifests are changed only by plans inside those repositories.
- **[SE-11] Flaky dispatcher timeout test is not fixed here**: (spec section 5 C2)
  `tests/test_fpg_runner_personas.py` carries 11 pre-existing `mypy` errors that the all-Allowed-files
  `TIER-B` rule would pull into scope. The suites already run per file in parallel under `verify.sh`
  today with this test passing; the fix stays tracked as a kit tooling defect.
- **[SE-12] Cache is declared in a top-level `capability_cache` map**: (spec section 5 C5) the six
  stack schemas define capabilities as arrays (only `coverage` is an object), and each validator and
  both capability loops would need changes to accept an object form. A top-level additive key is
  validated once in `validate_additive_provider_fields`, like `heavy_capabilities`.
- **[SE-13] Kit `heavy_capabilities` is unchanged**: `tests/test_gfhs_semaphore_and_estimator.py`
  pins `["test", "architecture"]`.
- **[SE-14] Cache hits are reported in the check summary**: (spec section 5 C5) the provider
  result schema forbids additional check properties, so there is no `cached_from_sha` field and no
  `cache_hit` step-event field; the summary `cache_hit: reused PASS from <sha>` carries both facts.
- **[SE-15] The review receipt check applies at round 1 entry**: (spec section 5 C6) fix rounds
  commit new SHAs that are verified by Tier 1 tests only, so requiring a receipt for HEAD on every
  round would block round 2. The full `epic` run after convergence covers the final SHA.
- **[SE-16] Run retention lives in `run_state_transaction`**: (spec section 5 C1) the quality
  runner writes `quality_active.json` through `run_state_transaction` directly and never calls
  `update_quality_run`, so pruning there would not run in production.
- **[SE-17] Task 01 also isolates the Rust cache environment test**: (Role 1.0, 2026-12-01)
  dispatched workers inherit `CARGO_BUILD_JOBS=6`, which made
  `tests/test_rwc_rust_cache_env.py::test_warm_runner_uses_cache_env_without_job_limits` fail inside
  the live `verify.sh` run. The test now clears the ambient job-limit variables it asserts on.
- **[SE-18] Tests that pin a retired behaviour move with the change**: (Role 1.0, 2026-12-01) Task 02
  also updates case 3 of `test_auto_triage_gate_classifications`, which asserted the path-only
  `FIX_LOOP` rule. For the rest of this epic Role 1.0 authorized adding such a test file to a
  task's Allowed files through `package_epic.py --revise` without a further pause, when an existing
  test pins exactly the behaviour the approved design changes; each case is listed at Gate 5. Any
  other scope change still stops for Role 1.0.
- **[SE-19] Kit manifest commands run verify.sh in quiet mode**: (Role 1.0, 2026-12-01)
  `tests/test_polyglot_gate4.py::test_tto_ec_02_tail_lines_25_and_python_quiet_flags` requires quiet
  test output from the kit manifest. Both `verify.sh` commands gain `--quiet`, `G4T-HP-12` states
  the new token lists, and the pinned test checks `--quiet` for the kit manifest while keeping the
  pytest flags for the scaffolder template.
- **[SE-20] Unresolvable closure entries never produce a cache key**: (Role 1.0, 2026-12-01; found
  by the Task 06 review) the Task 06 contract hashed a closure path that does not resolve at HEAD
  as the literal `missing`, so a glob, a pathspec or an ignored path would yield a key that never
  changes and a stale PASS. Correction, applied as one `[GATE4_THROUGHPUT] Fix ...` commit after the
  last task and before Gate 4: `validate_additive_provider_fields` rejects a `closure` entry that
  contains `*`, `?`, `[` or starts with `:` (finding code `invalid_capability_cache`);
  `compute_key` returns `None` when `git rev-parse HEAD:<path>` fails for any closure path, so
  `lookup` reports `key_unavailable` and `store` refuses; tests cover both, and the speed guide
  states that closure entries are tracked directories or files.
- **[SE-21] Human lifecycle diagrams follow the new order**: (Role 1.0, 2026-12-01; found by the
  Task 07 review) Task 08 also updates the epic diagram in `docs/lifecycles.en.md`, the runner state
  diagram in `autonomous-mode.md` and the diagram-edge assertions of
  `scripts/test_verifiable_handoff_text.py`; `G4T-AR-08` gains one clause for it. The Vietnamese
  mirror `docs/lifecycles.vi.md` is not touched and becomes stale until Role 1.0 asks for it.

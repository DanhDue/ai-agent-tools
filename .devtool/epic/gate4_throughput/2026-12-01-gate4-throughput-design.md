# Gate 4 Throughput Design Spec

- **Date**: 2026-12-01
- **Topic / Epic Slug**: `gate4_throughput`
- **PIC**: `huynhminhtien0510`
- **Status**: Approved (Gate 1)
- **Target Runtime**: Python 3.11+ standard library across `d3nexus` (`ai-agent-tools`)

## Table of Contents

- [1 Problem Statement and Goals](#1-problem-statement-and-goals)
- [2 Shared Contract Warnings](#2-shared-contract-warnings)
- [3 Evidence](#3-evidence)
- [4 Alternatives Considered and Decision](#4-alternatives-considered-and-decision)
- [5 Component Design](#5-component-design)
- [6 Data Flow and Error Handling](#6-data-flow-and-error-handling)
- [7 Testing Strategy and Acceptance Criteria](#7-testing-strategy-and-acceptance-criteria)
- [8 Dependencies Risks and Scope Boundaries](#8-dependencies-risks-and-scope-boundaries)
- [9 Consumer Repository Recommendations](#9-consumer-repository-recommendations)

## 1 Problem Statement and Goals

Gate 4 is the slowest mechanical step of the epic lifecycle and it runs more often than it needs
to. A review of nine archived epic event streams, the gate ledger and the quality telemetry of
`D3Nexus`, `lyrics-sync` and `nexus` (2026-12-01) found six causes that the kit can remove:

1. The kit's own `test` capability runs 1,625 tests in one serial process (608 s), then the
   `architecture` capability runs 99 of the same 115 test files again, and three tests start a
   nested `scripts/verify.sh --full` from inside pytest.
2. Full Gate 4 runs before cross-model review. Review round 1 requested changes in 7 of 9 epics, so
   the certified SHA was superseded and Gate 4 ran in full a second time.
3. The quality runner keeps executing heavy capabilities after a cheap static check has failed.
4. Only `D3Nexus` has a content-addressed capability cache, as a repository-local script; the other
   repositories and the kit re-run every heavy capability on every Gate 4.
5. The `FIX_LOOP` circuit breaker matches on file path, so an unrelated new finding in a task file
   that was edited in the previous round halts auto mode (7 of 9 epics halted at round 2).
6. Quality-runner tests write fixture runs into the live `.devtool` telemetry, and the web provider
   reports one coarse `web` step, so neither dashboards nor timing analysis can be trusted.

### Goals

- Kit Gate 4 (`epic` profile) completes in under 180 s on the reference host (14 cores), down from
  about 700 s.
- No heavy capability starts in a provider after an earlier capability of that provider failed
  (profiles `pr` and `epic`).
- A heavy capability whose declared closure is unchanged since a recorded PASS is served from a
  cache shared by every worktree of the repository.
- The reviewer only ever receives a SHA that passed the `pr` profile; the `epic` profile runs once,
  on the converged SHA.
- `FIX_LOOP` halts only when a finding repeats at a location fixed in the previous round.
- A full test run leaves zero fixture-provider records in live telemetry, and web capabilities are
  reported individually.

### Non-Goals

- Token-cost reductions (session boundaries, lean headless reviewers, skill splitting) belong to the
  queued epic `lifecycle_token_economy`.
- Editing the quality manifests of `D3Nexus`, `lyrics-sync` or `nexus`. Section 9 lists what each
  repository should change in its own plan after this epic is released.

## 2 Shared Contract Warnings

`shared-contracts/` is absent in this repository (the kit is neither Hub nor Satellite), so no
contract check ran and there are no warnings to decide. The epic changes no wire contract.

## 3 Evidence

Measurements taken on 2026-12-01 from `.devtool/archive/events_*.jsonl`, `.devtool/state/` and a
clean clone of `main` at `d2e5773b`.

| Measurement | Value |
|---|---|
| Kit `test` capability, serial | 608 s for 1,625 tests; 246-1,030 s across 32 recorded runs |
| Same suites, one process per file on 14 workers (`verify.sh --full`) | 93 s for 137 suites |
| Nested `verify.sh` time inside the serial run | 304 s across three tests |
| Recorded kit test runs that failed | 6 of 32 |
| Epics whose first full-suite run failed before review | 3 of 9 |
| Epics with a second full Gate 4 record | 11 of 14 |
| Round-2 `FIX_LOOP` halts | 7 of 9 epics; 6-239 minutes to the next round |
| Fixture `quality_check` events in kit epic streams | 2,682 of 3,768 events |
| Stale runs in kit `quality_active.json` | 883 runs, 1.26 MB |

Consumer repositories, grouped into runs per provider:

| Repository and provider | Runs | Median | p90 | Failed runs | Dominant capabilities |
|---|---|---|---|---|---|
| `D3Nexus` `rust-core` | 79 | 162 s | 736 s | 18% | `acceptance` 37% and `coverage` 27% of repository time |
| `D3Nexus` `web-quality` | 60 | 98 s | 191 s | 35% | single `web` step |
| `lyrics-sync` `python-core` | 117 | 183 s | 249 s | 51% | `coverage` 52%, `test` 25% |
| `lyrics-sync` `web-quality` | 95 | 13 s | 62 s | 21% | single `web` step |
| `nexus` `flutter-core` | 42 | 34 s | 102 s | 21% | `test` 76% |

Time spent on later capabilities after a cheap capability had already failed: 33 minutes in
`D3Nexus` `rust-core` and 34 minutes in `lyrics-sync` `python-core`.

## 4 Alternatives Considered and Decision

**Epic scope.** Three options were weighed: one epic for speed, tokens and quality together; a
measure-first epic that only builds a Gate 4 analyser; or two kit epics with consumer changes as
per-repository plans. Role 1.0 chose the third. This spec covers the first of the two epics.

**Order of Gate 4 and cross-model review.**

| Option | Reviewer sees broken code | Heavy runs per epic | Decision |
|---|---|---|---|
| Review before any quality run | Possible in about 3 of 9 epics | 1 | Rejected: spends reviewer tokens on failures a machine finds for free |
| Keep full Gate 4 before review | Never | 2 in most epics | Rejected: the first heavy run certifies a SHA that rarely lands |
| `pr` profile before review, `epic` profile after convergence | Never for compile, type and unit-test failures | 1 | **Chosen** by Role 1.0 |
| Full Gate 4 in parallel with review round 1 | Possible | 2 | Rejected: no reduction in host load |

**Fail-fast shape.** Reordering capabilities into a static tier and a heavy tier was rejected
because some capabilities consume artifacts of earlier ones (`coverage` reads the lcov file that
`test` writes). The chosen rule keeps declared order and skips the remainder of a provider once a
heavy capability is reached after a failure.

**Cache.** Vendoring the `D3Nexus` script into each repository was rejected in favour of a
manifest-declared cache inside the kit runner, with the same safety semantics.

## 5 Component Design

Seven components. C3, C4 and C5 edit the same runner file and are therefore serialized.

```mermaid
flowchart TD
    T["All tasks done and merged"] --> P["Pre-review gate:<br>audit_epic + BDD traceability + profile pr"]
    P -->|FAIL| F1["Fix commits"]
    F1 --> P
    P -->|PASS| R["Cross-model review loop<br>(max 3 rounds, Tier 1 tests per fix)"]
    R -->|converged| G["Gate 4:<br>audit_epic + BDD traceability + profile epic"]
    G -->|FAIL| F2["Fix commits"]
    F2 --> G
    G -->|PASS| M["mark-gate4-complete"]
    M --> S["Stage 4: Gate 5 and Finish"]
```

### C1 Telemetry Isolation

- [`_state_envelope.py`](../../../scripts/_state_envelope.py) and
  [`verify_polyglot_registry.py`](../../../skills/quality_check/resources/scripts/verify_polyglot_registry.py)
  resolve telemetry targets through one helper that honours `D3NEXUS_TELEMETRY_DIR`.
- When `PYTEST_CURRENT_TEST` is set or `VERIFY_SH_ACTIVE=1`, and `D3NEXUS_TELEMETRY_DIR` is unset,
  the runner writes no event and no `quality_active.json` record. This mirrors the hermetic rule
  already used by `resolve_heavy_slot_count`.
- A session-scoped autouse fixture in a new `tests/conftest.py` sets `D3NEXUS_TELEMETRY_DIR` to a
  temporary directory, so tests that assert on telemetry still observe it. The suite scheduler of
  C2 exports the same variable to every child process, which covers the `unittest` suites that
  pytest fixtures do not reach.
- `quality_active.json` drops finished runs older than 14 days on every write.

### C2 Kit Test Suite

- The suite scheduler now embedded in [`verify.sh`](../../../scripts/verify.sh) moves to
  `scripts/run_test_suites.py` (longest-job-first, one process per suite, content-hash cache kept).
  Every `tests/test_*.py` file is discovered by glob; suites outside `tests/` stay listed explicitly.
- [`python-quality.json`](../../../.agents/quality/python-quality.json): `test` becomes
  `python3 scripts/run_test_suites.py --full`; `architecture` becomes
  `bash scripts/verify.sh --static-only` (sections 1-10). Each suite therefore runs once per Gate 4.
- `bash scripts/verify.sh` without flags keeps its current meaning for releases: static sections,
  then the suites through the shared scheduler.
- No test may run the suite scheduler against the real repository.
  `test_ohk_ar_03_verify_sh_passes` asserts `verify.sh --static-only`; the two
  `test_tto_ec_06_*` tests use a mini-kit whose suite list holds at most three suites. Each of the
  three must finish in under 15 s.
- The load-sensitive test
  `test_model_dispatcher_pooled_dispatch_honors_timeout_seconds` waits for a readiness marker
  written by the child before the timeout clock matters.

### C3 Fail-Fast Within a Provider

- `execute_provider` keeps the declared capability order. On reaching a capability for which
  `is_heavy_capability` is true, if any earlier capability of the same provider has status `FAIL`
  or `BLOCKED`,
  that capability and every later one are recorded with status `SKIPPED` and blocker code
  `skipped_after_failure`, naming the first failed capability. The provider verdict stays `FAIL`.
- The rule applies to profiles `pr` and `epic`. Profiles `scheduled` and `release` run everything.
  `--no-fail-fast` restores the old behaviour for any profile.

### C4 Per-Capability Web Events

- `_execute_web_provider` calls `coordinator.start_step` and `complete_step` once per web
  capability with its real name and duration, replacing the single `web` step. The heartbeat thread
  and the run-isolated log copies are unchanged.

### C5 Capability Cache

- A capability written in object form may declare
  `"cache": {"closure": ["<path>", ...], "artifacts": ["<path>", ...]}`. Capabilities in list form,
  or without `cache`, always run live.
- Key: SHA-256 over the `git rev-parse HEAD:<path>` tree hashes of the closure, the substituted
  command, the resolved base SHA when the command contains `{base_ref}`, and the toolchain versions
  the provider reports.
- A lookup requires `git status --porcelain -uall -- <closure>` to be empty. Otherwise the
  capability runs live and nothing is stored.
- Storage: `<git common dir>/d3nexus/quality-cache/<provider>__<capability>.json` plus an
  `artifacts/` directory, written with `fcntl.flock`, a temporary file and `os.replace`. Every
  worktree and pool slot of the repository shares it.
- Hit: artifacts are restored with a fresh mtime, the check is recorded `PASS` with
  `cached_from_sha` and the stored duration, and the step event carries `cache_hit: true`.
- Only exit code 0 is stored. A corrupt, schema-mismatched or artifact-incomplete record is ignored
  and the capability runs live.
- Profiles `scheduled` and `release` never read the cache; they run live and overwrite the record.
- The provider manifest validators accept the new key. Release notes warn that repository-local
  strict key whitelists must be updated (observation 2053).

### C6 Pre-Review Gate

- Stage 3 order becomes: tasks merged, then the pre-review gate (`audit_epic.py`,
  `check_bdd_traceability.py tests --results`, quality profile `pr`), then cross-model review to
  convergence, then Gate 4 (`audit_epic.py`, traceability, quality profile `epic`) once, then
  `--mark-gate4-complete`.
- The `pr` run writes `build/quality/pre_review_receipt.json`. `--mark-gate4-complete` and
  `integrate_branch.py` refuse any receipt whose `profile` is not `epic`.
- `run_external_review.py run --kind code` refuses to start unless a `pr` or `epic` PASS receipt
  exists for the candidate SHA.
- A Gate 4 failure after convergence is fixed with `[EPIC_NAME] Fix ...` commits and Gate 4 reruns.
  The existing Two-Tier Risk Assessment decides whether the fix needs one delta review round, within
  the configured round cap.
- Gate 4 is recorded in the ledger once, after the `epic` PASS. The pre-review PASS is a state
  update (`Stage 3: Pre-Review Gate PASS`), not a gate record.
- Files: [`dev-lifecycle/SKILL.md`](../../../skills/dev-lifecycle/SKILL.md),
  [`dev-implementation/SKILL.md`](../../../skills/dev-implementation/SKILL.md),
  [`cross-model-review/SKILL.md`](../../../skills/cross-model-review/SKILL.md),
  [`lifecycle_runner.py`](../../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py),
  [`governance-checklists.md`](../../../skills/dev-lifecycle/references/governance-checklists.md),
  [`orchestration-roles.md`](../../../skills/dev-lifecycle/references/orchestration-roles.md) and
  [`CRITICAL_RULES.md`](../../../rules/CRITICAL_RULES.md) section 5. Size-capped files are trimmed
  by moving bulk to `references/`; no cap is raised.

### C7 Fix-Loop Granularity

- In `auto_triage_section` of
  [`run_external_review.py`](../../../skills/dev-implementation/resources/scripts/run_external_review.py),
  a blocking row of round N counts toward `FIX_LOOP` only when its path was marked `fixed in` in
  round N-1 **and** its Problem cell carries `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]`. This is the
  criterion already documented in `governance-checklists.md`.
- A blocking row on a previously fixed path without either tag is treated as a new finding and stays
  `AUTO_FIX_ELIGIBLE`.
- The reviewer prompt already requests these tags; the triage output states which rows were counted.

## 6 Data Flow and Error Handling

| Situation | Behaviour |
|---|---|
| Telemetry directory override points to an unwritable path | Runner prints one warning to stderr and continues without telemetry |
| A suite process crashes or times out in `run_test_suites.py` | Suite reported `FAIL` with its last 25 lines; other suites continue; exit code 1 |
| Cache record unreadable or artifact missing | Record ignored, capability runs live, new record written on exit 0 |
| Closure dirty at lookup | Live run, nothing stored, check evidence notes `cache_skipped: dirty_closure` |
| Two worktrees finish the same capability concurrently | `flock` serializes writes; the later record replaces the earlier |
| `pr` receipt presented to `--mark-gate4-complete` | Refused with exit 2 and message naming the required profile |
| Review requested without a PASS receipt for HEAD | `run_external_review.py` exits 2 before any model call |
| Heavy capability skipped after failure | `SKIPPED` check with `skipped_after_failure`; aggregate verdict `FAIL` |

## 7 Testing Strategy and Acceptance Criteria

Each component gets BDD scenarios across happy path, edge, exception and rollback dimensions.
Component-specific obligations:

- **C1**: a test that runs a fixture provider and asserts the repository's real
  `.devtool/state/quality_active.json` and event log are byte-identical before and after.
- **C2**: a test asserting every `tests/test_*.py` is scheduled exactly once and that the
  `architecture` command does not invoke the scheduler.
- **C3**: parametrized cases over capability order (failure before the first heavy capability,
  failure after it, no failure, `--no-fail-fast`, profile `release`).
- **C4**: event stream for a web fixture contains one start and one completion per capability and no
  step named `web`.
- **C5**: hit, miss on closure change, miss on command change, dirty closure, corrupt record,
  artifact restore, `release` profile bypass, two-worktree sharing.
- **C6**: runner state-machine tests for the new order, receipt refusal cases, and text tests on the
  three skills and `CRITICAL_RULES.md`.
- **C7**: golden replay of recorded round tables. Tables from epics whose round-2 rows carry no
  repeat tag must yield `AUTO_FIX_ELIGIBLE`; a table with a tagged repeat must still halt.

Acceptance at Gate 5:

1. `verify_polyglot_registry.py --profile epic --execute` on the kit passes in under 180 s.
2. After that run, no telemetry record names a provider other than `agent-tools-python`.
3. The epic's own Stage 3 used the new order: one `pr` receipt before review and one `epic` receipt
   after it.
4. `scripts/verify.sh` passes.

Wall-clock budgets are verified at Gate 5 and are not asserted inside tests.

## 8 Dependencies Risks and Scope Boundaries

**Implementation order.** C1 and C7 first (independent). C2 after C1. C3, then C4, then C5 (shared
file). C6 after C5. Documentation, `verify.sh` registration and acceptance last.

**Dependencies.** `main` currently fails
`tests/test_token_throttling_acceptance.py::test_tto_hp_08_end_to_end_pipeline` since `d2e5773b`
(fixture lacks an HLD `Status`). The fix is the first task of this epic and blocks every other
task, because C2 edits the same test file and every task's regression rows need a green baseline.

**Risks.**

| Risk | Mitigation |
|---|---|
| Cache returns a stale PASS | Clean-closure check, command and toolchain in the key, live `scheduled` and `release` profiles, opt-in per capability |
| `pr` profile misses a defect that `epic` catches after review | Gate 4 still runs in full before landing; risk assessment may add one delta review round |
| Epic changes its own lifecycle while running under it | Stage 3 of this epic follows the old order until C6 merges; acceptance item 3 is checked on the first later epic if C6 lands last |
| Auto-discovery schedules a test file that was deliberately unregistered | The 16 currently unregistered files are run once during design; any that cannot run in isolation is fixed or listed in an explicit exclusion with a reason |
| Concurrent session edits on `main` | Work happens in the epic worktree; ledger commits are path-limited |

**Assumptions.** The reference host stays at 14 cores. Reviewer prompts keep emitting the two repeat
tags.

## 9 Consumer Repository Recommendations

These are inputs for a plan in each repository after the kit release; nothing here is implemented by
this epic.

- **`D3Nexus`**: declare `cache` on `acceptance`, `coverage`, `wasm`, `ffi`, web `coverage` and
  `test_e2e`, with a closure per capability instead of the per-stack `RUST_CLOSURE_PATHS` (which
  includes `apps/learning-web/src`, so a web change invalidates Rust results); then retire
  `scripts/quality/cached_cap_runner.py`. Since that script landed, `acceptance` and `coverage` hit
  the cache in 0 of 6 runs.
- **`lyrics-sync`**: half of all `python-core` runs fail, most of them inside `coverage` after
  about 3 minutes. Make `scripts/run_python_coverage.py` report test failures and threshold misses
  as distinct exit codes; declare `cache` on `coverage` and `acceptance`; measure `-n 8` against the
  current `-n 4`.
- **`nexus`**: declare `cache` on `test` with closure `lib`, `packages`, `test`, `pubspec.lock`. No
  other change is justified by the data.
- **All three**: after C4, re-measure the web provider per capability before changing its profile.

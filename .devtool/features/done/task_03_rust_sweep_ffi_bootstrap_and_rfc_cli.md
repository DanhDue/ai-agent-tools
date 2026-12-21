---
id: "task_03_rust_sweep_ffi_bootstrap_and_rfc_cli"
status: "done"
priority: "high"
assignee: null
epic: "quality_providers_bootstrap_and_stage4_integration"
dueDate: null
created: "2026-12-21T13:25:00+07:00"
modified: "2026-12-21T08:17:48Z"
completedAt: "2026-12-21T08:17:48Z"
labels: ["feature", "concurrency"]
order: "a03"
review_tier: "full"
---

# Task 03: Rust Non-Debug Sweep, Flutter FFI Bootstrap & `--rfc` CLI Alignment

Epic: [quality_providers_bootstrap_and_stage4_integration](../../epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md)

## Requirement Analysis

Resolve three storage/bootstrap/CLI reliability gaps (`#2393`, `#2444`, `#2445`; `LCD-2`):

1. **Non-`debug` Cargo profile sweep, size/age warm triggers, partial sweep & skipped-sweep visibility (`#2393`, `LCD-2`)**:
   - In `scripts/_worktree_storage.py`, add `sweep_stale_rust_profiles(target_dir, *, max_age_days=14.0, dry_run=False, list_processes=None) -> SweepResult` to evict unlocked, non-symlink, non-`debug` profile subdirectories older than `max_age_days` while sparing `target/debug`, symlinks, active `.cargo-lock` holders, and directories referenced by live Rust tools.
   - In `_warm_locked()`, collect `artifact_logs` for Cargo steps that exited `0`; when all required steps pass (even if an optional step like `clippy` failed), run `sweep_stale_rust_units` on the succeeded step logs plus `sweep_stale_rust_profiles`, and persist `"sweep_status"` and `"sweep_detail"` into `target/.d3nexus-warm.json`.
   - In `maybe_trigger_warm_base()`, honor `D3NEXUS_WARM_TARGET_MAX_GB` (default `25.0`) and `D3NEXUS_WARM_MAX_AGE_DAYS` (default `7.0`) so a Rust base whose stamp matches `HEAD` still re-warms when `finished_at` exceeds `max_age_days` (treating missing `finished_at` as non-expired to preserve existing tests) or `target/` size exceeds `max_target_gb`.
   - In `bootstrap-seed` CLI output (and `bootstrap_worktree.sh`), emit `WARM_SWEEP_WARNING=<detail>` whenever the Rust warm stamp records `sweep_status == "skipped"`.
2. **Flutter host FFI dylib preflight (`#2444`)**:
   - In `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`, after Dart/Melos bootstrap completes, if `$WORKTREE_PATH/scripts/ensure_bindings_flutter.sh` exists as a regular file, execute `(cd "$WORKTREE_PATH" && bash ./scripts/ensure_bindings_flutter.sh)` and fail loudly on non-zero exit.
   - In `skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py:run_capabilities()`, before the first test/coverage capability, invoke `["bash", str(root_path / "scripts" / "ensure_bindings_flutter.sh")]` once when present; on non-zero exit, record a `"ffi_bindings_preflight_failed"` blocker and return `status == "BLOCKED"` before executing broken FFI tests.
3. **Align `sync_contracts.py --rfc` argparse & `SKILL.md` synopsis (`#2445`)**:
   - In `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` (`L3189, L3218`), change `--rfc` on `check` and `ack` from `action="append"` to `action="extend", nargs="+"` so both `--rfc RFC-001 RFC-002` and `--rfc RFC-001 --rfc RFC-002` work seamlessly.
   - Align `skills/sync-shared-contracts/SKILL.md` (`L68-L100`) synopsis and examples.

## Files

Allowed files:
- `scripts/_worktree_storage.py`
- `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`
- `skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py`
- `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`
- `skills/sync-shared-contracts/SKILL.md`
- `tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py` (new)

Read-only context:
- `.devtool/epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md`
- `.devtool/epic/quality_providers_bootstrap_and_stage4_integration/bdd_scenarios.md`
- `tests/test_rwc_rust_warm_sweep.py`
- `tests/test_rwc_rust_warm_cache.py`
- `tests/test_dwpc_dart_storage_and_bootstrap.py`
- `tests/test_asdl_sync_contracts_integration.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:doc_quality_check`.
- Short-circuiting the `target/` size walk in `maybe_trigger_warm_base` as soon as accumulated bytes exceed `max_target_gb * 1024^3` bounds worst-case latency even on huge multi-gigabyte Rust workspaces (`LCD-2`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/_worktree_storage.py` (`4495` lines): `sweep_stale_rust_units` (`L2053-L2120`), `_warm_locked` (`L2380-L2455`), `maybe_trigger_warm_base` (`L2501-L2556`), `bootstrap-seed` CLI printing, plus new `sweep_stale_rust_profiles`.
  - `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` (`561` lines): `SEED_OUTPUT` warning block (`L255-L290`) and post-Melos Flutter section (`L530-L561`).
  - `skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py`: `run_capabilities` test/coverage preflight loop.
  - `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` (`3263` lines): `main` `--rfc` arguments (`L3188-L3191`, `L3218`).
  - `skills/sync-shared-contracts/SKILL.md` (`216` lines): Steps 2–3 & CLI Engine Reference (`L68-L100`).
- **Downstream Callers**: `tests/test_rwc_rust_warm_sweep.py`, `tests/test_rwc_rust_warm_cache.py`, `tests/test_dwpc_dart_storage_and_bootstrap.py`, `tests/test_asdl_sync_contracts_integration.py`, `tests/test_v142_quality_providers.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: QPBS-HP-03, QPBS-EC-03, QPBS-ST-03, QPBS-AR-03, QPBS-FR-03

```gherkin
Scenario: [QPBS-HP-03] [Tier C - Integration] _worktree_storage sweeps stale non-debug Cargo profiles, bootstrap_worktree invokes ensure_bindings_flutter.sh, and sync_contracts accepts multi-value --rfc flags
Given a temporary Rust repository with a stale "target/llvm-cov-target" profile older than 14 days and a fresh "target/release" profile, a temporary Flutter worktree containing executable "scripts/ensure_bindings_flutter.sh" writing a marker file, and a temporary Satellite workspace with "RFC-001" and "RFC-002" in "gaps_and_rfcs.md"
When "sweep_stale_rust_profiles()" runs, "bootstrap_worktree.sh" runs on the Flutter worktree, and "sync_contracts.py ack --rfc RFC-001 RFC-002" followed by "sync_contracts.py check --rfc RFC-001 RFC-002 --strict" execute
Then "target/llvm-cov-target" is removed while "target/release" is preserved, "scripts/ensure_bindings_flutter.sh" executes idempotently creating its marker file, and both "sync_contracts.py" commands exit 0 acknowledging and verifying both "RFC-001" and "RFC-002"

Scenario: [QPBS-EC-03] [Tier C - Integration] maybe_trigger_warm_base triggers on target size (with single-fire hysteresis per SHA) or stamp age while preserving fresh for legacy stamps without finished_at, and sync_contracts accepts mixed repeated and multi-value --rfc flags
Given a temporary Rust repository whose warm stamp matches "HEAD" under four cases: (A) stamp lacks "finished_at" and "target/" is small, (B) stamp "finished_at" is 10 days old, (C) stamp is fresh and "target/" exceeds "D3NEXUS_WARM_TARGET_MAX_GB=0.0001" with no "size_triggered_sha", and (D) same oversized "target/" after stamp records "size_triggered_sha == HEAD", plus a Satellite workspace with "RFC-001", "RFC-002", and "RFC-003"
When "maybe_trigger_warm_base()" runs for cases A, B, C, and D, and "sync_contracts.py ack --rfc RFC-001 RFC-002 --rfc RFC-003" executes
Then cases A and D return "'fresh'" with 0 spawns, cases B and C each return "'spawned'", and "sync_contracts.py ack" records all 3 RFCs ("['RFC-001', 'RFC-002', 'RFC-003']") in ".agents/contract_sync.json"

Scenario: [QPBS-ST-03] [Tier C - Integration] warm_base sweeps succeeded step hashes even when an optional Cargo step fails, honors D3NEXUS_WARM_SWEEP=0, and surfaces skipped sweep warnings via bootstrap-seed
Given a temporary Rust repository running "warm_base()" where (1) required "cargo check" succeeds with captured artifact JSON while optional "cargo clippy" exits 1, (2) "D3NEXUS_WARM_SWEEP=0" is set with an old "target/custom-prof" dir present, and (3) a warm stamp records "sweep_status == 'skipped'"
When "_worktree_storage.warm_base()" and "bootstrap-seed" execute
Then run (1) writes "sweep_status == 'swept'" in "target/.d3nexus-warm.json" evicting stale hashes not in the succeeded required step, run (2) preserves "target/custom-prof" with "sweep_status == 'disabled'", and for run (3) "bootstrap-seed" prints a "WARM_SWEEP_WARNING=" line

Scenario: [QPBS-AR-03] [Tier C - Integration] sweep_stale_rust_profiles respects symlinks, nested .cargo-lock holders, criterion baselines, and running Rust processes without touching target/debug
Given a temporary Rust "target/" directory containing "target/debug" (old mtime), a symlinked "target/release" pointing outside, a locked "target/aarch64-apple-darwin/debug" holding an exclusive flock on a nested ".cargo-lock", an old "target/criterion" baseline dir, and an unlocked stale "target/custom-prof" (containing ".fingerprint" with mtime 20 days ago)
When "_worktree_storage.sweep_stale_rust_profiles()" executes
Then "target/debug", symlinked "target/release" (and its external target), nested-locked "target/aarch64-apple-darwin", and "target/criterion" are all untouched, while only unlocked stale "target/custom-prof" is removed

Scenario: [QPBS-FR-03] [Tier C - Integration] validate_flutter_quality run_capabilities fails closed with BLOCKED when scripts/ensure_bindings_flutter.sh exits non-zero
Given a temporary Flutter repository with an executable "scripts/ensure_bindings_flutter.sh" that prints an error to stderr and exits 1, and a test capability that would otherwise pass
When "validate_flutter_quality.run_capabilities()" executes
Then it aborts before running the test capability and returns "status == 'BLOCKED'" with blocker code "'ffi_bindings_preflight_failed'"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py::test_qpbs_hp_03_rust_profiles_ffi_bootstrap_and_multivalue_rfc` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rwc_rust_warm_sweep.py tests/test_rwc_rust_warm_cache.py tests/test_dwpc_dart_storage_and_bootstrap.py tests/test_asdl_sync_contracts_integration.py tests/test_v142_quality_providers.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/_worktree_storage.py skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py skills/sync-shared-contracts/resources/scripts/sync_contracts.py tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py && ruff format --check scripts/_worktree_storage.py skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py skills/sync-shared-contracts/resources/scripts/sync_contracts.py tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py && mypy scripts/_worktree_storage.py skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py skills/sync-shared-contracts/resources/scripts/sync_contracts.py tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py --ignore-missing-imports --follow-imports=silent && bash -n skills/dev-implementation/resources/scripts/bootstrap_worktree.sh && d3nexus check-doc skills/sync-shared-contracts/SKILL.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/qpbs-task-03.xml tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py` | exit 0; results build/test-results/qpbs-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/_worktree_storage.py:2053-2120, 2380-2556`, `LCD-2`)**:
  - `sweep_stale_rust_profiles(target_dir, *, max_age_days=14.0, dry_run=False, list_processes=None) -> SweepResult` checks live Rust processes referencing `target_dir` first, then iterates direct child entries of `target_dir` skipping `debug`, `criterion`, hidden entries (`name.startswith(".")`), symlinks, non-directories, and any directory containing neither `.cargo-lock` nor `.fingerprint` (at depth <= 2); for each candidate, tests non-blocking `flock` on every `.cargo-lock` up to depth 2 (`<cand>/.cargo-lock` and `<cand>/*/.cargo-lock`), computes max mtime across non-symlink files, and removes (or counts in `dry_run`) when `now - newest_mtime > max_age_days * 86400`.
  - In `_warm_locked`, append `stdout` to `succeeded_artifact_logs` only when `rc == 0`; if all required steps passed and `sweep_mode != "0"` (honoring `D3NEXUS_WARM_SWEEP=0` / `dry-run`), run `sweep_stale_rust_units(repo_root / "target", succeeded_artifact_logs, dry_run=sweep_mode == "dry-run")` and `sweep_stale_rust_profiles(repo_root / "target", dry_run=sweep_mode == "dry-run")`, recording `"sweep_status"`, `"sweep_detail"`, `"size_triggered_sha"` (when `target_bytes > max_target_gb * 1024**3`), and `"target_bytes"` in the warm stamp JSON.
  - In `maybe_trigger_warm_base`, read `D3NEXUS_WARM_TARGET_MAX_GB` (default `25.0`; `<= 0` disables the size trigger) and `D3NEXUS_WARM_MAX_AGE_DAYS` (default `7.0`); only trigger age re-warm when `isinstance(stamp.get("finished_at"), (int, float))` and `time.time() - finished_at > max_age_days * 86400`; when `max_target_gb > 0` and `stamp.get("size_triggered_sha") != head_sha` (single-fire hysteresis per SHA), compare `stamp.get("target_bytes")` against `max_target_gb * 1024**3` when present (avoiding synchronous full `target/` walks below threshold), falling back to a short-circuiting size walk only when `target_bytes` is absent from the stamp.
- **Source (`bootstrap_worktree.sh:530-561` & `validate_flutter_quality.py`)**:
  - Place the `scripts/ensure_bindings_flutter.sh` hook **after** the entire Dart/Melos `if/elif/else/fi` bootstrap block (so the CoW-seeded `.dart_tool` branch runs it too) and invoke `_restore_ide_title_before_exit` before exiting non-zero on failure; in `validate_flutter_quality.run_capabilities()` (and `--preflight`), fail closed with `"ffi_bindings_preflight_failed"` (`BLOCKED`) if it exits non-zero.
- **Source (`sync_contracts.py:3189, 3218` & `skills/sync-shared-contracts/SKILL.md:68-100`)**:
  - Change `--rfc` on `p_check` and `p_ack` to `action="extend", nargs="+"` so both `--rfc A B` and `--rfc A --rfc B` flatten to `["A", "B"]`.

## Definition of Done

- [x] `sweep_stale_rust_profiles`, partial-step sweep on optional failures, size/age triggers in `maybe_trigger_warm_base`, and `WARM_SWEEP_WARNING` in `bootstrap-seed`/`bootstrap_worktree.sh` pass all tests (V2, V3) — V2 exit 0 (5 passed), V3 exit 0 (75 passed)
- [x] `bootstrap_worktree.sh` and `validate_flutter_quality.py` invoke `scripts/ensure_bindings_flutter.sh` idempotently and fail closed on non-zero exit (V2, V3) — V2 exit 0 (5 passed), V3 exit 0 (75 passed), plus 16 downstream tests passed
- [x] `sync_contracts.py --rfc` accepts both multi-value and repeated flags and `SKILL.md` passes `d3nexus check-doc` (V2, V3, V4) — V2/V3 exit 0, V4 `d3nexus check-doc` exit 0 (0 findings)
- [x] `ruff check`, `ruff format --check`, `mypy`, and `bash -n` pass across all Allowed files (V4) — V4 exit 0 (0 ruff/mypy/bash findings)
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/qpbs-task-03.xml` (V5) — V5 exit 0 (5 passed), `check_bdd_traceability.py tests` 5/5 PASS

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/quality_providers_bootstrap_and_stage4_integration/task_02_pool_mounts_and_mobile_providers.md) (sequential edit of `validate_flutter_quality.py`).

## References & Rollback

- Reference HLD: [quality_providers_bootstrap_and_stage4_integration.md](../../epic/quality_providers_bootstrap_and_stage4_integration/quality_providers_bootstrap_and_stage4_integration.md)

# Verification and Gate Ledger Hardening Design Specification

- **Date**: 2026-12-16
- **Epic**: `verification_and_ledger_hardening`
- **Repository**: `ai-agent-tools` (`d3nexus`)
- **PIC**: trananh
- **Status**: Approved (Gate 1)
- **Prerequisite for**: `merged_red_team_review_consolidation` (Epic B + `ADR 0002`)

## Table of Contents

- [1. Problem Statement and Goals](#1-problem-statement-and-goals)
- [2. Architecture and Component Contracts](#2-architecture-and-component-contracts)
  - [2.1 Nested Built-In Proof Keep Globs](#21-nested-built-in-proof-keep-globs)
  - [2.2 Untracked Build Directory Handling in External Review Dirty Checks](#22-untracked-build-directory-handling-in-external-review-dirty-checks)
  - [2.3 Rust Proof Measurement Report Accuracy and Anonymization](#23-rust-proof-measurement-report-accuracy-and-anonymization)
  - [2.4 Pure Read-Only Gate Ledger Scanning and Shared UTC Timestamp Sorting](#24-pure-read-only-gate-ledger-scanning-and-shared-utc-timestamp-sorting)
  - [2.5 Per-Signal Hermetic Host Gate, Subprocess Reaping, and Regression Guard](#25-per-signal-hermetic-host-gate-subprocess-reaping-and-regression-guard)
  - [2.6 Critic Metadata Eligibility in Fast-Path Gate 4 Rebinding](#26-critic-metadata-eligibility-in-fast-path-gate-4-rebinding)
- [3. Data Flow and Error-Handling Invariants](#3-data-flow-and-error-handling-invariants)
- [4. Testing, Existing-Test Amendments, and Acceptance Criteria](#4-testing-existing-test-amendments-and-acceptance-criteria)
- [5. Risks and Dependencies](#5-risks-and-dependencies)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## 1. Problem Statement and Goals

Six post-merge follow-up items from [`verification_integrity`](../../../.devtool/epic/verification_integrity/verification_integrity.md) and [`project_charter_backpressure`](../../../.devtool/epic/project_charter_backpressure/project_charter_backpressure.md), together with one read-only sandbox regression uncovered during the [`2026-12-16-critic-consolidation-and-merged-review-ab-report.md`](../../../docs/reports/2026-12-16-critic-consolidation-and-merged-review-ab-report.md) benchmark (Case C2), currently affect verification soundness, gate-ledger consistency, and Gate 4 execution reliability:

1. **False-`PROVEN` verdicts on nested projects (`task_01`)**: Built-in `proof_keep_globs` containing `/` (`.cargo/config.toml`, `gradle/**`, `*.xcodeproj/**`) match only from the repository root, so reverting changes in nested mobile or workspace layouts (`android/gradle/...`, `ios/Runner.xcodeproj/...`, `crate/.cargo/config.toml`) breaks the revert build and misclassifies unproven tests as `PROVEN`.
2. **External review refusal on un-ignored `build/` directories (`task_02`)**: `run_external_review.py:status_lines()` runs `git status --porcelain` without `--untracked-files=all`, causing git to collapse an untracked `build/` directory holding only `build/quality/` or `build/reviews/` artifacts into `?? build/` and blocking reviews.
3. **Inaccurate field/input claims in the Rust proof measurement report (`task_03`)**: Two sentences in `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` overstate withheld input values and `null` semantics (`revert_compiling` is `[]`, and timed-out `*_exit` fields are `null`), and both measurement documents name a private workspace directly.
4. **Gate-ledger timestamp sort drift and read-only sandbox crash (`task_05` + Case C2 regression)**: `scripts/back_pressure.py:224` and `skills/check-tasks/resources/scripts/check_tasks.py:3009` sort timestamps lexicographically (`'Z' > '.' > '+'`) while `scripts/resume_context.py:541` sorts parsed UTC datetimes; meanwhile, `scripts/resume_context.py:1822-1828` (`scan_gate_ledger`) opens `.devtool/state/gate_ledger.jsonl` with `"a+"` and `fcntl.LOCK_EX`, crashing with `PermissionError` inside read-only `--sandbox` sessions.
5. **Host-gate signal cross-activation, orphan test helpers, and recursive `verify.sh` task rows (`task_06`, Observations `2419` and `2421`)**: Setting `D3NEXUS_HOST_MEMORY_GATE=4` alone disables the `VERIFY_SH_ACTIVE=1` exemption for *both* host-gate signals and re-enables `D3NEXUS_HOST_LOAD_MAX=1.0` inside `verify.sh`; `tests/test_gfhs_fast_path_and_runner.py` pops `PYTEST_CURRENT_TEST` without zeroing `D3NEXUS_HOST_*` and leaks orphan `run_web_peer.py` processes on timeout; `tests/test_ohk_docs_and_acceptance.py` truncates failing suite names; and task `REGRESSION` rows can invoke `scripts/verify.sh` without a design-time warning.
6. **Gate 4 fast-path rebind rejection on critic metadata (`task_07`, Observation `2421`)**: `verify_polyglot_registry.py` omits `critic_measurement.md`, `critic_review.json`, and `critic_design.json` from `_is_rebind_allowed_metadata_path`, invalidating certified Gate 4 receipts when post-convergence critic records or Gate 5 dispositions are committed.

**Goal**: Resolve all six items cleanly in a single hardening epic (`verification_and_ledger_hardening`) before starting Epic B (`merged_red_team_review_consolidation`), ensuring Gate 4, negative proof, review admission, and gate-ledger readers are deterministic and friction-free.

## 2. Architecture and Component Contracts

```mermaid
flowchart TD
    subgraph ProofAndReview["Negative Proof & Review Admission"]
        C1["2.1 _stack_lifecycle_registry.py<br/>Nested **/* built-in proof_keep_globs"]
        C2["2.2 run_external_review.py<br/>git status --porcelain -z -uall"]
        C3["2.3 Rust Proof Reports<br/>Accurate []/null prose & anonymization"]
    end

    subgraph GateLedger["Gate Ledger Read & UTC Ordering"]
        C4A["2.4a resume_context.py<br/>Read-only in-memory scan_gate_ledger + shared UTC key"]
        C4B["2.4b back_pressure.py<br/>Shared UTC sort + fail-closed invalid timestamp"]
        C4C["2.4c check_tasks.py<br/>Shared UTC sort key"]
        C4A --> C4B
        C4A --> C4C
    end

    subgraph QualityInfra["Host Gate, Contract Guard & Receipt Rebind"]
        C5A["2.5a _host_heavy_semaphore.py<br/>Independent per-signal hermetic exemption"]
        C5B["2.5b test_gfhs_* & test_ohk_*<br/>D3NEXUS_HOST_*=0, child reaping, FAIL-suite lines"]
        C5C["2.5c check_task_contract.py & check_epic_readiness.py<br/>WARN on REGRESSION rows invoking verify.sh"]
        C6["2.6 verify_polyglot_registry.py<br/>Allow critic_measurement.md & critic_*.json in rebind"]
    end
```

### 2.1 Nested Built-In Proof Keep Globs

- **Target**: [`skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`](../../../skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py) (`BUILTIN_STACKS`), [`CHANGELOG.md`](../../../CHANGELOG.md), and [`tests/test_vint_registry_signals.py`](../../../tests/test_vint_registry_signals.py).
- **Contract**:
  - Update the three slash-containing built-in `proof_keep_globs` entries to use `**/` prefixes (supported at zero or more directory levels by `_glob_to_regex` via `(?:.*/)?`):
    - Rust: `".cargo/config.toml"` becomes `"**/.cargo/config.toml"` (matches both `.cargo/config.toml` and `crate/.cargo/config.toml`).
    - Android: `"gradle/**"` becomes `"**/gradle/**"` (matches both `gradle/libs.versions.toml` and `android/gradle/libs.versions.toml`).
    - iOS: `"*.xcodeproj/**"` becomes `"**/*.xcodeproj/**"` (matches both `Runner.xcodeproj/project.pbxproj` and `ios/Runner.xcodeproj/project.pbxproj`).
  - Keep `is_proof_kept_path(rel_path, globs)` unchanged: slash-less globs match basenames at any depth, and slash-containing globs match normalized repository-relative paths, preserving explicit root-anchored semantics for custom project manifest overrides (e.g., `"apps/web/package.json"`).

### 2.2 Untracked Build Directory Handling in External Review Dirty Checks

- **Target**: [`skills/dev-implementation/resources/scripts/run_external_review.py`](../../../skills/dev-implementation/resources/scripts/run_external_review.py) (`status_lines()`).
- **Contract**:
  - Replace `git_run(root, "status", "--porcelain")` with `git_run(root, "status", "--porcelain", "-z", "--untracked-files=all")`, matching `prove_epic_tests.py` and `verify_polyglot_registry.py`.
  - Parse NUL-delimited entries (`XY <path>\0`, plus origin `<orig_path>\0` when `"R" in status or "C" in status`). An entry is skipped only when *every* path associated with that status record (both destination and origin for renames/copies) is either under `("build/reviews", "build/quality", ".devtool/logs")` or accepted by `bookkeeping.is_bookkeeping_path(path, active_epic)`.
  - Re-emit non-exempt entries in canonical `f"{status} {path}"` form so downstream `blocking_changes()` (`.vscode/settings.json` title-only check at `line[3:]`) and `tree_changes()` continue operating without signature drift.
  - **Fail-closed invariant**: An untracked `build/quality/gate4_receipt.json` or `build/reviews/run.raw.log` in a repository without `.gitignore` passes cleanly, whereas any non-exempt untracked file inside `build/` (such as `build/rogue.txt` or `build/dist/app.js`) still appears as `?? build/rogue.txt` and blocks review admission.

### 2.3 Rust Proof Measurement Report Accuracy and Anonymization

- **Target**: [`docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`](../../../docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md) and [`.devtool/epic/verification_integrity/rust_proof_measurement.md`](../../../.devtool/epic/verification_integrity/rust_proof_measurement.md).
- **Contract**:
  - Anonymize `- **Measured repository**: D3Nexus (a private Rust workspace)` to `- **Measured repository**: a private Rust workspace` in both documents.
  - In `2026-12-13-verification-integrity-rust-proof-measurement.md`:
    1. Replace the inaccurate claim `"the report names them and never gives their values"` with an exact statement that the report withholds the filesystem path `VINT_RUST_REPO` while stating the test command (`VINT_RUST_TEST_CMD`) and the merge base resolved from `VINT_RUST_BASE`.
    2. Replace the inaccurate blanket rule `"a field that belongs to a run that did not happen is null"` and the `control_exit` / `revert_exit` row notes so they match `prove_epic_tests.py`: `revert_compiling` is an empty list `[]` when no revert run was made, scalar timing/exit fields of an unexecuted revert run are `null`, and `control_exit` / `revert_exit` are also `null` when their run timed out.
  - Do not modify `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json`.

### 2.4 Pure Read-Only Gate Ledger Scanning and Shared UTC Timestamp Sorting

- **Target**: [`scripts/resume_context.py`](../../../scripts/resume_context.py), [`scripts/back_pressure.py`](../../../scripts/back_pressure.py), and [`skills/check-tasks/resources/scripts/check_tasks.py`](../../../skills/check-tasks/resources/scripts/check_tasks.py).
- **Contract**:
  1. **Pure read-only `scan_gate_ledger(root, epic_slug=None)`**:
     - Remove `hydrate_gate_ledger_jsonl_if_needed(devtool_dir)` and `gate_ledger_lock(devtool_dir)` (`open("a+")` + `LOCK_EX`) from `scan_gate_ledger`.
     - Read `.devtool/state/gate_ledger.jsonl` (when present) via `open("r", encoding="utf-8")`, attempting a non-mutating shared advisory lock `fcntl.flock(fh.fileno(), fcntl.LOCK_SH)` inside `contextlib.suppress(OSError)` so read-only filesystems and `--sandbox` processes never fail with `PermissionError` and never create `.devtool/state/` or `gate_ledger.jsonl`.
     - Read `.devtool/GATE_LEDGER.md` (when present) via `parse_gate_ledger_markdown(md_path)` without hydrating disk state, merge JSONL entries first followed by any missing Markdown entries (deduplicated by `_gate_entry_key`), and sort via `_dedup_and_sort_gate_entries`.
     - Retain `hydrate_gate_ledger_jsonl_if_needed` under exclusive `gate_ledger_lock` on all write/render paths (`record_gate_approval`, `revoke_gate_approval`, `render_gate_ledger_markdown`, `_append_gate_entry_jsonl_only`, and `LifecycleRunner._sync_gate_ledger_fallback`).
  2. **Shared UTC chronological timestamp sort helper**:
     - Expose `gate_entry_utc_sort_key(entry)` (and `parse_gate_timestamp_utc(raw) -> datetime | None` delegating to `_state_envelope._parse_iso_datetime`) from `scripts/resume_context.py`.
     - In `scripts/back_pressure.py`: validate timestamps across merged ledger entries with `resume_context.parse_gate_timestamp_utc(entry.get("timestamp"))`; **fail closed by raising `_BackPressureError`** (`exit 2`, `status=stop`) if any entry carries a missing or unparsable ISO-8601 timestamp (preserving `PCB-FR-04`), and sort `merged` using the parsed UTC `datetime` so `2026-12-14T10:00:00Z` sorts chronologically *before* `2026-12-14T10:00:00.500000+00:00` and non-UTC offsets (`+07:00`) normalize to UTC.
     - In `skills/check-tasks/resources/scripts/check_tasks.py` (`parse_gate_ledger_entries`): sort `merged` using `(_gate_utc_sort_key(e), int(e.get("gate", 0)))` backed by `_load_state_envelope()._parse_iso_datetime` (falling back gracefully on malformed historical rows without crashing the dashboard).

### 2.5 Per-Signal Hermetic Host Gate, Subprocess Reaping, and Regression Guard

- **Target**:
  - [`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`](../../../skills/quality_check/resources/scripts/_host_heavy_semaphore.py) and [`skills/quality_check/references/gate4-speed-guide.md`](../../../skills/quality_check/references/gate4-speed-guide.md)
  - [`tests/test_gfhs_fast_path_and_runner.py`](../../../tests/test_gfhs_fast_path_and_runner.py) and [`tests/test_ohk_docs_and_acceptance.py`](../../../tests/test_ohk_docs_and_acceptance.py)
  - [`skills/dev-implementation/resources/scripts/check_task_contract.py`](../../../skills/dev-implementation/resources/scripts/check_task_contract.py) and [`skills/dev-implementation/resources/scripts/check_epic_readiness.py`](../../../skills/dev-implementation/resources/scripts/check_epic_readiness.py)
- **Contract**:
  1. **Independent per-signal hermetic exemption (`_host_heavy_semaphore.py`)**:
     - Under `hermetic` (`VERIFY_SH_ACTIVE == "1"` or `bool(PYTEST_CURRENT_TEST)`), default `D3NEXUS_HOST_LOAD_MAX` to `0.0` unless `D3NEXUS_HOST_LOAD_MAX` itself is explicitly set in `active_env`, and default `D3NEXUS_HOST_MEMORY_GATE` to `0` unless `D3NEXUS_HOST_MEMORY_GATE` itself is explicitly set in `active_env`.
     - Setting `D3NEXUS_HOST_MEMORY_GATE=4` inside `VERIFY_SH_ACTIVE=1` therefore produces `HostLoadGate(max_load_ratio=0.0, memory_level=4, ...)` (keeping `test_ghc_ar_01` green while leaving the CPU load gate disabled across `verify.sh`'s parallel workers). Update `gate4-speed-guide.md` to document per-signal override independence under `VERIFY_SH_ACTIVE=1` / pytest.
  2. **Deterministic slot-test environment & child reaping (`tests/test_gfhs_fast_path_and_runner.py`)**:
     - In `_run_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat` and `_run_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock` (which pop `PYTEST_CURRENT_TEST` to test heavy-slot `fcntl.flock` queuing), set `"D3NEXUS_HOST_LOAD_MAX": "0"` and `"D3NEXUS_HOST_MEMORY_GATE": "0"` in the spawned subprocess environments so workstation load or macOS level-2 memory warnings never starve slot-serialization tests when run standalone via `pytest`.
     - Wrap `holder`, `p_poly`, and `p_web` lifecycles in `try/finally` cleanup blocks that `kill()` and `wait()` any still-running child subprocess on timeout or failure, eliminating orphan `run_web_peer.py` processes.
  3. **Failing-suite extraction (`tests/test_ohk_docs_and_acceptance.py`)**:
     - In `_assert_verify_sh_passes`, extract lines reporting failing suites or failed sections (e.g., lines matching `^\s*(?:FAIL\b|not ok\b|❌)` in `proc.stdout`) and prepend them before `tail_out` when `proc.returncode != 0`.
  4. **Design-time `verify.sh` warning on task `Verification` rows (`check_task_contract.py` & `check_epic_readiness.py`)**:
     - In `check_task_contract.py` (active when `design and not allow_hist`), inspect `RED`, `GREEN`, and `REGRESSION` rows: emit a non-blocking `check.warnings` diagnostic (`warning: <stem>:<row.id>: ... invokes scripts/verify.sh ...`) whenever (a) the row command directly invokes `scripts/verify.sh` without setting `VERIFY_SH_ACTIVE=1`, or (b) the row targets an existing repository test file whose source contains `scripts/verify.sh` (such as `tests/test_ohk_docs_and_acceptance.py`) without `VERIFY_SH_ACTIVE=1` in the row command.
     - In `check_epic_readiness.py`, surface matching `scripts/verify.sh` warning lines from `check_task_contract.py --design` `stderr` as `Finding("R1", "WARN", ...)` so Role 2.1 and Role 1.0 see the warning before Gate 2 without breaking `0 WARN` expectations on unrelated missing-PATH executables.

### 2.6 Critic Metadata Eligibility in Fast-Path Gate 4 Rebinding

- **Target**: [`skills/quality_check/resources/scripts/verify_polyglot_registry.py`](../../../skills/quality_check/resources/scripts/verify_polyglot_registry.py) (`REBIND_ALLOWED_METADATA_PATTERNS` and `_is_rebind_allowed_metadata_path`).
- **Contract**:
  - Add `.devtool/epic/<slug>/critic_measurement.md`, `.devtool/epic/<slug>/critic_review.json`, and `.devtool/epic/<slug>/critic_design.json` to `REBIND_ALLOWED_METADATA_PATTERNS` and `_is_rebind_allowed_metadata_path(rel_path)`.
  - Keep all contract, grading, and task-definition artifacts (`<epic_dir>.md`, `*-design.md`, `bdd_scenarios.md`, `task_*.md`, `handoff.md`, `manual_smoke_checklist.md`, `.devtool/features/**`, `docs/superpowers/**`) returning `False` (`REBIND_INELIGIBLE`).

## 3. Data Flow and Error-Handling Invariants

1. **Zero silent fail-open in `back_pressure.py`**: While `resume_context.scan_gate_ledger` and `check_tasks.parse_gate_ledger_entries` tolerate malformed historical timestamps by sorting them into a deterministic fallback bucket, `back_pressure.awaiting_epics` MUST treat unparsable timestamps as a corrupt ledger (`_BackPressureError` -> `status=stop`, exit code `2`), preserving `PCB-FR-04`.
2. **Zero filesystem mutation on read-only CLI paths**: Running `resume_context.py` in read-only harvest mode or `--check-gate` against a directory with `0o555` (`r-xr-xr-x`) permissions on `.devtool/` and `.devtool/state/` (and `0o444` on `gate_ledger.jsonl` / `GATE_LEDGER.md`) MUST exit `0` without raising `PermissionError` or creating any file.
3. **Fail-closed untracked file detection**: `run_external_review.py:status_lines()` with `-z --untracked-files=all` MUST reject any untracked file outside exempt prefixes, including files with spaces, quotes, non-ASCII characters, or git rename/copy pairs where one side lies outside exempt paths.

## 4. Testing, Existing-Test Amendments, and Acceptance Criteria

Per `verification_integrity` existing-test lock governance, tasks modifying pre-existing test files MUST declare explicit `(amend: <reason>)` justifications in `Allowed files`:

- `tests/test_vint_registry_signals.py (amend: update pinned BUILTIN_STACKS proof_keep_globs for **/.cargo/config.toml, **/gradle/**, and **/*.xcodeproj/**)`
- `tests/test_gfhs_fast_path_and_runner.py (amend: zero D3NEXUS_HOST_* in heavy-slot queuing subprocesses, reap child processes in try/finally, and cover critic metadata rebind patterns)`
- `tests/test_ohk_docs_and_acceptance.py (amend: surface failing verify.sh suite lines ahead of truncated stdout tail)`

**Acceptance Criteria**:
1. Built-in `proof_keep_globs` keep `android/gradle/libs.versions.toml`, `ios/Runner.xcodeproj/project.pbxproj`, and `crate/.cargo/config.toml` (as well as root-level equivalents) during `proof_revert.compute_revert_set`, while custom root-anchored slash globs in project manifests remain root-scoped.
2. `run_external_review.py:blocking_changes()` returns `[]` on a repository with an un-ignored, wholly untracked `build/quality/gate4_receipt.json` and `build/reviews/attempt.raw.log`, and returns non-empty when `build/untracked.txt` is present.
3. Both Rust proof measurement Markdown files pass `check_document.py`, anonymize the repository name to `a private Rust workspace`, and accurately state `[]` vs `null` and input value disclosures without altering `evidence/rust_proof_measure.json`.
4. `resume_context.scan_gate_ledger`, `back_pressure.awaiting_epics`, and `check_tasks.parse_gate_ledger_entries` agree on chronological ordering across mixed `Z`, fractional `+00:00`, and `+07:00` approval/revocation timestamps; `scan_gate_ledger` succeeds on a `0o444`/`0o555` read-only `.devtool/state` tree without writing disk files; `back_pressure` exits `2` (`stop`) on unparsable timestamps.
5. `resolve_host_load_gate({"VERIFY_SH_ACTIVE": "1", "D3NEXUS_HOST_MEMORY_GATE": "4"})` returns `max_load_ratio == 0.0` and `memory_level == 4`; `test_gfhs_st_04` and `test_gfhs_ar_02` pass even when ambient `D3NEXUS_HOST_LOAD_MAX=0.01` / `D3NEXUS_HOST_MEMORY_GATE=2` are set in the parent environment and leave zero orphan `run_web_peer.py` processes on forced timeout; `check_task_contract.py --design` and `check_epic_readiness.py` warn on `REGRESSION` rows invoking `scripts/verify.sh` without `VERIFY_SH_ACTIVE=1`.
6. `verify_polyglot_registry.py --rebind-if-code-unchanged` succeeds when only `.devtool/epic/<slug>/critic_measurement.md`, `critic_review.json`, or `critic_design.json` changed since `verified_code_sha`, and continues rejecting `task_*.md`, `bdd_scenarios.md`, `<epic_dir>.md`, and `*-design.md` edits.

## 5. Risks and Dependencies

- **Charter load-bearing classification (`R10`)**: Touching `skills/quality_check/references/gate4-speed-guide.md` matches `behaviour_doc_paths` (`skills/**/*.md`), not `load_bearing_paths`, and none of the six components require editing `rules/**`, `.agents/**`, `hooks/**`, or `scripts/verify.sh` (unless a new standalone test suite is registered in `scripts/verify.sh`, which would trigger `R10` `review_tier: "full"` on that registration task — extending existing registered test suites or registering one dedicated integration suite with `review_tier: "full"` will be evaluated in Stage 2).
- **Sequencing with Epic B**: Landing this epic first ensures `verify.sh` host-gate isolation, untracked `build/` review checks, read-only sandbox `resume_context.py` calls, and critic-metadata rebinding are active before Epic B (`merged_red_team_review_consolidation`) executes its lifecycle gates.

## Shared Contract Warnings

No `shared-contracts/` directory or cross-repository wire/API/FFI schema exists in `ai-agent-tools`. Zero contract warnings apply.

## Non-Goals

- Consolidating standalone `--kind critic` into Principal Review and Cross-Model Review or authoring `ADR 0002` (deferred to Epic B: `merged_red_team_review_consolidation`).
- Adding weekly quota reset timestamps or per-gate quota telemetry to `dev_config.py quota-check` (`Observation 2418`, kept in the observation backlog).
- Refactoring gate-ledger storage into a brand-new standalone module outside `scripts/resume_context.py`, `scripts/back_pressure.py`, and `skills/check-tasks/resources/scripts/check_tasks.py`.

## Shipped Announcement

Negative-test proofs now preserve nested mobile and workspace build configurations automatically, preventing broken revert builds from producing false proof passes in monorepos and multi-platform apps. External code and design reviews start cleanly in repositories that do not ignore their build output folder, and read-only sandbox reviewers can query the gate approval ledger without permission crashes or chronological ordering mismatches across timezones. Workstation memory-pressure overrides no longer re-enable CPU load throttling inside parallel self-test runs, orphan helper processes are reaped cleanly on timeout, task authors receive an early design warning before embedding full kit verification runs inside task-level regression checks, and post-review measurement notes rebind to certified quality receipts in under two seconds.

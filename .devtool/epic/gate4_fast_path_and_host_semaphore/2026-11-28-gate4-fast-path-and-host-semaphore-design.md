# Gate 4 Code-Tree Equivalence Fast-Path and Host Heavy-Capability Semaphore Design Spec

- **Date**: 2026-11-28
- **Topic / Epic Slug**: `gate4_fast_path_and_host_semaphore`
- **PIC**: `tess`
- **Status**: Approved (Gate 1)
- **Target Runtime**: Python 3.11+ standard library across `d3nexus` (`ai-agent-tools`)

## Table of Contents

- [1 Problem Statement and Goals](#1-problem-statement-and-goals)
- [2 Shared Contract Warnings](#2-shared-contract-warnings)
- [3 Alternatives Considered and Architectural Decision](#3-alternatives-considered-and-architectural-decision)
- [4 Component Design](#4-component-design)
- [5 Data Flow and Error Handling](#5-data-flow-and-error-handling)
- [6 Testing Strategy and Acceptance Criteria](#6-testing-strategy-and-acceptance-criteria)
- [7 Dependencies Risks and Scope Boundaries](#7-dependencies-risks-and-scope-boundaries)

## 1 Problem Statement and Goals

Across multi-repository polyglot execution (`D3Nexus`, `lyrics-sync`, `nexus`, `android_digital_wallet`, and `ios_digital_wallet`), three operational bottlenecks remain open in the observation backlog (`#0021`/`#2028`, `#0026`, and `#2035`):

1. **Redundant Full Gate 4 Reruns on Metadata-Only Commits (`#0021`, `#2028`)**:
   - At the end of Stage 3, a fresh `gate4-verifier` executes full Gate 4 (`@quality_check --profile epic`, `238–242s` on polyglot repos) on `SHA_1` and writes `build/quality/gate4_receipt.json`.
   - Immediately afterward, `run_external_review.py run` writes `.devtool/epic/<epic_dir>/review_results.md` and commits `[EPIC_NAME] Record cross-model review round 1` (`SHA_2`). Even when Round 1 returns `AUTO_PASS_CLEAN` (`0` code/test changes — 100% of `SHA_1..SHA_2` touches `.devtool/`), [lifecycle_runner.py](../../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py) (`step_cross_model_review`) and [dev-implementation/SKILL.md](../../../skills/dev-implementation/SKILL.md) re-execute full Gate 4 on `SHA_2`.
   - In addition, prose in [cross-model-review/SKILL.md](../../../skills/cross-model-review/SKILL.md) (`After every fix a fresh gate4-verifier reruns Gate 4 in full`) contradicts its own `FINAL GATE ONLY` Tier 1 rule, and prose in [finishing-a-development-branch/SKILL.md](../../../skills/finishing-a-development-branch/SKILL.md) and [dev-lifecycle/SKILL.md](../../../skills/dev-lifecycle/SKILL.md) unconditionally mentions running `Test All once` at Step 5 despite `verify-tier == noop` already authorizing `gate4_receipt.json` reuse when only archival `.devtool/`/`docs/` commits were added.
2. **Cross-Repository Heavy-Capability CPU Starvation and Linear Wave Estimation (`#0026`)**:
   - When multiple repositories execute `verify_polyglot_registry.py --profile epic --execute` concurrently on one host (`cargo llvm-cov` + `pytest -n 4 --cov` + `node --test` + Playwright + Gradle/SwiftPM), host 1-minute CPU load exceeds `90`, starving wall-clock latency assertions and real-timer browser/JS ramps even when all functional logic is sound.
   - Meanwhile, [estimate_heartbeat.py](../../../scripts/estimate_heartbeat.py) computes wave workload duration by summing `PER_TASK_SEC * resolved_tasks` linearly rather than accounting for concurrent 2-slot worker pool execution via `max()` per slot batch.
3. **Ephemeral `.vscode/settings.json` Fingerprint and Review Discard Friction (`#2035`)**:
   - Calling [resume_context.py](../../../scripts/resume_context.py) inside an ephemeral `-slot-<N>` pool worktree mutates tracked `.vscode/settings.json` (`window.title`), invalidating `check_task_contract.py` verification fingerprints prior to `finalize-slot`.
   - During `run_external_review.py`, a concurrent session hook updating only `"window.title"` inside `.vscode/settings.json` causes [run_external_review.py](../../../skills/dev-implementation/resources/scripts/run_external_review.py) to discard a clean `PASS` review round as `discarded: tree modified (.vscode/settings.json)` — and if `.vscode/settings.json` were left dirty on disk, Unit 1's clean tracked working-tree gate (`git status --porcelain -uno` empty) would fail closed immediately afterward.

### Goals

- Eliminate redundant full Gate 4 executions (`240s` -> `< 2s`) after `AUTO_PASS_CLEAN` Cross-Model Review commits and during `verify-tier == noop` Stage 4 finishes while requiring `gate4_complete=True` (`--mark-gate4-complete`), unchanged `(base_sha, merge_base_sha)`, and 100% cryptographic non-drift guarantees on all paths outside `REBIND_ALLOWED_METADATA_PATTERNS` (preserving `bdd_scenarios.md`, `<epic_dir>.md`, and `task_*.md` inside `code_tree_sha`).
- Bound concurrent heavy test/coverage/architecture capabilities across all repositories on a single host using a stdlib `fcntl.flock` slot semaphore (`K = 2` default, `D3NEXUS_HEAVY_SLOT_HELD_DIR` lock-dir-scoped re-entrancy, zero daemon, live heartbeats, signal-safe) while letting fast static checks run immediately without waiting.
- Upgrade `estimate_heartbeat.py` to model parallel worker-slot batches via `max()` across concurrent tasks in a wave.
- Prevent `window.title` updates in `.vscode/settings.json` from dirtying `-slot-<N>` worktrees, and **mandatorily restore `before_vscode_settings`** after benign `"window.title"`-only mutations across all 5 review execution sites in `run_external_review.py` using lossless `decimal.Decimal` JSON comparison so `git status --porcelain -uall` stays clean for Unit 1 fast-path re-binding.

## 2 Shared Contract Warnings

- `shared-contracts/` is absent at the `ai-agent-tools` repository root (`sync_contracts.py` check: clean / not applicable).
- All changes to `.agents/quality/check_quality.json` (`host_heavy_concurrency`), `.agents/quality/<stack>-quality.json` (`heavy_capabilities`), and `build/quality/gate4_receipt.json` (`verified_code_sha`, `code_tree_sha`, `rebound_from_sha`) are strictly additive and backward-compatible with `d3nexus v1.36.0` manifests across all 5 downstream repositories.

## 3 Alternatives Considered and Architectural Decision

| Approach | Summary | Pros | Cons | Decision |
| :--- | :--- | :--- | :--- | :--- |
| **Approach A (Selected)** | Receipt-backed `code_tree_sha` + `verified_code_sha` re-binding (`< 2s`) paired with `fcntl.flock` slot files (`~/.d3nexus/locks/heavy_quality_slot_1..K.lock`, `K=2` default, `0.25s` heartbeat-preserving poll) and mandatory `.vscode/settings.json` `before_vscode_settings` restoration. | Zero external dependencies, kernel-guaranteed lock release on `SIGKILL`, preserves live `quality_active.json` heartbeats while queued, keeps working tree clean for immediate fast-path receipt re-binding, and works identically in autonomous and interactive modes. | Slot acquisition under heavy contention (>2 waiters) is near-FIFO (`250ms` polling jitter), which is negligible for multi-minute test suites. | **Selected** |
| **Approach B** | Ad-hoc `git diff` checks without receipt metadata + atomic `mkdir` lock directories. | Simple implementation. | `mkdir` locks leak stale directories on `SIGKILL`/power loss and require fragile PID-reuse heuristics. | Rejected |
| **Approach C** | Persistent local Unix domain socket coordinator daemon scheduling jobs by live `os.getloadavg()`. | Exact FIFO ordering and dynamic load-average throttling. | Introduces daemon lifecycle management, startup races, and socket cleanup complexity disproportionate to workstation needs. | Rejected |

## 4 Component Design

```mermaid
flowchart TD
    subgraph FastPath["Unit 1: Code-Tree Equivalence Fast-Path"]
        R1["verify_polyglot_registry.py\nwrites gate4_receipt.json\n(repository_sha + verified_code_sha + code_tree_sha)"] --> CMR["Cross-Model Review\nrestores benign window.title & commits review_results.md"]
        CMR --> REBIND["rebind-receipt / lifecycle_runner.py\nverifies code_tree_sha unchanged + clean tree\n+ run_external_review.py check + audit_epic.py"]
        REBIND -->|"Unchanged (<2s)"| G5["Re-bind receipt to HEAD\nand advance to Stage 4 noop Finish"]
        REBIND -->|"Code/test changed"| FULL["Dispatch fresh gate4-verifier\nfor full Gate 4"]
    end

    subgraph Semaphore["Unit 2: Host Heavy-Capability Semaphore (K=2)"]
        CAP["Provider Capability Runner\n(verify_polyglot_registry.py & validate_web_quality.py)"] --> KIND{"Heavy capability?\n(coverage, diff_coverage, test,\ntest_unit, test_e2e, acceptance, wasm, ffi)"}
        KIND -->|"No (Static Check)"| IMM["Execute immediately (0s wait)"]
        KIND -->|"Yes"| LOCK["Acquire fcntl.flock on\n~/.d3nexus/locks/heavy_quality_slot_1..K.lock\n(0.25s poll + live heartbeat + SIGINT/SIGTERM)"]
        LOCK --> RUN["Execute heavy subprocess &\nrelease flock in finally"]
    end
```

### 4.1 Unit 1 — Receipt-Backed Code-Tree Equivalence Fast-Path (`#0021`, `#2028`)

- **Receipt Schema Extension (`skills/quality_check/resources/scripts/verify_polyglot_registry.py`)**:
  - Add deterministic helper `compute_code_tree_fingerprint(repo_root: Path, ref: str = "HEAD") -> str` that hashes the git tree state of all tracked paths except permitted review/ledger/docs metadata paths (`REBIND_ALLOWED_METADATA_PATTERNS`: `.devtool/epic/*/review_results.md`, `.devtool/epic/*/principal_review.md`, `.devtool/epic/*/fix_plan_round*.md`, `.devtool/GATE_LEDGER.md`, `.devtool/PROJECT_LEDGER.md`, `.devtool/state/**`, `.devtool/logs/**`, and `docs/**` excluding `docs/superpowers/**`). Epic execution and grading inputs (`bdd_scenarios.md`, `<epic_dir>.md`, `task_*.md`) remain **included** inside `code_tree_sha` so any scenario or verification-table amendment invalidates fast-path re-binding and forces full Gate 4 checks.
  - When `verify_polyglot_registry.py` writes `build/quality/gate4_receipt.json` on provider `PASS` (`epic`/`release`), include:
    - `"repository_sha"`: `<HEAD>`
    - `"verified_code_sha"`: `<HEAD>`
    - `"code_tree_sha"`: `<64-hex SHA-256>`
    - `"base_sha"`: resolved commit of `<base_ref>` (`git rev-parse --verify <base_ref>^{commit}`)
    - `"merge_base_sha"`: resolved merge-base (`git merge-base <base_ref> <HEAD>`)
    - `"gate4_complete"`: `False` (provider aggregation alone does NOT certify complete Gate 4 acceptance)
  - Add `--mark-gate4-complete` CLI flag (and `mark_gate4_complete_on_receipt(repo_root, sha, base_ref)`) invoked by `gate4-verifier` / `lifecycle_runner.py::run_gate4()` **only after** `audit_epic.py`, HLD `Integration results:`, `check_bdd_traceability.py tests --results`, clean `git status --porcelain -uall`, and provider `gate4_receipt.json` (`repository_sha == HEAD`) have ALL passed on `HEAD`, setting `"gate4_complete": True` and `"gate4_completed_at": <timestamp>`.
  - Add CLI sub-mode / flag `--rebind-if-code-unchanged` on `verify_polyglot_registry.py` (and callable Python helper `rebind_gate4_receipt_if_code_unchanged(repo_root, profile, base_ref)`):
    1. Verifies `build/quality/gate4_receipt.json` exists, has `status == "PASS"` AND **`gate4_complete is True`**, matches `profile` and `base_ref`, matches current resolved `base_sha` and `merge_base_sha` (rejecting re-binding if `base_ref` moved or changed comparison target), and has a valid `verified_code_sha` ancestor of `HEAD`.
    2. Verifies full working-tree cleanliness (`git status --porcelain -uall` empty after excluding `.devtool/state/` runtime heartbeats, so non-ignored untracked inputs such as an untracked `tests/test_rogue.py` are rejected fail-closed), verifies every path in `git diff --name-only <verified_code_sha>..HEAD` matches `REBIND_ALLOWED_METADATA_PATTERNS` (rejecting any edit to `bdd_scenarios.md`, `<epic_dir>.md`, or `task_*.md`), AND verifies `compute_code_tree_fingerprint(repo_root, "HEAD") == receipt["code_tree_sha"]`.
    3. Atomically updates `gate4_receipt.json` with `"repository_sha": <HEAD>`, `"rebound_from_sha": receipt["repository_sha"]`, preserving `"verified_code_sha"`, `"code_tree_sha"`, `"base_sha"`, `"merge_base_sha"`, and `"gate4_complete": True`; exits `0` on fast-path re-bind, or exits `1` (`REBIND_INELIGIBLE: <reason>`) without mutating the receipt when full Gate 4 is required.
- **Orchestrator & Runner Integration (`lifecycle_runner.py` & Lifecycle Docs)**:
  - In `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`run_gate4` and `step_cross_model_review`), stamp `mark_gate4_complete_on_receipt` upon full Gate 4 `PASS`, and when `action == "AUTO_PASS_CLEAN"` (or after `AUTO_PASS_FINAL_MINOR_SWEEP` if only permitted review/ledger/docs metadata changed since `verified_code_sha`): run `run_external_review.py check` + `audit_epic.py` + `rebind_gate4_receipt_if_code_unchanged(...)`; when all three pass, record `--gate 4` for `HEAD` and transition directly to `StageName.AWAITING_FINISH` without calling `self.run_gate4()`. Fall back to full `self.run_gate4()` whenever ineligible.
  - Synchronize [dev-implementation/SKILL.md](../../../skills/dev-implementation/SKILL.md), [cross-model-review/SKILL.md](../../../skills/cross-model-review/SKILL.md) (removing contradictory line 90), [review-triage.md](../../../skills/cross-model-review/references/review-triage.md), [finishing-a-development-branch/SKILL.md](../../../skills/finishing-a-development-branch/SKILL.md) (aligning Step 1 line 50 with Step 5 `verify-tier == noop` line 198), [dev-lifecycle/SKILL.md](../../../skills/dev-lifecycle/SKILL.md) (line 26), [governance-checklists.md](../../../skills/dev-lifecycle/references/governance-checklists.md) (`L22, L28`), [orchestration-roles.md](../../../skills/dev-lifecycle/references/orchestration-roles.md) (`L96`), and [CRITICAL_RULES.md](../../../rules/CRITICAL_RULES.md) (`L41`) so interactive and autonomous flows define the exact same receipt-rebind eligibility exception.

### 4.2 Unit 2 — Host Heavy-Capability Semaphore (`K=2`) and Parallel Wave Estimator (`#0026`)

- **Shared Host Semaphore Module (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`)**:
  - Default heavy capability set: `{"coverage", "diff_coverage", "test", "test_unit", "test_e2e", "acceptance", "wasm", "ffi"}` (overridable per provider manifest via optional `"heavy_capabilities": ["..."]` validated in `_provider_manifest_common.py` and the 6 `*-quality.schema.json` files; `.agents/quality/python-quality.json` in `ai-agent-tools` declares `"heavy_capabilities": ["test", "architecture"]` so `scripts/verify.sh` under `architecture` also acquires a host slot).
  - Slot count & nested-reentrancy resolution (`resolve_heavy_slot_count`):
    1. Lock-directory-scoped nested re-entrancy bypass: when an outer process acquires a slot inside `resolved_lock_dir`, `verify_polyglot_registry.py` and `validate_web_quality.py` export `D3NEXUS_HEAVY_SLOT_HELD_DIR = str(resolved_lock_dir.resolve())` in the child subprocess `env`. In `resolve_heavy_slot_count()`, if `active_env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR")` matches `str(effective_lock_dir.resolve())`, return `0` immediately — preventing nested self-deadlock at `K=1` whether `D3NEXUS_LOCK_DIR` is defaulted or explicitly set, while still locking when an inner test targets a distinct `D3NEXUS_LOCK_DIR`. Likewise, under `PYTEST_CURRENT_TEST` or `VERIFY_SH_ACTIVE == "1"` when neither `D3NEXUS_LOCK_DIR`, `D3NEXUS_HEAVY_QUALITY_SLOTS`, nor `registry_data["host_heavy_concurrency"]` is explicitly set, return `0` so existing pytest suites stay isolated from live host locks.
    2. `D3NEXUS_HEAVY_QUALITY_SLOTS` environment variable (integer; `<= 0` disables locking for isolated unit tests or explicit opt-out).
    3. Optional `"host_heavy_concurrency"` integer (`>= 0`) in `.agents/quality/check_quality.json` (validated in `validate_quality_contract.py` and `check-quality.schema.json`).
    4. Default **`2`** (`K = 2`).
  - Lock directory resolution: `D3NEXUS_LOCK_DIR` env override -> `Path(os.environ.get("REAL_HOME") or Path.home()) / ".d3nexus" / "locks"` (so isolated multi-profile `HOME` sessions on the same workstation share one physical host lock directory).
  - Context manager `acquire_heavy_capability_slot(...)`:
    - Iterates `heavy_quality_slot_1.lock` .. `heavy_quality_slot_K.lock` attempting `fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)`. Normal lock contention (`BlockingIOError` or `OSError` with `errno` in `{EAGAIN, EWOULDBLOCK, EACCES}` on `fcntl.flock`) closes `fd`, tries remaining slots, and polls in `0.25s` slices; cancellation raises `HeavySlotAbortedError(Exception)` (inheriting directly from `Exception`, never `OSError`) so it always propagates cleanly; unlocked `stderr` fallback is restricted strictly to lock-infrastructure filesystem failures (`mkdir`/`open` `OSError` or unsupported `ENOSYS`/`ENOLCK`).
    - While all `K` slots are busy, sleeps in `0.25s` slices, checks `is_aborted()` on every slice, and invokes `on_wait_tick()` at `heartbeat_interval` cadence so `quality_active.json` records live progress (`waiting_for_host_slot: True`) and never expires its lease TTL while queued.
    - Writes diagnostic metadata (`pid`, `repo_root`, `provider_id`, `capability`, `acquired_at`) into the held slot file and releases `LOCK_UN` + closes the descriptor in `finally`.
    - Wired into both `verify_polyglot_registry.py` (`_run_capability_subprocess`) and `validate_web_quality.py` (`run_capabilities`).
- **Parallel Wave `max()` Estimator (`scripts/estimate_heartbeat.py`)**:
  - Add `--parallel-slots <int>` CLI/API parameter (default `2` when `epic_dir` or `wave` is supplied, `1` when only flat `--tasks-count` is passed unless `--parallel-slots` is explicit).
  - When computing duration across pending tasks in a wave (or layered waves of an epic), partition each wave's pending tasks into batches of size `parallel_slots`, taking `max(task_cost)` per concurrent slot batch (`task_cost = PER_TASK_SEC + PER_FILE_SEC * len(task.allowed_files)`) instead of summing every parallel task sequentially, while preserving backward compatibility for flat `--tasks-count` callers.

### 4.3 Unit 3 — Worker-Slot and Mandatory External-Review `.vscode/settings.json` Restore (`#2035`)

- **Slot Worktree Exemption (`scripts/resume_context.py`)**:
  - Add `_is_pool_slot_worktree(path: Path) -> bool` detecting `-slot-<N>` worktree directory names or `.git/worktrees/*-slot-*` gitdir paths.
  - Return early at the top of `sync_window_title()` when `root` is a pool slot worktree so tracked `.vscode/settings.json` inside worker slots is never mutated.
- **Mandatory `before_vscode_settings` Restoration on Benign `window.title` Diff (`skills/dev-implementation/resources/scripts/run_external_review.py`)**:
  - Standardize `VsCodeSettingsSnapshot(existed: bool, raw_bytes: bytes | None, vscode_dir_existed: bool)` captured via `snapshot_vscode_settings(root: Path)` alongside `before = status_lines(root)` across all five review execution sites: `run_principal_doc`, `run_principal`, `run_adhoc_code`, `run` (epic code review), and `run_local` (Ollama slice review).
  - In `tree_changes(root, before, sha, before_vscode_settings: VsCodeSettingsSnapshot | None = None)`, inspect live `(root / ".vscode" / "settings.json")` directly against `before_vscode_settings` whenever `before_vscode_settings is not None` and `head_of(root) == sha` (never gating on `.vscode/settings.json` appearing as a literal line in `status_lines(root)`, because default `git status --porcelain` collapses a new `.vscode/settings.json` into `?? .vscode/`).
  - Verify lossless JSON equivalence outside `"window.title"` using `json.loads(..., parse_float=_parse_strict_json_decimal, parse_constant=_reject_nonstandard_json_constant)` (parsing fractional/exponent numbers losslessly via arbitrary-precision `decimal.Decimal` so `9007199254740992.0` != `9007199254740993.0` and `1e400` != `2e400`, while rejecting non-finite `NaN`/`Infinity` values) and recursive type-exact comparison (`_json_strict_equal` checking `type(a) is type(b)` so `1` never matches `true` and `0` never matches `false`, and requiring `"window.title"` when present to be `str`).
  - When verified as a benign `"window.title"`-only mutation, **mandatorily restore `before_vscode_settings` on disk** (writing exact `before_vscode_settings.raw_bytes` back to `.vscode/settings.json`, or unlinking `.vscode/settings.json` if `not before_vscode_settings.existed`, removing `root / ".vscode"` only when `not before_vscode_settings.vscode_dir_existed` and the directory is empty so unrelated `.vscode/*` files are preserved) BEFORE re-computing `status_lines(root)`. Never leave `.vscode/settings.json` dirty and merely filter it from `changed`: restoring `before_vscode_settings` guarantees `git status --porcelain -uall` is clean immediately after review so Unit 1 (`rebind_gate4_receipt_if_code_unchanged`) succeeds without failing closed.
  - Any change to any other key or value type in `.vscode/settings.json` (e.g. `1` -> `true`), nonstandard JSON constants (`NaN`/`Infinity`), malformed JSON, unexpected file deletion, or any other modified file is left untouched (never overwritten) and triggers `discarded: tree modified (...)` immediately.

## 5 Data Flow and Error Handling

- **Lock-Infrastructure Fallback vs Contention**: If creating or opening `~/.d3nexus/locks/heavy_quality_slot_<i>.lock` raises `OSError` (`PermissionError`, `EROFS`, `ENOTDIR`, `ENOENT`) or `flock` raises `ENOSYS`/`ENOLCK`, `acquire_heavy_capability_slot` logs a one-line warning to `stderr` and yields `slot_index=None` (unlocked fallback); normal `flock` contention (`BlockingIOError`/`EAGAIN`/`EWOULDBLOCK`/`EACCES`) always polls and `is_aborted()` raises `HeavySlotAbortedError(Exception)`.
- **Fail-Closed Fast-Path**: Any git error, missing/corrupt `gate4_receipt.json`, `gate4_complete != True`, `base_ref` or `(base_sha, merge_base_sha)` mismatch, uncommitted or non-ignored untracked file (`git status --porcelain -uall` excluding `.devtool/state/`), or single changed path outside `REBIND_ALLOWED_METADATA_PATTERNS` (including `bdd_scenarios.md`, `<epic_dir>.md`, or `task_*.md`) causes `--rebind-if-code-unchanged` to return non-zero (`REBIND_INELIGIBLE`) without modifying `gate4_receipt.json`, forcing a full `gate4-verifier` execution.
- **Lease TTL Extension Under Contention**: While waiting for a host heavy slot, `coordinator.emit_heartbeat()` refreshes `updated_at` and `expires_at` in `quality_active.json`, preventing false `STALE` alerts on the Check-Tasks Dashboard when 3 repos queue behind `K=2` slots.

## 6 Testing Strategy and Acceptance Criteria

1. **Tier A Unit Suites**:
   - `compute_code_tree_fingerprint`, `mark_gate4_complete_on_receipt`, and `rebind_gate4_receipt_if_code_unchanged`: allowed review/ledger/docs metadata commits succeed in `< 1s` when `gate4_complete=True`; provider-only receipts (`gate4_complete=False`), `bdd_scenarios.md`/`task_*.md` edits, `base_ref` movement, `src/`/`tests/`/`pyproject.toml` edits, or dirty/untracked `-uall` files fail closed.
   - `_host_heavy_semaphore.py`: `K=2` bounds 4 concurrent worker processes to `max_concurrent <= 2` (verified via high-water-mark shared counter); static capabilities bypass lock (`0ms` wait while all `K` slots are held); `.agents/quality/python-quality.json` locks `architecture` (`verify.sh`); `D3NEXUS_HEAVY_SLOT_HELD_DIR` prevents nested `K=1` self-deadlock even with explicit `D3NEXUS_LOCK_DIR`; `is_aborted` raises `HeavySlotAbortedError` within `< 0.5s`; `REAL_HOME` shares locks across isolated profile `HOME` overrides; lock-infrastructure `open`/`mkdir` errors degrade gracefully with warning while normal contention keeps polling.
   - `estimate_heartbeat.py`: 2-task parallel wave with disjoint 4-file tasks estimates `max(task1, task2)` rather than `task1 + task2`, while 3-task wave on 2 slots estimates `batch1_max + batch2_max`.
   - `resume_context.py` & `run_external_review.py`: `sync_window_title` leaves `-slot-1/.vscode/settings.json` untouched; `run_external_review.py` mandatorily restores `before_vscode_settings` after a `"window.title"`-only mutation (leaving `git status --porcelain -uall` empty) while discarding and preserving mutations to `"editor.tabSize"`, scalar types (`1` -> `true`), `>2^53` precision floats, `1e400` exponent range values, or `src/app.py`.
2. **Tier B Static & Schema Gates**:
   - `ruff check`, `ruff format --check`, `mypy`, `validate_quality_contract.py`, `check-quality.schema.json`, and all 6 `validate_<stack>_quality.py` + `*-quality.schema.json` suites pass.
3. **Tier C1 Subcutaneous Integration & End-to-End Acceptance**:
   - Cross-unit integration test verifying that a benign `"window.title"`-only mutation during `run_external_review.py` restores `.vscode/settings.json` to `before_vscode_settings`, leaves `git status --porcelain -uall` empty, commits `review_results.md`, and enables `rebind_gate4_receipt_if_code_unchanged` to succeed on the new `HEAD` without triggering a full Gate 4 rerun.
   - Full `lifecycle_runner.py` `step_cross_model_review` `AUTO_PASS_CLEAN` fast-path test proving `run_gate4()` is invoked `0` additional times when `review_results.md` is the sole commit after a complete Gate 4 receipt (`gate4_complete=True`), and invoked `1` time when `review-fixer` modifies source/test/BDD/task files or `gate4_complete=False`.
   - Registered in `scripts/verify.sh` Section 28 and passing `bash scripts/verify.sh --full`.

## 7 Dependencies Risks and Scope Boundaries

- **Depends on epic**: None (`shift_left_quality_resolver` and `polyglot_lifecycle_and_quality_architecture` are already merged into `main` at `v1.36.0`).
- **Out of Scope**:
  - Distributed cross-machine build queues or persistent background daemons.
  - Skipping Gate 4 when `gate4_complete` is `False`, `(base_sha, merge_base_sha)` moved, or any path outside `REBIND_ALLOWED_METADATA_PATTERNS` changed (including `bdd_scenarios.md`, `<epic_dir>.md`, `task_*.md`, `pyproject.toml`, `package.json`, `.agents/quality/*.json`, `skills/`, `scripts/`, `rules/`, or `tests/`).

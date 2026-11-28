# Gate 4 Code-Tree Equivalence Fast-Path and Host Heavy-Capability Semaphore High-Level Design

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

- **Epic name**: `gate4_fast_path_and_host_semaphore`
- **Status**: Packaged (2026-11-28)
- **PIC**: `tess`
- **Target release**: Next `d3nexus` plugin release (`v1.37.0`)
- **Platform**: Python 3 stdlib CLI tooling, JSON Schemas, and Markdown skills (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Gate 4 Code-Tree Equivalence Fast-Path and Host Heavy-Capability Semaphore Design Spec](2026-11-28-gate4-fast-path-and-host-semaphore-design.md)

## Background

Following the `d3nexus v1.36.0` rollout across `D3Nexus`, `lyrics-sync`, `nexus`, `android_digital_wallet`, and `ios_digital_wallet`, three performance and stability bottlenecks remain open (`lyrics-sync #0021` / `ai-agent-tools #2028`, `lyrics-sync #0026`, and `ai-agent-tools #2035`):

1. **Redundant Full Gate 4 Reruns on Metadata-Only Commits (`#0021`, `#2028`)**: `verify_polyglot_registry.py` (`L1581-L1603`) writes `build/quality/gate4_receipt.json` bound strictly to `repository_sha` (`SHA_1`). When `run_external_review.py run` commits `.devtool/epic/<epic_dir>/review_results.md` (`SHA_2`) with `AUTO_PASS_CLEAN` (`0` non-`.devtool/` changes), `lifecycle_runner.py::step_cross_model_review()` (`L3935-L3942`) and `skills/dev-implementation/SKILL.md` (`L296-L309`) re-run full Gate 4 (`238–242s`) on a byte-identical code tree. Furthermore, `skills/cross-model-review/SKILL.md` (`L90`) contradicts its own `FINAL GATE ONLY` Tier 1 rule (`L111`), and `skills/finishing-a-development-branch/SKILL.md` (`L50`) + `skills/dev-lifecycle/SKILL.md` (`L26`) contain unconditional `Test All once` prose that conflicts with `verify-tier == noop` receipt reuse (`L198`).
2. **Cross-Repo Heavy-Capability CPU Contention & Linear Wave Estimation (`#0026`)**: Running `verify_polyglot_registry.py --profile epic --execute` concurrently across 2–3 repositories spikes host 1-minute CPU load above `90`, starving wall-clock latency assertions and JS real-timer ramps. Additionally, `scripts/estimate_heartbeat.py` (`L259-L265`) sums task and file costs linearly (`PER_TASK_SEC * tasks + PER_FILE_SEC * files`) instead of taking per-batch `max()` across concurrent worker slots.
3. **Worker-Slot & External-Review `.vscode/settings.json` Friction (`#2035`)**: `scripts/resume_context.py::sync_window_title()` (`L649-L695`) rewrites tracked `.vscode/settings.json` inside ephemeral `-slot-<N>` pool worktrees, breaking task verification fingerprints. Meanwhile, `run_external_review.py::tree_changes()` (`L1512`, `L1903`, `L2219`, `L2241`) treats a concurrent IDE hook updating `"window.title"` in `.vscode/settings.json` as a working-tree mutation (`discarded: tree modified`) — and if `.vscode/settings.json` were left dirty on disk rather than restored to `before_vscode_settings`, clean-tree receipt re-binding would fail closed immediately after review.

## Goals and Non-Goals

### Goals

- Extend `build/quality/gate4_receipt.json` with `verified_code_sha`, `code_tree_sha` (`SHA-256` of tracked git tree entries excluding only `REBIND_ALLOWED_METADATA_PATTERNS` review/ledger/docs paths so `bdd_scenarios.md`, `<epic_dir>.md`, and `task_*.md` remain hashed), `(base_sha, merge_base_sha)` binding, and `gate4_complete` certification (`--mark-gate4-complete`), plus `--rebind-if-code-unchanged` (`< 2.0s`) so post-CMR `AUTO_PASS_CLEAN` runs and Stage 4 `noop` finishes skip redundant `240s` Gate 4 executions whenever zero non-metadata files changed and `git status --porcelain -uall` is clean.
- Introduce a stdlib `fcntl.flock` host heavy-capability semaphore (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, default `K = 2` slots under `$REAL_HOME/.d3nexus/locks/`, `D3NEXUS_HEAVY_SLOT_HELD_DIR` lock-dir-scoped re-entrancy, `0.25s` abort-and-heartbeat-aware polling, graceful lock-infrastructure fallback) wired into `verify_polyglot_registry.py`, `validate_web_quality.py`, and `.agents/quality/python-quality.json` (`"heavy_capabilities": ["test", "architecture"]`) while allowing static checks (`0ms` lock wait) to run immediately.
- Upgrade `scripts/estimate_heartbeat.py` with `--parallel-slots` (default `2` for epic/wave scopes) using slot-batched `max(task_cost)` across concurrent wave tasks.
- Skip `sync_window_title()` inside `-slot-<N>` pool worktrees in `scripts/resume_context.py`, and **mandatorily restore `before_vscode_settings` bytes** on benign `"window.title"`-only mutations across all 5 review execution sites in `run_external_review.py` using lossless `decimal.Decimal` JSON comparison so `git status --porcelain -uall` remains clean for immediate fast-path receipt re-binding.
- Synchronize `quality_check`, `dev-implementation`, `cross-model-review`, `finishing-a-development-branch`, and `dev-lifecycle` skills plus `review-triage.md`, `governance-checklists.md`, `orchestration-roles.md`, and `rules/CRITICAL_RULES.md`, register Section 28 in `scripts/verify.sh`, and pass all word/byte caps and contract suites.

### Non-Goals

- Building a persistent background daemon or cross-host network lock service.
- Allowing fast-path receipt re-binding when `gate4_complete` is `False`, `(base_sha, merge_base_sha)` moved, or any file outside `REBIND_ALLOWED_METADATA_PATTERNS` changed (including `bdd_scenarios.md`, `<epic_dir>.md`, `task_*.md`, `pyproject.toml`, `.agents/quality/*.json`, `skills/`, `scripts/`, `tests/`, or dirty/untracked files).

## Architecture and Technical Design

### End-to-End Fast-Path and Host Semaphore Architecture

```mermaid
flowchart TD
    subgraph ReviewGuard["Unit 3: Slot & Review .vscode/settings.json Guard"]
        SLOT["resume_context.py::sync_window_title\nskips -slot-N linked worktrees"]
        REV["run_external_review.py\nsnapshots before_vscode_settings &\nmandatorily restores benign window.title diff"]
    end

    subgraph FastPath["Unit 1: Receipt-Backed Code-Tree Equivalence Fast-Path"]
        G4["verify_polyglot_registry.py\nwrites gate4_receipt.json\n(repository_sha, verified_code_sha, code_tree_sha)"]
        REBIND["verify_polyglot_registry.py --rebind-if-code-unchanged\n+ lifecycle_runner.py::step_cross_model_review"]
        NOOP["finishing-a-development-branch\nverify-tier == noop reuses rebound receipt (0s)"]
        G4 --> REV --> REBIND --> NOOP
    end

    subgraph HostSem["Unit 2: Host Heavy-Capability Semaphore (K=2) & Wave max()"]
        REG["check_quality.json (host_heavy_concurrency)\n*-quality.json (heavy_capabilities)"] --> SEM["_host_heavy_semaphore.py\nfcntl.flock slot_1..slot_K\n($REAL_HOME/.d3nexus/locks)"]
        SEM --> VPR["verify_polyglot_registry.py\n(_run_capability_subprocess)"]
        SEM --> VWQ["validate_web_quality.py\n(run_capabilities)"]
        EST["estimate_heartbeat.py\n(--parallel-slots wave batch max())"]
    end
```

### Post-Review Restore-and-Rebind Sequence

```mermaid
sequenceDiagram
    participant Runner as lifecycle_runner.py / Orchestrator
    participant Review as run_external_review.py
    participant VPR as verify_polyglot_registry.py
    participant Sem as _host_heavy_semaphore.py

    Runner->>VPR: --profile epic --execute (@ SHA_1)
    VPR->>Sem: acquire_heavy_capability_slot (test / coverage)
    Sem-->>VPR: slot_1 acquired (live heartbeat maintained)
    VPR-->>Runner: PASS -> writes gate4_receipt.json (SHA_1 + code_tree_sha)
    Runner->>Review: run --epic-dir <slug> --auto-quota
    Note over Review: Hook mutates only .vscode/settings.json "window.title"
    Review->>Review: Mandatory restore of before_vscode_settings (clean git status)
    Review-->>Runner: Commits review_results.md (@ SHA_2), AUTO_PASS_CLEAN
    Runner->>VPR: --rebind-if-code-unchanged (SHA_1..SHA_2 only .devtool/)
    VPR-->>Runner: Rebinds gate4_receipt.json repository_sha=SHA_2 (< 2s, 0 test reruns)
```

## Feature Maintenance Map

| Capability | Canonical Entry Point | Paired Verification Suite |
| :--- | :--- | :--- |
| Host `fcntl.flock` heavy-capability semaphore (`K=2`), `host_heavy_concurrency` & `heavy_capabilities` schema/validator parity (`.agents/quality/python-quality.json` `["test", "architecture"]`), and parallel wave `max()` estimator | `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, `skills/quality_check/resources/scripts/_provider_manifest_common.py`, `skills/quality_check/resources/scripts/validate_quality_contract.py`, `skills/quality_check/resources/schemas/check-quality.schema.json`, `skills/*-quality-check/resources/schemas/*-quality.schema.json`, `.agents/quality/python-quality.json`, `scripts/estimate_heartbeat.py` | `tests/test_gfhs_semaphore_and_estimator.py`, `skills/quality_check/resources/scripts/test_validate_quality_contract.py`, `tests/test_runtime_sync_and_dashboard_hardening.py` |
| Worker-slot `sync_window_title` exemption and mandatory lossless `before_vscode_settings` restoration in external review | `scripts/resume_context.py`, `skills/dev-implementation/resources/scripts/run_external_review.py` | `tests/test_gfhs_vscode_settings_guard.py`, `scripts/test_resume_context.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py` |
| `code_tree_sha` + `base_sha`/`merge_base_sha` + `gate4_complete` receipt certification, `--mark-gate4-complete` & `--rebind-if-code-unchanged`, heavy-slot runner wiring (`verify_polyglot_registry.py` & `validate_web_quality.py`), and `lifecycle_runner.py` fast-path | `skills/quality_check/resources/scripts/verify_polyglot_registry.py`, `skills/web-quality-check/resources/scripts/validate_web_quality.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` | `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_polyglot_gate4.py`, `tests/test_web_quality_provider.py`, `tests/test_lifecycle_runner.py` |
| Skill & governance synchronization (`quality_check`, `dev-implementation`, `cross-model-review`, `review-triage`, `finishing-a-development-branch`, `dev-lifecycle`, `governance-checklists`, `orchestration-roles`, `CRITICAL_RULES`), `verify.sh` §28 registration, and end-to-end acceptance | `skills/quality_check/SKILL.md`, `skills/dev-implementation/SKILL.md`, `skills/cross-model-review/SKILL.md`, `skills/cross-model-review/references/review-triage.md`, `skills/finishing-a-development-branch/SKILL.md`, `skills/dev-lifecycle/SKILL.md`, `skills/dev-lifecycle/references/governance-checklists.md`, `skills/dev-lifecycle/references/orchestration-roles.md`, `rules/CRITICAL_RULES.md`, `scripts/verify.sh` | `tests/test_gfhs_end_to_end_acceptance.py`, `scripts/test_lifecycle_document_contract.py`, `tests/test_fpg_governance_text.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_tto_docs_and_slimming.py` |

## Module Contracts and CLI Interfaces

1. **`_host_heavy_semaphore.py`, `_provider_manifest_common.py`, `validate_quality_contract.py`, `.agents/quality/python-quality.json`, and JSON Schemas**:
   - `HeavySlotAbortedError(Exception)`: inherits directly from `Exception` (NEVER `InterruptedError` / `OSError`) so cancellation propagates cleanly without being caught by filesystem `OSError` handlers.
   - `DEFAULT_HEAVY_CAPABILITIES: frozenset[str] = frozenset({"coverage", "diff_coverage", "test", "test_unit", "test_e2e", "acceptance", "wasm", "ffi"})`. In `.agents/quality/python-quality.json`, configure `"heavy_capabilities": ["test", "architecture"]` so this repository's `bash scripts/verify.sh` (`architecture`) capability also acquires a host slot under concurrent runs.
   - `resolve_lock_dir(env: Mapping[str, str] | None = None) -> Path`: uses `D3NEXUS_LOCK_DIR` when non-empty; else `Path(env.get("REAL_HOME") or Path.home()) / ".d3nexus" / "locks"`.
   - `resolve_heavy_slot_count(registry_data: Mapping[str, Any] | None = None, env: Mapping[str, str] | None = None, lock_dir: Path | None = None) -> int`:
     1. Lock-directory-scoped re-entrancy & pytest isolation: compute `effective_lock_dir = str((lock_dir or resolve_lock_dir(active_env)).resolve())`. If `active_env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR") == effective_lock_dir`, return `0` immediately (bypassing re-acquisition when a child shares its parent's effective lock directory — even when `D3NEXUS_LOCK_DIR` is explicitly set as in `GFHS-AR-02` — while still locking when an inner test overrides `D3NEXUS_LOCK_DIR` to a distinct directory). Likewise, when `active_env.get("VERIFY_SH_ACTIVE") == "1"` or `active_env.get("PYTEST_CURRENT_TEST")` is set and none of `"D3NEXUS_LOCK_DIR"`, `"D3NEXUS_HEAVY_QUALITY_SLOTS"`, or `registry_data["host_heavy_concurrency"]` is explicitly provided, return `0` so unit/integration tests under every pytest entry point stay isolated from live workstation locks.
     2. Parses `D3NEXUS_HEAVY_QUALITY_SLOTS` env int (`<= 0` -> `0`, disabling locks).
     3. Else `registry_data.get("host_heavy_concurrency")` when `isinstance(..., int)` and not `bool`.
     4. Else `2`.
   - `is_heavy_capability(cap_name: str, manifest_data: Mapping[str, Any] | None = None) -> bool`: uses `manifest_data["heavy_capabilities"]` when present as a list of strings, else `cap_name in DEFAULT_HEAVY_CAPABILITIES`.
   - `acquire_heavy_capability_slot(*, slot_count: int, lock_dir: Path | None = None, provider_id: str = "", capability: str = "", repo_root: Path | None = None, poll_interval: float = 0.25, heartbeat_interval: float = 15.0, is_aborted: Callable[[], bool] | None = None, on_wait_tick: Callable[[], None] | None = None) -> Iterator[int | None]`:
     - Yields `None` immediately when `slot_count <= 0`.
     - Distinguishes normal `fcntl.flock(..., LOCK_EX | LOCK_NB)` contention (`BlockingIOError`, or `OSError` with `exc.errno in {errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES}` on `fcntl.flock`) — which closes `fd`, tries remaining slots `1..slot_count`, and sleeps/polls in `0.25s` slices — from lock-infrastructure filesystem failures (`lock_dir.mkdir` / `open` raising `OSError` such as `PermissionError`, `EROFS`, `ENOTDIR`, `ENOENT`, or `flock` raising `ENOSYS`/`ENOLCK`), which write one warning line to `sys.stderr` and yield `None` (unlocked fallback).
     - Raises `HeavySlotAbortedError` immediately if `is_aborted()` becomes `True` while waiting (never caught by unlocked fallback).
   - `validate_quality_contract.py` (`L77`) and `check-quality.schema.json` accept optional `"host_heavy_concurrency"` (`int >= 0`, not `bool`; emits `"invalid_host_heavy_concurrency"` on invalid type/negative value).
   - `_provider_manifest_common.py::validate_additive_provider_fields()` and all 6 `*-quality.schema.json` files accept optional `"heavy_capabilities"` (list of non-empty capability name strings matching `^[a-z0-9_]+$`; emits `"invalid_heavy_capabilities"` on failure).

2. **`scripts/estimate_heartbeat.py`**:
   - `estimate_workload(..., parallel_slots: int | None = None) -> dict[str, Any]` and CLI `--parallel-slots <int>`:
     - Default `parallel_slots = 2` when `epic_dir is not None` (and caller did not pass manual `tasks_count`/`files_count` overrides without `epic_dir`), else `1` when omitted (preserving exact backward compatibility for flat `estimate_workload(tasks_count=..., files_count=...)` callers).
     - When `epic_dir` resolves pending task entries and `effective_slots >= 2`, computes wave-aware duration by grouping each topological layer's (or requested `--wave`'s) pending tasks in deterministic order into chunks of size `effective_slots` and summing `max(PER_TASK_SEC + PER_FILE_SEC * len(set(t["allowed_files"])) for t in chunk)` across chunks (plus `BASE_SEC + profile_sec + e2e_sec`). Exposes `"parallel_slots": effective_slots` in returned JSON.

3. **`scripts/resume_context.py` & `skills/dev-implementation/resources/scripts/run_external_review.py`**:
   - `_is_pool_slot_worktree(root: Path) -> bool` in `resume_context.py`: returns `True` when `re.search(r"-slot-\d+$", root.resolve().name)` matches or `(root / ".git")` points to a gitdir path containing `-slot-`. `sync_window_title()` returns immediately when `_is_pool_slot_worktree(root)` is `True`.
   - `@dataclass(frozen=True) class VsCodeSettingsSnapshot(existed: bool, raw_bytes: bytes | None, vscode_dir_existed: bool)`, `snapshot_vscode_settings(root: Path) -> VsCodeSettingsSnapshot`, `_parse_strict_json_decimal(token: str) -> Decimal`, `_json_strict_equal(a: Any, b: Any) -> bool`, and `restore_benign_vscode_window_title(root: Path, snapshot: VsCodeSettingsSnapshot) -> bool` in `run_external_review.py`:
     - Captured via `before_vscode = snapshot_vscode_settings(root)` and passed to `tree_changes(root, before, sha, before_vscode_settings=before_vscode)` across all five review execution sites: `run_principal_doc` (`L1505`, `L1512`), `run_principal` (`L1862`, `L1869`), `run_adhoc_code` (`L1896`, `L1903`), `run` (`L2102`, `L2111`), and `run_local` (`L2165`, `L2219`). `before_vscode_settings: VsCodeSettingsSnapshot | None = None` defaults to `None` so direct `tree_changes(root, before, sha)` callers remain compatible.
     - Directly compares the live filesystem bytes of `settings_path = root / ".vscode" / "settings.json"` against `snapshot` whenever `snapshot is not None` and `head_of(root) == sha` (never relying on `.vscode/settings.json` appearing literally in `status_lines(root)`, since default `git status --porcelain` collapses new directories to `?? .vscode/`).
     - Parses JSON losslessly via `json.loads(..., parse_float=_parse_strict_json_decimal, parse_constant=_reject_nonstandard_json_constant)` where `_parse_strict_json_decimal` constructs an arbitrary-precision `decimal.Decimal` under unbounded construction (`9007199254740992.0` != `9007199254740993.0` and `1e400` != `2e400`) and raises `ValueError` if `not d.is_finite()` (`NaN`, `Infinity`, exponent overflow), requires `"window.title"` (when present in `cur_obj`) to be `isinstance(..., str)`, and compares `{k: v for k, v in cur_obj.items() if k != "window.title"}` against `prev_obj` without `"window.title"` using recursive `_json_strict_equal` (`type(a) is type(b)` at every scalar/container node so `1` never equals `True`, `0` never equals `False`, and `Decimal` values compare losslessly):
       * Case 1 (`snapshot.existed` and `snapshot.raw_bytes is not None`): writes `snapshot.raw_bytes` back to `settings_path`.
       * Case 2 (`not snapshot.existed`): when `set(cur_obj.keys()) <= {"window.title"}`, unlinks `settings_path`, and removes `root / ".vscode"` ONLY if `not snapshot.vscode_dir_existed` and `not any((root / ".vscode").iterdir())` (preserving any unrelated `.vscode/*` files).
     - Re-evaluates `sorted(set(status_lines(root)) ^ set(before))` after restoration so `changed` is empty AND `git status --porcelain -uall` on disk is clean! Any non-`window.title` key/type/precision/exponent edit (`1` -> `true`, `9007199254740992.0` -> `9007199254740993.0`, `1e400` -> `2e400`), nonstandard/nonfinite JSON constant, malformed JSON, or file deletion when `snapshot.existed` is never overwritten and remains in `changed`.

4. **`verify_polyglot_registry.py`, `validate_web_quality.py`, and `lifecycle_runner.py`**:
   - `REBIND_ALLOWED_METADATA_PATTERNS`: `_is_rebind_allowed_metadata_path(rel_path: str) -> bool` permits ONLY review/ledger/docs metadata commits: `.devtool/epic/<slug>/review_results.md`, `.devtool/epic/<slug>/principal_review.md`, `.devtool/epic/<slug>/fix_plan_round*.md`, `.devtool/GATE_LEDGER.md`, `.devtool/PROJECT_LEDGER.md`, `.devtool/state/**`, `.devtool/logs/**`, and `docs/**` (excluding `docs/superpowers/**`). Grading and contract inputs (`bdd_scenarios.md`, `<epic_dir>.md`, `task_*.md`, `.devtool/features/**`, `manual_smoke_checklist.md`) return `False` (NOT excluded!).
   - `compute_code_tree_fingerprint(repo_root: Path, ref: str = "HEAD") -> str`: runs `git -C <repo_root> ls-tree -r -z <ref>`, filters out ONLY paths where `_is_rebind_allowed_metadata_path(path)` is `True` (so `bdd_scenarios.md`, `<epic_dir>.md`, and `task_*.md` ARE hashed inside `code_tree_sha`!), sorts entries, and returns `hashlib.sha256(...).hexdigest()`.
   - `_resolve_base_and_merge_base(repo_root: Path, base_ref: str, target_ref: str) -> tuple[str, str]`: resolves `(git rev-parse --verify <base_ref>^{commit}, git merge-base <base_ref> <target_ref>)` (matching `check_diff_coverage.py:L799-L825`).
   - `gate4_receipt.json` payload on provider `PASS` (`epic`/`release`): writes `"repository_sha": repository_sha`, `"verified_code_sha": repository_sha`, `"code_tree_sha": ...`, `"base_ref": base_ref`, `"base_sha": ...`, `"merge_base_sha": ...`, and **`"gate4_complete": False`** (provider execution alone never sets `gate4_complete: True`).
   - `mark_gate4_complete_on_receipt(repo_root: Path, *, sha: str = "", base_ref: str = "") -> dict[str, Any]` + CLI flag `--mark-gate4-complete` on `verify_polyglot_registry.py`: verifies an existing `PASS` receipt matches `repository_sha == head_sha` (and `base_ref`/`base_sha`/`merge_base_sha` when provided) on a clean `git status --porcelain -uall` tree, then sets `"gate4_complete": True` and `"gate4_completed_at": time.time()`. Called by `lifecycle_runner.py::run_gate4()` (`L3130`) and `gate4-verifier` ONLY after `audit_epic.py`, HLD `Integration results:`, `check_bdd_traceability.py tests --results`, and `@quality_check` all pass!
   - `rebind_gate4_receipt_if_code_unchanged(repo_root: Path, *, profile: str = "epic", base_ref: str = "develop", target_sha: str = "") -> dict[str, Any]` + CLI flag `--rebind-if-code-unchanged` on `verify_polyglot_registry.py`:
     - Validates existing `gate4_receipt.json` (`status == "PASS"`, **`gate4_complete is True`**, `profile == requested_profile`, `base_ref == base_ref`, current `(base_sha, merge_base_sha)` equal to `(receipt["base_sha"], receipt["merge_base_sha"])`, non-empty `verified_code_sha` and `code_tree_sha`), full working-tree cleanliness via `git status --porcelain -uall` (excluding only `.devtool/state/` runtime heartbeats), `is_ancestor(verified_code_sha, head_sha)`, every path in `git diff --name-only <verified_code_sha>..HEAD` satisfying `_is_rebind_allowed_metadata_path(p)`, and `compute_code_tree_fingerprint(repo_root, head_sha) == receipt["code_tree_sha"]`.
     - On success, atomically writes updated receipt (`repository_sha = head_sha`, `rebound_from_sha = prev_repo_sha`, keeping `verified_code_sha`, `code_tree_sha`, `base_sha`, `merge_base_sha`, and `gate4_complete: True`) and returns `{"status": "PASS", "rebound": True, ...}` (`exit 0`). On any mismatch (including `gate4_complete is not True`, scenario/task amendment, `base_ref` movement, or untracked test file), leaves receipt untouched and returns `{"status": "REBIND_INELIGIBLE", "rebound": False, "reason": ...}` (`exit 1`).
   - `_run_capability_subprocess` (`verify_polyglot_registry.py`) and `run_capabilities` (`validate_web_quality.py`) wrap heavy capability execution in `acquire_heavy_capability_slot(...)`, exporting `D3NEXUS_HEAVY_SLOT_HELD_DIR=str(resolved_lock_dir.resolve())` in the spawned child subprocess environment while a slot is held, and passing `coordinator.aborted` / `proc_hooks["is_aborted"]` and `coordinator.emit_heartbeat(..., waiting_for_host_slot=True)`.
   - `lifecycle_runner.py`: in `_build_gate4_verifier_prompt()` (`L3013-L3035`), when `(self.root / ".agents/quality/check_quality.json").is_file()`, step 5 instructs running `python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --base-ref {self.config.base_branch}` and reporting `"quality_check_report": "build/quality/gate4_receipt.json"` (preserving `bash scripts/verify.sh --quiet` fallback when `.agents/quality/check_quality.json` is absent in synthetic unit-test roots). In `run_gate4()` (`L3129-L3136`), once all candidate SHA, `clean_tree`, `audit_exit`, `failures`, and `quality_check_report` checks pass, `mark_gate4_complete_on_receipt(self.root, sha=candidate_sha, base_ref=self.config.base_branch)` executes **before** `self.sync_gate_ledger(4, ...)` (when `build/quality/gate4_receipt.json` exists on disk) so `GATE_LEDGER.md` never dirties the tree prior to marking `gate4_complete: True`. In `step_cross_model_review()` (`L3935-L3942` and post-convergence exit), `_try_fast_path_gate4_rebind()` (`run_external_review.py check` + `audit_epic.py` + `rebind_gate4_receipt_if_code_unchanged`) records Gate 4 for `HEAD` and transitions to `StageName.AWAITING_FINISH` without invoking `self.run_gate4()` whenever `True`.

## Impact Analysis

`check_code_impact.py --base-ref main` passed **🟢 CLEAN** (0 divergent commits on `main`) across 25 downstream caller files:

- **Target Files > 200 lines (Bounded-Read Anchors)**:
  - `skills/quality_check/resources/scripts/_provider_manifest_common.py` (`415` lines): `validate_additive_provider_fields` (`L195-L360`).
  - `skills/quality_check/resources/scripts/validate_quality_contract.py` (`1074` lines): `validate_registry` (`L68-L140`).
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`1787` lines): `_QualityRunCoordinator` (`L280-L520`), `_run_capability_subprocess` (`L897-L980`), `_execute_web_provider` (`L982-L1095`), `execute_provider` (`L1161-L1375`), `verify_polyglot_execution` & `main` (`L1550-L1787`).
  - `skills/web-quality-check/resources/scripts/validate_web_quality.py` (`778` lines): `validate_manifest` (`L53-L165`), `run_capabilities` (`L267-L470`).
  - `scripts/estimate_heartbeat.py` (`375` lines): `_resolve_epic_counts` & `estimate_workload` & `build_parser` (`L182-L375`).
  - `scripts/resume_context.py` (`3600+` lines): `sync_window_title` (`L649-L710`).
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (`2550+` lines): `status_lines` (`L675-L682`), `run_principal_doc` (`L1500-L1520`), `run_principal` & `run_adhoc_code` (`L1855-L1910`), `run` & `run_local` & `tree_changes` (`L2095-L2250`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`4302` lines): `run_gate4` (`L3010-L3140`), `step_cross_model_review` (`L3868-L4060`).
  - `skills/dev-implementation/SKILL.md` (`342` lines): Phase 4 & Automated Review Pipeline (`L244-L315`).
  - `skills/finishing-a-development-branch/SKILL.md` (`358` lines): Step 1 (`L47-L61`) & Step 5 `verify-tier` (`L190-L204`).
  - `scripts/verify.sh` (`576` lines): `SUITES` registry (`L495-L515`).
  - `tests/test_check_tasks_server.py` (`735` lines): `ruff format` alignment (`L685-L735`).

## Shared Contract Impact

None — self-contained feature inside `ai-agent-tools` (`shared-contracts/` does not exist in this repository).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/check_quality.json, .devtool/epic/gate4_fast_path_and_host_semaphore/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/gate4-fast-path-and-host-semaphore.xml tests/test_gfhs_semaphore_and_estimator.py tests/test_gfhs_vscode_settings_guard.py tests/test_gfhs_fast_path_and_runner.py tests/test_gfhs_end_to_end_acceptance.py -> build/test-results/gate4-fast-path-and-host-semaphore.xml

## Verification Environment

- **Data & Lock Isolation**: All unit and integration tests MUST isolate filesystem state inside pytest `tmp_path` fixtures and pass `D3NEXUS_LOCK_DIR=<tmp_path>/locks` (or `REAL_HOME=<tmp_path>/real_home`) plus isolated `GIT_CONFIG_GLOBAL=/dev/null` git environments so tests never contend with or mutate live workstation `~/.d3nexus/locks/` or `~/.gemini/` directories.
- **Forbidden Live Stores**: Host `~/.d3nexus/locks/`, `~/.gemini/`, `~/.claude/`, and live external LLM CLIs (`claude`, `codex`, `kiro`, `agy` — mocked via deterministic fake executables in subprocess tests).
- **Required `Needs` Environment Variables**: None (100% hermetic host/VM `Tier C1` subcutaneous execution `< 15s`, zero `Tier C2` browser/simulator dependencies).

## Comprehensive BDD Scenario Coverage

All 20 adversarial scenarios across Happy Path (`GFHS-HP-01..05`), Edge Cases (`GFHS-EC-01..04`), State Transitions (`GFHS-ST-01..04`), Architecture & Isolation (`GFHS-AR-01..03`), and Fault Resilience (`GFHS-FR-01..04`) are specified in [bdd_scenarios.md](bdd_scenarios.md) and mapped 1-to-1 across Tasks 01–04.

## Rollout Strategy and Mitigation

- **Backward Compatibility**: Existing `.agents/quality/check_quality.json` and `*-quality.json` manifests omit `host_heavy_concurrency` and `heavy_capabilities`, automatically inheriting `K = 2` host heavy slots and `DEFAULT_HEAVY_CAPABILITIES` with zero repository config changes required.
- **Instant Escape Hatch**: Setting `D3NEXUS_HEAVY_QUALITY_SLOTS=0` in the environment disables host `fcntl.flock` serialization immediately without modifying any repository file.
- **Rollback**: Revert the merge commit on `main` and remove `~/.d3nexus/locks/heavy_quality_slot_*.lock` if desired.

## Kanban Tasks Breakdown

- **Wave 1 (Parallel — Disjoint Files)**:
  - [Task 01](task_01_host_heavy_semaphore_schemas_and_wave_estimator.md) — Build `_host_heavy_semaphore.py` (`K=2` `fcntl.flock`), add `host_heavy_concurrency` & `heavy_capabilities` validator/schema parity across `check-quality.schema.json` + all 6 `*-quality.schema.json` files, and upgrade `scripts/estimate_heartbeat.py` with `--parallel-slots` wave `max()` batching (`Covers: GFHS-HP-01, GFHS-HP-02, GFHS-EC-01, GFHS-EC-02, GFHS-AR-01, GFHS-FR-01, GFHS-FR-02, GFHS-FR-03`; `review_tier: "full"`).
  - [Task 02](task_02_slot_window_title_and_review_vscode_restore.md) — Exempt `-slot-<N>` pool worktrees in `scripts/resume_context.py::sync_window_title()` and implement mandatory `before_vscode_settings` restoration for benign `"window.title"`-only mutations in `run_external_review.py` while preserving strict discard on any other edit (`Covers: GFHS-HP-03, GFHS-EC-03, GFHS-ST-01`; `review_tier: "full"`).
- **Wave 2 (Blocked by Task 01 & Task 02)**:
  - [Task 03](task_03_code_tree_fast_path_and_polyglot_semaphore_wiring.md) — Wire `_host_heavy_semaphore` into `verify_polyglot_registry.py` and `validate_web_quality.py`, implement `compute_code_tree_fingerprint` + `--rebind-if-code-unchanged` on `gate4_receipt.json`, wire `lifecycle_runner.py::step_cross_model_review` fast-path, and verify the cross-unit `.vscode/settings.json` restore -> clean `git status` -> fast-path receipt re-bind pipeline (`Covers: GFHS-HP-04, GFHS-EC-04, GFHS-ST-02, GFHS-ST-03, GFHS-ST-04, GFHS-AR-02, GFHS-FR-04`; `review_tier: "full"`).
- **Wave 3 (Blocked by Task 03)**:
  - [Task 04](task_04_lifecycle_skill_sync_verify_registry_and_acceptance.md) — Synchronize `quality_check`, `dev-implementation`, `cross-model-review`, `finishing-a-development-branch`, and `dev-lifecycle` `SKILL.md` files, format pre-existing unformatted `tests/test_check_tasks_server.py` (`[SE-02]`), register Section 28 in `scripts/verify.sh`, and run full end-to-end acceptance, word-cap, reachability, and confidentiality checks (`Covers: GFHS-HP-05, GFHS-AR-03`; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Mandatory `before_vscode_settings` Restoration in Unit 3 (Role 1.0 Gate 1 Refinement)**: Removed any option to merely ignore `.vscode/settings.json` in `run_external_review.py::tree_changes()`; `before_vscode_settings` bytes MUST be restored on disk before re-evaluating git status so `git status --porcelain -uno` is empty when `verify_polyglot_registry.py --rebind-if-code-unchanged` runs immediately afterward (`GFHS-ST-03`).
- **[SE-02] Upstream `tests/test_check_tasks_server.py` Formatting Cleanup in Task 04**: Upstream commit `62abac4` left `tests/test_check_tasks_server.py` unformatted on `main`, which trips `.agents/quality/python-quality.json`'s `ruff format --check ... tests` capability during Gate 4 `--profile epic`. Including `tests/test_check_tasks_server.py` in Task 04's `Allowed files` allows Role 2.3 to run `ruff format` cleanly within governance boundaries.

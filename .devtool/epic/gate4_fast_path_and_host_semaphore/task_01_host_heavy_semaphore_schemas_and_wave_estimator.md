---
id: "task_01_host_heavy_semaphore_schemas_and_wave_estimator"
status: "done"
priority: "high"
assignee: null
epic: "gate4_fast_path_and_host_semaphore"
dueDate: null
created: "2026-11-28T14:26:30+07:00"
modified: "2026-11-28T08:38:43Z"
completedAt: "2026-11-28T08:38:43Z"
labels: ["architecture", "concurrency", "contract", "schema"]
order: "a01"
review_tier: "full"
---

# Task 01: Host Heavy-Capability Semaphore, Registry/Provider Schemas, and Parallel Wave Estimator

Epic: [gate4_fast_path_and_host_semaphore](gate4_fast_path_and_host_semaphore.md)

## Requirement Analysis

Create the stdlib `fcntl.flock` host heavy-capability semaphore (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py`, default `K = 2` slots under `$REAL_HOME/.d3nexus/locks/`, `0.25s` abort-and-heartbeat-aware polling, graceful read-only fallback), extend `validate_quality_contract.py` + `check-quality.schema.json` (`host_heavy_concurrency`) and `_provider_manifest_common.py` + all six `*-quality.schema.json` files (`heavy_capabilities`), and upgrade `scripts/estimate_heartbeat.py` with `--parallel-slots` slot-batched `max()` wave duration estimation (`#0026`).

## Files

Allowed files:
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` (new)
- `skills/quality_check/resources/scripts/_provider_manifest_common.py`
- `skills/quality_check/resources/scripts/validate_quality_contract.py`
- `skills/quality_check/resources/schemas/check-quality.schema.json`
- `skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json`
- `skills/rust-quality-check/resources/schemas/rust-quality.schema.json`
- `skills/web-quality-check/resources/schemas/web-quality.schema.json`
- `skills/python-quality-check/resources/schemas/python-quality.schema.json`
- `skills/android-quality-check/resources/schemas/android-quality.schema.json`
- `skills/ios-quality-check/resources/schemas/ios-quality.schema.json`
- `.agents/quality/python-quality.json`
- `scripts/estimate_heartbeat.py`
- `tests/test_gfhs_semaphore_and_estimator.py` (new)

Read-only context:
- `.devtool/epic/gate4_fast_path_and_host_semaphore/gate4_fast_path_and_host_semaphore.md`
- `.devtool/epic/gate4_fast_path_and_host_semaphore/bdd_scenarios.md`
- `skills/quality_check/resources/scripts/test_validate_quality_contract.py`
- `tests/test_plq_quality_contracts_and_scaffolder.py`
- `tests/test_runtime_sync_and_dashboard_hardening.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check` (100% Python 3 stdlib, zero third-party packages, zero upward imports into `verify_polyglot_registry.py`, `validate_web_quality.py`, or `lifecycle_runner.py`).
- Using kernel-managed `fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)` on `$REAL_HOME/.d3nexus/locks/heavy_quality_slot_<1..K>.lock` guarantees automatic lock release even on `SIGKILL` and unifies slot contention across isolated profile `HOME` directories on the same physical workstation.
- Keeping `host_heavy_concurrency` (`check_quality.json`) and `heavy_capabilities` (`*-quality.json`) strictly optional and additive preserves 100% backward compatibility with all existing manifests.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` (new): `DEFAULT_HEAVY_CAPABILITIES`, `resolve_lock_dir`, `resolve_heavy_slot_count`, `is_heavy_capability`, `acquire_heavy_capability_slot`.
  - `skills/quality_check/resources/scripts/_provider_manifest_common.py` (`L195-L360`): extend `validate_additive_provider_fields()` to validate optional `"heavy_capabilities"` (list of capability name strings matching `^[a-z0-9_]+$`; finding code `"invalid_heavy_capabilities"`).
  - `skills/quality_check/resources/scripts/validate_quality_contract.py` (`L68-L140`): allow `"host_heavy_concurrency"` in `allowed_top` of `validate_registry()`, rejecting booleans, non-integers, or negative integers with finding code `"invalid_host_heavy_concurrency"`.
  - `skills/quality_check/resources/schemas/check-quality.schema.json` (`L10-L81`): add optional `"host_heavy_concurrency": {"type": "integer", "minimum": 0}`.
  - `skills/flutter-quality-check/resources/schemas/flutter-quality.schema.json` (`L15-L95`): add optional top-level `"heavy_capabilities"`.
  - `skills/rust-quality-check/resources/schemas/rust-quality.schema.json` (`L15-L95`): add optional top-level `"heavy_capabilities"`.
  - `skills/web-quality-check/resources/schemas/web-quality.schema.json` (`L15-L95`): add optional top-level `"heavy_capabilities"`.
  - `skills/python-quality-check/resources/schemas/python-quality.schema.json` (`L15-L95`): add optional top-level `"heavy_capabilities"`.
  - `skills/android-quality-check/resources/schemas/android-quality.schema.json` (`L15-L95`): add optional top-level `"heavy_capabilities"`.
  - `skills/ios-quality-check/resources/schemas/ios-quality.schema.json` (`L15-L95`): add optional top-level `"heavy_capabilities"`.
  - `.agents/quality/python-quality.json`: add `"heavy_capabilities": ["test", "architecture"]` so this repository's `bash scripts/verify.sh` (`architecture`) capability acquires a host heavy slot under concurrent runs.
  - `scripts/estimate_heartbeat.py` (`L182-L375`): add `_resolve_epic_wave_batches()`, `parallel_slots: int | None = None` on `estimate_workload()`, and `--parallel-slots` CLI argument on `build_parser()` / `main()`.
  - `tests/test_gfhs_semaphore_and_estimator.py` (new): Tier A + Tier C1 tests covering `GFHS-HP-01`, `GFHS-HP-02`, `GFHS-EC-01`, `GFHS-EC-02`, `GFHS-AR-01`, `GFHS-FR-01`, `GFHS-FR-02`, `GFHS-FR-03`.
- **Downstream Callers**: `skills/quality_check/resources/scripts/test_validate_quality_contract.py`, `tests/test_plq_quality_contracts_and_scaffolder.py`, `tests/test_slqr_registry_and_schemas.py`, `tests/test_runtime_sync_and_dashboard_hardening.py`.
- **Cross-Platform Bridges**: None (kit Python & JSON Schema contracts).
- **Target Coverage Threshold**: >= 90% across `_host_heavy_semaphore.py`, validator extensions, and `estimate_heartbeat.py` parallel batching.

### BDD SCENARIOS

Covers: GFHS-HP-01, GFHS-HP-02, GFHS-EC-01, GFHS-EC-02, GFHS-AR-01, GFHS-FR-01, GFHS-FR-02, GFHS-FR-03

```gherkin
Scenario: [GFHS-HP-01] [Tier C - Integration] Host heavy-capability semaphore bounds concurrent processes to K=2 while static checks execute with zero wait
Given an isolated lock directory with slot_count=2 and 4 concurrent worker processes acquiring heavy_quality_slot_1..2.lock for 0.30 seconds each
When all 4 heavy workers launch simultaneously alongside a non-heavy static check ("lint")
Then the recorded maximum concurrent heavy-worker count never exceeds 2 and all 4 heavy workers complete with exit code 0
And the non-heavy "lint" check bypasses flock acquisition completely and finishes in under 0.10 seconds while both heavy slots are occupied

Scenario: [GFHS-HP-02] [Tier C - Integration] Registry/provider schemas accept host_heavy_concurrency and heavy_capabilities, .agents/quality/python-quality.json locks architecture, and estimate_heartbeat computes wave max() batches
Given a check_quality.json declaring "host_heavy_concurrency": 2, stack manifests declaring "heavy_capabilities": ["coverage", "test_e2e"], this repository's ".agents/quality/python-quality.json" declaring "heavy_capabilities": ["test", "architecture"], and a 2-task parallel Wave 1 epic where each task touches 4 distinct files
When check-quality.schema.json, validate_quality_contract.py, all 6 "*-quality.schema.json" schemas, all 6 "validate_*_quality.py" validators, is_heavy_capability("architecture", repo_python_manifest), and "estimate_heartbeat.py --epic-dir <slug> --wave 1 --json" execute
Then registry and all 6 stack validators return status "PASS" with 0 findings, is_heavy_capability("architecture", repo_python_manifest) returns True so concurrent "architecture" runs acquire host slots, and estimate_heartbeat.py with default parallel_slots=2 reports estimated_sec equal to 5 + max(25 + 4*5, 25 + 4*5) = 50 seconds instead of the linear sum 95 seconds

Scenario: [GFHS-EC-01] [Tier C - Integration] D3NEXUS_HEAVY_QUALITY_SLOTS=0 disables locking and REAL_HOME unifies lock directory across isolated profile HOME paths
Given two processes with distinct HOME="/tmp/p1" and HOME="/tmp/p2" sharing REAL_HOME="/tmp/shared_host" (and no D3NEXUS_LOCK_DIR override)
When resolve_lock_dir() and resolve_heavy_slot_count() evaluate both environments and D3NEXUS_HEAVY_QUALITY_SLOTS="0"
Then both profile processes resolve the identical lock path "/tmp/shared_host/.d3nexus/locks", and D3NEXUS_HEAVY_QUALITY_SLOTS="0" resolves slot_count=0 yielding slot_index=None with 0 lock files opened

Scenario: [GFHS-EC-02] [Tier C - Integration] estimate_heartbeat preserves legacy linear behavior for flat --tasks-count callers and batches odd task counts cleanly
Given a 3-task Wave 1 epic with task costs [45s, 35s, 30s] under parallel_slots=2 and a standalone flat call estimate_workload(tasks_count=2, files_count=8) without epic_dir
When estimate_workload() evaluates both inputs
Then the 3-task wave estimates 5 + max(45, 35) + max(30) = 80 seconds, while the flat call without epic_dir preserves backward-compatible parallel_slots=1 returning 5 + 2*25 + 8*5 = 95 seconds

Scenario: [GFHS-AR-01] [Tier C - Integration] _host_heavy_semaphore maintains 100% Python 3 stdlib purity and zero upward lifecycle imports
Given "skills/quality_check/resources/scripts/_host_heavy_semaphore.py"
When its AST imports are inspected and the module is imported in a clean Python 3 environment
Then 100% of imported modules belong to the Python 3 standard library and it imports neither verify_polyglot_registry, validate_web_quality, check_task_contract, nor lifecycle_runner

Scenario: [GFHS-FR-01] [Tier C - Integration] Lock-infrastructure open/mkdir failure degrades gracefully with stderr warning while normal flock contention continues polling
Given a lock path blocked by an unopenable path (non-directory file or read-only directory) versus a valid lock file held by another process returning EAGAIN/BlockingIOError
When acquire_heavy_capability_slot executes against both cases
Then the lock-infrastructure open/mkdir error emits one warning to stderr and yields slot_index=None allowing the capability to pass, whereas normal flock EAGAIN/BlockingIOError contention never falls back unlocked and polls until the holder releases

Scenario: [GFHS-FR-02] [Tier C - Integration] Aborted waiter raises HeavySlotAbortedError within 0.50 seconds without triggering unlocked OSError fallback
Given slot_count=1 where heavy_quality_slot_1.lock is held indefinitely by another process
When a waiting caller sets is_aborted() to True after 0.15 seconds
Then acquire_heavy_capability_slot raises HeavySlotAbortedError (not OSError) within 0.50 seconds without running the guarded body unlocked or corrupting the external holder's lock

Scenario: [GFHS-FR-03] [Tier C - Integration] Validator rejects negative or boolean host_heavy_concurrency and malformed heavy_capabilities
Given a check_quality.json with "host_heavy_concurrency": -1 (or true) and a provider manifest with "heavy_capabilities": ["../bad"]
When validate_quality_contract.py and validate_additive_provider_fields() run
Then both fail closed with status "BLOCKED" and finding codes "invalid_host_heavy_concurrency" and "invalid_heavy_capabilities" respectively
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_semaphore_and_estimator.py::test_gfhs_hp_01_semaphore_bounds_concurrency_and_bypasses_static` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_semaphore_and_estimator.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/quality_check/resources/scripts/test_validate_quality_contract.py tests/test_plq_quality_contracts_and_scaffolder.py tests/test_slqr_registry_and_schemas.py tests/test_runtime_sync_and_dashboard_hardening.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/quality_check/resources/scripts/_host_heavy_semaphore.py skills/quality_check/resources/scripts/_provider_manifest_common.py skills/quality_check/resources/scripts/validate_quality_contract.py tests/test_gfhs_semaphore_and_estimator.py && ruff format --check scripts/estimate_heartbeat.py skills/quality_check/resources/scripts/_host_heavy_semaphore.py skills/quality_check/resources/scripts/_provider_manifest_common.py skills/quality_check/resources/scripts/validate_quality_contract.py tests/test_gfhs_semaphore_and_estimator.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/quality_check/resources/scripts/_host_heavy_semaphore.py skills/quality_check/resources/scripts/_provider_manifest_common.py skills/quality_check/resources/scripts/validate_quality_contract.py tests/test_gfhs_semaphore_and_estimator.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_semaphore_and_estimator.py --junitxml=build/test-results/gfhs_task_01.xml` | exit 0; results build/test-results/gfhs_task_01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`validate_quality_contract.py` `L77`, `_provider_manifest_common.py` `L195-L360`, `estimate_heartbeat.py` `L182-L375`)**: `validate_registry()` currently restricts top-level keys to `{"schema_version", "providers", "pool_mounts"}`; `estimate_workload()` currently computes `BASE_SEC + PER_TASK_SEC * resolved_tasks + PER_FILE_SEC * resolved_files + profile_sec + e2e_sec`.
- **New contract**:
  - `_host_heavy_semaphore.py` defines `class HeavySlotAbortedError(Exception): pass` (MUST inherit directly from `Exception`, NOT `InterruptedError` / `OSError`, so cancellation is never caught by filesystem `OSError` fallback handlers), `DEFAULT_HEAVY_CAPABILITIES = frozenset({"coverage", "diff_coverage", "test", "test_unit", "test_e2e", "acceptance", "wasm", "ffi"})`, `resolve_lock_dir(env=None)`, `resolve_heavy_slot_count(registry_data=None, env=None, lock_dir=None)`, `is_heavy_capability(cap_name, manifest_data=None)`, and `@contextlib.contextmanager def acquire_heavy_capability_slot(...) -> Iterator[int | None]`. Also configure `"heavy_capabilities": ["test", "architecture"]` in `.agents/quality/python-quality.json`.
  - In `resolve_heavy_slot_count(registry_data=None, env=None, lock_dir=None)`: let `active_env = os.environ if env is None else env` and `effective_lock_dir = str((lock_dir or resolve_lock_dir(active_env)).resolve())`. First check lock-directory-scoped re-entrancy: if `active_env.get("D3NEXUS_HEAVY_SLOT_HELD_DIR") == effective_lock_dir`, return `0` immediately (so nested provider invocations sharing the parent's effective lock directory — even when `D3NEXUS_LOCK_DIR` is explicitly set in `GFHS-AR-02` — reuse the ancestor's held slot without self-deadlock at `K=1`, while inner tests specifying a distinct `D3NEXUS_LOCK_DIR` still test real contention!). Second check test-runner isolation: if (`active_env.get("VERIFY_SH_ACTIVE") == "1"` or `"PYTEST_CURRENT_TEST"` in active_env) and `"D3NEXUS_LOCK_DIR"` not in active_env and `"D3NEXUS_HEAVY_QUALITY_SLOTS"` not in active_env and not (isinstance(registry_data, Mapping) and "host_heavy_concurrency" in registry_data), return `0`. Then resolve `D3NEXUS_HEAVY_QUALITY_SLOTS` -> `registry_data["host_heavy_concurrency"]` -> `2` (`<= 0` returns `0`).
  - Contention vs Lock-Infrastructure Failure Separation in `acquire_heavy_capability_slot`:
    1. Wrap `lock_dir.mkdir(parents=True, exist_ok=True)` and `os.open(slot_path, os.O_CREAT | os.O_RDWR, 0o644)` in a dedicated `try ... except OSError as infra_err:` block: if creating the directory or opening the lock file fails (`PermissionError`, `EROFS`, `ENOTDIR`, `ENOENT`, etc.), write `[quality_check] warning: host heavy semaphore unavailable (<infra_err>); proceeding unlocked\n` to `sys.stderr` and `yield None` immediately.
    2. Once `fd` is open, call `fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)` inside its own `try ... except OSError as lock_err:` block: if `isinstance(lock_err, BlockingIOError)` or `lock_err.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES)`, treat it strictly as **normal lock contention** (`os.close(fd)` and try the next slot `1..slot_count`, then sleep/poll in `0.25s` slices checking `is_aborted()` -> `raise HeavySlotAbortedError("aborted while waiting for host heavy slot")` and calling `on_wait_tick()`). Only if `lock_err.errno in (errno.ENOSYS, errno.ENOLCK)` (filesystem does not support `flock`), close `fd`, emit the stderr warning, and `yield None`. Never catch `HeavySlotAbortedError` in any fallback block!
  - In `estimate_heartbeat.py`: when `epic_dir is not None` and `tasks_count is None and files_count is None`, `effective_slots = 2 if parallel_slots is None else max(1, int(parallel_slots))`; when `epic_dir is None`, `effective_slots = 1 if parallel_slots is None else max(1, int(parallel_slots))`. For epic/wave task entries with `effective_slots >= 2`, compute wave task/file cost per selected layer by sorting pending tasks in deterministic `_task_sort_key` order, slicing into batches of size `effective_slots`, and summing `max(PER_TASK_SEC + PER_FILE_SEC * len(set(t["allowed_files"])) for t in batch)` across batches! When explicit `tasks_count` without `epic_dir` is given and `effective_slots >= 2`, distribute files evenly or batch `ceil(resolved_tasks / effective_slots)` cleanly. Include `"parallel_slots": effective_slots` in the returned dictionary.
  - In TDD `RED` (`V1`), write `test_gfhs_hp_01_semaphore_bounds_concurrency_and_bypasses_static` importing `_host_heavy_semaphore` before creating the module (or raising `NotImplementedError` stub) so `V1` exits `1` with `"FAILED"` during pytest execution (use an assertion/stub failure inside the test body rather than module-level `ImportError` collection error so pytest prints `FAILED`).

## Definition of Done

- [x] `_host_heavy_semaphore.py` implements `K=2` `fcntl.flock` slot acquisition, `$REAL_HOME` lock directory unification, `D3NEXUS_HEAVY_QUALITY_SLOTS=0` bypass, `0.25s` abort/heartbeat-aware polling, and read-only `OSError` fallback using 100% Python 3 stdlib (V2, V5) — exit 0, 9 passed
- [x] `validate_quality_contract.py`, `check-quality.schema.json`, `_provider_manifest_common.py`, and all 6 `*-quality.schema.json` files accept `host_heavy_concurrency` and `heavy_capabilities` and fail closed on invalid values (V2, V3, V5) — exit 0, 9 passed (V2/V5), 75 passed + 10 subtests (V3)
- [x] `scripts/estimate_heartbeat.py` supports `--parallel-slots` wave `max()` batching while preserving flat-call backward compatibility (V2, V3, V5) — exit 0, 9 passed (V2/V5), 75 passed + 10 subtests (V3)
- [x] All 8 assigned scenarios (`GFHS-HP-01`, `GFHS-HP-02`, `GFHS-EC-01`, `GFHS-EC-02`, `GFHS-AR-01`, `GFHS-FR-01`, `GFHS-FR-02`, `GFHS-FR-03`) pass with JUnit XML written to `build/test-results/gfhs_task_01.xml` (V2, V5) — exit 0, 9 passed, 8/8 BDD scenarios PASS
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed Python files (V4) — exit 0, 0 ruff issues, 5 formatted, 11 files mypy clean

## Dependencies & Blockers

- None (Wave 1 root task, parallel with Task 02).

## References & Rollback

- Reference HLD: [gate4_fast_path_and_host_semaphore.md](gate4_fast_path_and_host_semaphore.md)
- Rollback: Revert modified validator/schema/`estimate_heartbeat.py` files and delete `_host_heavy_semaphore.py` and `tests/test_gfhs_semaphore_and_estimator.py`.

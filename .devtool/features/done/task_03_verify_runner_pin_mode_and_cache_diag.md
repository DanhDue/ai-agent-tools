---
id: "task_03_verify_runner_pin_mode_and_cache_diag"
status: "done"
priority: "high"
assignee: null
epic: "multi-epic-landing-queue"
dueDate: null
created: "2026-12-29T15:45:00+07:00"
modified: "2026-12-29T12:19:40Z"
completedAt: "2026-12-29T12:19:40Z"
labels: ["architecture", "concurrency", "quality-gate"]
order: "03"
review_tier: "full"
---

# Task 03: Integrate Gate Turn, Disk Preflight, Pinned-Base Mode, and Cache Diagnostics

## Epic Reference

- **HLD**: [multi_epic_landing_queue.md](../../epic/multi_epic_landing_queue/multi_epic_landing_queue.md)
- **Source Spec**: [2026-12-29-multi-epic-landing-queue-design.md](../../epic/multi_epic_landing_queue/2026-12-29-multi-epic-landing-queue-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/multi_epic_landing_queue/bdd_scenarios.md)
- **LCD**: `LCD-1`, `LCD-2`, `LCD-3`

## Requirement Analysis

1. In `verify_polyglot_registry.py` (`_execute_all`, `L4555+`):
   - When `<git-common-dir>/d3nexus/landing-queue/state.json` holds an `active_turn` for the current branch/epic, atomically transition `SYNCING -> VERIFYING`, record `(pid, started)`, and refresh `active_turn.heartbeat_at` while waiting for and holding `heavy_gate_turn.lock` (never holding `queue.lock` across the wait or run; `LCD-1`). Clear the runner PID heartbeat link cleanly on exit.
   - Acquire `acquire_heavy_gate_turn()` around `epic` and `release` `--execute` runs. Nested capability slots inside keep using `_host_heavy_semaphore` as today.
   - Call `preflight_low_swap_disk(repo_root, gate_profile=requested_profile, registry_data=registry_data)` before starting any heavy provider command; on block, return `BLOCKED` with `host_low_swap_disk` without executing sentinel/provider commands. In `_unlink_receipt()` (`L4238-L4244`), preserve an existing `profile == "pr"` receipt when an `epic`/`release` run exits `BLOCKED` before executing providers (`MLQ-FR-03`).
2. Mid-run base movement detection (Obs `2538`):
   - Record `start_base_sha` before running providers and re-read `end_base_sha` after providers finish.
   - If `base_mode == "branch"` and `end_base_sha != start_base_sha`, compute overlapping files between `<start_base_sha>..<end_base_sha>` and `<start_base_sha>...HEAD`, print `BASE_MOVED_DURING_RUN: <files>` (or `no overlap`), and stamp `"base_moved_during_run": True` and `"landing_certified": False` on `gate4_receipt.json` (never certifying a mid-run moved base!).
3. Explicit pinned-base mode (`base_pin_sha`, `LCD-3`):
   - Detect `"pinned"` by checking symbolic `"HEAD"` and `git show-ref --verify --quiet <ref>` (plus `refs/heads/`, `refs/remotes/`, `refs/tags/`) so `"HEAD"` and full refnames (`refs/heads/develop`) classify as `"branch"`, while raw commit SHAs classify as `"pinned"` (or accept `--base-mode {auto,pinned,branch}`).
   - Resolve `base_branch` via `resolve_default_base_ref(repo_root, registry_data, None)` and stamp `"base_mode": "pinned" | "branch"`, `"base_branch": "<branch>"`, `"base_moved_during_run": bool`, and `"landing_certified": bool` onto `gate4_receipt.json` (`L4663-L4676`).
   - Allow `--mark-pre-review-complete` on `pinned` receipts.
   - In `mark_gate4_complete_on_receipt(pre_review=False)` (`L1772-L1892`) and `receipt_reuse_failure()` (`L1895-L1959`, for `branch` mode), refuse any receipt with `base_mode == "pinned"`, `landing_certified is False`, or `base_moved_during_run is True` with `reason: "pinned_base_not_landing_certified"` / `"base_moved_during_run"`.
   - In `main()` (`L5122-L5155`) and `finalize_pre_review_receipt()` (`L2255+`) / `_rebind_receipt()` (`L1962-L2172`): resolve pinned-receipt upgrades strictly against a **live branch ref** (`args.base_ref` if it is a branch ref, else `receipt["base_branch"]` / `resolve_default_base_ref(..., None)` — never defaulting `rebind_base` to a raw `<pin_sha>`!). Permit `rec_base != req_base` at `L2005` **only** for `pinned -> branch` upgrades when `rev(base_branch) == receipt["base_sha"]` and `merge_base(base_branch, HEAD) == receipt["merge_base_sha"]`, upgrading in place to `base_mode: "branch"`, `base_ref: base_branch`, and `landing_certified: true` (`LCD-3`).
4. Cache diagnostics (`_capability_cache.py` + `verify_polyglot_registry.py`):
   - Store both `base_sha` and an additive `base_independent_key` (hashing closure + command template + `key_commands` without `base_sha`) inside the cache record metadata (`store`, `L522+`). Report `reason: "base_ref_moved"` inside `_serve` (`L305+`) and `_peek_locked` (`L347+`) **iff** `base_independent_key` matches and `base_sha` differs (zero cache-key weakening; closure edits + base moves still report `key_mismatch`).
   - Emit a `--plan` advisory warning line whenever a heavy capability command embeds `{base_ref}` (`L3816,4430`), and render `PLAN_WARN:` lines from `res["warnings"]` inside `format_plan_compact_output()` (`L4795-L4810`).

## Impact Analysis & Blast Radius

- `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`L1772-L1892`: `mark_gate4_complete_on_receipt`, `L1962-L2172`: `_rebind_receipt`, `L2255`: `finalize_pre_review_receipt`, `L3816,4430`: `uses_base_ref`, `L4555+`: `_execute_all`, `L4663-L4676`: receipt write)
- `skills/quality_check/resources/scripts/_capability_cache.py` (`L164-L200`: `_static_key_parts`, `L305-L346`: `_serve`, `L347-L385`: `_peek_locked`, `L522-L592`: `store`)
- Downstream regression suites: `tests/test_g4t_capability_cache.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_gpr_pre_review_receipt_integration.py`, `tests/test_vint_gate4_binding_integration.py`, `tests/test_vint_e2e_acceptance.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`.

## Files

Allowed files:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/quality_check/resources/scripts/_capability_cache.py`
- `tests/test_mlq_pinned_base_and_cache_integration.py` (new)

Read-only context:
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`
- `tests/test_g4t_capability_cache.py`
- `tests/test_gpr_pre_review_receipt_integration.py`
- `tests/test_vint_gate4_binding_integration.py`

## Decisions Already Made

- **Source (`verify_polyglot_registry.py:3816,4430`)**: `uses_base_ref = any("{base_ref}" in arg for arg in cmd)`. Warn in `--plan` output when a heavy capability sets `uses_base_ref=True`, advising splitting `coverage` from `diff_coverage`.
- **Source (`verify_polyglot_registry.py:4663-4676`)**: Receipt JSON currently records `status`, `profile`, `repository_sha`, `verified_code_sha`, `code_tree_sha`, `base_ref`, `base_sha`, `merge_base_sha`, `gate4_complete`, `timestamp`. Add `base_mode`, `base_branch`, and `landing_certified` additively so existing readers remain compatible (`LCD-3`).
- **Source (`_capability_cache.py:164-200`)**: Do NOT drop `base_sha` from `_static_key_parts()` when `uses_base_ref=True` — only record `base_sha` alongside `key` to surface `reason: "base_ref_moved"` accurately when the static closure/command match except for `base_sha`.
- **Source (`verify_polyglot_registry.py:4555+`)**: Acquire `heavy_gate_turn.lock` strictly inside `epic`/`release` `--execute`; never lock during `--plan`, `pr`, or static-only checks.

### BDD SCENARIOS

Covers: MLQ-HP-05, MLQ-EC-04, MLQ-ST-03, MLQ-ST-04, MLQ-AR-03, MLQ-FR-03

```gherkin
Scenario: [MLQ-HP-05] [Tier C - Integration] Pinned Pre-Review Gate passes with pinned metadata and upgrades only when live base matches
  Given a clean epic branch with a passing epic run invoked via --base-ref <pin_sha>
  When --mark-pre-review-complete runs, followed by --finalize-pre-review --epic-dir <dir> --base-ref develop while rev(develop) == <pin_sha> and merge_base matches
  Then the Pre-Review receipt records base_mode: "pinned" and landing_certified: false, --mark-pre-review-complete succeeds, and --finalize-pre-review upgrades the receipt to base_mode: "branch" and landing_certified: true

Scenario: [MLQ-EC-04] [Tier C - Integration] Heavy capability embedding base_ref warns on --plan and reports base_ref_moved on cache miss
  Given a manifest whose heavy coverage capability command contains {base_ref} and a warm cache stored against base_sha_1
  When develop advances to base_sha_2 and verify_polyglot_registry.py --plan plus _capability_cache.lookup() execute
  Then --plan emits a cache-invalidation warning naming the heavy capability and _capability_cache.lookup() returns hit: False with reason: "base_ref_moved"

Scenario: [MLQ-ST-03] [Tier C - Integration] VERIFYING lease does not expire while matching heavy_gate_turn.lock is live, and expires 15m after lock exit
  Given epic-1 holds VERIFYING with matching (pid, started) in heavy_gate_holder.json while heavy_gate_turn.lock is held
  When status runs after 90 minutes with the lock still held, and then runs again 16 minutes after the lock closes without state transition
  Then at 90 minutes active_turn stays VERIFYING with no expiry, and at 16 minutes post-exit it releases cleanly to PARKED_READY (if receipt exists) or QUEUED

Scenario: [MLQ-ST-04] [Tier C - Integration] Base branch moving mid-run emits BASE_MOVED_DURING_RUN and prevents landing_certified
  Given a verify_polyglot_registry.py --profile epic --base-ref develop --execute run where develop receives a commit touching a branch-modified file between gate start and gate finish
  When the run completes
  Then output includes BASE_MOVED_DURING_RUN: naming the overlapping file, and gate4_receipt.json does not set landing_certified: true

Scenario: [MLQ-AR-03] [Tier C - Integration] Pinned-base receipts cannot be landing-certified when live base moved
  Given a PASS gate4_receipt.json with base_mode: "pinned" against pin_sha, and develop has moved by one commit beyond pin_sha
  When mark_gate4_complete_on_receipt() and finalize_pre_review_receipt() run
  Then both refuse with reason: "pinned_base_not_landing_certified" and leave landing_certified: false

Scenario: [MLQ-FR-03] [Tier C - Integration] Preflight disk/memory failure unlinks no valid prior PR receipt and exits BLOCKED without running commands
  Given D3NEXUS_SIMULATE_FREE_DISK_GB=10.0 and D3NEXUS_GATE_MIN_FREE_DISK_GB=20.0 with a sentinel command that creates a marker file if executed
  When verify_polyglot_registry.py --profile epic --execute runs
  Then it returns BLOCKED with blocker code host_low_swap_disk, the sentinel marker file does not exist, and heavy_gate_turn.lock is released
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_pinned_base_and_cache_integration.py::test_mlq_hp_05_pinned_receipt_upgrade_when_base_unchanged` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_pinned_base_and_cache_integration.py::test_mlq_fr_03_disk_preflight_blocks_before_commands` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short tests/test_mlq_pinned_base_and_cache_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_g4t_capability_cache.py tests/test_g4t_pre_review_gate.py tests/test_gpr_pre_review_receipt_integration.py tests/test_vint_gate4_binding_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff format --check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/_capability_cache.py tests/test_mlq_pinned_base_and_cache_integration.py && ruff check skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/_capability_cache.py tests/test_mlq_pinned_base_and_cache_integration.py && mypy --ignore-missing-imports skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/quality_check/resources/scripts/_capability_cache.py tests/test_mlq_pinned_base_and_cache_integration.py` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mlq_pinned_base_and_cache_integration.py --junitxml=build/test-results/task_03_mlq.xml` | exit 0; results build/test-results/task_03_mlq.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- Any existing receipt or cache test fails because of the additive receipt fields (`LCD-3`).
- `verify_polyglot_registry.py` behaves differently from the cited `Decisions Already Made` lines.
- Any cache change weakens key matching or allows stale `base_sha` hits when `uses_base_ref=True`.
- Verification requires raising a size cap or weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/multi_epic_landing_queue/task_01_landing_queue_core_cli_and_hooks.md), [Task 02](../../epic/multi_epic_landing_queue/task_02_heavy_gate_turn_and_disk_preflight.md)

## Definition of Done

- [x] `verify_polyglot_registry.py` acquires `heavy_gate_turn.lock` for `epic`/`release` `--execute` and blocks on `preflight_low_swap_disk()` before running commands (V2, V3, V6) — V2 exit 1 RED PASS; V3 exit 0, 11 passed; V6 exit 0, 6 BDD cases passed (11 total)
- [x] `BASE_MOVED_DURING_RUN` prints overlapping files and prevents `landing_certified: true` when branch base moved mid-run (V3, V6) — V3 exit 0, 11 passed; V6 exit 0, 6 BDD cases passed
- [x] `base_mode` / `landing_certified` receipt checks refuse `pinned` certification when base moved and allow in-place upgrade only when live base matches exactly (V1, V3, V6) — V1 exit 1 RED PASS; V3 exit 0, 11 passed; V6 exit 0, 6 BDD cases passed
- [x] `_capability_cache.py` surfaces `base_ref_moved` on miss and `--plan` warns on heavy capabilities containing `{base_ref}` (V3, V4) — V3 exit 0, 11 passed; V4 exit 0, 137 passed
- [x] All regression and `TIER-B` checks pass cleanly (V4, V5) — V4 exit 0, 137 passed; V5 exit 0 (`ruff format --check`, `ruff check`, `mypy`: 0 issues); extra `test_dwpc_clean_tree_and_headless_env.py` + `test_vint_e2e_acceptance.py`: 14 passed
- [ ] Human review of `task_03` diff completes (Gate 5)

---
id: "task_05_sync_contracts_two_phase_and_guards"
status: "done"
priority: "high"
assignee: null
epic: "multi-epic-landing-queue"
dueDate: null
created: "2026-12-29T15:45:00+07:00"
modified: "2026-12-29T12:30:27Z"
completedAt: "2026-12-29T12:30:27Z"
labels: ["contract", "governance", "reliability"]
order: "05"
review_tier: "full"
---

# Task 05: Add Two-Phase Contract Ack Guards and Obs 2533/2534/2629 Fixes

## Epic Reference

- **HLD**: [multi_epic_landing_queue.md](../../epic/multi_epic_landing_queue/multi_epic_landing_queue.md)
- **Source Spec**: [2026-12-29-multi-epic-landing-queue-design.md](../../epic/multi_epic_landing_queue/2026-12-29-multi-epic-landing-queue-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/multi_epic_landing_queue/bdd_scenarios.md)
- **Observations**: `#2533`, `#2534`, `#2629`

## Requirement Analysis

1. **Obs `2533` — Accept unchanged pre-acknowledged live snapshot in `cmd_diff_check`:**
   - Inside Satellite mode evaluation (`sync_contracts.py:3060-3075`), when mapped source files changed and `base_d_info` exists with `base_d_info.get("snapshot_id") == live_snapshot_id` and `head_d_info == base_d_info`, mark `domain_covered = True` with `domain_proof = "pre_acknowledged_live_snapshot"`.
   - Keep strict failure whenever `base_d_info["snapshot_id"] != live_snapshot_id` (zero check weakening).
2. **Obs `2534` — Trunk fallback when configured standard trunk `base_ref` is missing locally:**
   - In `cmd_diff_check` (`L2525-L2545`), when the caller did not pass an explicit `--base-ref` and `head_map_data["base_ref"]` is a standard trunk name (`{"develop", "main", "master"}` or `origin/<trunk>`) that does not resolve locally, probe trunk refs using the same fallback chain as `verify_polyglot_registry.resolve_default_base_ref` (`origin/HEAD` ancestor-aware, then sole local `develop` or `main`, or the trunk `HEAD` forked from). Still fail closed `BLOCKED` (exit `2`) when ambiguous, absent, when an explicit `--base-ref` does not resolve, or when a non-trunk configured `base_ref` (e.g., `"nonexistent_branch_12345"` in `test_sync_contracts.py:1505-1531` `test_cdg_fr_02_unresolvable_base_ref_unlinked_domain_or_broken_topology`) fails to resolve.
3. **Obs `2629` — Stale tracked snapshot warning after `cmd_ack`:**
   - After `save_sync_state_atomic`, when `prev_snapshot_id` existed and differs from `current_snapshot_id`, scan tracked files (`git ls-files -z`, excluding `.devtool/archive/`, `*.log`, and `.agents/contract_sync.json`) for the literal `prev_snapshot_id` string and emit `WARNING: STALE_SNAPSHOT_REFERENCES:` on `stderr` listing each path (e.g., stale committed briefs).
4. **Base-branch guard on `cmd_ack` (Obs `2533`):**
   - Refuse running `cmd_ack` directly while `HEAD` is on a base branch (`develop`, `main`, or configured `base_ref`) with exit `1`, unless `--allow-on-base` is explicitly passed (for Unit 0 contract landings). Non-git fixtures or detached `HEAD` (where `git symbolic-ref --quiet --short HEAD` returns non-zero) are unaffected.
   - Never add or recommend `--all-rfcs`.

## Impact Analysis & Blast Radius

- `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` (`L2096-L2302`: `cmd_ack`, `L2401-L3170`: `cmd_diff_check`, `L3064-L3075`: Satellite proof check, `L3172+`: argparse `--allow-on-base`).
- Downstream Contract Diff-Check Gate suites:
  - `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py`
  - `tests/test_ohk_cmr_and_contracts.py`
  - `tests/test_asdl_sync_contracts_integration.py`

## Files

Allowed files:
- `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`
- `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` (amend) — pass --allow-on-base on intentional base-branch fixture setup ack calls and advance the Hub live snapshot after Satellite base commit in `test_cdg_ec_05` and `test_cdg_st_03` so un-acked Satellite edits continue to test exit 1 under Obs 2533
- `tests/test_asdl_sync_contracts_integration.py` (amend) — pass --allow-on-base on intentional base-branch fixture setup ack calls
- `tests/test_ohk_cmr_and_contracts.py` (amend) — pass --allow-on-base on intentional base-branch fixture setup ack calls
- `tests/test_mlq_sync_contracts_integration.py` (new)
- `tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py` (amend) — pass --allow-on-base on intentional base-branch fixture setup ack calls
- `tests/test_qpbs_e2e_acceptance_integration.py` (amend) — pass --allow-on-base on intentional base-branch fixture setup ack calls

Read-only context:
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`

## Decisions Already Made

- **Source (`skills/sync-shared-contracts/resources/scripts/sync_contracts.py:3064-3070`)**: Currently `was_added_or_updated = (base_d_info is None) or (head_d_info != base_d_info)` and `snapshot_matched = head_d_info.get("snapshot_id") == live_snapshot_id`. Add the exact `elif` branch for `base_d_info is not None and head_d_info == base_d_info and base_d_info.get("snapshot_id") == live_snapshot_id` -> `domain_proof = "pre_acknowledged_live_snapshot"`.
- **Source (`skills/quality_check/resources/scripts/verify_polyglot_registry.py:1465-1538`)**: Reuse `resolve_default_base_ref` semantics (via import or clean shared helper without upward lifecycle deps) only when `--base-ref` is omitted and a configured standard trunk `base_ref` (`{"develop", "main", "master"}` or `origin/<trunk>`) is missing locally; non-trunk unresolvable values stay `BLOCKED` (exit `2`, preserving `test_sync_contracts.py:1505-1531` `test_cdg_fr_02`).
- **New contract (`sync_contracts.py cmd_ack`)**: Add `--allow-on-base` CLI flag (default `False`). Check `git symbolic-ref --quiet --short HEAD` against `{"develop", "main"}` plus configured `contract_map.json` `base_ref` when present. Emit `WARNING: STALE_SNAPSHOT_REFERENCES:` to `stderr` after writing the updated watermark whenever tracked files still embed `prev_snapshot_id`.
- **Fixture amendment policy**: Only pass `--allow-on-base` on intentional base-branch fixture setup `ack` calls before branching — `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` (`L704, L1004, L1190, L1374`; keep `test_cdg_fr_02` and non-git tests unchanged), `tests/test_asdl_sync_contracts_integration.py` (`L206, L401, L436, L553, L575, L661, L676, L804, L828, L873, L884, L950, L972, L982`), and `tests/test_ohk_cmr_and_contracts.py` (`L444`; `L566` already runs on `feat/ui-polish` from `L470`). No assertion is weakened or deleted.
- **Mid-Stage-3 amendment (Obs 2533 fixture alignment & V5 format scope)**: In `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py`, advance the Hub contract snapshot after Satellite `develop` base ack in `test_cdg_ec_05` (move the existing `Hub satellite sync` edit before `exit_sat1`) and `test_cdg_st_03` (append a Hub contract update before `feat/sibling`) so both failure-path fixtures represent a diverged live snapshot and keep every `assertEqual(..., 1)` assertion untouched. Narrow `V5` `ruff format --check` to the 4 already-formatted files (`sync_contracts.py`, `test_asdl_sync_contracts_integration.py`, `test_ohk_cmr_and_contracts.py`, `test_mlq_sync_contracts_integration.py`) while keeping `ruff check` and `mypy` across all 5 files, avoiding unrelated whole-file reformatting churn in `test_sync_contracts.py` (which is excluded from `.agents/quality/python-quality.json` `format`).

### BDD SCENARIOS

Covers: MLQ-HP-07, MLQ-EC-06, MLQ-AR-05

```gherkin
Scenario: [MLQ-HP-07] [Tier C - Integration] diff-check accepts unchanged Satellite live snapshot already acknowledged at merge base
  Given a Satellite repository whose merge_base .agents/contract_sync.json already matches the live snapshot_id of shared-contracts/<domain>/
  When a branch edits mapped source files without modifying .agents/contract_sync.json and runs sync_contracts.py diff-check --base-ref develop --json
  Then diff-check exits 0 (PASS) and records proof: "pre_acknowledged_live_snapshot" for that domain

Scenario: [MLQ-EC-06] [Tier C - Integration] diff-check falls back across trunk refs when configured base_ref is missing locally
  Given a repository whose .agents/contract_map.json declares base_ref: "develop" but only local main exists
  When sync_contracts.py diff-check --json runs without --base-ref
  Then it resolves main using the shared trunk-fallback priority and evaluates cleanly instead of failing BLOCKED on missing develop (and still fails closed BLOCKED when neither develop nor main exists)

Scenario: [MLQ-AR-05] [Tier C - Integration] sync_contracts ack warns on stale tracked snapshot references and refuses running directly on base branch
  Given a tracked docs/contract_brief.md pinning prev_snapshot_id and HEAD checked out on develop
  When sync_contracts.py ack --rfc RFC-001 runs on develop, then on a feature branch with --allow-on-base tested separately on develop
  Then the unflagged develop run exits 1 refusing base-branch ack, the feature-branch ack succeeds while printing WARNING: STALE_SNAPSHOT_REFERENCES: naming docs/contract_brief.md, and --allow-on-base permits Unit 0 ack on develop
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_sync_contracts_integration.py::test_mlq_hp_07_pre_acknowledged_live_snapshot` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_sync_contracts_integration.py::test_mlq_ar_05_ack_base_guard_and_stale_ref_warning` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short tests/test_mlq_sync_contracts_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py tests/test_ohk_cmr_and_contracts.py tests/test_asdl_sync_contracts_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff format --check skills/sync-shared-contracts/resources/scripts/sync_contracts.py tests/test_asdl_sync_contracts_integration.py tests/test_ohk_cmr_and_contracts.py tests/test_mlq_sync_contracts_integration.py && ruff check skills/sync-shared-contracts/resources/scripts/sync_contracts.py skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py tests/test_asdl_sync_contracts_integration.py tests/test_ohk_cmr_and_contracts.py tests/test_mlq_sync_contracts_integration.py && mypy --ignore-missing-imports skills/sync-shared-contracts/resources/scripts/sync_contracts.py skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py tests/test_asdl_sync_contracts_integration.py tests/test_ohk_cmr_and_contracts.py tests/test_mlq_sync_contracts_integration.py` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mlq_sync_contracts_integration.py --junitxml=build/test-results/task_05_mlq.xml` | exit 0; results build/test-results/task_05_mlq.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- Any existing `test_sync_contracts.py`, `test_ohk_cmr_and_contracts.py`, or `test_asdl_sync_contracts_integration.py` assertion fails unexpectedly.
- Any change permits an outdated `merge_base` snapshot (`!= live_snapshot_id`) to pass `diff-check`.
- Verification requires raising a size cap or weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: None (Wave 1)

## Definition of Done

- [x] `cmd_diff_check` reports `proof: "pre_acknowledged_live_snapshot"` only when `merge_base` already acknowledged the exact live snapshot (V1, V3, V6) — V1 RED exit 1; V3 3 passed (3.68s); V6 3 passed (3.90s, fresh junitxml)
- [x] `cmd_diff_check` falls back across trunk refs when configured `base_ref` is missing locally and fails closed otherwise (V3, V6) — V3 3 passed (3.68s); V6 `test_mlq_ec_06_diff_check_trunk_fallback` passed
- [x] `cmd_ack` refuses base-branch runs unless `--allow-on-base` is passed and warns on tracked stale-snapshot references (V2, V3, V6) — V2 RED exit 1; V3 3 passed (3.68s); V6 `test_mlq_ar_05_ack_base_guard_and_stale_ref_warning` passed
- [x] Regression suites and `TIER-B` checks pass cleanly (V4, V5) — V4 46 passed (15.91s); V5 4 files formatted, ruff check passed, mypy clean in 5 files
- [ ] Human review of `task_05` diff completes (Gate 5)

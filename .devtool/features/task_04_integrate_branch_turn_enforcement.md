---
id: "task_04_integrate_branch_turn_enforcement"
status: "todo"
priority: "high"
assignee: null
epic: "multi-epic-landing-queue"
dueDate: null
created: "2026-12-29T15:45:00+07:00"
modified: "2026-12-29T15:45:00+07:00"
completedAt: null
labels: ["concurrency", "architecture", "safety"]
order: "04"
review_tier: "full"
---

# Task 04: Enforce Landing Queue Turn and Certified Receipts in integrate_branch land

## Epic Reference

- **HLD**: [multi_epic_landing_queue.md](../epic/multi_epic_landing_queue/multi_epic_landing_queue.md)
- **Source Spec**: [2026-12-29-multi-epic-landing-queue-design.md](../epic/multi_epic_landing_queue/2026-12-29-multi-epic-landing-queue-design.md)
- **BDD Suite**: [bdd_scenarios.md](../epic/multi_epic_landing_queue/bdd_scenarios.md)
- **LCD**: `LCD-1`

## Requirement Analysis

1. Update `integrate_branch.py` (`cmd_land`, `L867-L955`, and `build_parser`, `L1228+`) to add optional `--break-turn` and `--confirm-text` flags (owner emergency override only, logged to `history`).
2. Before checking `is_ancestor(old_base, sha)` and merging into `args.base`, acquire `queue.lock` via `scripts/landing_queue.py` (never waiting on `heavy_gate_turn.lock`; deadlock-free order):
   - Evaluate lazy TTLs (`LCD-1`).
   - Refuse with exit `3` (`EXIT_PRECONDITION`) if `active_turn` belongs to a different epic (naming holder epic, sub-state, `since`, and remaining TTL), unless `--break-turn --confirm-text` is explicitly supplied.
   - If `active_turn` is empty and no epics wait ahead in the queue, create an ephemeral `LANDING` turn for the duration of the merge and release it on exit so single-epic repos need zero manual enqueue/claim steps.
   - If `active_turn` is empty while other epics wait in the queue, refuse with exit `3` prompting `d3nexus landing-queue claim`.
3. Enforce receipt certification before merging (when `build/quality/gate4_receipt.json` is present):
   - Refuse with exit `3` if `receipt.get("base_mode") == "pinned"` or `receipt.get("landing_certified") is False` or (when `base_sha` is recorded) `receipt["base_sha"] != rev(args.base)`.
   - Never weaken existing `cmd_land` checks (`.gate4_active.lease`, clean tree, closure guard, ledger set-aside, `check_landed` rollback).
4. Export `D3NEXUS_LANDING_TOKEN=<active_turn.token>` strictly into the `git merge` subprocess environment (never logged or echoed) so opt-in local hooks accept the authorized merge.
5. On merge/hook failure or `check_landed` rollback: revert `active_turn.state` from `LANDING` back to `AWAITING_OWNER` (or clear ephemeral turn). On success: mark the epic `LANDED`, increment `pass_over_count` on eligible unparked waiting epics with earlier `review_done_at`, remove `pins/<epic>.json`, and release `active_turn`.

## Impact Analysis & Blast Radius

- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py` (`L867-L955`: `cmd_land`, `L1228+`: `build_parser`)
- Downstream regression suites: `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py`, `tests/test_gpr_readiness_and_landing_integration.py`, `tests/test_rbc_land_drops_target.py`.

## Files

Allowed files:
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`
- `tests/test_mlq_land_turn_integration.py` (new)

Read-only context:
- `scripts/landing_queue.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py`
- `tests/test_gpr_readiness_and_landing_integration.py`

## Decisions Already Made

- **Source (`skills/finishing-a-development-branch/resources/scripts/integrate_branch.py:867-955`)**: `cmd_land` already raises `Refusal(..., EXIT_PRECONDITION)` (exit `3`) for lease/ancestry/closure preconditions and invokes `git(..., cwd=checkout, check=False)` for `--no-ff` merges.
- **New contract (`cmd_land`, `LCD-1`)**: Acquire `queue.lock` for check+transition only, release `queue.lock` during `git merge` (keeping `active_turn.state="LANDING"` with `10 min` TTL and random `token`), and re-acquire `queue.lock` in `finally:` to mark `LANDED` or roll back to `AWAITING_OWNER` (or clear ephemeral turn).
- **New contract (`cmd_land`)**: Existing repositories/tests that run `integrate_branch.py land` with no `gate4_receipt.json` on disk keep passing via the empty-queue ephemeral turn path, while any existing `gate4_receipt.json` declaring `base_mode: "pinned"` or `landing_certified: false` is refused exit `3`.

### BDD SCENARIOS

Covers: MLQ-HP-06, MLQ-EC-05, MLQ-AR-04, MLQ-FR-04

```gherkin
Scenario: [MLQ-HP-06] [Tier C - Integration] Authorized turn holder lands cleanly and updates pass_over_count and pin cleanup
  Given epic-b (review_done_at=14:05) holds AWAITING_OWNER while eligible epic-a (review_done_at=14:00) is waiting in QUEUED and epic-b has a landing_certified: true receipt matching live develop
  When integrate_branch.py land --verified <sha> --title "[EPIC_B] Land" --base develop executes
  Then cmd_land verifies active_turn, merges --no-ff with D3NEXUS_LANDING_TOKEN, removes epic-b and its pins/epic-b.json, clears active_turn, and increments epic-a.pass_over_count from 0 to 1

Scenario: [MLQ-EC-05] [Tier C - Integration] Empty-queue single-epic land creates an ephemeral turn automatically
  Given a repository with an empty landing queue, no active_turn, and a certified live-base Gate 4 receipt
  When integrate_branch.py land --verified <sha> --title "[SOLO] Land" --base develop runs
  Then cmd_land succeeds without requiring a prior manual enqueue/claim and leaves active_turn empty after completion

Scenario: [MLQ-AR-04] [Tier C - Integration] integrate_branch land refuses out-of-turn merges and pinned receipts unless explicit owner break-turn is supplied
  Given epic-1 holds active_turn (AWAITING_OWNER) on develop, and epic-2 attempts to land
  When epic-2 runs integrate_branch.py land without --break-turn, and in a separate test epic-1 tries to land with a base_mode: "pinned" receipt
  Then epic-2 is refused with exit 3 naming epic-1, epic-1's pinned-receipt land is refused with exit 3, and --break-turn --confirm-text "<words>" succeeds only while logging an auditable override entry in history

Scenario: [MLQ-FR-04] [Tier C - Integration] Failed git merge in cmd_land rolls back active_turn from LANDING to AWAITING_OWNER
  Given epic-1 holds active_turn in AWAITING_OWNER and a rejecting pre-merge-commit hook fails the merge inside cmd_land
  When integrate_branch.py land runs and exits non-zero
  Then state.json reverts epic-1's active_turn.state from LANDING back to AWAITING_OWNER (never stranding it in LANDING) and no merge commit lands on develop
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_land_turn_integration.py::test_mlq_ar_04_refuse_out_of_turn_and_pinned_receipt` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_land_turn_integration.py::test_mlq_fr_04_rollback_landing_state_on_hook_failure` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short tests/test_mlq_land_turn_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py tests/test_gpr_readiness_and_landing_integration.py tests/test_rbc_land_drops_target.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff format --check skills/finishing-a-development-branch/resources/scripts/integrate_branch.py tests/test_mlq_land_turn_integration.py && ruff check skills/finishing-a-development-branch/resources/scripts/integrate_branch.py tests/test_mlq_land_turn_integration.py && mypy --ignore-missing-imports skills/finishing-a-development-branch/resources/scripts/integrate_branch.py tests/test_mlq_land_turn_integration.py` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mlq_land_turn_integration.py --junitxml=build/test-results/task_04_mlq.xml` | exit 0; results build/test-results/task_04_mlq.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- Any existing `test_integrate_branch.py`, `test_gpr_readiness_and_landing_integration.py`, or `test_rbc_land_drops_target.py` assertion fails.
- `cmd_land` ever holds `queue.lock` while blocking on another lock or prints `D3NEXUS_LANDING_TOKEN`.
- Verification requires raising a size cap or weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: [Task 01](../epic/multi_epic_landing_queue/task_01_landing_queue_core_cli_and_hooks.md), [Task 03](../epic/multi_epic_landing_queue/task_03_verify_runner_pin_mode_and_cache_diag.md)

## Definition of Done

- [ ] `cmd_land` enforces `active_turn` ownership, supports ephemeral empty-queue landings, and logs owner `--break-turn --confirm-text` overrides (V1, V3, V4, V6)
- [ ] `cmd_land` refuses `base_mode: "pinned"` and `landing_certified: false` receipts with exit `3` (V1, V3, V6)
- [ ] `D3NEXUS_LANDING_TOKEN` passes cleanly to `git merge` without leaking to logs; failed merges roll `LANDING` back to `AWAITING_OWNER` (V2, V3, V6)
- [ ] Successful landings mark `LANDED`, update `pass_over_count`, prune `pins/<epic>.json`, and clear `active_turn` (V3, V6)
- [ ] Regression suites and `TIER-B` checks pass cleanly (V4, V5)
- [ ] Human review of `task_04` diff completes (Gate 5)

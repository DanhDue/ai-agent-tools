# Multi-Epic Verification Turn and Landing Queue — BDD Scenarios

## Table of Contents

- [1. Happy Path (`HP`)](#1-happy-path-hp)
- [2. Edge Cases (`EC`)](#2-edge-cases-ec)
- [3. State Transitions (`ST`)](#3-state-transitions-st)
- [4. Authorization and Risk (`AR`)](#4-authorization-and-risk-ar)
- [5. Failure and Recovery (`FR`)](#5-failure-and-recovery-fr)

## 1. Happy Path (`HP`)

```gherkin
Scenario: [MLQ-HP-01] [Tier C - Integration] Two worktrees and profiles share one repo landing queue in FIFO order
  Given a git repository with two linked worktrees running with different HOME paths under simulated antigravity_homes/profile-a and antigravity_homes/profile-b
  When epic-a enqueues with review_done_at=2026-12-29T14:00:00Z from worktree A and epic-b enqueues with review_done_at=2026-12-29T14:05:00Z from worktree B
  Then both worktrees read the identical <git-common-dir>/d3nexus/landing-queue/state.json, d3nexus landing-queue status --json lists epic-a at position 1 and epic-b at position 2, and claim --epic epic-a succeeds while claim --epic epic-b exits 2

Scenario: [MLQ-HP-02] [Tier C - Integration] Unified status command shows machine gate holder, repo turn, waiting queue, and disk health
  Given a held heavy_gate_turn.lock with sanitized holder metadata, an active VERIFYING turn, one QUEUED epic, and one PARKED_READY epic
  When d3nexus landing-queue status and status --all-repos --json run
  Then output names the holder repository, epic slug, phase, pid, elapsed time, free disk vs 20.0 GiB, active turn state and pin, queue positions, and parked entry, and omits account profile names, emails, and D3NEXUS_LANDING_TOKEN

Scenario: [MLQ-HP-03] [Tier A - Unit] Deterministic ordering advisor ranks overlapping epics by dependency, starvation, priority, impact, and FIFO
  Given queued epics with overlapping files, contract domains, and migration paths where one epic is Unit 0 shared-only, one has a depends_on edge, one has pass_over_count=2, and one has owner_priority=5
  When d3nexus landing-queue advise --json runs
  Then it outputs the exact deterministic rank order honoring depends_on -> pass_over_count >= 2 -> owner_priority -> (is_unit0_shared_only, -overlapped_peers, total_changed_files, -(domains+migrations)) -> review_done_at, includes per-swap reasons, and leaves state.json unmodified

Scenario: [MLQ-HP-04] [Tier C - Integration] Machine heavy-gate turn lock serializes concurrent epic gates across profiles
  Given two subprocesses launched with HOME=<tmp>/antigravity_homes/p1 and HOME=<tmp>/antigravity_homes/p2 and REAL_HOME unset
  When both call acquire_heavy_gate_turn() against the shared host lock directory
  Then resolve_lock_dir() resolves both to <tmp>/.d3nexus/locks, only one process holds heavy_gate_turn.lock at any instant, the second waits until release, and heavy_gate_holder.json is cleared upon release

Scenario: [MLQ-HP-05] [Tier C - Integration] Pinned Pre-Review Gate passes with pinned metadata and upgrades only when live base matches
  Given a clean epic branch with a passing epic run invoked via --base-ref <pin_sha>
  When --mark-pre-review-complete runs, followed by --finalize-pre-review --epic-dir <dir> --base-ref develop while rev(develop) == <pin_sha> and merge_base matches
  Then the Pre-Review receipt records base_mode: "pinned" and landing_certified: false, --mark-pre-review-complete succeeds, and --finalize-pre-review upgrades the receipt to base_mode: "branch" and landing_certified: true

Scenario: [MLQ-HP-06] [Tier C - Integration] Authorized turn holder lands cleanly and updates pass_over_count and pin cleanup
  Given epic-b (review_done_at=14:05) holds AWAITING_OWNER while eligible epic-a (review_done_at=14:00) is waiting in QUEUED and epic-b has a landing_certified: true receipt matching live develop
  When integrate_branch.py land --verified <sha> --title "[EPIC_B] Land" --base develop executes
  Then cmd_land verifies active_turn, merges --no-ff with D3NEXUS_LANDING_TOKEN, removes epic-b and its pins/epic-b.json, clears active_turn, and increments epic-a.pass_over_count from 0 to 1

Scenario: [MLQ-HP-07] [Tier C - Integration] diff-check accepts unchanged Satellite live snapshot already acknowledged at merge base
  Given a Satellite repository whose merge_base .agents/contract_sync.json already matches the live snapshot_id of shared-contracts/<domain>/
  When a branch edits mapped source files without modifying .agents/contract_sync.json and runs sync_contracts.py diff-check --base-ref develop --json
  Then diff-check exits 0 (PASS) and records proof: "pre_acknowledged_live_snapshot" for that domain

Scenario: [MLQ-HP-08] [Tier C - Integration] Impact checker reports base_mode and separates hot shared docs from code divergence
  Given an epic branch and a develop branch that moved on both docs/planning/backlog.md and src/core/service.py
  When check_code_impact.py --files docs/planning/backlog.md src/core/service.py --base-ref develop --format json runs
  Then the JSON report includes base_mode: "branch", classifies docs/planning/backlog.md as hot_shared_doc and src/core/service.py as code, keeps has_divergence: true, and still exits 1

Scenario: [MLQ-HP-09] [Tier C - Integration] End-to-end multi-epic lifecycle runs parallel pinned reviews, serial turns, 55m park, resume, and landing
  Given a temporary git repository with develop, epic-1, and epic-2 sharing a hot file and registered landing-queue + integrate_branch.py + verify_polyglot_registry.py
  When epic-1 and epic-2 pin base_pin_sha, run pinned Pre-Review checks, enqueue, epic-1 claims and enters AWAITING_OWNER, clock advances 56 minutes so epic-1 auto-parks to PARKED_READY, epic-2 claims/verifies/lands on develop, and epic-1 resumes at queue front
  Then epic-1 retains its verified_head_sha, sees develop moved while parked, re-verifies on the live develop tip without merging out of turn, and lands cleanly after owner-turn release
```

## 2. Edge Cases (`EC`)

```gherkin
Scenario: [MLQ-EC-01] [Tier A - Unit] Ordering advisor short-circuits when queued epics do not overlap
  Given two queued epics touching completely disjoint files, contract domains, and migration paths with no depends_on edges
  When d3nexus landing-queue advise runs
  Then it prints no overlap: FIFO order applies, exits 0, and performs zero LLM dispatches even when --explain-llm is passed

Scenario: [MLQ-EC-02] [Tier A - Unit] Ordering advisor fails closed on cyclic dependencies and skips pass_over penalty for blocked or parked epics
  Given a queue where epic-a and epic-b form a depends_on cycle, and a separate test case where epic-c is blocked on an unmet dependency or PARKED_READY when a later-arriving epic-d lands
  When advise runs on the cycle and epic-d lands in the separate case
  Then advise exits 2 naming the cycle members (epic-a, epic-b), and epic-c.pass_over_count remains 0

Scenario: [MLQ-EC-03] [Tier C - Integration] Unconditional 20.0 GiB disk preflight blocks heavy gate start without pressure while Rule B keeps 5.0 GiB
  Given D3NEXUS_SIMULATE_FREE_DISK_GB=19.5 and normal macOS memory pressure (level=1)
  When preflight_low_swap_disk() runs with epic gate defaults (D3NEXUS_GATE_MIN_FREE_DISK_GB=20.0)
  Then it returns BLOCKED code host_low_swap_disk recommending d3nexus worktree-gc and target/debug/incremental, while calling preflight_low_swap_disk() without the gate floor preserves the existing Rule B 5.0 GiB + memory-pressure contract

Scenario: [MLQ-EC-04] [Tier C - Integration] Heavy capability embedding base_ref warns on --plan and reports base_ref_moved on cache miss
  Given a manifest whose heavy coverage capability command contains {base_ref} and a warm cache stored against base_sha_1
  When develop advances to base_sha_2 and verify_polyglot_registry.py --plan plus _capability_cache.lookup() execute
  Then --plan emits a cache-invalidation warning naming the heavy capability and _capability_cache.lookup() returns hit: False with reason: "base_ref_moved"

Scenario: [MLQ-EC-05] [Tier C - Integration] Empty-queue single-epic land creates an ephemeral turn automatically
  Given a repository with an empty landing queue, no active_turn, and a certified live-base Gate 4 receipt
  When integrate_branch.py land --verified <sha> --title "[SOLO] Land" --base develop runs
  Then cmd_land succeeds without requiring a prior manual enqueue/claim and leaves active_turn empty after completion

Scenario: [MLQ-EC-06] [Tier C - Integration] diff-check falls back across trunk refs when configured base_ref is missing locally
  Given a repository whose .agents/contract_map.json declares base_ref: "develop" but only local main exists
  When sync_contracts.py diff-check --json runs without --base-ref
  Then it resolves main using the shared trunk-fallback priority and evaluates cleanly instead of failing BLOCKED on missing develop (and still fails closed BLOCKED when neither develop nor main exists)

Scenario: [MLQ-EC-07] [Tier C - Integration] Pinned SHA passed to check_code_impact reports base_mode pinned and ignores later base commits
  Given develop advanced on src/app.py after pin_sha
  When check_code_impact.py --files src/app.py --base-ref <pin_sha> --format json runs
  Then divergence.base_mode is "pinned", divergence.base_ref is <pin_sha>, and divergence.has_divergence is false
```

## 3. State Transitions (`ST`)

```gherkin
Scenario: [MLQ-ST-01] [Tier C - Integration] AWAITING_OWNER auto-parks to PARKED_READY after 55 minutes and resumes ahead of new arrivals
  Given epic-1 holds active_turn in AWAITING_OWNER with verified_base_sha and verified_head_sha, and epic-2 waits in QUEUED
  When the injected clock advances 55 * 60 + 1 seconds and epic-2 calls claim
  Then epic-1 transitions to PARKED_READY without merging or acknowledging, history records the auto-park event, epic-2 claims SYNCING, and once epic-2 releases, epic-1 resumes at the head of the queue

Scenario: [MLQ-ST-02] [Tier C - Integration] Stale SYNCING and dead owner-pid leases release automatically under lazy TTL evaluation
  Given one queue where epic-1 is in SYNCING with heartbeat 31 minutes old, and a second case where epic-2 registered a --owner-pid that has exited
  When any queue command (status or claim) runs
  Then epic-1 is marked STALE_RELEASED and returned to QUEUED preserving review_done_at, and epic-2 is released immediately without waiting for TTL

Scenario: [MLQ-ST-03] [Tier C - Integration] VERIFYING lease does not expire while matching heavy_gate_turn.lock is live, and expires 15m after lock exit
  Given epic-1 holds VERIFYING with matching (pid, started) in heavy_gate_holder.json while heavy_gate_turn.lock is held
  When status runs after 90 minutes with the lock still held, and then runs again 16 minutes after the lock closes without state transition
  Then at 90 minutes active_turn stays VERIFYING with no expiry, and at 16 minutes post-exit it releases cleanly to PARKED_READY (if receipt exists) or QUEUED

Scenario: [MLQ-ST-04] [Tier C - Integration] Base branch moving mid-run emits BASE_MOVED_DURING_RUN and prevents landing_certified
  Given a verify_polyglot_registry.py --profile epic --base-ref develop --execute run where develop receives a commit touching a branch-modified file between gate start and gate finish
  When the run completes
  Then output includes BASE_MOVED_DURING_RUN: naming the overlapping file, and gate4_receipt.json does not set landing_certified: true
```

## 4. Authorization and Risk (`AR`)

```gherkin
Scenario: [MLQ-AR-01] [Tier C - Integration] Opt-in local git hooks block accidental direct commit and merge on develop during another epic's turn
  Given d3nexus landing-queue install-hook was run in a repository that already had a custom pre-commit hook, and epic-1 holds an active VERIFYING turn on develop
  When a commit or git merge runs on develop without D3NEXUS_LANDING_TOKEN, and then with the matching D3NEXUS_LANDING_TOKEN
  Then without the token both are rejected exit 1 naming epic-1 and since; with the token the chained original pre-commit hook executes and succeeds; --uninstall removes only the wrapper and restores the original hook

Scenario: [MLQ-AR-02] [Tier A - Unit] Queue metadata never writes emails, secrets, account profiles, or leaked landing tokens
  Given an environment carrying HOME=/Users/x/antigravity_homes/secret-profile, D3NEXUS_LANDING_TOKEN, and an active turn
  When enqueue, claim, set-state, status, and advise run
  Then state.json, pins/*.json, heavy_gate_holder.json, repos_seen.json, and command stdout/stderr contain no account profile name, email, or echoed token value, and state.json has mode 0o600

Scenario: [MLQ-AR-03] [Tier C - Integration] Pinned-base receipts cannot be landing-certified when live base moved
  Given a PASS gate4_receipt.json with base_mode: "pinned" against pin_sha, and develop has moved by one commit beyond pin_sha
  When mark_gate4_complete_on_receipt() and finalize_pre_review_receipt() run
  Then both refuse with reason: "pinned_base_not_landing_certified" and leave landing_certified: false

Scenario: [MLQ-AR-04] [Tier C - Integration] integrate_branch land refuses out-of-turn merges and pinned receipts unless explicit owner break-turn is supplied
  Given epic-1 holds active_turn (AWAITING_OWNER) on develop, and epic-2 attempts to land
  When epic-2 runs integrate_branch.py land without --break-turn, and in a separate test epic-1 tries to land with a base_mode: "pinned" receipt
  Then epic-2 is refused with exit 3 naming epic-1, epic-1's pinned-receipt land is refused with exit 3, and --break-turn --confirm-text "<words>" succeeds only while logging an auditable override entry in history

Scenario: [MLQ-AR-05] [Tier C - Integration] sync_contracts ack warns on stale tracked snapshot references and refuses running directly on base branch
  Given a tracked docs/contract_brief.md pinning prev_snapshot_id and HEAD checked out on develop
  When sync_contracts.py ack --rfc RFC-001 runs on develop, then on a feature branch with --allow-on-base tested separately on develop
  Then the unflagged develop run exits 1 refusing base-branch ack, the feature-branch ack succeeds while printing WARNING: STALE_SNAPSHOT_REFERENCES: naming docs/contract_brief.md, and --allow-on-base permits Unit 0 ack on develop
```

## 5. Failure and Recovery (`FR`)

```gherkin
Scenario: [MLQ-FR-01] [Tier C - Integration] reorder requires owner confirmation text and preserves atomic state on error
  Given a queue holding epic-1, epic-2, and epic-3
  When reorder --order epic-3,epic-1,epic-2 runs with empty --confirm-text, then with valid --confirm-text "owner approved", then with an unknown epic slug
  Then empty confirmation and unknown slug exit non-zero leaving state.json byte-identical, while the valid reorder updates owner_priority, logs the confirmation text in history, and leaves state.json valid JSON

Scenario: [MLQ-FR-02] [Tier C - Integration] Killed heavy-gate process releases kernel flock immediately for the next waiter
  Given child process A acquires heavy_gate_turn.lock and child process B waits to acquire it
  When child process A receives SIGKILL
  Then child process B acquires heavy_gate_turn.lock immediately without waiting for any timeout and overwrites heavy_gate_holder.json cleanly with B's (pid, started)

Scenario: [MLQ-FR-03] [Tier C - Integration] Preflight disk/memory failure unlinks no valid prior PR receipt and exits BLOCKED without running commands
  Given D3NEXUS_SIMULATE_FREE_DISK_GB=10.0 and D3NEXUS_GATE_MIN_FREE_DISK_GB=20.0 with a sentinel command that creates a marker file if executed
  When verify_polyglot_registry.py --profile epic --execute runs
  Then it returns BLOCKED with blocker code host_low_swap_disk, the sentinel marker file does not exist, and heavy_gate_turn.lock is released

Scenario: [MLQ-FR-04] [Tier C - Integration] Failed git merge in cmd_land rolls back active_turn from LANDING to AWAITING_OWNER
  Given epic-1 holds active_turn in AWAITING_OWNER and a rejecting pre-merge-commit hook fails the merge inside cmd_land
  When integrate_branch.py land runs and exits non-zero
  Then state.json reverts epic-1's active_turn.state from LANDING back to AWAITING_OWNER (never stranding it in LANDING) and no merge commit lands on develop

Scenario: [MLQ-FR-05] [Tier A - Unit] Updated skill files satisfy markdown lint, links, and byte-cap suite
  Given all seven updated skills and reference files
  When check_document.py and pytest tests/test_lte_skill_mass.py run
  Then check_document.py reports 0 findings, test_lte_skill_mass.py exits 0, and skills/sync-shared-contracts/SKILL.md forbids --all-rfcs while skills/dev-designer/SKILL.md requires ## Shared & Hot Surfaces and Unit 0
```

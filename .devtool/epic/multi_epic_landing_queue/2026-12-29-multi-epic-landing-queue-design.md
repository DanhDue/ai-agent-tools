# Multi-Epic Verification Turn, Landing Queue, and Shared-Surface Coordination Design

- **Date**: 2026-12-29
- **Repository**: `ai-agent-tools`
- **PIC**: role-2.1-architect (host profile identifier omitted per exposure rules)
- **Status**: Approved — Gate 1 passed 2026-12-29 (Option A, 55-minute `AWAITING_OWNER` hold, `20.0 GiB` disk floor)
- **Scope**: Kit-level design for coordinating concurrent epic sessions working on one repository and one workstation (design-only; zero changes to `D3Nexus` or kit code)

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Concrete Defect Scenario and Evaluated Approaches](#concrete-defect-scenario-and-evaluated-approaches)
- [Structural Inventory](#structural-inventory)
- [Architecture and State Locations](#architecture-and-state-locations)
- [Turn Lifecycle, Crash Recovery, and Owner-Wait Handling](#turn-lifecycle-crash-recovery-and-owner-wait-handling)
- [Enforcing Exclusive Merge Into Develop](#enforcing-exclusive-merge-into-develop)
- [Hot Shared Surfaces, Unit 0, and Two-Phase Contract Acknowledgement](#hot-shared-surfaces-unit-0-and-two-phase-contract-acknowledgement)
- [Fixed Base Commit Until Landing Turn and Coverage Cache Reuse](#fixed-base-commit-until-landing-turn-and-coverage-cache-reuse)
- [Pre-Flight Disk and Memory Gate](#pre-flight-disk-and-memory-gate)
- [Unified Status Command and CLI Surface](#unified-status-command-and-cli-surface)
- [Ordering Advisor](#ordering-advisor)
- [Affected Skills, Scripts, and Pinned Tests](#affected-skills-scripts-and-pinned-tests)
- [Concurrency Audit and Worst-Case Numeric Bounds](#concurrency-audit-and-worst-case-numeric-bounds)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Observations Addressed](#observations-addressed)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)
- [Gate 1 Decisions](#gate-1-decisions)

## Premises Checked Against the Repository

| Premise in Brief | Repository Shows (`ai-agent-tools` @ `8401c2e8`) | Consequence |
|---|---|---|
| Decision of 2026-12-26 rejected a queue or lock | No decision document rejecting a queue or lock exists in `ai-agent-tools` (searched `docs/`, `skill-observations/`, `.devtool/`, and git history). Commit `88635a60` (2026-12-26) added a CPU-core budget semaphore (`DEFAULT_HEAVY_SLOT_COUNT = 4`) in `_host_heavy_semaphore.py:38`, letting heavy steps run beside each other, with no landing queue or whole-gate turn lock. | This design supersedes `88635a60`'s multi-gate concurrency model for `epic`/`release` gates while keeping per-capability slots for `pr`, `d3nexus heavy-run`, and task checks. |
| `IMPACT-DIVERGENCE` trips when `develop` moves during a gate | Not a kit rule; it is a repository-side impact check documented in `skill-observations/observation-log/2538-base-commit-during-branch-gate-trips-impact-divergence.md`. The kit records `base_sha` and `merge_base_sha` only *after* PASS (`verify_polyglot_registry.py:4663-4676`) and emits no mid-run warning when `base_ref` moves. | Add start/end `base_sha` comparison and `BASE_MOVED_DURING_RUN` reporting in `verify_polyglot_registry.py`; classify hot docs vs code in `check_code_impact.py` without hiding divergence. |
| Rust coverage is cached by base commit, forcing 1-hour rebuilds when `develop` moves | Confirmed in code: `_capability_cache.py:172-200` appends `git rev-parse <base_ref>` to the cache key whenever `uses_base_ref` is `True`, and `verify_polyglot_registry.py:3816,4430` sets `uses_base_ref = any("{base_ref}" in arg for arg in cmd)`. When `{base_ref}` is absent from a capability's command, `base_sha` is already omitted from the key. | Two-part fix: (1) allow `--base-ref <pin_sha>` for Pre-Review Gate only; (2) guide repositories to split heavy `coverage` collection (no `{base_ref}`) from fast `diff_coverage` (`check_diff_coverage.py --base-ref {base_ref}`), and warn in `--plan` when a heavy capability embeds `{base_ref}`. |
| Ledger keeps one snapshot per domain, causing repeated owner acks | Confirmed: `sync_contracts.py:1688-1748` (`evaluate_domain_sync`) stores one `snapshot_id`, `file_hashes`, `baseline_snapshot`, and `acknowledged_rfcs` per domain in `.agents/contract_sync.json`. In Satellite mode, `cmd_diff_check` (`sync_contracts.py:2401-3170`) also rejects an unchanged `contract_sync.json` even when `merge_base` already acknowledged the exact live snapshot (Obs `2533`). `cmd_ack` (`sync_contracts.py:2096-2302`) has no base-branch guard and does not report stale tracked briefs (Obs `2629`). | Move contract edits into small Unit 0 landings, fix Obs `2533` (`pre_acknowledged_live_snapshot`), run scoped `check --rfc ... --ignore-unacked-out-of-scope` during parallel work, and perform one owner-approved scoped `ack` (plus brief refresh) inside the landing turn. |
| No disk/memory preflight stops a gate before it runs out of disk | Confirmed: `preflight_low_swap_disk()` exists at `_host_heavy_semaphore.py:1198-1254` and is never called (also listed in `docs/reports/2026-12-23-kit-open-work-checklist.md:85`). Its default macOS floor is `5.0` GiB (`DEFAULT_LOW_SWAP_DISK_CRITICAL_GB`, line `82`) and applies only when `_under_memory_pressure()` is true. `SHARED_MIN_FREE_DISK_GB = 8.0` and `SHARED_MIN_FREE_MEMORY_GB = 8.0` (lines `60-61`) apply only when `others > 0` (`_take_slot`), not when a heavy gate runs alone. `wave_disk.py` protects `dispatch-wave` only. | Wire `preflight_low_swap_disk()` into `verify_polyglot_registry.py` with an unconditional heavy-gate start floor (default `20.0` GiB free disk for `epic`/`release`) and memory check, while keeping `5.0` GiB + pressure for Rule B `SIGKILL` classification intact. |
| Profiles have different `HOME` directories and can miss shared locks | Partially confirmed bug in existing code: `persona_config.get_real_home()` (`scripts/persona_config.py:273-284`) strips `/antigravity_homes/<profile>` even when `REAL_HOME` is unset, whereas `_host_heavy_semaphore.resolve_lock_dir()` (`_host_heavy_semaphore.py:136-152`) only checks `D3NEXUS_LOCK_DIR`, `REAL_HOME`, then `HOME`/`Path.home()`. Meanwhile `cache_root()` (`_capability_cache.py:139-144`) and `store_dir()` (`base_gate.py:92-96`) already anchor on `git rev-parse --git-common-dir`, which is profile-independent. | Anchor per-repository queue and landing-turn state under `<git-common-dir>/d3nexus/landing-queue/`. Fix `resolve_lock_dir()` to share `get_real_home()`'s `/antigravity_homes/` stripping so the machine-wide `heavy_gate_turn.lock` always lands in one directory across all profiles. |
| Existing `.gate4_active.lease` and `back-pressure` serialize concurrent epics | Refuted: `build/quality/.gate4_active.lease` (`verify_polyglot_registry.py:4555-4575`, `integrate_branch.py:871-875`) is per-worktree, so two worktrees never see each other's lease. `scripts/back_pressure.py` counts unlanded Gate 4 epics (default limit 3) to stop opening *new* epics, not to order or serialize Gate 4 or `develop` merges. | Keep `back-pressure` for WIP limits on starting new epics; add repo-wide landing queue + machine-wide heavy-gate turn lock for finishing epics. |
| `verify_polyglot_registry.py` and `check_code_impact.py` accept a fixed commit SHA | Confirmed in code: `_resolve_and_verify_base_ref` (`verify_polyglot_registry.py:1540-1556`) and `_resolve_base_and_merge_base` (`L1355-1398`) run `git rev-parse --verify <ref>^{commit}`. `check_code_impact.py:118-132` returns an explicit `--base-ref` candidate verbatim. However, `gate4_receipt.json` does not currently distinguish a pinned SHA from a live branch ref. | Add `base_mode` (`"pinned"` vs `"branch"`) and `landing_certified` (`false` vs `true`) to `gate4_receipt.json` and refuse landing on any pinned-base receipt. |

## Concrete Defect Scenario and Evaluated Approaches

**Scenario (D3Nexus, 2026-12-28):** Three epics (`E1`, `E2`, `E3`) run in parallel worktrees on one 64 GB Mac across two Antigravity profiles. All three touch contract domain `lyrics-sync` and update `docs/planning/backlog.md`. `E1` finishes cross-model review at 14:00, `E2` at 14:05, `E3` at 14:10. `E1` launches a 1-hour Rust coverage Gate 4; while it runs, `E2` messages `E3` with a conflicting merge order, merges a contract edit into `develop`, and bumps `.agents/contract_sync.json`. When `E1`'s gate finishes, free disk has fallen under 5 GiB, `IMPACT-DIVERGENCE` trips on `backlog.md`, the coverage cache misses (forcing another 1-hour rebuild), and `E1` needs a third owner contract acknowledgement.

### Option A (Recommended) — Two-Layer File Queue + Machine Heavy-Gate Turn + Split Coverage & Two-Phase Scoped Ack + Deterministic Advisor

- **In the scenario:** Shared contracts land first as small Unit 0 before `E1`/`E2`/`E3` branch (or pull once). During coding and Pre-Review Gate, all three compare against their own `base_pin_sha` (`base_mode: "pinned"`). At 14:00 `E1` enters `<git-common-dir>/d3nexus/landing-queue/` and acquires the repo landing turn (`SYNCING` -> `VERIFYING`); `E2` and `E3` queue behind it at 14:05 and 14:10 with zero peer-chat negotiation. `E1` acquires the machine-wide `heavy_gate_turn.lock` only while executing Gate 4, after passing a 20 GiB free-disk and memory check. If `E1` waits more than 55 minutes for the owner in `AWAITING_OWNER`, it automatically parks (`PARKED_READY`) and releases the turn so `E2` proceeds without losing `E1`'s work or auto-merging. `integrate_branch.py land` rejects out-of-turn merges (and an opt-in local `pre-commit`/`pre-merge-commit` hook blocks accidental direct commits on `develop`). Split coverage skips `{base_ref}` in its cache key while `diff_coverage` runs in seconds against live `develop`. One owner-approved scoped `ack` (plus brief refresh) happens at each epic's landing turn (zero if Unit 0 already acked the live snapshot). When `E1`/`E2`/`E3` overlap, `d3nexus landing-queue advise` prints a deterministic order with reasons.
- **Mechanism:** Pure stdlib Python (`scripts/landing_queue.py` behind `d3nexus landing-queue`), `fcntl.flock` + atomic `os.replace`, zero daemons or background services, targeted edits to the existing six skills plus `finishing-a-development-branch`.

### Option B (Out-of-the-Box) — Speculative Merge Train (Bors / GitLab Style) With Local Coordinator

- **In the scenario:** A local coordinator continuously creates hidden speculative branches (`develop + E1`, `develop + E1 + E2`, `develop + E1 + E2 + E3`) and runs Gate 4 across each stack in parallel or pipeline order. If `E1` fails or parks, the train rebuilds `develop + E2 + E3` and re-runs Gate 4.
- **Trade-offs:** Highest theoretical throughput when epics rarely fail and owners approve immediately. Rejected because on one 64 GB workstation with 15 GiB peak Rust builds, speculative stacks multiply disk demand (3x worktrees/targets), waste 1-hour rebuilds whenever an earlier epic fails, parks, or updates an `ack`, require a persistent coordinator daemon, and cannot batch human merge/ack approvals ("silence is not approval").

### Option C — Pure Policy + Advisory JSON File (No Enforcement)

- **In the scenario:** Sessions still run 4-slot concurrent heavy steps under `_host_heavy_semaphore.py`, write an advisory JSON file showing merge order, and follow a markdown rulebook for Unit 0 and `base_pin_sha`.
- **Trade-offs:** Smallest diff and fastest to ship. Rejected because it fails every physical failure mode from 2026-12-28: two sessions can still launch 15 GiB gates together (disk falls below 5 GiB while `preflight_low_swap_disk` stays dead), `integrate_branch.py land` still merges out of turn, `gate4_receipt.json` cannot tell pinned runs from landing-certified runs, Obs `2533` still forces redundant re-acks, and `base_sha` still invalidates 1-hour coverage caches.

### Side-by-Side Comparison

| Dimension | Option A (Recommended) | Option B (Merge Train) | Option C (Policy Only) |
|---|---|---|---|
| Daemon / service required | None (files + `fcntl.flock`) | Yes (coordinator) | None |
| Peak disk on 1 workstation | 1 heavy gate at a time (`20 GiB` start floor) | 2-3x speculative build trees | Unbounded (up to 4 slots) |
| Cross-profile visibility | `<git-common-dir>` + `get_real_home()` | Coordinator socket/state | Manual file path |
| Owner-wait deadlock risk | Auto-parks to `PARKED_READY` after TTL | Stalls or rebuilds whole train | Manual chat coordination |
| Out-of-turn kit merge blocked | Yes (`integrate_branch.py land` exit `3`) | Yes (train owns base) | No (warning only) |
| Direct commit on `develop` | Opt-in local git hook + post-hoc detection | Opt-in hook | Warning only |
| Redundant contract re-ack | Eliminated (Unit 0 + Obs `2533` + landing-turn ack) | Complex speculative ack churn | Partly reduced by policy |
| Implementation size | Small-medium (1 new stdlib script + targeted edits) | Large | Tiny |

## Structural Inventory

New artifacts added by this design (zero daemons, zero background threads, zero third-party packages):

| Artifact | Kind | Purpose |
|---|---|---|
| `scripts/landing_queue.py` | Script (stdlib) | Owns queue state, landing-turn lease, base pins, `status`, `advise`, and opt-in git hook installer |
| `d3nexus landing-queue` (`bin/d3nexus`) | CLI entrypoint | Single operator and agent command surface for all queue, pin, advisor, and status operations |
| `<git-common-dir>/d3nexus/landing-queue/state.json` | Per-repo runtime state | Stores `active_turn`, `queue`, `parked`, `history`, and `owner_overrides` keyed by base branch |
| `<git-common-dir>/d3nexus/landing-queue/queue.lock` | Lockfile | `fcntl.flock` mutex serializing all reads/writes of `state.json` |
| `<git-common-dir>/d3nexus/landing-queue/pins/<epic>.json` | Per-epic pin record | Stores `base_pin_sha`, `base_branch`, `pinned_at`, and `review_done_at` (untracked) |
| `<real_home>/.d3nexus/locks/heavy_gate_turn.lock` | Machine-wide lockfile | Kernel `fcntl.flock` held only while an `epic`/`release` gate process runs |
| `<real_home>/.d3nexus/locks/heavy_gate_holder.json` | Machine-wide metadata | Sanitized holder record (repo path, epic slug, phase, PID, start time, since, free disk) |
| `<git-common-dir>/hooks/pre-commit` & `pre-merge-commit` (opt-in) | Optional git hooks | Chained hook installed only by `d3nexus landing-queue install-hook` |

No new persistent job type, daemon, web service, or database is introduced.

## Architecture and State Locations

Two distinct scopes avoid both cross-repository bottlenecks and cross-profile blind spots:

```mermaid
flowchart TD
    subgraph Machine["Machine Scope (real_home/.d3nexus/locks)"]
        GATE_LOCK["heavy_gate_turn.lock (kernel flock)"]
        GATE_META["heavy_gate_holder.json (sanitized)"]
    end

    subgraph Repo["Repository Scope (git-common-dir/d3nexus/landing-queue)"]
        Q_LOCK["queue.lock (kernel flock)"]
        Q_STATE["state.json (active_turn, queue, parked)"]
        PINS["pins/epic.json (base_pin_sha)"]
    end

    W1["Worktree E1 (profile-a)"] --> Q_LOCK
    W2["Worktree E2 (profile-b)"] --> Q_LOCK
    W3["Repo B Worktree"] --> GATE_LOCK
    W1 -->|"epic/release gate only"| GATE_LOCK
    W2 -->|"epic/release gate only"| GATE_LOCK
    W1 -->|"Pre-Review Gate"| PINS
```

1. **Per-repository landing queue (`<git-common-dir>/d3nexus/landing-queue/`)**:
   - Resolved via `git rev-parse --git-common-dir` (same pattern as `_capability_cache.py:139-144` and `base_gate.py:92-96`).
   - Completely independent of `HOME`, `REAL_HOME`, and `antigravity_homes/<profile>`.
   - Untracked and outside every worktree checkout, so queue updates never dirty Gate 4 or `diff-check` working trees.
   - Keyed by target base branch (`develop`, `main`, etc.) inside `branches.<base>` so multi-trunk repositories stay isolated.
   - Two different repositories on the same machine have independent landing queues (Repo B never blocks Repo A's merge into Repo B's `develop`).
2. **Machine-wide heavy-gate turn (`<real_home>/.d3nexus/locks/heavy_gate_turn.lock`)**:
   - Resolved via `_host_heavy_semaphore.resolve_lock_dir()`, updated to call `persona_config.get_real_home()` logic (stripping `/antigravity_homes/...` even when `REAL_HOME` is unset) and preserving `D3NEXUS_LOCK_DIR` override for hermetic tests.
   - Held **only** while `verify_polyglot_registry.py --profile epic|release --execute` is actively running heavy work, so a single 15 GiB Gate 4 runs at a time across the entire workstation while cheap coding, unit tests, `pr` checks, and cross-model reviews run in parallel.
   - `heavy_gate_holder.json` stores only `pid`, `process_start_time`, `repo_name`, `repo_common_dir`, `epic_slug`, `profile` (gate profile, **not** Antigravity account profile!), `phase`, `started_at`, and `heartbeat_at`. No account profile names, email addresses, or tokens are written.

### End-to-End Multi-Epic Sequence

```mermaid
sequenceDiagram
    participant U0 as "Unit 0 (Contracts)"
    participant E1 as "Epic E1"
    participant E2 as "Epic E2"
    participant Q as "Landing Queue (git-common-dir)"
    participant G as "Heavy Gate Turn (machine lock)"
    participant O as "Owner (Role 1.0)"

    U0->>O: "Approve small contract + ack"
    U0-->>Q: "Merged to develop early"
    par "Parallel cheap work"
        E1->>E1: "Code, task tests, CMR vs base_pin_sha"
    and
        E2->>E2: "Code, task tests, CMR vs base_pin_sha"
    end
    E1->>Q: "enqueue (review_done_at=14:00)"
    E2->>Q: "enqueue (review_done_at=14:05)"
    E1->>Q: "claim -> SYNCING (base=develop)"
    E1->>E1: "Merge latest develop, inspect contract delta"
    E1->>G: "Acquire heavy_gate_turn + 20 GiB disk/RAM check"
    E1->>E1: "Gate 4 vs live develop (split coverage cache hits if unchanged)"
    E1->>G: "Release heavy_gate_turn"
    E1->>Q: "set-state AWAITING_OWNER (hold 55 min)"
    alt "Owner approves within 55 min"
        O->>E1: "Yes (scoped ack if needed + merge)"
        E1->>Q: "set-state LANDING -> integrate_branch land"
        E1-->>Q: "Release turn -> E2 is next"
    else "Owner waits > 55 min"
        Q->>E1: "Auto-park -> PARKED_READY (turn released)"
        E2->>Q: "claim -> SYNCING -> VERIFYING -> AWAITING_OWNER"
    end
```

## Turn Lifecycle, Crash Recovery, and Owner-Wait Handling

Separating the **compute lock** (`heavy_gate_turn.lock`) from the **landing-turn lease** (`state.json` `active_turn`) prevents both deadlocks after crashes and stalled queues during long owner approvals.

### Two Independent Lifetimes

1. **Compute Lock (`heavy_gate_turn.lock`):**
   - Acquired via `fcntl.flock(fd, LOCK_EX)` (with heartbeat waiting up to `D3NEXUS_GATE_TURN_WAIT`, default `7200` s; `--no-wait` exits `BLOCKED` immediately).
   - **Crash / `SIGKILL`:** The OS kernel releases `flock` immediately when the runner exits. Zero stale compute locks can survive process death.
   - **Interrupt / pause:** `SIGINT`/`SIGTERM` triggers existing coordinator teardown (`verify_polyglot_registry.py` `_execute_with_coordinator`), reaps child PGIDs, and releases `flock`.
   - **Metadata safety:** On acquire, record `pid` and `started` from `_worker_records.process_start_time(pid)` (`scripts/_worker_records.py:43-61`). A reader treating the lock as free trusts `flock(LOCK_SH | LOCK_NB)`, never the metadata file alone.

2. **Landing-Turn Lease (`state.json` `branches.<base>.active_turn`):**

| Sub-State | Purpose | Holds `heavy_gate_turn.lock`? | Default TTL (No Heartbeat) | On Expiry / Crash |
|---|---|---|---|---|
| `SYNCING` | Merge latest `develop`, resolve conflicts, inspect contract delta | No | `30 min` | Marked `STALE_RELEASED`; returned to `QUEUED` (same `review_done_at`); turn released |
| `VERIFYING` | Running Gate 4 on live `develop` tip | Yes (while runner runs) | `15 min` *after* runner flock is gone | If `heavy_gate_turn.lock` is still held by matching `(pid, started)`, TTL never expires; once gone for `15 min`, auto-parked to `PARKED_READY` if `receipt` exists else `QUEUED` |
| `AWAITING_OWNER` | Gate 4 passed on live `develop`; waiting for owner yes (ack/merge/push) | **No** | `55 min` (configurable) | Auto-transitions to **`PARKED_READY`**; `verified_base_sha` and `verified_head_sha` kept; turn released so next epic runs |
| `LANDING` | Owner approved; running `integrate_branch.py land` | No | `10 min` | Checked against `git merge-base --is-ancestor`; if already merged, marked `LANDED`; else returned to `PARKED_READY` with warning |

### Guarantees on `PARKED_READY`

- Silence is **never** approval: expiry or `park` never merges, never acknowledges an RFC, and never discards work.
- An owner or session can release early via `d3nexus landing-queue park --epic <slug> --reason "<text>"`.
- When the owner later approves a `PARKED_READY` epic, it resumes with `resume_priority: true` (placed immediately after any active turn, ahead of newly arrived `QUEUED` epics unless another epic already has `pass_over_count >= 2`).
- At resume: if `rev(develop) == verified_base_sha`, the certified Gate 4 receipt is reused immediately (`0s`); if `develop` moved while parked, it enters `SYNCING`, merges the new `develop`, and re-verifies against the live tip (reusing split coverage cache whenever coverage closure paths did not change).
- **Dead-session detection:** Every queue command, `verify_polyglot_registry.py`, and `integrate_branch.py` refreshes `heartbeat_at`. When an optional `--owner-pid` is supplied (e.g., `lifecycle_runner.py`), `landing_queue.py` checks `(owner_pid, owner_started)` via `_worker_records.process_start_time()` and releases the lease immediately on confirmed process death without waiting for TTL. Interactive chat sessions have no stable supervisor PID across turns, so they rely on explicit sub-state TTLs plus manual `park`/`release`.
- **Lazy evaluation (no daemon):** TTL transitions are evaluated atomically under `queue.lock` whenever any command (`status`, `claim`, `enqueue`, `land`, `verify_polyglot_registry.py`) reads `state.json`. Every automatic release appends a one-line audit event to `history` (capped at 200 entries).

## Enforcing Exclusive Merge Into Develop

A warning alone proved insufficient on 2026-12-28: two sessions held opposite merge orders and merged over each other's running gates. This design uses two complementary layers while remaining honest about local-git limits:

1. **Mandatory Kit-Level Enforcement (`integrate_branch.py land`):**
   - Inside `cmd_land` (`skills/finishing-a-development-branch/resources/scripts/integrate_branch.py:867-955`), acquire `queue.lock` before checking `is_ancestor(old_base, sha)` and moving `refs/heads/<base>`.
   - If `branches.<base>.active_turn` exists (after lazy TTL evaluation) and belongs to a **different** epic, refuse with exit `3` (`EXIT_PRECONDITION`), naming the holder epic, sub-state, `since`, and remaining TTL.
   - If `active_turn` is empty and no other epic is ahead (single-epic repo with an empty queue), `cmd_land` creates an ephemeral `LANDING` turn for the duration of the merge and releases it on exit, so single-epic repos need zero extra manual steps!
   - If the queue has other waiting epics and the caller is not the `active_turn` holder, `cmd_land` refuses with exit `3` telling the session to run `d3nexus landing-queue claim` first.
   - Owner emergency override: `--break-turn --confirm-text "<owner words>"` logs an auditable override entry in `history` and proceeds (never used autonomously by agents).
   - Before invoking `git merge`, `cmd_land` exports `D3NEXUS_LANDING_TOKEN=<active_turn.token>` (random 128-bit hex token held only in `state.json`, never logged) so the opt-in hook permits the authorized merge.

2. **Opt-In Local Git Hooks (`pre-commit` + `pre-merge-commit`):**
   - Why opt-in rather than automatic: agents must never silently mutate repository hooks, and some teams want direct emergency hotfix commits on `develop` without hook friction.
   - Installed via `d3nexus landing-queue install-hook` (uninstall via `--uninstall`). Placed in `<git-common-dir>/hooks/pre-commit` and `pre-merge-commit`, chaining any pre-existing executable hook without overwriting it.
   - Behavior: if `git symbolic-ref --short HEAD` matches a tracked base branch (e.g., `develop`) AND `state.json` holds an unexpired `active_turn` AND `D3NEXUS_LANDING_TOKEN` does not match `active_turn.token`: exit `1` with holder epic, sub-state, `since`, and how to check/park (`d3nexus landing-queue status`).
   - Why **not** `reference-transaction`: it fires on every ref update across all worktrees, stashes, and rebases, risking broken git plumbing or deadlocks inside `git rebase` and `integrate_branch.py` itself.

3. **Explicit Bypass Limits (Post-Hoc Safety Net):**
   - `git commit --no-verify`, `git update-ref`, or commits fetched from a remote bypass local hooks.
   - Therefore `verify_polyglot_registry.py` compares `start_base_sha` vs `end_base_sha` at run completion (printing `BASE_MOVED_DURING_RUN: <overlapping files>` per Obs `2538`), and `cmd_land` retains `is_ancestor(old_base, sha)` plus receipt `base_sha` equality. Bypassed commits can delay a turn, never silently produce a false green merge.

## Hot Shared Surfaces, Unit 0, and Two-Phase Contract Acknowledgement

### 1. Shared and Hot Surfaces Land First (`Unit 0`)

- `dev-designer` requires a `## Shared & Hot Surfaces` section in every HLD listing:
  - Canonical contract files (`shared-contracts/<domain>/*`) and `.agents/contract_map.json` / `.agents/contract_sync.json`
  - Shared interfaces, public wire DTOs, and database migrations
  - Hot planning documents (`docs/planning/backlog.md`, tracked contract briefs, ledgers)
- Any contract, interface, or migration change needed by more than one epic is decomposed as **Unit 0** — a small standalone landing unit merged into `develop` early and acknowledged once on `develop` before feature epics rely on it.
- Feature epics **pull** Unit 0 (`integrate_branch.py rebase --base develop --strategy merge` when SHA-pinned) and do **not** bump contract header `Version:` lines in parallel. Only Unit 0 bumps a contract version line.
- Hot planning docs (such as `backlog.md` status edits) are updated either in Unit 0 or inside the epic's landing turn, not mid-flight on `develop` while another epic runs a gate (Obs `2538`).

### 2. Fixing Redundant Re-Acknowledgements Without Weakening Any Check

- **Fix Obs `2533` in `sync_contracts.py` (`cmd_diff_check`):** In Satellite mode, when mapped source files changed and `base_d_info["snapshot_id"] == live_snapshot_id` (meaning `merge_base` already acknowledged the exact live contract snapshot on disk) and `head_d_info == base_d_info`, report `proof: "pre_acknowledged_live_snapshot"` (`PASS`).
  - Why this does **not** weaken the check: if the contract moved since `merge_base` (`base_d_info["snapshot_id"] != live_snapshot_id`), `diff-check` still returns `FAIL` until a fresh scoped `ack` or newly added waiver referencing an active `GAP` exists.
- **Two-Phase Acknowledgement Protocol:**
  1. **Parallel Branch Work & Pre-Review Gate:** Never mutate `.agents/contract_sync.json` repeatedly as siblings move `develop`. Verify the epic's own contract delta with:
     - `sync_contracts.py check --strict --rfc <epic_rfcs> --ignore-unacked-out-of-scope` (already implemented at `sync_contracts.py:1825-1841`: rejects missing/modified scoped RFCs, removed endpoints/keys, and concrete type breaks)
     - `sync_contracts.py diff-check --base-ref <base_pin_sha>`
  2. **Single Landing-Turn Acknowledgement:** Inside the epic's `SYNCING` turn (after pulling latest `develop`, when nobody else is merging into `develop`):
     - If `base_d_info["snapshot_id"] == live_snapshot_id`: zero new `ack` needed (`pre_acknowledged_live_snapshot`).
     - If contracts moved since `base_pin_sha`: print the exact Hub commit diff since `prev_hub_commit_sha` (Obs `2629` — reading the diff is mandatory, never blind re-ack!), pause for the owner's **explicit yes** naming the exact `--rfc <epic_rfcs>` list (never `--all-rfcs`), regenerate any tracked brief in the same commit, and run `sync_contracts.py ack --snapshot <live_snapshot_id> --rfc <epic_rfcs>`.
     - Gate 4 then runs strict `sync_contracts.py diff-check --base-ref develop` (without `--allow-dirty`).
- **Stale-Brief & Base-Branch Guard in `sync_contracts.py` (`cmd_ack`):**
  - After `ack`, scan tracked files for the replaced `snapshot_id` (excluding `.devtool/archive/` and logs) and print `WARNING: STALE_SNAPSHOT_REFERENCES:` naming any tracked brief or doc left behind (Obs `2629`).
  - Warn/refuse accidental `ack` executed directly while `HEAD` is on a base branch (`develop`/`main`) unless `--allow-on-base` is passed (for Unit 0 contract landings; ties into Obs `2533`).
  - Reuse `resolve_default_base_ref` logic when configured `base_ref` is missing locally (Obs `2534`).
- **Explicit Prohibition:** `--all-rfcs` is banned in lifecycle skills and never suggested by the queue or advisor. Every `ack` names only the epic's own RFC/GAP IDs and requires owner approval when renewing against a changed snapshot.

## Fixed Base Commit Until Landing Turn and Coverage Cache Reuse

### 1. Explicit Pinned-Base Mode (`base_pin_sha`)

- Answering the brief directly: **Yes**, a gate may compare against a fixed `develop` commit (`base_pin_sha`) until the landing turn — **strictly for Pre-Review Gate and intermediate branch checks, never to certify landing**.
- When an epic branch is created (or manually updated via `d3nexus landing-queue pin-base --epic <slug>`), record `base_pin_sha = rev(develop)` in `<git-common-dir>/d3nexus/landing-queue/pins/<epic>.json`.
- `verify_polyglot_registry.py --profile epic --base-ref <base_pin_sha>` stamps two new fields on `gate4_receipt.json`:
  - `"base_mode": "pinned"` (when `base_ref` matches a full/abbreviated commit SHA rather than a branch/tag ref, or `--base-mode pinned` is passed) else `"branch"`.
  - `"landing_certified": false` whenever `base_mode == "pinned"` (else `true` only after Gate 4 passes on a branch ref).
  - `"base_branch": "<configured branch>"` (from `check_quality.json` / `contract_map.json` / pin record).
- **Hard refusal (no check weakening):**
  - `mark_gate4_complete_on_receipt()` refuses any receipt with `base_mode == "pinned"`, `landing_certified is False`, or `base_moved_during_run is True` with reason `pinned_base_not_landing_certified` (note: `--mark-pre-review-complete` *is* allowed on `pinned` so `/cross-model-review` can proceed cleanly).
  - `finalize_pre_review_receipt()` resolves pinned-receipt upgrades strictly against a live branch ref (never defaulting `rebind_base` to `<pin_sha>`) and refuses a `pinned` receipt with `pinned_base_not_landing_certified` whenever `rev(base_branch) != receipt["base_sha"]` or `merge_base(base_branch, HEAD) != receipt["merge_base_sha"]`; only when both match exactly may it upgrade the receipt in place to `base_mode: "branch"`, `base_ref: base_branch`, and `landing_certified: true`.
  - `integrate_branch.py land` and `_has_valid_post_rebase_receipt()` refuse any receipt with `base_mode == "pinned"`, `landing_certified is False`, `base_moved_during_run is True`, or `base_sha != rev(args.base)` (preserving compatibility with legacy receipts lacking `landing_certified`).

### 2. Eliminating the 1-Hour Rust Coverage Rebuild

- Today `_capability_cache.py:194-200` invalidates a cached capability whenever `base_sha` changes if `{base_ref}` appears anywhere in the capability command (`uses_base_ref == True`).
- Two complementary improvements:
  1. **Manifest pattern (documented in `gate4-speed-guide.md`, checked by `--plan` warning):** Split heavy **`coverage`** (runs tests and writes `lcov.info`; **no `{base_ref}`** in `command`, so cache key depends solely on source/test/toolchain closure!) from lightweight **`diff_coverage`** (runs `check_diff_coverage.py --base-ref {base_ref}` against the restored `lcov.info` in `< 2 s`). When `develop` advances via an unrelated doc or sibling-feature commit outside the coverage closure, `coverage` hits cache in `< 1 s` and `diff_coverage` still evaluates strictly against the live `develop` tip!
  2. **Diagnostics (`_capability_cache.py` + `verify_polyglot_registry.py`):** Record `base_sha` separately inside the cache record so `_capability_cache.lookup`/`peek` can report `reason: "base_ref_moved"` instead of opaque `key_mismatch`, and emit a `--plan` advisory line whenever a heavy capability command embeds `{base_ref}`.
- **Mid-run movement detection (Obs `2538`):** At the start of `verify_polyglot_registry.py`, capture `start_base_sha = _git_ref_commit(root, effective_base_ref)`. Before writing the verdict, re-read `end_base_sha`; if it changed, compute intersecting files with `git diff --name-only <start_base_sha>..<end_base_sha>` vs `git diff --name-only <start_base_sha>...HEAD` and emit `BASE_MOVED_DURING_RUN: <files>` (or `no overlap`) next to the verdict. If `base_mode == "branch"` and `end_base_sha != start_base_sha`, refuse to mark `landing_certified: true` (`base_moved_during_run`).

## Pre-Flight Disk and Memory Gate

Wiring the existing dead helper closes the gap identified on 2026-12-28 (15 GiB peak, 20 GiB free needed to start, stopped under 5 GiB):

1. **Call `preflight_low_swap_disk()` in `verify_polyglot_registry.py`** right before launching any heavy capability (and before acquiring long-running provider work, after checking `heavy_gate_turn.lock`). This resolves the open item in `docs/reports/2026-12-23-kit-open-work-checklist.md:85`.
2. **Dedicated heavy-gate start floors** (separate from Rule B's `5.0 GiB` + pressure `SIGKILL` classification, which remains untouched so existing tests stay valid):

| Check | Setting (Env / `check_quality.json`) | Default (`epic` / `release`) | Behaviour When Breached |
|---|---|---|---|
| Unconditional free disk | `D3NEXUS_GATE_MIN_FREE_DISK_GB` / `gate_min_free_disk_gb` | `20.0` GiB (`0` disables) | `BLOCKED` (`host_low_swap_disk`), zero commands run; prints free GiB, floor, and `d3nexus worktree-gc` / `target/debug/incremental` advice |
| Unconditional memory gate | `D3NEXUS_HOST_MEMORY_GATE` (existing) + `D3NEXUS_GATE_MIN_FREE_MEMORY_GB` / `gate_min_free_memory_gb` | Existing pressure level `2` (`warning`) + optional GB floor `0` (unset; projects on 64 GB hosts may set `8.0`) | `BLOCKED` (`host_busy`, `kind: "memory_pressure"`), zero commands run; prints top-5 RSS processes |
| Peak-adjusted check | `wave_disk.py` / recorded peak in `<real_home>/.d3nexus/locks/heavy_step_costs.json` (optional field `peak_disk_gib`) | `max(20.0, 1.25 * measured_peak_gib)` when measured peak exists | `BLOCKED` before start if `free_gib < required_gib` |
| Mid-run low-disk heartbeat | `D3NEXUS_GATE_WARN_FREE_DISK_GB` | `8.0` GiB | Emits `GATE_WARN: free disk <X> GiB` on heartbeat (never kills blindly; OOM guard Rule B still handles true pressure emergencies) |

3. **Hermetic isolation:** Under `VERIFY_SH_ACTIVE=1` or `PYTEST_CURRENT_TEST` without explicit `D3NEXUS_GATE_MIN_FREE_DISK_GB` or `D3NEXUS_SIMULATE_FREE_DISK_GB`, the new floor defaults to `0.0` (matching `resolve_host_load_gate` and `preflight_low_swap_disk`).
4. **Why `20.0` GiB default?** Directly matches the measured 2026-12-28 D3Nexus observation (15 GiB peak, 20 GiB free needed to start -> `5 GiB` buffer above peak equals Rule B's `DEFAULT_LOW_SWAP_DISK_CRITICAL_GB = 5.0` GiB emergency floor!). Smaller stacks (Python/JS) can override `gate_min_free_disk_gb` downward in `.agents/quality/check_quality.json`.

## Unified Status Command and CLI Surface

One command shows machine slot, repo turn, waiting queue, parked epics, pins, and disk/memory health across all worktrees and profiles:

```text
d3nexus landing-queue status [--base develop] [--all-repos] [--json]
```

Example text output:

```text
=== Heavy-Gate Slot (machine: /Users/<user>/.d3nexus/locks) ===
HOLDER: D3Nexus | epic=billing-v2 | VERIFYING | pid=41203 | since=14:12:04Z (18m) | disk=27.4/20.0 GiB | mem=normal

=== Landing Queue (repo: D3Nexus | base: develop @ a1b2c3d4) ===
ACTIVE TURN: billing-v2 | state=VERIFYING | since=14:08:11Z (22m) | ttl=no-expiry (gate running) | pin=98f12e3a (behind 3 commits)

POS  EPIC              STATE         PRIORITY  PASS_OVER  REVIEW_DONE  OVERLAP / DEPS              PIN
1    search-filters    QUEUED        0         1          14:05:22Z    contracts:lyrics-sync       98f12e3a (behind 3)
2    backlog-cleanup   QUEUED        0         0          14:07:10Z    docs/planning/backlog.md    a1b2c3d4 (current)
-    auth-refresh      PARKED_READY  -         0          13:10:00Z    verified@98f12e3a (parked)  -

Warnings:
- 2 queued epics overlap on contracts/hot files; run `d3nexus landing-queue advise` for suggested order.
```

Full subcommand surface of `scripts/landing_queue.py`:

| Subcommand | Purpose |
|---|---|
| `status [--base B] [--all-repos] [--json]` | Read-only view of machine gate holder, repo active turn, ordered queue, parked epics, disk/mem, warnings |
| `enqueue --epic E --branch BR [--base B] [--depends-on D...] [--priority N] [--review-done-at ISO]` | Add an epic after cross-model review converges (auto-computes touched files, contract domains, migrations from git diff) |
| `claim [--epic E] [--base B] [--owner-pid PID]` | Claim `active_turn` (`SYNCING`) if eligible next; otherwise print blocker and exit `2` |
| `set-state --epic E --state <SYNCING\|VERIFYING\|AWAITING_OWNER\|LANDING\|PARKED_READY> [--base B]` | Transition active turn state and refresh heartbeat |
| `park [--epic E] [--base B] [--reason TEXT]` | Voluntarily release active turn to `PARKED_READY` without losing verified SHA |
| `release [--epic E] [--base B] [--reason TEXT]` | Release active turn back to `QUEUED` (or remove if already landed) |
| `remove --epic E [--base B]` | Remove an abandoned/cancelled epic from the queue |
| `reorder --order E1,E2,... --confirm-text TEXT [--base B]` | Owner-only reorder; records `owner_priority`, logs reason, updates `pass_over_count` honestly |
| `pin-base --epic E [--ref SHA\|BRANCH] [--show] [--base B]` | Store or show `base_pin_sha` for Pre-Review Gate runs |
| `advise [--base B] [--explain-llm] [--json]` | On-demand overlap-only ordering advisor (read-only; never mutates queue, approves, acks, or merges) |
| `install-hook [--uninstall]` | Opt-in chained `pre-commit` + `pre-merge-commit` hook in `<git-common-dir>/hooks/` |

`d3nexus landing-queue status --all-repos` discovers registered repos by reading sanitized metadata pointers written under `<real_home>/.d3nexus/locks/repos_seen.json` (only `repo_common_dir` paths, updated when `landing-queue` runs in a repo; ignores missing paths).

## Ordering Advisor

The queue works 100% without the advisor (default order: dependencies -> `PARKED_READY` resume -> `pass_over_count >= 2` -> `owner_priority` -> `review_done_at` FIFO). The advisor runs **only on demand** (`d3nexus landing-queue advise`) and **only when at least two queued epics overlap** (shared changed files, shared contract domain from `.agents/contract_map.json`, shared migration directory, or declared `depends_on`). When zero overlap exists, it prints `no overlap: FIFO order applies` and exits `0`.

### Deterministic Ranking Tuple (Default — Zero Tokens, Offline-Safe)

Among queued, unparked epics for `<base>`:

1. **Dependencies (`depends_on`):** Topological sort from queue entries + HLD `Depends on epic:`. An epic with an unmet dependency is placed strictly after its prerequisite (cycles fail closed with exit `2` and print the cycle for the owner).
2. **Starvation Guard (`pass_over_count >= 2`):** Among *dependency-eligible* epics, any epic passed over **at least twice** moves to the front! (Ties broken by highest `pass_over_count`, then rules 3-5.) An epic with an unmet dependency is never promoted past its prerequisite, and its `pass_over_count` is not incremented while blocked by that dependency or voluntarily `PARKED_READY`.
3. **Owner Priority (`owner_priority`):** Explicit integer set by `reorder` or `--priority` (default `0`; higher lands sooner).
4. **Measured Impact:** Computed deterministically from `git diff --name-only <merge_base>..HEAD` against `.agents/contract_map.json` and migration globs (`**/migrations/**`, `**/*.sql`, `**/alembic/**`):
   - Sort tuple: `(0 if is_unit0_shared_only else 1, -peers_overlapping_shared_files, total_changed_files, -(contract_domains_touched + migration_files_touched))`.
   - *Rationale:* small shared foundations (Unit 0 / contract-or-migration-only epics) land first to unlock everyone else, then epics that unblock the most waiting peers, breaking ties by smaller total diff (less risk and faster Gate 4) and then broader contract/migration impact so downstream epics pull the settled schema once. *(Confirmed by owner in [Gate 1 Decisions](#gate-1-decisions).)*
5. **Cross-Model Review Completion Time (`review_done_at`):** Earlier UTC timestamp goes first (FIFO).

### Pass-Over Counting Rule

When any epic `X` finishes landing (`LANDED`) while waiting epic `Y` was dependency-eligible and unparked: if `Y.review_done_at < X.review_done_at`, increment `Y.pass_over_count += 1`. Resuming a `PARKED_READY` epic that originally finished earlier than `X` does **not** falsely penalize `X` if `X` jumped ahead only while `Y` was parked waiting for the owner.

### Output, Owner Authority, and Optional LLM Explanation

- `advise` prints a Markdown or JSON table showing every epic's rank, exact facts (`deps`, `pass_over_count`, `owner_priority`, `shared_files`, `domains`, `migrations`, `review_done_at`), and one-line reason per swap relative to FIFO.
- **Hard prohibitions:** `advise` is strictly read-only. It never mutates `state.json`, never calls `sync_contracts.py ack`, never stamps a gate, and never calls `integrate_branch.py land`. To adopt the proposal, the owner runs `d3nexus landing-queue reorder --order <list> --confirm-text "<words>"`.
- **Optional `--explain-llm`:** After the deterministic engine produces facts, optionally dispatches a read-only Role 2.1 prompt via `scripts/dev_config.py dispatch --persona ai_architect_reviewer --mode read-only` (never raw `agy`) strictly to narrate semantic conflicts between overlapping diffs. It cannot override dependency or starvation rules, fails open to the deterministic table if quota is exhausted, and never runs automatically.

## Affected Skills, Scripts, and Pinned Tests

### Scripts and Entrypoints

| File | Planned Change |
|---|---|
| `scripts/landing_queue.py` (new) | Core queue, landing-turn lease, base pins, `status`, `advise`, and opt-in git hook installer (stdlib only) |
| `bin/d3nexus` | Register `"landing-queue": "scripts/landing_queue.py"` |
| `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` | Unify `resolve_lock_dir()` with `persona_config.get_real_home()` `/antigravity_homes/` stripping; add `acquire_heavy_gate_turn()` + holder metadata; extend `preflight_low_swap_disk()` with unconditional `D3NEXUS_GATE_MIN_FREE_DISK_GB` (`20.0` GiB default for `epic`/`release`) and optional `D3NEXUS_GATE_MIN_FREE_MEMORY_GB` |
| `skills/quality_check/resources/scripts/verify_polyglot_registry.py` | Acquire `heavy_gate_turn.lock` for `epic`/`release` `--execute`; call `preflight_low_swap_disk()`; track `start_base_sha` vs `end_base_sha` and emit `BASE_MOVED_DURING_RUN` (Obs `2538`); stamp `base_mode` and `landing_certified` on `gate4_receipt.json`; enforce `pinned_base_not_landing_certified` in `mark_gate4_complete` and `finalize_pre_review` (allowing upgrade in place only when `rev(base_branch) == base_sha`); warn on `--plan` when a heavy capability embeds `{base_ref}` (`L3816,4430`) |
| `skills/quality_check/resources/scripts/_capability_cache.py` | Store `base_sha` in record metadata and report `base_ref_moved` distinctly on miss (zero cache-key weakening) |
| `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py` | In `cmd_land`: acquire `queue.lock`, enforce `active_turn` ownership (exit `3` on collision unless owner `--break-turn --confirm-text`), refuse `base_mode == "pinned"`, `landing_certified is False`, or `base_moved_during_run is True`, export `D3NEXUS_LANDING_TOKEN` to `git merge` via `extra_env`, mark `LANDED` and update `pass_over_count` post-merge |
| `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` | Fix Obs `2533` (`pre_acknowledged_live_snapshot` in `cmd_diff_check`), Obs `2534` (trunk fallback matching `resolve_default_base_ref`), Obs `2629` (stale-snapshot tracked-file warning in `cmd_ack`), and base-branch guard (`--allow-on-base` for Unit 0) |
| `skills/impact-analysis/resources/scripts/check_code_impact.py` | Add `base_mode` field to JSON/Markdown output; classify divergent files into `code` vs `hot_shared_doc` without suppressing divergence or changing exit code |

### Skills (Documentation & Workflow Rules)

| Skill | Planned Change |
|---|---|
| `skills/dev-lifecycle/SKILL.md` (+ `references/governance-checklists.md`, `references/orchestration-roles.md`) | Insert landing-queue phase between cross-model review convergence and Stage 4 Finish; distinguish `back-pressure` (WIP cap on starting new epics) from `landing-queue` (turn order for finishing epics); forbid peer-chat merge-order coordination |
| `skills/dev-designer/SKILL.md` (+ `references/task-template-examples.md`) | Require `## Shared & Hot Surfaces` in HLDs; plan shared contracts/interfaces/migrations as small **Unit 0** landed first; ban feature-branch contract `Version:` bumps outside Unit 0 |
| `skills/dev-implementation/SKILL.md` (+ `references/worker-execution-rules.md`, `references/entry-point-and-resume.md`) | Pin `base_pin_sha` at Phase 1; use `base_pin_sha` for Pre-Review Gate and intermediate checks; enqueue after cross-model review; execute landing-turn loop (`claim` -> merge `develop` -> inspect contract delta -> Gate 4 on live `develop` -> owner yes -> `land`); note Obs `2619` isolation boundary |
| `skills/quality_check/SKILL.md` (+ `references/gate4-speed-guide.md`) | Document machine-wide heavy-gate turn, `20 GiB` disk preflight, `base_pin_sha` (Pre-Review only), split `coverage` vs `diff_coverage` manifest pattern, and `BASE_MOVED_DURING_RUN` |
| `skills/impact-analysis/SKILL.md` | Document pinned-base Check 1/2 during parallel work vs live-base Check 2 in the landing turn; hot-doc classification |
| `skills/sync-shared-contracts/SKILL.md` | Document Unit 0 contract-first landing, two-phase ack, Obs `2629` read-diff + regenerate-brief rule, `--allow-on-base`, and strict ban on `--all-rfcs` |
| `skills/finishing-a-development-branch/SKILL.md` | Document `landing-queue` turn check, `park` during long owner waits, and opt-in `install-hook` |

### Pinned Existing Tests to Inspect/Update During Implementation

Grep of `tests/` and skill test suites confirms these suites assert adjacent contracts and must be audited/amended (not broken) when implementing:

- `tests/test_gfhs_semaphore_and_estimator.py` & `tests/test_heavy_step_budget.py` — assert `_host_heavy_semaphore` lock path and slot semantics.
- `tests/test_qgcch_host_pressure_bench_and_harnesses_integration.py` — calls `sem.preflight_low_swap_disk(tmp_path, env=env)` directly (`L312`) and asserts Rule B `5.0 GiB` + pressure `host_low_swap_disk` behavior (`L281-323`).
- `tests/test_g4t_capability_cache.py` — asserts cache miss/hit reasons and key components (verify `base_ref_moved` keeps existing tests green or updates exact string assertions).
- `tests/test_gpr_pre_review_receipt_integration.py` & `tests/test_gpr_readiness_and_landing_integration.py` — assert `gate4_receipt.json` fields, `--mark-pre-review-complete`, `--finalize-pre-review`, and `cmd_land` preconditions.
- `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py` & `tests/test_rbc_land_drops_target.py` — exercise `cmd_land`.
- `skills/sync-shared-contracts/resources/scripts/test_sync_contracts.py` & `tests/test_ohk_cmr_and_contracts.py` — exercise `cmd_diff_check` and `cmd_ack`.
- `skills/impact-analysis/resources/scripts/test_check_code_impact.py` & `tests/test_asdl_check_code_impact_integration.py` — assert `check_code_impact.py` report format and exit code.
- `tests/test_ob2_docs_hygiene_integration.py` & `tests/test_tto_docs_and_slimming.py` — enforce `dev-designer/SKILL.md <= 22528` bytes, `dev-implementation/SKILL.md <= 4470` words, and `dev-lifecycle/SKILL.md <= 2500` words (`tests/test_lte_skill_mass.py` guards `task-observer` and `subagent-driven-development`).

## Concurrency Audit and Worst-Case Numeric Bounds

1. **Lock ordering (deadlock prevention):**
   - Fixed global order: `queue.lock` (repo scope) is **never** held while waiting on `heavy_gate_turn.lock` (machine scope)!
   - Exact sequence when starting Gate 4 during a landing turn:
     1. Acquire `queue.lock`, check/update `active_turn` to `VERIFYING`, release `queue.lock`.
     2. Acquire `heavy_gate_turn.lock` (wait up to `D3NEXUS_GATE_TURN_WAIT`).
     3. Run disk/memory preflight and execute heavy capabilities (nested heavy-slot semaphore runs inside, reusing `D3NEXUS_HEAVY_SLOT_HELD_DIR` so it never re-acquires `heavy_gate_turn.lock`).
     4. Release `heavy_gate_turn.lock`.
     5. Acquire `queue.lock`, transition `active_turn` to `AWAITING_OWNER` (or release/keep `VERIFYING` on `FAIL`), release `queue.lock`.
   - `cmd_land` acquires only `queue.lock` (short critical section, never waits on `heavy_gate_turn.lock`; checks `build/quality/.gate4_active.lease` and live `heavy_gate_holder.json` non-blockingly via `LOCK_SH | LOCK_NB`).
2. **Check-then-act boundaries:**
   - All `state.json` mutations (`enqueue`, `claim`, `park`, `release`, `reorder`, `cmd_land` check+transition, lazy TTL expiry) execute read-modify-atomic-replace inside a single `fcntl.flock(LOCK_EX)` on `queue.lock`.
   - `cmd_land` verifies `queue.lock` ownership **and** `rev(args.base) == old_base` **and** receipt `base_sha == old_base` before calling `git merge` / `git update-ref`; if `git merge` fails or a hook rejects it, `active_turn` reverts from `LANDING` to `AWAITING_OWNER` (or `PARKED_READY`) inside `finally:`.
   - `heavy_gate_turn.lock` avoids metadata races by writing `heavy_gate_holder.json` atomically (`tmp + os.replace`) **only after** `flock(LOCK_EX)` succeeds, and clearing it before `close(fd)`.
3. **Worst-case numeric bounds:**
   - **Disk:** With `heavy_gate_turn.lock` serializing `epic`/`release` gates (`1` concurrent run) and `D3NEXUS_GATE_MIN_FREE_DISK_GB = 20.0`, worst-case peak starting at floor `20.0 GiB` with observed `15.0 GiB` Rust peak leaves `5.0 GiB` free — matching Rule B's `DEFAULT_LOW_SWAP_DISK_CRITICAL_GB = 5.0` GiB margin. (Limitation: an unrelated non-kit process consuming disk *during* the run cannot be prevented; mid-run heartbeat warns at `8.0 GiB`.)
   - **Queue wait under owner delay:** With default `AWAITING_OWNER` hold `55 min`, `N` waiting epics where every owner ignores approvals wait at most `55 * (active_ahead)` minutes before auto-parking; `PARKED_READY` holds `0` locks.
   - **Starvation bound:** An eligible epic with `pass_over_count >= 2` moves to rank 1 ahead of priority and impact tie-breakers, so no eligible epic is overtaken more than twice by later-arriving epics (unless blocked by an explicit `depends_on` prerequisite or manually parked).
   - **State file growth:** `history` is capped at the last `200` events (`< 100 KB`); `pins/` holds one small JSON per active epic (`< 1 KB`), pruned on `LANDED`/`remove`.
4. **Exposure safety:** Zero emails, tokens, keychain values, or Antigravity account profile names are written to `state.json`, `heavy_gate_holder.json`, `pins/`, or `repos_seen.json`. `D3NEXUS_LANDING_TOKEN` lives strictly in ephemeral `active_turn` memory/JSON (`mode 0o600`), never echoed in stdout/stderr/logs.

## Shared Contract Warnings

Not applicable: `ai-agent-tools` has no `shared-contracts/` directory (`ls -d shared-contracts` absent). This design modifies zero wire contracts in `D3Nexus` or any Satellite repository, and strictly honors the read-only boundary (`D3Nexus` is untouched).

## Observations Addressed

The items below are planned for the implementation epic following Gate 1 approval (none are changed by this design spec alone):

| Observation | Outcome | Still open |
|---|---|---|
| `2533` | `partial` | Planned in this spec (`pre_acknowledged_live_snapshot` + `ack` base-branch guard); not yet implemented |
| `2534` | `partial` | Planned in this spec (`diff-check` trunk fallback aligned with `resolve_default_base_ref`); not yet implemented |
| `2538` | `partial` | Planned in this spec (`BASE_MOVED_DURING_RUN` + hot-doc guidance + pinned Pre-Review base); not yet implemented |
| `2629` | `partial` | Planned in this spec (`ack` reports tracked stale-snapshot files + read-diff-before-reack workflow); not yet implemented |
| `2628` | `partial` | Single-gate serialization reduces host contention during epic gates; known-flaky rerun/LCOV preservation remains out of scope (project-side/separate epic) |
| `2619` | `partial` | Noted as boundary in `dev-implementation` docs; scoping `sync_task_status.py` away from sibling worktrees belongs in a separate bugfix epic |

## Non-Goals

- Changing anything inside `D3Nexus` (including its flaky tests, hard-coded counts, `IMPACT-DIVERGENCE` rule, or `.agents/quality/*-quality.json` manifests).
- Running a background daemon, HTTP server, SQLite database, or speculative merge train.
- Auto-acknowledging contracts (`--all-rfcs`), auto-approving gates, auto-merging into `develop`, or auto-pushing without the owner's explicit yes.
- Weakening any existing quality check, diff-coverage floor, negative-test proof, or contract check.
- Rewriting `sync_task_status.py` root filtering (Obs `2619`) or `Task` amendment propagation (Obs `2636`), or adding known-flaky test quarantine/reruns (Obs `2628`).
- Enforcing server-side branch protection on GitHub remotes (local machine workflow only).

## Shipped Announcement

Multiple epic sessions can now work on the same repository and workstation without racing to verify or merge into the base branch. Cheap coding, task tests, and cross-model reviews continue in parallel against a fixed starting commit, while heavy full-epic gates take turns one at a time after checking free disk space and memory. Once review converges, each epic joins a single shared queue visible across every worktree and profile, pulls shared contract updates once during its turn, and automatically parks its slot if an owner approval takes too long so other waiting epics keep moving. When queued epics overlap, an on-demand advisor suggests a transparent landing order while keeping every approval, acknowledgement, and merge under the owner's control.

## Gate 1 Decisions

Approved by Role 1.0 on 2026-12-29:

1. **Approach choice:** **Option A** (two-layer file queue + machine heavy-gate turn + split coverage & two-phase ack + deterministic advisor).
2. **`AWAITING_OWNER` hold window:** **55 minutes** before auto-parking to `PARKED_READY`.
3. **Heavy-gate disk floor:** **`20.0 GiB`** default free disk for `epic`/`release` profiles (owner confirmed `20GB`, using binary `GiB` to match `os.statvfs` and `_host_heavy_semaphore._read_free_disk_gib`; overridable per repository in `check_quality.json`), keeping macOS memory pressure level `2` (`warning`).
4. **Measured-impact tie-breaker in Ordering Advisor:** Confirmed: `depends_on` -> `pass_over_count >= 2` -> `owner_priority` -> `(Unit 0 / shared-only first, most overlapped peers, fewest total changed files, contract/migration count)` -> `review_done_at` FIFO.
5. **Local git hook default:** `pre-commit` + `pre-merge-commit` stays **opt-in** (`d3nexus landing-queue install-hook`), while `integrate_branch.py land` enforcement is **always on**.
6. **Follow-up boundary:** **Obs `2619` / `2636`** (status sync writing into sibling worktrees) and **Obs `2628`** (flaky test rerun / LCOV preservation) remain out of scope as separate follow-ups.

---
id: "task_01_landing_queue_core_cli_and_hooks"
status: "done"
priority: "high"
assignee: null
epic: "multi-epic-landing-queue"
dueDate: null
created: "2026-12-29T15:45:00+07:00"
modified: "2026-12-29T12:00:52Z"
completedAt: "2026-12-29T12:00:52Z"
labels: ["architecture", "concurrency", "tooling"]
order: "01"
review_tier: "full"
---

# Task 01: Implement Landing Queue Core CLI, Advisor, and Opt-In Hooks

## Epic Reference

- **HLD**: [multi_epic_landing_queue.md](../../epic/multi_epic_landing_queue/multi_epic_landing_queue.md)
- **Source Spec**: [2026-12-29-multi-epic-landing-queue-design.md](../../epic/multi_epic_landing_queue/2026-12-29-multi-epic-landing-queue-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/multi_epic_landing_queue/bdd_scenarios.md)
- **LCD**: `LCD-1`

## Requirement Analysis

1. Create stdlib-only `scripts/landing_queue.py` and register `"landing-queue": "scripts/landing_queue.py"` in `bin/d3nexus` (`SUBCOMMANDS`, keeping keys sorted).
2. Anchor per-repository state at `<git-common-dir>/d3nexus/landing-queue/` (`state.json` mode `0o600`, `queue.lock` via `fcntl.flock`, `pins/<epic>.json`) resolved via `git rev-parse --git-common-dir`, independent of `HOME`, `REAL_HOME`, and `antigravity_homes/<profile>`.
3. Implement sub-state TTLs with lazy evaluation under `queue.lock` (capping `history` at `200` entries):
   - `SYNCING`: `30 min` without heartbeat -> `STALE_RELEASED`, returned to `QUEUED` preserving `review_done_at`.
   - `VERIFYING`: never expires while `heavy_gate_turn.lock` is held by matching `(pid, started)`; expires `15 min` after lock exits -> `PARKED_READY` if receipt exists else `QUEUED`.
   - `AWAITING_OWNER`: **`55 min`** without heartbeat -> auto-parks to `PARKED_READY` keeping `verified_base_sha` and `verified_head_sha`, releasing `active_turn` (never merges, acks, or discards).
   - `LANDING`: `10 min` -> checked via `git merge-base --is-ancestor`; marked `LANDED` if merged else `PARKED_READY`.
   - Optional `--owner-pid`: release immediately if `(owner_pid, owner_started)` from `_worker_records.process_start_time()` is dead (`LCD-1`).
4. Implement subcommands: `status [--base B] [--all-repos] [--json]`, `enqueue`, `claim`, `set-state`, `park`, `release`, `remove`, `reorder --order ... --confirm-text ...`, `pin-base`, `advise [--base B] [--explain-llm] [--json]`, and `install-hook [--uninstall]`.
5. Implement deterministic overlap-only Ordering Advisor (`advise`): short-circuits with `no overlap: FIFO order applies` and exit `0` when queued epics do not overlap; fails closed exit `2` on cyclic `depends_on`; sorts ready epics by `depends_on` -> `pass_over_count >= 2` -> `owner_priority` -> `(0 if is_unit0_shared_only else 1, -overlapped_peers, total_changed_files, -(contract_domains + migrations))` -> `review_done_at`; read-only (never mutates `state.json`, never acks, approves, or merges); `--explain-llm` runs only when overlap exists, invokes `scripts/dev_config.py dispatch --persona ai_architect_reviewer --mode read-only` (never raw `agy`), and fails open on quota errors.
6. Implement opt-in chained hooks (`pre-commit` + `pre-merge-commit`) in `<git-common-dir>/hooks/`: preserve existing executable hooks, block commits/merges on tracked base branches during an active turn unless `D3NEXUS_LANDING_TOKEN` matches `active_turn.token`, and restore originals cleanly on `--uninstall`.
7. Enforce exposure safety: zero emails, account profile names, or leaked tokens in `state.json`, `pins/*.json`, `heavy_gate_holder.json`, `repos_seen.json`, or stdout/stderr. Resolve `<lock_dir>` with the exact precedence used by `task_02` (`_host_heavy_semaphore.resolve_lock_dir`): `D3NEXUS_LOCK_DIR` > `REAL_HOME` > `persona_config.get_real_home(os.environ.get("REAL_HOME") or None)` (stripping `/antigravity_homes/<profile>` from `HOME` only when `REAL_HOME` is unset), and write `repos_seen.json` under `<lock_dir>/repos_seen.json`.

## Impact Analysis & Blast Radius

- `scripts/landing_queue.py` (new module — no existing callers)
- `bin/d3nexus` (L13-L52: `SUBCOMMANDS` dict — add `"landing-queue"` entry in sorted position)
- Read-only reused helpers: `scripts/persona_config.py` (`L273-L284`: `get_real_home`), `scripts/_worker_records.py` (`L43-L61`: `process_start_time`), `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` (`L138-L152`: `resolve_lock_dir`, `L1198-L1254`: `preflight_low_swap_disk` display data).
- Note: `bin/d3nexus` currently has no paired unit test; `tests/test_mlq_landing_queue_integration.py` invokes `bin/d3nexus landing-queue` end to end.

## Files

Allowed files:
- `scripts/landing_queue.py` (new)
- `bin/d3nexus`
- `tests/test_mlq_landing_queue_unit.py` (new)
- `tests/test_mlq_landing_queue_integration.py` (new)

Read-only context:
- `scripts/persona_config.py`
- `scripts/_worker_records.py`
- `skills/quality_check/resources/scripts/_capability_cache.py`
- `skills/quality_check/resources/scripts/_host_heavy_semaphore.py`

## Decisions Already Made

- **Source (`scripts/persona_config.py:273-284`)**: `get_real_home()` strips `/antigravity_homes/<profile>` from `os.path.expanduser("~")` *before* checking `os.environ.get("REAL_HOME")`. Pass `os.environ.get("REAL_HOME") or None` explicitly (after checking `D3NEXUS_LOCK_DIR`) so `landing_queue.py` honors `D3NEXUS_LOCK_DIR` > `REAL_HOME` > `HOME` `/antigravity_homes/<profile>` stripping — matching `_host_heavy_semaphore.resolve_lock_dir()` in `task_02` for `repos_seen.json`, `heavy_gate_holder.json`, and `heavy_gate_turn.lock`.
- **Source (`scripts/_worker_records.py:43-61`)**: `process_start_time(pid)` invokes `/bin/ps -o lstart= -p <pid>` with `LC_ALL=C` and `TZ=UTC0`. Reuse it to verify live `--owner-pid` and `heavy_gate_holder.json` PIDs.
- **Source (`bin/d3nexus:13-52`)**: `SUBCOMMANDS` maps portable CLI subcommand names to repo-relative script paths in alphabetical order.
- **New contract (`scripts/landing_queue.py`, `LCD-1`)**: Default `AWAITING_OWNER` hold window is `55` minutes (`3300` seconds); `SYNCING` is `30` minutes (`1800` s); `VERIFYING` grace after lock release is `15` minutes (`900` s); `LANDING` is `10` minutes (`600` s). Inject an optional `--now` / clock parameter in module functions for deterministic tests without sleeping.
- **New contract (`scripts/landing_queue.py`)**: `state.json` is created with `chmod 0o600`, written atomically via temp file + `os.replace` under `fcntl.flock(LOCK_EX)` on `queue.lock`. `D3NEXUS_LANDING_TOKEN` is a 128-bit hex token stored only inside `active_turn.token` and never emitted by any subcommand.
- **New contract (`advise`)**: Exact impact sort tuple `(0 if is_unit0_shared_only else 1, -overlapped_peers, total_changed_files, -(contract_domains + migration_files))`; `pass_over_count >= 2` promotes dependency-eligible waiting epics ahead of `owner_priority` and impact; blocked/parked epics never accrue `pass_over_count`.
- **RED tactic**: No stub is planned for `scripts/landing_queue.py`; tests import `landing_queue` inside test functions (or invoke `bin/d3nexus landing-queue`) so `RED` exits `1` cleanly with `"FAILED"`. Every single one of the 10 covered `MLQ-*` scenario IDs lives **uniquely** in `tests/test_mlq_landing_queue_integration.py` (`V6`, preventing `check_bdd_traceability.py` `duplicate_cases` errors); `tests/test_mlq_landing_queue_unit.py` holds extra fast pure-unit assertions with **no** duplicate `[MLQ-*]` tags.

### BDD SCENARIOS

Covers: MLQ-HP-01, MLQ-HP-02, MLQ-HP-03, MLQ-EC-01, MLQ-EC-02, MLQ-ST-01, MLQ-ST-02, MLQ-AR-01, MLQ-AR-02, MLQ-FR-01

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

Scenario: [MLQ-EC-01] [Tier A - Unit] Ordering advisor short-circuits when queued epics do not overlap
  Given two queued epics touching completely disjoint files, contract domains, and migration paths with no depends_on edges
  When d3nexus landing-queue advise runs
  Then it prints no overlap: FIFO order applies, exits 0, and performs zero LLM dispatches even when --explain-llm is passed

Scenario: [MLQ-EC-02] [Tier A - Unit] Ordering advisor fails closed on cyclic dependencies and skips pass_over penalty for blocked or parked epics
  Given a queue where epic-a and epic-b form a depends_on cycle, and a separate test case where epic-c is blocked on an unmet dependency or PARKED_READY when a later-arriving epic-d lands
  When advise runs on the cycle and epic-d lands in the separate case
  Then advise exits 2 naming the cycle members (epic-a, epic-b), and epic-c.pass_over_count remains 0

Scenario: [MLQ-ST-01] [Tier C - Integration] AWAITING_OWNER auto-parks to PARKED_READY after 55 minutes and resumes ahead of new arrivals
  Given epic-1 holds active_turn in AWAITING_OWNER with verified_base_sha and verified_head_sha, and epic-2 waits in QUEUED
  When the injected clock advances 55 * 60 + 1 seconds and epic-2 calls claim
  Then epic-1 transitions to PARKED_READY without merging or acknowledging, history records the auto-park event, epic-2 claims SYNCING, and once epic-2 releases, epic-1 resumes at the head of the queue

Scenario: [MLQ-ST-02] [Tier C - Integration] Stale SYNCING and dead owner-pid leases release automatically under lazy TTL evaluation
  Given one queue where epic-1 is in SYNCING with heartbeat 31 minutes old, and a second case where epic-2 registered a --owner-pid that has exited
  When any queue command (status or claim) runs
  Then epic-1 is marked STALE_RELEASED and returned to QUEUED preserving review_done_at, and epic-2 is released immediately without waiting for TTL

Scenario: [MLQ-AR-01] [Tier C - Integration] Opt-in local git hooks block accidental direct commit and merge on develop during another epic's turn
  Given d3nexus landing-queue install-hook was run in a repository that already had a custom pre-commit hook, and epic-1 holds an active VERIFYING turn on develop
  When a commit or git merge runs on develop without D3NEXUS_LANDING_TOKEN, and then with the matching D3NEXUS_LANDING_TOKEN
  Then without the token both are rejected exit 1 naming epic-1 and since; with the token the chained original pre-commit hook executes and succeeds; --uninstall removes only the wrapper and restores the original hook

Scenario: [MLQ-AR-02] [Tier A - Unit] Queue metadata never writes emails, secrets, account profiles, or leaked landing tokens
  Given an environment carrying HOME=/Users/x/antigravity_homes/secret-profile, D3NEXUS_LANDING_TOKEN, and an active turn
  When enqueue, claim, set-state, status, and advise run
  Then state.json, pins/*.json, heavy_gate_holder.json, repos_seen.json, and command stdout/stderr contain no account profile name, email, or echoed token value, and state.json has mode 0o600

Scenario: [MLQ-FR-01] [Tier C - Integration] reorder requires owner confirmation text and preserves atomic state on error
  Given a queue holding epic-1, epic-2, and epic-3
  When reorder --order epic-3,epic-1,epic-2 runs with empty --confirm-text, then with valid --confirm-text "owner approved", then with an unknown epic slug
  Then empty confirmation and unknown slug exit non-zero leaving state.json byte-identical, while the valid reorder updates owner_priority, logs the confirmation text in history, and leaves state.json valid JSON
```

## Verification

| ID | Phase | Command | Expect | Needs |
|---|---|---|---|---|
| V1 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_landing_queue_integration.py::test_mlq_hp_03_advisor_deterministic_order` | exit 1; contains "FAILED" | — |
| V2 | RED | `python3 -m pytest -q --tb=short tests/test_mlq_landing_queue_integration.py::test_mlq_hp_01_shared_queue_across_profiles` | exit 1; contains "FAILED" | — |
| V3 | GREEN | `python3 -m pytest -q --tb=short tests/test_mlq_landing_queue_unit.py tests/test_mlq_landing_queue_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short tests/test_pcb_back_pressure_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff format --check scripts/landing_queue.py tests/test_mlq_landing_queue_unit.py tests/test_mlq_landing_queue_integration.py && ruff check scripts/landing_queue.py tests/test_mlq_landing_queue_unit.py tests/test_mlq_landing_queue_integration.py && mypy --ignore-missing-imports scripts/landing_queue.py tests/test_mlq_landing_queue_unit.py tests/test_mlq_landing_queue_integration.py` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mlq_landing_queue_integration.py --junitxml=build/test-results/task_01_mlq.xml` | exit 0; results build/test-results/task_01_mlq.xml | — |

## Stop and Report If

- Any file outside `Allowed files` needs to be edited to make tests pass.
- Any pre-existing test fails for a reason outside this task's scope.
- `persona_config.get_real_home()` or `_worker_records.process_start_time()` behaves differently from the cited lines.
- A secret, host profile name, or real account address appears in any test fixture, state file, or output.
- Verification requires raising a size cap or weakening an existing assertion.

## Dependencies & Blockers

- Blocked by: None (Wave 1)

## Definition of Done

- [x] `scripts/landing_queue.py` and `bin/d3nexus` implement queue persistence under `<git-common-dir>`, TTLs (`55 min` `AWAITING_OWNER`), `PARKED_READY` resume, `pins/`, `status --all-repos`, and `reorder` with confirmation guard (V1, V2, V3, V6) — V1/V2 RED exit 1; V3 exit 0, 18 passed; V6 exit 0, 10 passed (`build/test-results/task_01_mlq.xml`)
- [x] Deterministic overlap-only Ordering Advisor (`advise`) matches exact tie-break tuple, short-circuits on non-overlapping queues, rejects cycles, and never mutates `state.json` (V1, V3) — V1 RED exit 1; V3 exit 0, 18 passed
- [x] Opt-in chained `pre-commit` / `pre-merge-commit` hook blocks unauthorized base-branch commits/merges and uninstalls cleanly preserving pre-existing hooks (V3, V6) — V3 exit 0, 18 passed; V6 exit 0, 10 passed
- [x] Exposure checks confirm zero emails, profile names, or leaked tokens and `state.json` mode `0o600` (V3) — V3 exit 0, 18 passed
- [x] `REGRESSION` and `TIER-B` (`ruff format --check`, `ruff check`, `mypy`) pass cleanly (V4, V5) — V4 exit 0, 25 passed; V5 exit 0, 3 files formatted, ruff & mypy 0 issues
- [ ] Human review of `task_01` diff completes (Gate 5)

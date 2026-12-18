---
id: "task_01_persona_argv_process_tree_and_dead_review_gc"
status: "todo"
priority: "high"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety"
dueDate: null
created: "2026-12-18T10:30:00+07:00"
modified: "2026-12-18T10:30:00+07:00"
completedAt: null
labels: ["architecture", "concurrency", "feature"]
order: "a01"
review_tier: "full"
---

# Task 01: Add CLI-Scoped agy_effort_args, Single-Fork Zombie-Safe Process-Tree Reaper, and Dead-PID Review Worktree GC

Epic: [dispatch_supervision_pool_and_full_auto_safety](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)

## Requirement Analysis

Close three foundational dispatch and workspace hygiene gaps (`Obs 2039, 2056, 2428, 2442, 2443`; `LCD-1`):

1. **CLI-scoped `agy_effort_args` & unrecognized-model classifier (`Obs 2039, 2056`)**: In `scripts/persona_config.py`, add `agy_effort_args(model_id: str, effort: str) -> list[str]` suppressing redundant `--effort` flags when `effort == "none"` or `model_id` already ends with `-(?:light|low|medium|high|xhigh|extra-high)$` (`re.IGNORECASE`), and invoke it **exclusively** inside the `if cli == "agy":` branch of `build_dispatch_argv()` (`cli == "claude"` and `cli == "codex"` retain `--effort` untouched; non-suffixed `agy` models like `gemini-3.8-flash` keep `--effort`). Add `is_unrecognized_model_output(text: str) -> bool` distinguishing model-entitlement rejections from `401`/`403` auth and `429` quota errors, and update the 7 direct `build_dispatch_argv` pinned test callers via authorized `(amend)` entries.
2. **Single-fork cross-platform `ps` snapshot, BSD/Linux CPU parser & zombie-excluding `terminate_process_tree` (`Obs 2428`, `LCD-1`)**: In `scripts/_process_safety.py`, add `_parse_ps_cpu_seconds(raw: str) -> float` (supporting macOS BSD `MM:SS.xx` / `H:MM:SS.xx` fractional centiseconds and Linux `procps` `[DD-]HH:MM:SS` / `MM:SS` formats), `collect_descendant_tree_snapshot(root_pid: int) -> ProcessTreeSnapshot` (`ps -axo pid=,ppid=,pgid=,stat=,time=`, `timeout=2.0`, single `ps` fork), `collect_descendant_pids_and_pgids(root_pid: int)`, and `terminate_process_tree(root_pid: int, *, grace_seconds: float = 1.0)` (snapshotting *before* `SIGTERM`, filtering via `is_protected_pid()`, excluding `stat.upper().startswith("Z")` zombies from Step 3 grace waits and Step 4 `SIGKILL`, and reaping `start_new_session=True` lock-holding grandchildren).
3. **Dead-PID `*-review-<dead_pid>` auto-prune (`Obs 2443`)**: Add `prune_dead_review_worktrees(primary: Path) -> list[Path]` in `skills/dev-implementation/resources/scripts/proof_workspace.py` (invoked on entry to `review_worktree()` before `check_disk_budget()`) and classify detached dead-PID `<primary>/.worktrees/*-review-<dead_pid>` (`os.kill(pid, 0)` -> `ProcessLookupError` / `ESRCH`) directories in `scripts/worktree_gc.py` into existing `bucket="MERGED_CLEAN", reason="stale_dead_pid_review_worktree"` (`--apply` force-removes + prunes).

## Files

Allowed files:
- `scripts/persona_config.py`
- `scripts/_process_safety.py`
- `skills/dev-implementation/resources/scripts/proof_workspace.py`
- `scripts/worktree_gc.py`
- `tests/test_fpg_persona_config.py` (amend) — Obs 2039 omits redundant --effort on effort-suffixed cli==agy bindings at L424-426
- `tests/test_fpg_dispatch_and_quota.py` (amend) — Obs 2039 updates dev_config resolve --format argv expectations for suffixed agy bindings at L80-102 while preserving claude/codex at L106-140
- `tests/test_erif_oauth_and_quota_preflight_integration.py` (amend) — Obs 2039 asserts parity between run_external_review and persona_config.build_dispatch_argv on gemini-4-argon-high at L295-304
- `tests/test_fpg_agy_dispatch.py` (amend) — Obs 2039 updates seen_argv expectation for gemini-4-hydrogen-xhigh at L497-498 while preserving L628-654 401 behavior
- `tests/test_assistant_orchestrator_handoff.py` (amend) — Obs 2039 updates emitted agy handoff command expectation on suffixed model at L179-180
- `tests/test_fpg_checkpoint_and_briefs.py` (amend) — Obs 2039 updates emitted agy brief command expectations on suffixed models at L231 and L246
- `tests/test_token_throttling_acceptance.py` (amend) — Obs 2039 updates captured cli==agy worker argv expectation on gemini-4-hydrogen-xhigh at L661-664
- `tests/test_dspf_argv_tree_and_worktree_gc_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md`
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_phase3_watchdog_se12_and_c7.py`
- `tests/test_vint_proof_workspace_integration.py`
- `tests/test_awso_worktree_gc_and_disk_guard.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Combining tree discovery and CPU sampling into one `ps -axo pid=,ppid=,pgid=,stat=,time=` call (`LCD-1`) halves `ps` subprocess forks and avoids TOCTOU `ps -p <pids>` failures when short-lived verification workers exit mid-poll.
- Excluding `.devtool/state/quality_active.json`, `.devtool/state/.quality_active.lock`, `*.lock`, and `*.tmp` in the live-store sentinel (`DSPF-HP-01`, `Obs 2442`) prevents flaky failures when background 15-second `verify_polyglot_registry.py` heartbeats run concurrently.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/persona_config.py` (`1813` lines): `_MODEL_FAILURE_PATTERNS` (`L131-L165`), `build_dispatch_argv` (`L1535-L1585`), and new `agy_effort_args` + `is_unrecognized_model_output`.
  - `scripts/_process_safety.py` (`92` lines): `is_protected_pid` (`L85-L92`) and new `_parse_ps_cpu_seconds`, `ProcessTreeSnapshot`, `collect_descendant_tree_snapshot`, `collect_descendant_pids_and_pgids`, and `terminate_process_tree`.
  - `skills/dev-implementation/resources/scripts/proof_workspace.py` (`202` lines): `review_worktree` (`L142-L174`) and new `prune_dead_review_worktrees`.
  - `scripts/worktree_gc.py` (`1037` lines): `BUCKETS` (`L50-L70`), worktree classification (`L238-L385`), and `--apply` removal loop (`L665-L733`).
- **Downstream Callers**: `tests/test_fpg_persona_config.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_erif_oauth_and_quota_preflight_integration.py`, `tests/test_fpg_agy_dispatch.py`, `tests/test_assistant_orchestrator_handoff.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_token_throttling_acceptance.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_vint_proof_workspace_integration.py`, `tests/test_awso_worktree_gc_and_disk_guard.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% line and branch coverage on `agy_effort_args`, `is_unrecognized_model_output`, `_parse_ps_cpu_seconds`, `collect_descendant_tree_snapshot`, `terminate_process_tree`, and `prune_dead_review_worktrees`.

### BDD SCENARIOS

Covers: DSPF-HP-01, DSPF-EC-01, DSPF-ST-01, DSPF-AR-01, DSPF-FR-01

```gherkin
Scenario: [DSPF-HP-01] [Tier C - Integration] agy_effort_args and build_dispatch_argv omit --effort exclusively on effort-suffixed agy models while preserving non-suffixed agy, claude, and codex flags and live-store hygiene
Given a temporary workspace and a pre-run snapshot of the checkout ".devtool/state/" and simulated "REAL_HOME" excluding ".devtool/state/quality_active.json", ".devtool/state/.quality_active.lock", "*.lock", and "*.tmp"
When "persona_config.build_dispatch_argv(binding, mode)" is evaluated across "cli == 'agy'" with suffixed model IDs ("gemini-4-neon-xhigh", "gemini-4-argon-high", "claude-opus-5-5-high"), "cli == 'agy'" with non-suffixed "gemini-3.8-flash" ("effort='high'"), "cli == 'claude'" ("model_id='claude-opus-4-high'", "effort='high'"), and "cli == 'codex'" ("model_id='gpt-6.1-sol'", "effort='xhigh'")
Then every effort-suffixed "cli == 'agy'" argv omits "--effort", non-suffixed "cli == 'agy'" "gemini-3.8-flash" includes "['--effort', 'high']", "cli == 'claude'" includes "['--effort', 'high']", and "cli == 'codex'" includes "model_reasoning_effort=\"xhigh\""
And the post-run live-store snapshot excluding heartbeat and lock files remains byte-identical to the pre-run snapshot

Scenario: [DSPF-EC-01] [Tier C - Integration] _parse_ps_cpu_seconds parses BSD centiseconds and Linux DD-HH:MM:SS formats and terminate_process_tree skips Z zombies during grace waits and SIGKILL
Given "ps -axo pid=,ppid=,pgid=,stat=,time=" table samples containing macOS BSD times ("01:23.45", "1:02:03.40"), Linux procps times ("2-01:02:03", "00:01:15"), and an exited child row with "stat == 'Z+'"
When "_process_safety._parse_ps_cpu_seconds()" parses each token and "_process_safety.terminate_process_tree()" evaluates a snapshot whose only remaining descendant row has "stat == 'Z+'"
Then "_parse_ps_cpu_seconds" returns 83.45, 3723.4, 176523.0, and 75.0 respectively, and "terminate_process_tree" finishes immediately without sleeping the full "grace_seconds" or calling "os.kill(..., SIGKILL)" on the zombie PID

Scenario: [DSPF-ST-01] [Tier C - Integration] terminate_process_tree snapshots PPID tree before SIGTERM and reaps a start_new_session=True SIG_IGN grandchild holding an fcntl.flock lockfile
Given a spawned parent shell process that launches a detached Python grandchild via "start_new_session=True" which ignores "SIGTERM" ("signal.SIG_IGN") and holds an exclusive "fcntl.flock(LOCK_EX)" on "tmp_path / 'test-state-demo.lock'"
When "_process_safety.terminate_process_tree(parent.pid, grace_seconds=0.3)" executes
Then both the parent shell and the detached-session grandchild terminate within "< 1.2s" ("os.kill(grandchild_pid, 0)" raises "ProcessLookupError")
And an immediate non-blocking "fcntl.flock(fd, LOCK_EX | LOCK_NB)" on "test-state-demo.lock" succeeds without contention

Scenario: [DSPF-AR-01] [Tier C - Integration] review_worktree entry and worktree_gc auto-prune dirty dead-PID review worktrees while preserving live-PID review worktrees and 5-bucket schema
Given a temporary git repository containing "<repo>/.worktrees/stale-review-999999" (verified dead PID via "ESRCH") with dirty untracked files and an unmerged detached HEAD commit, alongside "<repo>/.worktrees/active-review-<os.getpid()>" (live PID)
When "worktree_gc.py --json" and "worktree_gc.py --apply" (or "proof_workspace.review_worktree(repo, 'next')") execute
Then "stale-review-999999" is classified into existing "bucket == 'MERGED_CLEAN'" with "reason == 'stale_dead_pid_review_worktree'" ("len(worktree_gc.BUCKETS) == 5") and force-removed + pruned from git worktrees
And "active-review-<os.getpid()>" remains completely untouched on disk

Scenario: [DSPF-FR-01] [Tier C - Integration] is_unrecognized_model_output separates model-entitlement errors from 401 auth and 429 quota errors and ps snapshot degrades safely on errors or protected PIDs
Given stderr samples for unrecognized model ("Model 'gemini-4-neon-xhigh' is not recognized as a known model"), OAuth failure ("401 Unauthorized: please log in"), and quota exhaustion ("HTTP 429 RESOURCE_EXHAUSTED"), plus a mocked "ps" table containing a protected "com.docker.backend" PID and an "OSError" failure case
When "persona_config.is_unrecognized_model_output()" and "_process_safety.collect_descendant_tree_snapshot()" evaluate those inputs
Then "is_unrecognized_model_output" returns True only for the unrecognized-model sample and False for 401 and 429, protected Docker/VM PIDs are excluded from "live_pids" and "live_pgids", and "OSError" during "ps" returns an empty snapshot without raising
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_argv_tree_and_worktree_gc_integration.py::test_dspf_hp_01_agy_effort_args_cli_scope_and_live_store_sentinel` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_argv_tree_and_worktree_gc_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_persona_config.py tests/test_fpg_dispatch_and_quota.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_agy_dispatch.py tests/test_assistant_orchestrator_handoff.py tests/test_fpg_checkpoint_and_briefs.py tests/test_token_throttling_acceptance.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_vint_proof_workspace_integration.py tests/test_awso_worktree_gc_and_disk_guard.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/persona_config.py scripts/_process_safety.py skills/dev-implementation/resources/scripts/proof_workspace.py scripts/worktree_gc.py tests/test_fpg_persona_config.py tests/test_fpg_dispatch_and_quota.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_agy_dispatch.py tests/test_assistant_orchestrator_handoff.py tests/test_fpg_checkpoint_and_briefs.py tests/test_token_throttling_acceptance.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py && ruff format --check scripts/_process_safety.py tests/test_fpg_persona_config.py tests/test_fpg_dispatch_and_quota.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_agy_dispatch.py tests/test_assistant_orchestrator_handoff.py tests/test_fpg_checkpoint_and_briefs.py tests/test_token_throttling_acceptance.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py && mypy scripts/persona_config.py scripts/_process_safety.py skills/dev-implementation/resources/scripts/proof_workspace.py scripts/worktree_gc.py tests/test_fpg_persona_config.py tests/test_fpg_dispatch_and_quota.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_agy_dispatch.py tests/test_assistant_orchestrator_handoff.py tests/test_fpg_checkpoint_and_briefs.py tests/test_token_throttling_acceptance.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dspf-task-01.xml tests/test_dspf_argv_tree_and_worktree_gc_integration.py` | exit 0; results build/test-results/dspf-task-01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/persona_config.py`, `L1535-L1585`)**:
  - Define `_AGY_EFFORT_SUFFIX_RE = re.compile(r"-(?:light|low|medium|high|xhigh|extra-high)$", re.IGNORECASE)` and `agy_effort_args(model_id: str, effort: str) -> list[str]`:
    - Strip/lowercase `raw_eff = (effort or "").strip().lower()`; map `"extra-high"` and `"extra_high"` to `"xhigh"`.
    - Return `[]` if `not raw_eff`, `raw_eff == "none"`, or `_AGY_EFFORT_SUFFIX_RE.search(model_id.strip())` is not `None`; else return `["--effort", raw_eff]`.
  - In `build_dispatch_argv(binding, mode, headless_flags=None)` (`L1553-L1564`), compute `agy_eff = agy_effort_args(model_id, effort)` inside `if cli == "agy":` only, keeping `effort_args = [] if effort == "none" else ["--effort", effort]` untouched for `cli == "claude"` (`L1565-L1579`) and `_CODEX_EFFORT_MAP` untouched for `cli == "codex"` (`L1580-L1595`).
  - Add `is_unrecognized_model_output(text: str) -> bool`: lowercase `text`; return `False` immediately if auth (`"401"`, `"403"`, `"unauthorized"`, `"need_login"`, `"please log in"`, `"failed to authenticate"`, `"oauth session expired"`) or quota (`"429"`, `"resource_exhausted"`, `"quota exhausted"`, `"rate limit"`, `"too many requests"`) substrings appear; return `True` when any of `("not recognized as a known model", "unknown model", "invalid model selection", "model is not available", "not entitled to model", "unsupported model")` appears.
- **Source (`scripts/_process_safety.py`, `L68-L92`, `LCD-1`)**:
  - Add `_parse_ps_cpu_seconds(raw: str) -> float`: strip `raw`; return `0.0` if empty; split optional leading `days-` (`"-" in raw`: `days = int(day_str)`, remainder `hms`); split `hms` on `":"` (`2` parts `MM:SS[.xx]` -> `hours = 0, mins = int(p0), secs = float(p1)`; `3` parts `HH:MM:SS[.xx]` -> `hours = int(p0), mins = int(p1), secs = float(p2)`), returning `days * 86400.0 + hours * 3600.0 + mins * 60.0 + secs` (catching `ValueError` -> `0.0`).
  - Define `@dataclass(frozen=True) class ProcessTreeSnapshot: live_pids: frozenset[int]; live_pgids: frozenset[int]; total_cpu_seconds: float`.
  - Add `collect_descendant_tree_snapshot(root_pid: int, *, ps_runner: Callable[[], str] | None = None, ps_lookup: Callable[[int], str] | None = None) -> ProcessTreeSnapshot`:
    - If `root_pid <= 1`: return empty snapshot. Run `["ps", "-axo", "pid=,ppid=,pgid=,stat=,time="]` (`timeout=2`, `try/except (OSError, subprocess.SubprocessError)`) when `ps_runner is None`.
    - Parse each 5-field line `(pid, ppid, pgid, stat, time_tok)`. Build `children_by_ppid` across all rows, BFS from `root_pid` to collect `tree_pids = {root_pid} | descendants`, sum `_parse_ps_cpu_seconds(time_tok)` across `tree_pids`, exclude `os.getpid()` and any `pid` where `stat.upper().startswith("Z")` or `is_protected_pid(pid, ps_lookup=ps_lookup)` is `True` to form `live_pids`, and form `live_pgids` from `pgid_of[pid]` for `pid in live_pids` excluding `<= 1`, `os.getpgrp()`, and any `pgid` containing a protected PID.
  - Add `collect_descendant_pids_and_pgids(root_pid: int) -> tuple[set[int], set[int]]` returning `(set(snap.live_pids), set(snap.live_pgids))` and `terminate_process_tree(root_pid: int, *, grace_seconds: float = 1.0) -> None` (Step 1 pre-`SIGTERM` snapshot -> Step 2 `SIGTERM` to `live_pgids` and residual `live_pids` -> Step 3 `0.05s` poll re-snapshotting and dropping exited/`Z`-zombie PIDs -> Step 4 `SIGKILL` strictly to surviving non-zombie `pgid`s and `pid`s).
- **Source (`skills/dev-implementation/resources/scripts/proof_workspace.py`, `L142-L174`, and `scripts/worktree_gc.py`, `L238-L385,665-733`)**:
  - Define `_DEAD_REVIEW_WT_RE = re.compile(r"^.+?-review-(\d+)$")`. Probe PID liveness via `os.kill(pid, 0)` (`ProcessLookupError` -> dead; `PermissionError` or `None` -> alive; skip `pid <= 1`, `pid == os.getpid()`, and `entry.is_symlink()`).
  - In `proof_workspace.py`, run `prune_dead_review_worktrees(primary)` under non-blocking `<primary>/.worktrees/.review-gc.lock` at the start of `review_worktree()` before `_load_worktree_storage().check_disk_budget(primary)`.
  - In `scripts/worktree_gc.py`, keep `BUCKETS` as the exact 5-element tuple and classify detached (`branch is None`) non-symlink `<primary>/.worktrees/*-review-<dead_pid>` (`ESRCH`) worktrees into `bucket="MERGED_CLEAN", reason="stale_dead_pid_review_worktree"`, passing `--force` to `git worktree remove` during `--apply`.

## Definition of Done

- [ ] `agy_effort_args()` omits `--effort` exclusively on effort-suffixed `cli == "agy"` models while preserving `--effort` on non-suffixed `agy`, `claude`, and `codex` bindings, `is_unrecognized_model_output()` separates model-catalog rejections from `401`/`429` errors, and all 7 amended `build_dispatch_argv` test suites pass (V2, V3)
- [ ] Single-fork `collect_descendant_tree_snapshot()`, `_parse_ps_cpu_seconds()`, and `terminate_process_tree()` parse BSD/Linux CPU formats, exclude `Z` zombies and protected PIDs, and reap `start_new_session=True` `SIG_IGN` `fcntl.flock` lock-holding grandchildren cleanly (V2, V3)
- [ ] `prune_dead_review_worktrees()` and `worktree_gc.py` prune dirty/unmerged dead-PID `*-review-<dead_pid>` orphans while leaving live-PID review worktrees untouched (V2, V3)
- [ ] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4)
- [ ] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/dspf-task-01.xml` (V5)

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [dispatch_supervision_pool_and_full_auto_safety.md](../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)
- Rollback: Revert `scripts/persona_config.py`, `scripts/_process_safety.py`, `skills/dev-implementation/resources/scripts/proof_workspace.py`, `scripts/worktree_gc.py`, and the 7 amended test anchors; delete `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`.

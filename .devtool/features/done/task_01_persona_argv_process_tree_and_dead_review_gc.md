---
id: "task_01_persona_argv_process_tree_and_dead_review_gc"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety"
dueDate: null
created: "2026-12-18T10:30:00+07:00"
modified: "2026-12-18T05:46:12Z"
completedAt: "2026-12-18T05:46:12Z"
labels: ["architecture", "concurrency", "feature"]
order: "a01"
review_tier: "full"
---

# Task 01: Add CLI-Scoped agy_effort_args, Single-Fork Zombie-Safe Process-Tree Reaper, and Dead-PID Review Worktree GC

Epic: [dispatch_supervision_pool_and_full_auto_safety](../../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)

## Requirement Analysis

Close three foundational dispatch and workspace hygiene gaps (`Obs 2039, 2056, 2428, 2442, 2443`; `LCD-1`):

1. **CLI-scoped `agy_effort_args` & unrecognized-model classifier (`Obs 2039, 2056`)**: In `scripts/persona_config.py`, add `agy_effort_args(model_id: str, effort: str) -> list[str]` suppressing redundant `--effort` flags when `effort == "none"` or `model_id` already ends with `-(?:light|low|medium|high|xhigh|extra-high)$` (`re.IGNORECASE`), and invoke it **exclusively** inside the `if cli == "agy":` branch of `build_dispatch_argv()` (`cli == "claude"` and `cli == "codex"` retain `--effort` untouched; non-suffixed `agy` models like `gemini-3.8-flash` keep `--effort`). Add `is_unrecognized_model_output(text: str) -> bool` distinguishing model-entitlement rejections from `401`/`403` auth and `429` quota errors, and update the 8 direct `build_dispatch_argv` pinned test callers via authorized `(amend)` entries.
2. **Single-fork cross-platform `ps` snapshot, multi-root frontier, protected `os.killpg` fallback & zombie-excluding `terminate_process_tree` (`Obs 2428`, `LCD-1`)**: In `scripts/_process_safety.py`, add `_parse_ps_cpu_seconds(raw: str) -> float` (supporting macOS BSD `MM:SS.xx` / `H:MM:SS.xx` fractional centiseconds and Linux `procps` `[DD-]HH:MM:SS` / `MM:SS` formats), `collect_descendant_tree_snapshot(root_pid: int, *, seed_pids: Collection[int] = (), seed_pgids: Collection[int] = (), timeout_seconds: float = 0.5) -> ProcessTreeSnapshot` (`ps -axo pid=,ppid=,pgid=,stat=,time=,command=` with `split(None, 5)`, `timeout <= 0.5s`, table-backed `ps_lookup` with `0` extra per-PID `ps` forks, and `discovery_ok: bool`), `collect_descendant_pids_and_pgids(root_pid: int)`, and `terminate_process_tree(root_pid: int, *, grace_seconds: float = 1.0, root_command: str = "") -> TreeTerminationResult` (shared `<= grace_seconds + 0.5s` deadline, protected `os.killpg` fallback when `not discovery_ok`, cumulative multi-root `frontier_pids`/`frontier_pgids` across Step 3 re-snapshots for reparented/`SIGTERM`-handler-forked descendants, and `Z` zombie exclusion).
3. **Detached/marker-owned dead-PID `*-review-<dead_pid>` auto-prune (`Obs 2443`)**: Stamp `.d3nexus_review_worktree` inside worktrees created by `proof_workspace.review_worktree()`; add `prune_dead_review_worktrees(primary: Path) -> list[Path]` in `skills/dev-implementation/resources/scripts/proof_workspace.py` (invoked on entry to `review_worktree()` before `check_disk_budget()`) and classify dead-PID `<primary>/.worktrees/*-review-<dead_pid>` (`ESRCH`) directories in `scripts/worktree_gc.py` into existing `bucket="MERGED_CLEAN", reason="stale_dead_pid_review_worktree"` **only** when (a) registered in `git worktree list --porcelain` as **detached** (`branch is None`) or (b) unregistered AND containing `.d3nexus_review_worktree` (preserving live-PID, branch-attached, and unknown unregistered directories).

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
- `tests/test_agy_effortless_models.py` (amend) — Obs 2039 updates build_dispatch_argv expectation on effort-suffixed gemini-4-neon-high at L345-374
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
- **Downstream Callers**: `tests/test_fpg_persona_config.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_erif_oauth_and_quota_preflight_integration.py`, `tests/test_fpg_agy_dispatch.py`, `tests/test_assistant_orchestrator_handoff.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_token_throttling_acceptance.py`, `tests/test_agy_effortless_models.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_vint_proof_workspace_integration.py`, `tests/test_awso_worktree_gc_and_disk_guard.py`.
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

Scenario: [DSPF-EC-01] [Tier C - Integration] Single-fork ps table parses BSD/Linux CPU times, performs zero extra per-PID ps forks for protection checks, skips Z zombies, and honors the shared 1.5s teardown budget
Given "ps -axo pid=,ppid=,pgid=,stat=,time=,command=" table samples containing 10 descendant rows with macOS BSD times ("01:23.45", "1:02:03.40"), Linux procps times ("2-01:02:03", "00:01:15"), and an exited child row with "stat == 'Z+'", plus a slow-"ps" probe stub
When "_process_safety._parse_ps_cpu_seconds()", "_process_safety.collect_descendant_tree_snapshot()", and "_process_safety.terminate_process_tree(grace_seconds=0.3)" evaluate those inputs while counting subprocess invocations
Then "_parse_ps_cpu_seconds" returns 83.45, 3723.4, 176523.0, and 75.0 respectively, "collect_descendant_tree_snapshot" performs exactly 1 subprocess call with 0 extra per-PID "ps" forks, and "terminate_process_tree" skips "SIGKILL" on "stat == 'Z+'" rows while finishing within the shared "grace_seconds + 0.5s" wall-clock bound even under slow "ps"

Scenario: [DSPF-ST-01] [Tier C - Integration] terminate_process_tree reaps both start_new_session=True SIG_IGN lock-holders and grandchildren detached inside a SIGTERM handler after parent exit
Given a spawned parent process launching (a) a "start_new_session=True" Python child ignoring "SIGTERM" ("signal.SIG_IGN") while holding an exclusive "fcntl.flock(LOCK_EX)" on "tmp_path / 'test-state-demo.lock'", and (b) a second child whose "SIGTERM" trap forks a detached "start_new_session=True" grandchild after the root parent exits (reparenting to PID 1)
When "_process_safety.terminate_process_tree(parent.pid, grace_seconds=0.35)" executes
Then the parent, the "SIG_IGN" lock-holder, and the "SIGTERM"-handler detached grandchild all terminate within "< 1.5s" ("os.kill(pid, 0)" raises "ProcessLookupError" for each)
And an immediate non-blocking "fcntl.flock(fd, LOCK_EX | LOCK_NB)" on "test-state-demo.lock" succeeds without contention

Scenario: [DSPF-AR-01] [Tier C - Integration] review_worktree entry and worktree_gc auto-prune detached or marker-owned dead-PID review worktrees while preserving live-PID, branch-attached, and unknown unregistered directories
Given a temporary git repository containing detached ".d3nexus_review_worktree"-stamped "<repo>/.worktrees/stale-review-999999" (dead PID via "ESRCH") with dirty untracked files, live-PID "<repo>/.worktrees/active-review-<os.getpid()>", branch-attached worktree "<repo>/.worktrees/feat-review-999998" ("branch == 'epic/feat'"), and an unregistered directory "<repo>/.worktrees/rogue-review-999997" without ".d3nexus_review_worktree"
When "worktree_gc.py --json" and "worktree_gc.py --apply" (and "proof_workspace.review_worktree(repo, 'next')") execute
Then "stale-review-999999" is classified into existing "bucket == 'MERGED_CLEAN'" with "reason == 'stale_dead_pid_review_worktree'" ("len(worktree_gc.BUCKETS) == 5") and force-removed + pruned from git worktrees
And "active-review-<os.getpid()>", branch-attached "feat-review-999998", and unknown unregistered "rogue-review-999997" all remain completely untouched on disk

Scenario: [DSPF-FR-01] [Tier C - Integration] is_unrecognized_model_output separates model-entitlement errors from 401 and 429 errors and initial or mid-grace ps failures preserve captured targets and fall back to protected os.killpg
Given stderr samples for unrecognized model ("Model 'gemini-4-neon-xhigh' is not recognized as a known model"), OAuth failure ("401 Unauthorized: please log in"), and quota exhaustion ("HTTP 429 RESOURCE_EXHAUSTED"), plus mocked "ps" probes covering a protected "com.docker.backend" PID, missing/failing/timed-out initial "ps", and a successful initial snapshot of a "SIG_IGN" child followed by a failing mid-grace re-snapshot
When "persona_config.is_unrecognized_model_output()", "_process_safety.collect_descendant_tree_snapshot()", and "_process_safety.terminate_process_tree()" evaluate those inputs
Then "is_unrecognized_model_output" returns True only for the unrecognized-model sample and False for 401 and 429, protected Docker/VM PIDs are excluded from "live_pids" and "live_pgids", initial "ps" failure executes protected "os.killpg" fallback ("discovery_ok == False", "used_pgid_fallback == True"), and mid-grace re-snapshot failure preserves the previously captured "SIG_IGN" child target for Step 4 "SIGKILL" while returning "discovery_ok == False"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_argv_tree_and_worktree_gc_integration.py::test_dspf_hp_01_agy_effort_args_cli_scope_and_live_store_sentinel` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_argv_tree_and_worktree_gc_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_persona_config.py tests/test_fpg_dispatch_and_quota.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_agy_dispatch.py tests/test_assistant_orchestrator_handoff.py tests/test_fpg_checkpoint_and_briefs.py tests/test_token_throttling_acceptance.py tests/test_agy_effortless_models.py tests/test_phase3_watchdog_se12_and_c7.py tests/test_vint_proof_workspace_integration.py tests/test_awso_worktree_gc_and_disk_guard.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/persona_config.py scripts/_process_safety.py skills/dev-implementation/resources/scripts/proof_workspace.py scripts/worktree_gc.py tests/test_fpg_persona_config.py tests/test_fpg_dispatch_and_quota.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_agy_dispatch.py tests/test_assistant_orchestrator_handoff.py tests/test_fpg_checkpoint_and_briefs.py tests/test_token_throttling_acceptance.py tests/test_agy_effortless_models.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py && ruff format --check scripts/_process_safety.py tests/test_fpg_persona_config.py tests/test_fpg_dispatch_and_quota.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_agy_dispatch.py tests/test_assistant_orchestrator_handoff.py tests/test_fpg_checkpoint_and_briefs.py tests/test_token_throttling_acceptance.py tests/test_agy_effortless_models.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py && mypy scripts/persona_config.py scripts/_process_safety.py skills/dev-implementation/resources/scripts/proof_workspace.py scripts/worktree_gc.py tests/test_fpg_persona_config.py tests/test_fpg_dispatch_and_quota.py tests/test_erif_oauth_and_quota_preflight_integration.py tests/test_fpg_agy_dispatch.py tests/test_assistant_orchestrator_handoff.py tests/test_fpg_checkpoint_and_briefs.py tests/test_token_throttling_acceptance.py tests/test_agy_effortless_models.py tests/test_dspf_argv_tree_and_worktree_gc_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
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
  - Define `@dataclass(frozen=True) class ProcessTreeSnapshot: live_pids: frozenset[int]; live_pgids: frozenset[int]; total_cpu_seconds: float; discovery_ok: bool = True` and `@dataclass(frozen=True) class TreeTerminationResult: discovery_ok: bool; used_pgid_fallback: bool; surviving_pids: frozenset[int]`.
  - Add `collect_descendant_tree_snapshot(root_pid: int, *, seed_pids: Collection[int] = (), seed_pgids: Collection[int] = (), timeout_seconds: float = 0.5, ps_runner: Callable[[], str] | None = None, ps_lookup: Callable[[int], str] | None = None) -> ProcessTreeSnapshot`:
    - If `root_pid <= 1` and not `seed_pids`: return empty snapshot (`discovery_ok=True`). Run `["ps", "-axo", "pid=,ppid=,pgid=,stat=,time=,command="]` (`timeout=min(0.5, max(0.05, timeout_seconds))`, catching `(OSError, subprocess.SubprocessError)` or `proc.returncode != 0` -> return empty snapshot with `discovery_ok=False`!) when `ps_runner is None`.
    - Parse each line via `line.strip().split(None, 5)` (`pid, ppid, pgid, stat, time_tok` + optional `cmd`, supporting legacy 5-column test fixtures with `cmd = ""`). Build `cmd_by_pid[pid] = cmd` and supply `eff_lookup = ps_lookup or (lambda p: cmd_by_pid.get(p, ""))` to `is_protected_pid(pid, ps_lookup=eff_lookup)` so **zero** extra per-PID `ps` subprocesses ever spawn!
    - Walk BFS over `children_by_ppid` starting from `{p for p in ({root_pid} | set(seed_pids)) if p > 1}` **and** union all table rows whose `pgid` is in `{g for g in seed_pgids if g > 1}`; sum `_parse_ps_cpu_seconds(time_tok)` across discovered tree PIDs; exclude `os.getpid()` and any `pid` where `stat.upper().startswith("Z")` or `is_protected_pid(pid, ps_lookup=eff_lookup)` is `True` to form `live_pids`; and form `live_pgids` from `pgid_of[pid]` for `pid in live_pids` excluding `<= 1`, `os.getpgrp()`, and any `pgid` containing a protected PID.
  - Add `collect_descendant_pids_and_pgids(root_pid: int) -> tuple[set[int], set[int]]` and `terminate_process_tree(root_pid: int, *, grace_seconds: float = 1.0, root_command: str = "", ps_runner: Callable[[], str] | None = None) -> TreeTerminationResult`:
    - Enforce shared wall-clock budget `deadline = time.monotonic() + max(0.0, grace_seconds) + 0.5`.
    - If Step 1 pre-`SIGTERM` snapshot has `not snap.discovery_ok`: check `not is_protected_host_or_vm_process(root_command)`, deliver protected `os.killpg(root_pid, SIGTERM)` + `os.kill(root_pid, SIGTERM)` -> poll `os.kill(root_pid, 0)` up to `min(grace_seconds, remaining)` -> `os.killpg(root_pid, SIGKILL)` + `os.kill(root_pid, SIGKILL)`, and return `TreeTerminationResult(discovery_ok=False, used_pgid_fallback=True, surviving_pids=...)`.
    - Otherwise maintain cumulative `frontier_pids: set[int] = {root_pid} | set(snap.live_pids)`, `frontier_pgids: set[int] = set(snap.live_pgids)`, `last_good_pids: set[int] = set(snap.live_pids)`, `last_good_pgids: set[int] = set(snap.live_pgids)`, and `any_discovery_failed = False`; deliver `SIGTERM` to `snap.live_pgids` and residual `snap.live_pids`; poll `0.05s` up to `grace_seconds` calling `collect_descendant_tree_snapshot(root_pid, seed_pids=frontier_pids, seed_pgids=frontier_pgids, timeout_seconds=remaining)`:
      - When `cur.discovery_ok` is `True`: deliver `SIGTERM` to any newly discovered non-zombie `cur.live_pids - frontier_pids` and `cur.live_pgids - frontier_pgids`, update `frontier_pids |= set(cur.live_pids)`, `frontier_pgids |= set(cur.live_pgids)`, `last_good_pids = set(cur.live_pids)`, and `last_good_pgids = set(cur.live_pgids)`, and break early once `not last_good_pids`.
      - When `not cur.discovery_ok` (mid-grace `ps` failure): set `any_discovery_failed = True`, **preserve** `last_good_pids` and `last_good_pgids` (pruning only PIDs where `os.kill(pid, 0)` raises `ProcessLookupError`), and wait the remaining bounded grace slice.
      - In Step 4, escalate `SIGKILL` strictly to surviving non-zombie `last_good_pgids` and `last_good_pids` (plus protected `os.killpg(root_pid, SIGKILL)` fallback when `any_discovery_failed` and `not is_protected_host_or_vm_process(root_command)`), returning `TreeTerminationResult(discovery_ok=not any_discovery_failed, used_pgid_fallback=any_discovery_failed, surviving_pids=...)`.
- **Source (`skills/dev-implementation/resources/scripts/proof_workspace.py`, `L142-L174`, and `scripts/worktree_gc.py`, `L238-L385,665-733`)**:
  - Define `REVIEW_WORKTREE_MARKER = ".d3nexus_review_worktree"` and `_DEAD_REVIEW_WT_RE = re.compile(r"^.+?-review-(\d+)$")`. Stamp `<wt>/.d3nexus_review_worktree` (`json.dumps({"owner_pid": os.getpid(), "kind": "review_worktree"})`) inside `proof_workspace.review_worktree()` immediately after `git worktree add --detach` (and remove or ignore it cleanly on teardown).
  - In both `prune_dead_review_worktrees(primary)` (run under non-blocking `<primary>/.worktrees/.review-gc.lock` at the start of `review_worktree()` before `check_disk_budget(primary)`) and `scripts/worktree_gc.py`:
    - Parse `git -C <primary> worktree list --porcelain` first (`registered[resolved_path] -> branch_or_None`).
    - Probe PID liveness via `os.kill(pid, 0)` (`ProcessLookupError` -> dead; `PermissionError` or `None` -> alive; skip `pid <= 1`, `pid == os.getpid()`, and `entry.is_symlink()`).
    - Prune a dead-PID `*-review-<dead_pid>` directory **only** if (a) it is registered in git as **detached** (`registered_branch is None`) -> `git -C <primary> worktree remove --force <entry>`, OR (b) it is unregistered in git AND `(entry / REVIEW_WORKTREE_MARKER).is_file()` -> `shutil.rmtree(entry)`. **Never** remove a branch-attached worktree (`registered_branch is not None`) and **never** call `shutil.rmtree` on an unknown unregistered directory lacking `.d3nexus_review_worktree`! Run `git -C <primary> worktree prune` once when `>= 1` entry was removed, and classify matching entries in `worktree_gc.py` into existing `bucket="MERGED_CLEAN", reason="stale_dead_pid_review_worktree"` (`len(BUCKETS) == 5`).

## Definition of Done

- [x] `agy_effort_args()` omits `--effort` exclusively on effort-suffixed `cli == "agy"` models while preserving `--effort` on non-suffixed `agy`, `claude`, and `codex` bindings, `is_unrecognized_model_output()` separates model-catalog rejections from `401`/`429` errors, and all 8 amended `build_dispatch_argv` test suites (including `tests/test_agy_effortless_models.py`) pass (V2, V3) — `V2 exit 0, 7 passed; V3 exit 0, 237 passed`
- [x] Single-fork `collect_descendant_tree_snapshot()`, `_parse_ps_cpu_seconds()`, and `terminate_process_tree()` parse BSD/Linux CPU formats, exclude `Z` zombies and protected PIDs, and reap `start_new_session=True` `SIG_IGN` `fcntl.flock` lock-holding grandchildren cleanly (V2, V3) — `V2 exit 0, 7 passed; V3 exit 0, 237 passed`
- [x] `prune_dead_review_worktrees()` and `worktree_gc.py` prune dirty/unmerged dead-PID `*-review-<dead_pid>` orphans while leaving live-PID review worktrees untouched (V2, V3) — `V2 exit 0, 7 passed; V3 exit 0, 237 passed`
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — `V4 exit 0, ruff check/format + mypy 13 files clean`
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/dspf-task-01.xml` (V5) — `V5 exit 0, 7 passed, fresh JUnit XML; BDD traceability 5/5 PASS`

## Dependencies & Blockers

- Blocked by: None (Wave 1).

## References & Rollback

- Reference HLD: [dispatch_supervision_pool_and_full_auto_safety.md](../../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)
- Rollback: Revert `scripts/persona_config.py`, `scripts/_process_safety.py`, `skills/dev-implementation/resources/scripts/proof_workspace.py`, `scripts/worktree_gc.py`, and the 8 amended test anchors (including `tests/test_agy_effortless_models.py`); delete `tests/test_dspf_argv_tree_and_worktree_gc_integration.py`.

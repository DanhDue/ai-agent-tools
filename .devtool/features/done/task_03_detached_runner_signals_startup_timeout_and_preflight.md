---
id: "task_03_detached_runner_signals_startup_timeout_and_preflight"
status: "done"
priority: "high"
assignee: null
epic: "external_review_isolation_and_failover"
dueDate: null
created: "2026-12-17T11:35:00+07:00"
modified: "2026-12-17T07:35:33Z"
completedAt: "2026-12-17T07:35:33Z"
labels: ["architecture", "concurrency", "security", "feature"]
order: "a03"
review_tier: "full"
---

# Task 03: Wire Detached Review Worktree Execution, Signal and PGID Teardown, Startup Timeout, and Fast Quota Preflight

Epic: [external_review_isolation_and_failover](../../epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md)

## Requirement Analysis

Harden `skills/dev-implementation/resources/scripts/run_external_review.py` against shared-checkout interference, orphaned child processes/leases, 15-minute startup hangs, opaque dirty-tree errors, and post-pytest quota exhaustion (`Obs 2139, 2143, 2166, 2167, 2335, 2355, 2367, 2378`; `LCD-1`):

1. **Detached `review_worktree` execution, `--auto-quota` `tree_modified` rotation, `SIGTERM`/`SIGHUP` guard & `PGID` `SIGKILL`**: Run external CLI candidates in `exec_cwd = review_wt.path` (`proof_workspace.review_worktree(root, target_slug, sha=sha)`), evaluate `status_lines`/`tree_changes` on `exec_cwd`, write `.raw.log`, `.live.log`, and verdicts under `source_root`, reset-and-rotate on `tree_modified` when `auto_quota=True` (keeping `exit 2` in single-CLI mode, and updating `test_run_external_review.py:416` `assertTrue` -> `assertFalse` via 1-line `(amend)`), wrap `_run_with_candidate_exhaustion()` in `_review_signal_teardown_guard` (`SIGTERM`+`SIGHUP` -> `SystemExit(128 + signum)`), and upgrade `_terminate_process_group()` to check `process.poll()` + `os.killpg(pgid, 0)` and escalate to `os.killpg(pgid, signal.SIGKILL)`.
2. **Live log streaming & provider-aware `startup_idle_timeout` (`LCD-1`)**: Pass a concrete `build/reviews/*.live.log` path into `_execute_candidate()`, add `--startup-idle-timeout` (`180.0s` default, `0` disables), enforce strict pipe-byte startup checks on eager-streaming `codex`/`kiro`, and pass a `try/except`-guarded `ps` + session-directory `mtime_ns` `liveness_probe` on buffered `claude`/`agy`.
3. **Dirty-path stderr list, `AGY_ERROR`/OAuth stream failover, fast candidate preflight & quota reset hints**: Wire `is_append_only_gate_ledger_change(root)` into `blocking_changes()`, list every blocking dirty path on `exit 2`, expand `_AUTH_PATTERNS`/`_QUOTA_PATTERNS`/`_MODEL_UNAVAILABLE_PATTERNS` and structured `AGY_ERROR:` banner classification, run `_preflight_has_eligible_candidate()` *before* `check_epic_readiness.py` and `collect_facts()`, and append `resets=<time> (<countdown>)` strictly to `"quota: ..."` skip lines.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/test_run_external_review.py` (amend) — ERIF-ST-01 detached review_worktree keeps source root clean on single-CLI rogue file creation at line 416
- `tests/test_gfhs_vscode_settings_guard.py` (amend) — ERIF-ST-01 detached review_worktree leaves source repo .vscode/settings.json untouched at original_bytes on single-CLI discard exit 2 in `test_gfhs_st_01_rejects_key_type_precision_and_overflow_mutations` (L442-L450)
- `tests/test_erif_runner_isolation_and_preflight_integration.py` (new)

Read-only context:
- `.devtool/epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md`
- `.devtool/epic/external_review_isolation_and_failover/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/proof_workspace.py`
- `scripts/_bookkeeping_paths.py`
- `scripts/agy_quota.py`
- `tests/test_rpe_review_exhaustion.py`
- `tests/test_rpe_lifecycle_and_docs.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Python's default `SIGTERM` and `SIGHUP` handlers terminate the process at the C level without running `finally:` blocks; converting the first signal into `SystemExit(128 + signum)` after killing the active child `pgid` guarantees deterministic `agy_profile_pool.release()` and `git worktree remove --force`.
- Wrapping `ps` (`ps -o pid=,cputime= -g <pgid>` with portable `ps -axo pid=,pgid=,cputime=` fallback filtered by `int(pgid_col) == pgid`) inside `try/except (OSError, subprocess.SubprocessError, ValueError)` and ignoring non-zero `ps` exit codes (`LCD-1`) prevents race exceptions when `pgid` exits mid-poll.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (`7548` lines): `evaluate_provider_quota` (`L467-L564`), `blocking_changes` (`L1062-L1079`), `_terminate_process_group` (`L1277-L1298`), `_execute_streaming` (`L1327-L1443`), `execute` (`L1446-L1490`), `_QUOTA_PATTERNS` / `_AUTH_PATTERNS` / `_MODEL_UNAVAILABLE_PATTERNS` (`L2705-L2763`), `classify_review_attempt` (`L2839-L2918`), `_write_attempt_raw_log` (`L2947-L2993`), `_install_sigterm_forwarder` (`L3020-L3037`), `_spawn_managed_process` (`L3076-L3125`), `_execute_candidate` (`L3127-L3229`), `_stop_or_continue` (`L3924-L3966`), `_run_with_candidate_exhaustion` (`L3969-L4506`), `run_principal` (`L4861-L4938`), `run` (`L5015-L5210`), `tree_changes` (`L5903-L5917`), and `main` (`L7380-L7548`).
  - `skills/dev-implementation/resources/scripts/test_run_external_review.py` (`1390` lines): `test_vth_fr_07` (`L411-L422`, single-line change at `L416`).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_vlh_review_dirty_check_integration.py`, `tests/test_phase1a_review_and_streaming.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage on signal/PGID teardown, `startup_idle_timeout` (`streaming` vs `buffered`), `--auto-quota` `tree_modified` rotation, fast preflight, and `_format_quota_reset_hint`.

### BDD SCENARIOS

Covers: ERIF-HP-04, ERIF-EC-03, ERIF-ST-01, ERIF-ST-02, ERIF-AR-02, ERIF-FR-03

```gherkin
Scenario: [ERIF-HP-04] [Tier C - Integration] Pinned review_worktree isolates prechecks and execution from concurrent source commits, serializes same-target review and record-decision writers, and streams live_log_path
Given a temporary git repository with epic "demo_epic" whose precheck and fake reviewer CLI both verify "os.getcwd()" is inside ".worktrees/demo_epic-review-<pid>" pinned at candidate "<sha>", while a concurrent commit advances "HEAD" on the primary source checkout during prechecks/execution, a second concurrent same-target "run_external_review.py run" attempts to start, and "record-decision" waits on the same canonical target lock rather than overwriting in-flight rounds
When "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --cli codex" executes against the primary source checkout
Then the primary review exits with code 0, collects prechecks and prompts strictly from "<sha>", records Round 1 bound to "<sha>" in "<source>/.devtool/epic/demo_epic/principal_review.md", writes live chunks during execution under "<source>/build/reviews/", rejects the concurrent same-target "run" with exit code 2 while serializing "record-decision" without clobbering "principal_review.md", and removes ".worktrees/demo_epic-review-<pid>" on completion

Scenario: [ERIF-EC-03] [Tier C - Integration] Invocation-attributed startup_idle_timeout kills silent streaming CLIs and frozen buffered claude/agy CLIs despite concurrent same-profile session activity while keeping active buffered CLIs alive
Given "--startup-idle-timeout 0.4" and "--idle-timeout 3.0" in "run_external_review.py" alongside background threads continuously touching both an unrelated "~/.claude/projects/other-project/unrelated.jsonl" file and a post-spawn unattributable same-profile "~/antigravity_homes/<prof>/.gemini/antigravity/brain/unrelated-conv/transcript.jsonl" file every 0.05s
When an eager-streaming "codex" stub sleeps 1.2s before emitting its first byte, an active buffered "claude" (and attributable "agy") stub emits 0 pipe bytes for 0.9s while updating its own "<encoded_exec_cwd>" (or "exec_cwd"-referencing "brain/<own_conv>/") transcript every 0.15s before printing "Verdict: PASS", and wedged buffered "claude" and "agy" stubs emit 0 pipe bytes with zero attributable transcript or "ps" delta for 1.2s
Then the silent "codex" attempt and both wedged "claude" and "agy" attempts are terminated within "< 1.3s" with "startup_stall_timeout" in "build/reviews/*_attempt*.raw.log" despite the concurrent unrelated Claude and same-profile AGY session activity
And the active buffered attempts survive past 0.4s without error (even when "ps" returns non-zero mid-poll) and complete with exit code 0

Scenario: [ERIF-ST-01] [Tier C - Integration] Rogue tree_modified candidate (including staged edits and commits) rotates cleanly under --auto-quota and fails closed exit 2 in single-CLI mode while keeping source_wt clean
Given a temporary git repository with epic "demo_epic" where fake provider "claude" creates untracked directory ":memory:/" and "DEMO-created.txt" and stages an index edit via "git add" inside its working directory before printing "Verdict: PASS", while fake provider "codex" asserts a byte-clean working tree and index at the candidate SHA before printing "Verdict: PASS"
When "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --cli claude" runs first, followed by "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --auto-quota --provider-priority claude,codex" with live quota mocked above thresholds
Then the single-CLI run exits with code 2, prints "reviewer modified working tree", logs "DEMO-created.txt" in "build/reviews/*_attempt1_*.raw.log", and leaves "<repo>/DEMO-created.txt" and "<repo>/:memory:" absent on the source checkout
And the "--auto-quota" run resets HEAD, index, and untracked files in the detached worktree after "claude", rotates to "codex", exits with code 0, and records "claude/default: SKIPPED (tree modified:" alongside "- **CLI**: codex" in "principal_review.md"

Scenario: [ERIF-ST-02] [Tier C - Integration] Runtime OAuth refresh failure and structured AGY_ERROR banners rotate under --auto-quota while 12-line 429 prose essay stays bad_review exit 2
Given "--auto-quota --provider-priority claude,agy,codex" where "claude" exits 1 with "Error: Failed to authenticate: OAuth session expired and could not be refreshed", "agy" profile "p1" exits 0 emitting "AGY_ERROR: Rate limit / quota exhausted for model" with no Verdict, and "codex" emits a clean "Verdict: PASS"
When "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --auto-quota --provider-priority claude,agy,codex" runs, and separately "--cli codex" emits a 12-line architectural essay mentioning "HTTP 429 RESOURCE_EXHAUSTED" with exit 1 and no structured error banner or Verdict
Then the "--auto-quota" run rotates past "claude" ("auth_failure") and "agy/p1" ("quota_failure") to "codex" and exits with code 0
And the 12-line prose essay run classifies as "bad_review" and fails closed with exit code 2

Scenario: [ERIF-AR-02] [Tier C - Integration] SIGTERM/SIGHUP signal guard, pre-allocated owner_id lease try/finally, and _terminate_process_group reap SIG_IGN grandchildren, release agy pool leases across mid-acquire, pre-spawn, and spawn windows, and delete review_worktree
Given a live "run_external_review.py" subprocess acquiring an "agy" profile lease in an isolated "agy_profile_leases.json" inside ".worktrees/demo_epic-review-<pid>" (tested across three interruption points: inside "acquire()" immediately after persisting the lease before returning `Acquisition`, during post-acquire prompt construction before "_execute_candidate()", and while a spawned fake "agy" child has a grandchild process ignoring "SIGTERM" via "signal.SIG_IGN")
When "SIGTERM" (or "SIGHUP") is sent to the "run_external_review.py" subprocess, and separately "_terminate_process_group()" runs on a timed-out wrapper process that exits immediately on "SIGTERM" while its "SIG_IGN" grandchild stays in the same "pgid"
Then the signaled "run_external_review.py" process exits with code "128 + signum", leaves zero active leases in "agy_profile_leases.json" across all three interruption windows, removes ".worktrees/demo_epic-review-<pid>", and reaps the "SIG_IGN" grandchild via "os.killpg(pgid, signal.SIGKILL)" so zero processes in "pgid" survive

Scenario: [ERIF-FR-03] [Tier C - Integration] Dirty tree lists every blocking file on exit 2 and zero-candidate preflight exits 3 with quota reset times without mutating leases or running prechecks
Given a temporary git repository with epic "demo_epic", an HLD "Integration results:" command that writes a marker file "build/precheck_ran.marker" if executed, an isolated "agy_profile_leases.json", and mocked provider quotas where "claude" is "NEED_LOGIN" and "codex" has "5H = 4%" ("resets=15:00 (2h 10m)")
When "run_external_review.py" runs first with dirty tracked/untracked files "README.md" and "notes.tmp", and second on a clean tree with "--auto-quota --provider-priority claude,codex"
Then the dirty-tree run exits with code 2 and stderr contains "commit or stash your changes before a review:" followed by both "README.md" and "notes.tmp"
And the clean-tree exhausted run exits with code 3 without creating "build/precheck_ran.marker" or mutating "agy_profile_leases.json" or "principal_review.md", prints "resets=15:00 (2h 10m)" on the "codex/default: SKIPPED (quota:" line, and omits the word "quota" from the "claude/default: SKIPPED (account status=NEED_LOGIN)" line
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_runner_isolation_and_preflight_integration.py::test_erif_hp_04_detached_worktree_survives_concurrent_source_commit_and_streams_live_log` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_erif_runner_isolation_and_preflight_integration.py skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpe_review_exhaustion.py tests/test_rpe_lifecycle_and_docs.py tests/test_vlh_review_dirty_check_integration.py tests/test_phase1a_review_and_streaming.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_erif_runner_isolation_and_preflight_integration.py && ruff check --select E9,F63,F7,F82 skills/dev-implementation/resources/scripts/test_run_external_review.py && ruff format --check tests/test_erif_runner_isolation_and_preflight_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py skills/dev-implementation/resources/scripts/run_external_review.py tests/test_erif_runner_isolation_and_preflight_integration.py --ignore-missing-imports --follow-imports=silent && mypy skills/dev-implementation/resources/scripts/test_run_external_review.py --ignore-missing-imports --follow-imports=silent --disable-error-code=var-annotated --disable-error-code=arg-type --disable-error-code=assignment --disable-error-code=attr-defined --disable-error-code=union-attr --disable-error-code=return-value --disable-error-code=call-arg --disable-error-code=misc` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/erif-task-03.xml tests/test_erif_runner_isolation_and_preflight_integration.py` | exit 0; results build/test-results/erif-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Bookkeeping symmetry & dirty-file stderr list (`run_external_review.py`, `L967-L976`, `L1062-L1079`, `L5068-L5070`)**:
  - In `blocking_changes(root, active_epic)`, exempt `.devtool/GATE_LEDGER.md` when `_bookkeeping_paths.is_append_only_gate_ledger_change(root)` is `True`.
  - Whenever `dirty = blocking_changes(...)` is non-empty, raise/print `"commit or stash your changes before a review:\n" + "\n".join(f"  - {entry}" for entry in dirty)` to `stderr` and exit `2`.
- **Canonical per-target lock across all writers, outer `_review_signal_teardown_guard`, pre-allocated lease `owner_id` & `_terminate_process_group` (`run_external_review.py`, `L1277-L1298`, `L3020-L3037`, `L3969-L4506`, `L6344-L6480`)**:
  - Define canonical context manager `review_target_lock(source_root: Path, target_key: str, *, blocking: bool = False, timeout_s: float = 30.0)` locking `source_root / ".devtool" / "state" / "locks" / f"review_{safe_target_key}.lock"` (or `source_root / "build" / "reviews" / f".lock_{safe_target_key}"` when `.devtool/` does not exist; `target_key = f"{epic_dir}:{kind}"` for epic runs):
    - `run` (`run_principal`, `run`, `run_principal_doc`, `run_adhoc_code`) acquires `review_target_lock(..., blocking=False)` (`LOCK_EX | LOCK_NB`), failing fast with `exit 2` (`"error: another external review is already running for target ..."`) on contention.
    - `record_decision_cmd()` (`L6344-L6480`) acquires `review_target_lock(root, f"{args.epic_dir}:{args.kind}", blocking=True)` around its read-modify-write of `principal_review.md` / `review_results.md` (and `task_04` wires `lifecycle_runner.py` decision writers to the exact same canonical lock path!).
  - Add `_pgid_is_alive(pgid: int) -> bool` returning `True` when `pgid > 1` and `os.killpg(pgid, 0)` succeeds or raises `PermissionError`, `False` on `ProcessLookupError` / `OSError`.
  - Update `_terminate_process_group(process)` to resolve `pgid = os.getpgid(process.pid)` (falling back to `process.pid`), verify `_process_safety`, send `os.killpg(pgid, signal.SIGTERM)`, poll up to `1.0s` until **both** `process.poll() is not None` **and** `not _pgid_is_alive(pgid)`, and call `os.killpg(pgid, signal.SIGKILL)` whenever `process.poll() is None` or `_pgid_is_alive(pgid)` remains `True`!
  - Wrap the entire detached worktree + precheck + candidate loop in `_review_signal_teardown_guard(active_proc_holder: list[subprocess.Popen[Any] | None])`: on the main thread, register handlers for `signal.SIGTERM` and `getattr(signal, "SIGHUP", None)` with a boolean `teardown_in_progress`; on the first signal, terminate `active_proc_holder[0]` via `_terminate_process_group()` and raise `SystemExit(128 + signum)`.
  - Pre-allocate `attempt_owner_id = f"review-{os.getpid()}-{uuid.uuid4().hex[:12]}"` and set `owner["owner_id"] = attempt_owner_id` **before** entering the outer `try:` around `pool_mod.acquire(owner, ...)` (`scripts/agy_profile_pool.py:1846` honors `owner["owner_id"]`!), and unconditionally call `pool_mod.release(attempt_owner_id, real_home=real_home)` in that outer `finally:` so even an interruption inside `acquire()` immediately after persisting `agy_profile_leases.json` (before `acq` is bound) releases `attempt_owner_id` deterministically!
- **Two-root split (`history_root = source_root` vs `snapshot_root = review_wt.path`) & `--auto-quota` `tree_modified` rotation (`run_external_review.py`, `L3924-L4506`, `L4555-L4585`, `L4861-L5210`)**:
  - Maintain strict separation between mutable review-ledger history on `history_root = source_root` (protected by `review_target_lock`) and immutable candidate artefact/diff inputs on `snapshot_root = review_wt.path`:
    - `_completed_rounds_count()`, `archive_superseded_rounds()` (`task_04`), `_precompute_delta_inputs(..., history_root=source_root)`'s review-history read (`source_root/.devtool/epic/<epic_dir>/{principal_review,review_results}.md`, captured into an in-memory snapshot under the target lock!), and `record_round()` always read/write `source_root`.
    - `check_epic_readiness.py`, `collect_facts()`, epic HLD/BDD/task artefact reads, `git diff` queries (`snapshot_root`), and candidate `exec_cwd = review_wt.path` always execute on `review_wt.path` pinned at `review_wt.head_sha == sha`!
  - On `cls.kind == "tree_modified"`: write `.raw.log` under `source_root`; if `auto_quota` is `True`, call `proof_workspace.reset_detached_worktree(exec_cwd, sha, review_wt.cache_mounts)`, append `f"{provider}/{prof_label}: SKIPPED ({cls.reason})"` to `skipped_ledger`, and rotate to the next candidate; if `auto_quota` is `False`, call `_handle_stopping_defect()` (`exit 2`).
  - Update line 416 of `skills/dev-implementation/resources/scripts/test_run_external_review.py` from `self.assertTrue((self.root / "DEMO-created.txt").exists())` to `self.assertFalse((self.root / "DEMO-created.txt").exists())`.
- **Live log & invocation-attributed `startup_idle_timeout` (`LCD-1`, `run_external_review.py`, `L1327-L1490`, `L3127-L3229`, `L7420-L7460`)**:
  - Add `--startup-idle-timeout` (`type=float`, `default=180.0`; `0` disables; effective value `min(idle_timeout, startup_idle_timeout)` when `idle_timeout > 0`).
  - Pass `live_log_path = source_root / "build" / "reviews" / f"{slug}_{kind}_attempt{attempt_idx}_{provider}_{prof_label}_{sha[:7]}_p{os.getpid()}.live.log"` into `_execute_candidate()` and unlink `.live.log` once the attempt completes.
  - For `codex` and `kiro` (`liveness_probe=None`): while `not out_chunks and not err_chunks`, `now - last_activity[0] >= eff_startup_idle` kills `pgid` (`SIGKILL`) and marks `startup_stall_timeout: no first output byte after {eff_startup_idle:.1f}s` (classified identically to timeout/stall rotation under `--auto-quota`).
  - For `claude` and `agy`: construct an **invocation-attributed** `liveness_probe` polled at most every `min(5.0, max(0.05, eff_startup_idle / 3.0))` seconds while `not out_chunks and not err_chunks`:
    1. Wrap `ps` inspection (`ps -o pid=,cputime= -g <pgid>` and fallback `ps -axo pid=,pgid=,cputime=` filtered to `pgid`) in `try/except (OSError, subprocess.SubprocessError, ValueError)` and treat any non-zero `returncode` or empty output cleanly as no new `ps` sample!
    2. Attribute session-directory `mtime_ns` strictly to THIS invocation: for `claude`, inspect `<child_home>/.claude/projects/<encoded_exec_cwd>/` (`encoded_exec_cwd = re.sub(r"[^A-Za-z0-9]", "-", str(exec_cwd.resolve()))`, unique to PID-salted `exec_cwd`); for `agy`, inspect post-spawn `brain/<conv_id>/` directories **only** when a file inside `brain/<conv_id>/` (bounded `<= 64 KiB` read in `try/except OSError`) contains the literal PID-unique string `str(exec_cwd)` — strictly ignoring unattributable concurrent conversations on the same profile!
    3. Refresh `last_activity[0] = now` whenever the `(pid_cputime_snapshot, invocation_mtime_ns)` tuple changes since the previous probe; terminate with `startup_stall_timeout` when neither pipe bytes nor `liveness_probe` advances for `eff_startup_idle`.
- **OAuth / `AGY_ERROR` patterns, pool-lease read-only preflight & quota reset hints (`run_external_review.py`, `L467-L564`, `L2705-L2918`, `L4878-L4883`, `L5115-L5135`)**:
  - Expand `_AUTH_PATTERNS`, `_QUOTA_PATTERNS`, and `_MODEL_UNAVAILABLE_PATTERNS` with `"failed to authenticate"`, `r"oauth (?:token|session) (?:has )?expired"`, `"could not be refreshed"`, and structured `AGY_ERROR` patterns; in `classify_review_attempt()`, scan explicit structured banner lines (`^\s*(?:AGY_ERROR:|Error:\s*Failed to authenticate|API Error:\s*40[13]\b)`) in `out` when `verdict is None and not findings` regardless of line count, while never scanning arbitrary prose lines `> 8` lines (`tests/test_rpe_review_exhaustion.py:627-657`).
  - Add `_format_quota_reset_hint(q_data, bucket_keys)` appending `, resets=<resetTimeLocal> (<countdown>)` ONLY to `"quota: ..."` failure details (never adding `"quota"` to `NEED_LOGIN` / `DISABLED` / `binary not found` lines).
  - Run `_preflight_has_eligible_candidate()` right after dirty-tree, single-flight lock, receipt, and `max_rounds` checks (before `review_worktree`, `check_epic_readiness.py`, and `collect_facts()`), without acquiring/mutating `agy_profile_leases.json`, `review_runtime.json`, or review files, caching fetched quota dicts for launch reuse, short-circuiting on the first eligible `(provider, profile)` pair, and exiting `3` immediately when `0` pairs are eligible.

## Definition of Done

- [x] External CLI candidates execute inside `<primary>/.worktrees/<safe_slug>-review-<pid>`, surviving concurrent commits on `source_wt`, streaming `.live.log`, rotating on `tree_modified` under `--auto-quota`, and failing closed `exit 2` in single-CLI mode while keeping `source_wt` clean (V2) — exit 0, 80 passed
- [x] `_review_signal_teardown_guard` (`SIGTERM`/`SIGHUP` -> `128 + signum`) releases `agy` pool leases and deletes `review_worktree`, and `_terminate_process_group()` reaps surviving `SIG_IGN` grandchildren via `os.killpg(pgid, signal.SIGKILL)` (V2) — exit 0, 80 passed
- [x] Provider-aware `startup_idle_timeout` terminates silent streaming CLIs and wedged buffered CLIs while keeping active buffered `claude`/`agy` alive via `try/except`-guarded `liveness_probe` (V2) — exit 0, 80 passed
- [x] `blocking_changes()` honors `is_append_only_gate_ledger_change()` and lists dirty paths on `exit 2`, OAuth/`AGY_ERROR` outputs rotate cleanly, and `_preflight_has_eligible_candidate()` exits `3` with `resets=` hints before running `check_epic_readiness.py` or `collect_facts()` (V2) — exit 0, 80 passed
- [x] Amended `test_run_external_review.py` and all downstream exhaustion/dirty-check/streaming regression suites pass cleanly (V2, V3) — exit 0, 80 passed (V2) & 72 passed (V3)
- [x] `ruff check`, `ruff format --check`, and `mypy` pass across all Allowed files (V4) — exit 0, 0 issues
- [x] Assigned BDD integration scenarios pass with a fresh JUnit XML report at `build/test-results/erif-task-03.xml` (V5) — exit 0, 6 passed (6/6 BDD covered)

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/external_review_isolation_and_failover/task_01_detached_review_workspace_and_ledger_bookkeeping.md) and [Task 02](../../epic/external_review_isolation_and_failover/task_02_oauth_401_quota_failover_and_failure_patterns.md).

## References & Rollback

- Reference HLD: [external_review_isolation_and_failover.md](../../epic/external_review_isolation_and_failover/external_review_isolation_and_failover.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/run_external_review.py` and `skills/dev-implementation/resources/scripts/test_run_external_review.py`; delete `tests/test_erif_runner_isolation_and_preflight_integration.py`.

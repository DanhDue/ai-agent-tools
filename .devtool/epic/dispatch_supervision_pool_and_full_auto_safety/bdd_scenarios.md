# Dispatch Process-Tree Supervision, Pool Entitlement, Observation Sweep, and Full Auto Safety BDD Scenarios

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience and Error-Handling Scenarios (FR)](#5-fault-resilience-and-error-handling-scenarios-fr)

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [DSPF-HP-01] [Tier C - Integration] agy_effort_args and build_dispatch_argv omit --effort exclusively on effort-suffixed agy models while preserving non-suffixed agy, claude, and codex flags and live-store hygiene
Given a temporary workspace and a pre-run snapshot of the checkout ".devtool/state/" and simulated "REAL_HOME" excluding ".devtool/state/quality_active.json", ".devtool/state/.quality_active.lock", "*.lock", and "*.tmp"
When "persona_config.build_dispatch_argv(binding, mode)" is evaluated across "cli == 'agy'" with suffixed model IDs ("gemini-4-neon-xhigh", "gemini-4-argon-high", "claude-opus-5-5-high"), "cli == 'agy'" with non-suffixed "gemini-3.8-flash" ("effort='high'"), "cli == 'claude'" ("model_id='claude-opus-4-high'", "effort='high'"), and "cli == 'codex'" ("model_id='gpt-6.1-sol'", "effort='xhigh'")
Then every effort-suffixed "cli == 'agy'" argv omits "--effort", non-suffixed "cli == 'agy'" "gemini-3.8-flash" includes "['--effort', 'high']", "cli == 'claude'" includes "['--effort', 'high']", and "cli == 'codex'" includes "model_reasoning_effort=\"xhigh\""
And the post-run live-store snapshot excluding heartbeat and lock files remains byte-identical to the pre-run snapshot

Scenario: [DSPF-HP-02] [Tier C - Integration] d3nexus full-auto log-decision validates canonical ALLOWED_DECISION_STAGES, supports --stage, logs the documented JSON example, and uses post-Round-2 wording
Given a temporary git repository armed via "d3nexus full-auto on --epics demo-epic --base main --for 12"
When "d3nexus full-auto log-decision --epic demo-epic --stage principal_review" executes with the documented JSON example from "skills/full-auto-on/arbiter-and-queue-protocol.md" (and a second call passes "\"stage\": \"gate_4\"" in JSON)
Then both commands exit with code 0, assign monotonic IDs "FAD-01" ("stage == 'principal_review'") and "FAD-02" ("stage == 'gate4'"), and "consume_arbiter_extra_round" docstrings and protocol docs reference "post-Round-2" with zero "post-Round-3" occurrences

Scenario: [DSPF-HP-03] [Tier C - Integration] Pooled quota-check and run_on_pool enforce required_model entitlement and rotate past runtime pre-work unrecognized-model errors without marking 5-hour quota exhausted
Given a 3-profile "agy" pool ("p1", "p2", "p3") in a temporary "REAL_HOME" where "p1" omits "gemini-4-neon-xhigh" from cached "availableModels", "p2" has uncached "availableModels" and its fake "agy" launcher exits 1 before git edits printing "Error: gemini-4-neon-xhigh is not recognized as a known model", and "p3" succeeds with exit 0
When "dev_config.py quota-check --personas programmer" and "agy_dispatch.run_on_pool()" execute for binding "gemini-4-neon-xhigh", and "dev_config.py dispatch --help" is inspected
Then "run_on_pool()" skips "p1" at preflight ("model_not_offered"), rotates past "p2" on runtime unrecognized-model stderr to complete on "p3" with "status == 'ok'" and "profile_used == 'p3'", leaves both "p1" and "p2" with "exhausted_until" unset in "agy_profile_leases.json", and "dispatch --help" states "--wait" bounds queue/lease wait only rather than "--timeout" execution runtime

Scenario: [DSPF-HP-04] [Tier C - Integration] manage_worker_pool retains a crash-safe Pass 1 observations journal across merge_slot into review_audit_notes.jsonl under both tier2-short-circuit and pass2-complete
Given a temporary git repository with an initialized 2-slot worker pool for epic "demo-epic" where Pass 1 "CHANGES_REQUESTED" review JSON on slot 1 and slot 2 each contain 1 "BLOCKER" and 2 non-blocking "observations"
When "manage_worker_pool.py sync --no-reset --status working --review-file pass1.json" runs for Fix Pass 1, slot 1 completes via "finalize-slot --mode tier2-short-circuit --risk-level LOW --rationale 'small fix'", and slot 2 completes via "finalize-slot --mode pass2-complete --review-file pass2.json" (where "pass2.json" adds 1 new observation)
Then ".devtool/state/pool_review_state/demo-epic/<task_id>.json" survives "merge_slot()" heartbeat clearing, ".devtool/epic/demo_epic/review_audit_notes.jsonl" commits both Pass 1 observations on slot 1 ("origin_pass == 1") and all 3 deduplicated Pass 1 + Pass 2 observations on slot 2 with deterministic "note_id" identifiers, and the finalization journal is removed cleanly after audit commit with zero dirty worktree files

Scenario: [DSPF-HP-05] [Tier C - Integration] resume_context --emit-prompt brief adapts agy plan-mode reviews, Hub vs Satellite shared-contracts permissions, 3-section fix-planner rules, and write-mode worker hygiene
Given a Hub temporary repository containing a physical "shared-contracts/" directory and a task listing "shared-contracts/api_contract.md" in "Allowed files", alongside a Satellite temporary repository where "shared-contracts" is a symlink
When "resume_context.py --emit-prompt brief" runs with "--task task_01_hub" across "task-implementer", "task-reviewer" (bound to "cli == 'agy'"), and "fix-planner" (bound to "cli == 'agy'") on both repositories
Then the "agy" "task-reviewer" and "fix-planner" briefs instruct static read-only file inspection ("evidence/task_01_hub.json", "bdd_scenarios.md", DoD checkboxes) with zero shell commands, the Hub "task-implementer" brief permits editing "shared-contracts/api_contract.md" within "Allowed files" while the Satellite brief forbids all "shared-contracts/" edits, the "fix-planner" brief mandates "## Same-Family Enumeration", "## Before/After Trace", and "## Convergence Options", and write-mode briefs include the "NO PATTERN-KILL" and ".vscode/settings.json" clean-tree rules
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [DSPF-EC-01] [Tier C - Integration] Single-fork ps table parses BSD/Linux CPU times, performs zero extra per-PID ps forks for protection checks, skips Z zombies, and honors the shared 1.5s teardown budget
Given "ps -axo pid=,ppid=,pgid=,stat=,time=,command=" table samples containing 10 descendant rows with macOS BSD times ("01:23.45", "1:02:03.40"), Linux procps times ("2-01:02:03", "00:01:15"), and an exited child row with "stat == 'Z+'", plus a slow-"ps" probe stub
When "_process_safety._parse_ps_cpu_seconds()", "_process_safety.collect_descendant_tree_snapshot()", and "_process_safety.terminate_process_tree(grace_seconds=0.3)" evaluate those inputs while counting subprocess invocations
Then "_parse_ps_cpu_seconds" returns 83.45, 3723.4, 176523.0, and 75.0 respectively, "collect_descendant_tree_snapshot" performs exactly 1 subprocess call with 0 extra per-PID "ps" forks, and "terminate_process_tree" skips "SIGKILL" on "stat == 'Z+'" rows while finishing within the shared "grace_seconds + 0.5s" wall-clock bound even under slow "ps"

Scenario: [DSPF-EC-02] [Tier C - Integration] canonicalize_decision_pivot_key accepts matching explicit canonical keys for _pass1, _pass2, and _r1 symbols while blocking synthetic suffixes and epic-stage category overrides
Given an armed Full Auto temporary repository for epic "demo-epic"
When (a) "log_decision" is called for "trigger='FIX_LOOP'" with authentic symbols "run_fix_pass1" ("scripts/manage_worker_pool.py:2243"), "triage_pass2" ("scripts/triage_pass2.py:18"), and "parse_r1" ("scripts/parser.py:12") including matching explicit "pivot_key" values ("scripts/triage_pass2.py::triage_pass2"), and (b) a caller passes synthetic round suffixes ("pivot_key='cross_model_review:demo-epic:round2'", "pivot_key='scripts/manage_worker_pool.py::run_fix_pass1:r2'", "symbol='run_fix_pass1:round2'") or structural/category overrides on an empty-location epic-stage decision
Then all authentic calls in (a) succeed and record canonical structural keys "scripts/manage_worker_pool.py::run_fix_pass1", "scripts/triage_pass2.py::triage_pass2", and "scripts/parser.py::parse_r1"
And every synthetic round-suffixed or epic-stage override call in (b) raises "ValueError" (CLI exit non-zero) without writing to the decision ledger

Scenario: [DSPF-EC-03] [Tier C - Integration] Bounded liveness_probe survives short-lived child PID turnover via CPU re-baselining, ignores .vscode and .DS_Store background writes under a 4000-file cap, and kills genuinely hung workers
Given "idle_timeout_seconds=0.8" (with probe interval scaled for test hook) in "agy_dispatch._execute_launch()" inside a workspace containing 4500 files plus background threads touching ".vscode/settings.json" and ".DS_Store" every 0.05s
When worker A emits 0 stdout bytes for 1.5s while spawning sequential short-lived "start_new_session=True" children (where child 1 consumes CPU and exits, dropping live descendant CPU total before child 2 spawns and consumes CPU), and worker B emits 0 stdout bytes for 1.5s with zero descendant/evidence progress while ".vscode/settings.json" and ".DS_Store" keep changing
Then worker A re-baselines "prev_cpu_seconds" on "live_pids" turnover, refreshes "last_activity", caps each "cwd" scan at "<= 4000" "stat()" calls, and exits 0
And worker B ignores the ".vscode" and ".DS_Store" touches, triggers "idle_stall_timeout" (exit 124), and reaps its entire descendant tree

Scenario: [DSPF-EC-04] [Tier C - Integration] finalize-slot --resume-merge recovers pre-merge, post-merge, and pre-audit-commit crashes idempotently without losing Pass 1 observations
Given a 2-slot worker pool where slot 1 crashed before merge with committed task_01 (`status: "done"`) and a persisted Pass 1 observation journal, and slot 2 crashed after "git merge" of task_02 (`status: "done"`) into "epic/demo-epic" (clearing slot counters) before audit-note commit and slot reset
When "manage_worker_pool.py finalize-slot --slot 1 --task task_01 --mode tier2-short-circuit --risk-level LOW --rationale 'fix' --resume-merge" and "manage_worker_pool.py finalize-slot --slot 2 --task task_02 --mode pass2-complete --review-file pass2.json --resume-merge" execute (followed by a repeat idempotent invocation)
Then slot 1 merges cleanly into "epic/demo-epic" without duplicate task commits, commits its Pass 1 observations from the retained journal, and resets to "idle"
And slot 2 detects "<slot_branch>" is already an ancestor of "epic/demo-epic", skips "merge_slot()", flushes the deduplicated Pass 1 + Pass 2 audit note once before unlinking its journal, and resets slot 2 to "idle"

Scenario: [DSPF-EC-05] [Tier C - Integration] lifecycle_runner omits --effort on suffixed agy models while keeping gemini-3.8-flash --effort, enforces full task-contract prompt parity, carries Pass 1 observations, and deduplicates Full Auto pivot increments
Given a "LifecycleRunner" instance in a temporary repository with "programmer" bound to "gemini-4-hydrogen-xhigh"
When "build_agy_command('gemini-4-hydrogen-xhigh', 'xhigh')" vs "build_agy_command('gemini-3.8-flash', 'high')" run, "_build_task_prompt()" renders a task prompt, "_execute_single_task()" runs Pass 1 ("observations=['nit-1']", "blockers=['b-1']") -> Fix -> Pass 2 ("observations=[]"), and "_draft_fix_plan()" logs an armed "FIX_LOOP" ruling
Then "build_agy_command" omits "--effort" on "gemini-4-hydrogen-xhigh" and retains "['--effort', 'high']" on "gemini-3.8-flash", the task prompt mandates "run_task_checks.py red" -> "verify" + DoD "[x]" + JSON summary, "nit-1" is written to "review_audit_notes.jsonl", and "full_auto_mode.json" records "pivot_counts[pkey] == 1" (never 2) with "post-Round-2" strings
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [DSPF-ST-01] [Tier C - Integration] terminate_process_tree reaps both start_new_session=True SIG_IGN lock-holders and grandchildren detached inside a SIGTERM handler after parent exit
Given a spawned parent process launching (a) a "start_new_session=True" Python child ignoring "SIGTERM" ("signal.SIG_IGN") while holding an exclusive "fcntl.flock(LOCK_EX)" on "tmp_path / 'test-state-demo.lock'", and (b) a second child whose "SIGTERM" trap forks a detached "start_new_session=True" grandchild after the root parent exits (reparenting to PID 1)
When "_process_safety.terminate_process_tree(parent.pid, grace_seconds=0.35)" executes
Then the parent, the "SIG_IGN" lock-holder, and the "SIGTERM"-handler detached grandchild all terminate within "< 1.5s" ("os.kill(pid, 0)" raises "ProcessLookupError" for each)
And an immediate non-blocking "fcntl.flock(fd, LOCK_EX | LOCK_NB)" on "test-state-demo.lock" succeeds without contention

Scenario: [DSPF-ST-02] [Tier C - Integration] Interactive log-decision increments pivot_counts to 1 on first FIX_LOOP and fails closed exit 2 with PIVOT_EXHAUSTED_FIX_LOOP on repeat without appending FAD-02
Given an armed Full Auto temporary repository for epic "demo-epic"
When "d3nexus full-auto log-decision --epic demo-epic" runs once with "stage='cross_model_review'", "trigger='FIX_LOOP'", "reported_location='scripts/foo.py:40'", and "symbol='run_sync'", and then runs a second time for the same function at line-shifted "reported_location='scripts/foo.py:78'"
Then the first call exits 0, records "FAD-01", and sets "pivot_counts['scripts/foo.py::run_sync'] == 1" in "full_auto_mode.json"
And the second call exits with code 2 printing "PIVOT_EXHAUSTED_FIX_LOOP", leaves "pivot_counts['scripts/foo.py::run_sync'] == 1", and leaves "full_auto_decisions.demo-epic.jsonl" with exactly 1 line ("FAD-01")

Scenario: [DSPF-ST-03] [Tier C - Integration] Empty-pool direct-agy dispatches serialize via O_CLOEXEC host lock while nested direct-agy dispatches fail fast in 0s even with non-empty extra_env
Given an empty "agy" profile pool in "REAL_HOME" and two concurrent top-level "agy_dispatch.run_on_pool()" workers targeting host profile "trananh", plus a nested "run_on_pool()" call passing non-empty "extra_env={'CUSTOM_FLAG': '1'}" while "os.environ['D3NEXUS_AGY_DIRECT_LOCK_HELD']" equals "'trananh:' + str(os.getpid())"
When the two top-level workers run concurrently (each checking open FDs inside the child to verify the lockfile FD was not inherited) and the nested call executes
Then the two top-level workers execute strictly one after another ("peak_concurrency == 1"), the second worker records "queued_seconds > 0", and zero child processes inherit the lockfile FD
And the nested call returns within "< 0.5s" with "status == 'slot_busy'", "exit_code == 1", and "reason == 'nested_direct_agy_lock_held'"

Scenario: [DSPF-ST-04] [Tier C - Integration] sweep-observations dispositions transition audit_epic.py from HUMAN_READ_REQUIRED unswept-task-observations to reasons=none while keeping exit code 0
Given a temporary epic repository whose "review_audit_notes.jsonl" contains two task review observations ("task_01:p1:0" and "task_02:p2:0") and otherwise clean task/proof evidence
When "audit_epic.py" runs before sweeping, "manage_worker_pool.py sweep-observations --epic-dir demo_epic --record task_01:p1:0 --disposition FIX_NOW --ref <commit_sha> --rationale 'fixed'" and "--record task_02:p2:0 --disposition DEFER --rationale 'doc nit'" run, and "audit_epic.py" runs again
Then the pre-sweep "audit_epic.py" run exits 0, renders "### Task review observations" showing 2 unswept items, and prints "HUMAN_READ_REQUIRED: yes reasons=unswept-task-observations"
And the post-sweep "audit_epic.py" run exits 0, reports 2 swept / 0 unswept observations, and prints "HUMAN_READ_REQUIRED: no reasons=none"

Scenario: [DSPF-ST-05] [Tier C - Integration] ModelDispatcher.dispatch routes empty-pool agy calls through agy_dispatch host serialization, persists ctx log_path across all CLIs, and reaps detached-session trees
Given a "ModelDispatcher" in "lifecycle_runner.py" with an empty "agy" profile pool on host profile "trananh", a concurrent CLI "agy_dispatch.run_on_pool()" call targeting "trananh", a non-agy "claude" stub, and "ctx['log_path']" pointing to "tmp_path / 'subagent.log'"
When "ModelDispatcher.dispatch()" executes for empty-pool "agy" concurrently with the CLI dispatch, executes for "claude", and times out on a non-agy dispatch spawning a "start_new_session=True" grandchild
Then the empty-pool runner "agy" launch and CLI "agy" launch serialize cleanly via "agy-direct-trananh.lock" ("peak_concurrency == 1"), "subagent.log" is populated with stdout/stderr and exit metadata on both empty-pool "agy" and "claude", and timeout teardown reaps the detached-session grandchild with zero surviving processes
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [DSPF-AR-01] [Tier C - Integration] review_worktree entry and worktree_gc auto-prune detached or marker-owned dead-PID review worktrees while preserving live-PID, branch-attached, and unknown unregistered directories
Given a temporary git repository containing detached ".d3nexus_review_worktree"-stamped "<repo>/.worktrees/stale-review-999999" (dead PID via "ESRCH") with dirty untracked files, live-PID "<repo>/.worktrees/active-review-<os.getpid()>", branch-attached worktree "<repo>/.worktrees/feat-review-999998" ("branch == 'epic/feat'"), and an unregistered directory "<repo>/.worktrees/rogue-review-999997" without ".d3nexus_review_worktree"
When "worktree_gc.py --json" and "worktree_gc.py --apply" (and "proof_workspace.review_worktree(repo, 'next')") execute
Then "stale-review-999999" is classified into existing "bucket == 'MERGED_CLEAN'" with "reason == 'stale_dead_pid_review_worktree'" ("len(worktree_gc.BUCKETS) == 5") and force-removed + pruned from git worktrees
And "active-review-<os.getpid()>", branch-attached "feat-review-999998", and unknown unregistered "rogue-review-999997" all remain completely untouched on disk

Scenario: [DSPF-AR-02] [Tier C - Integration] Atomic Wave-1 runner and interactive pivot canonicalization enforces a single-pivot cap across runner-to-interactive, interactive-to-runner, and concurrent calls
Given an armed Full Auto temporary repository for epic "demo-epic"
When (a) "record_pivot_attempt(repo, 'scripts/bar.py::parse')" returns "(True, 1)" followed by "full_auto_mode.log_decision(repo, 'demo-epic', payload, enforce_pivot_cap=False)" (as called by "lifecycle_runner.py") and then a subsequent interactive "log_decision(repo, 'demo-epic', payload)" (with default "enforce_pivot_cap=True"), and (b) an empty-location epic-stage "FIX_LOOP" runs first via interactive "log_decision" ("category='CAT_A'") and second via "lifecycle_runner" ("canonicalize_decision_pivot_key" + "record_pivot_attempt" with varying "category='CAT_B'")
Then in (a) the runner "log_decision" records "FAD-01" with "pivot_counts['scripts/bar.py::parse'] == 1" and the subsequent interactive "log_decision" immediately fails closed with "PivotExhaustedError" ("PIVOT_EXHAUSTED_FIX_LOOP") without appending "FAD-02"
And in (b) both empty-location epic-stage calls canonicalize to "'cross_model_review:demo-epic'" so the second runner call immediately returns "(False, 1)" triggering "PIVOT_EXHAUSTED_FIX_LOOP"

Scenario: [DSPF-AR-03] [Tier C - Integration] Dispatch ledger records queued_seconds and per-attempt exec_intervals and token_report.py and host_tuning.py exclude zero-spawn dispatches and retry acquisition gaps from execution concurrency
Given ".devtool/logs/dispatch_demo-epic.jsonl" containing a zero-attempt queued lock-timeout record ("status='slot_busy'", "exec_intervals=[]", "queued_seconds=15.0"), a preflight low-disk failure record ("status='low_disk'", "exec_intervals=[]"), a 2-attempt retrying worker with an inter-attempt pool re-acquisition gap ("exec_intervals=[['t1', 't2'], ['t3', 't4']]", "queued_seconds=12.0"), a worker active only during that re-acquisition gap ("['t2', 't3']"), and an overlapping pair executing simultaneously during "['t4', 't5']"
When "host_tuning.py" and "token_report.build_report()" evaluate the repository logs
Then zero-spawn "exec_intervals=[]" rows contribute zero execution intervals while still incrementing "dispatches" and "queued_seconds_total", neither initial queue wait nor the "['t2', 't3']" retry re-acquisition gap is counted as 2-worker overlap, and "token_report.build_report()" emits accurate "dispatch_concurrency" metrics ("dispatches", "queued_seconds_total", "queued_seconds_max", "peak_concurrency", "time_weighted_concurrency", "share_with_two_or_more")

Scenario: [DSPF-AR-04] [Tier C - Integration] sweep-observations refuses DEFER on fail-open verification observations with explicit FIX_NOW and DISMISS CLI guidance
Given a "review_audit_notes.jsonl" entry "task_03:p1:0" whose observation text reads "Fallback catch block is fail-open and silently skips signature verification on error"
When "manage_worker_pool.py sweep-observations --epic-dir demo_epic --record task_03:p1:0 --disposition DEFER --rationale 'later'" executes
Then the command exits non-zero without recording a disposition and stderr prints remediation guidance naming both "--disposition FIX_NOW --ref <commit_sha>" and "--disposition DISMISS --rationale"

Scenario: [DSPF-AR-05] [Tier C - Integration] scripts/verify.sh Section 54 registers all 5 DSPF suites and updated SKILL.md and reference docs stay within word limits and pass check_document.py
Given the repository's "scripts/verify.sh" and all updated skill/reference markdown files ("skills/full-auto-on/SKILL.md", "skills/full-auto-on/arbiter-and-queue-protocol.md", "skills/dev-config/SKILL.md", "skills/dev-implementation/SKILL.md", "skills/dev-implementation/references/worker-execution-rules.md", "skills/dev-lifecycle/references/orchestration-roles.md", "skills/cross-model-review/references/review-triage.md", "skills/dev-implementation/references/external-review-prompt.md")
When Section "54" entries in "scripts/verify.sh", word counts, and "check_document.py" / "bash scripts/verify.sh --static-only --quiet" execute
Then Section "54" registers all five "tests/test_dspf_*_integration.py" suites with "tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py" marked smoke-eligible ("True"), "skills/dev-implementation/SKILL.md" is "<= 4500" words, "check_document.py" reports 0 findings, and "verify.sh --static-only --quiet" exits 0
```

## 5. Fault Resilience and Error-Handling Scenarios (FR)

```gherkin
Scenario: [DSPF-FR-01] [Tier C - Integration] is_unrecognized_model_output separates model-entitlement errors from 401 and 429 errors and initial or mid-grace ps failures preserve captured targets and fall back to protected os.killpg
Given stderr samples for unrecognized model ("Model 'gemini-4-neon-xhigh' is not recognized as a known model"), OAuth failure ("401 Unauthorized: please log in"), and quota exhaustion ("HTTP 429 RESOURCE_EXHAUSTED"), plus mocked "ps" probes covering a protected "com.docker.backend" PID, missing/failing/timed-out initial "ps", and a successful initial snapshot of a "SIG_IGN" child followed by a failing mid-grace re-snapshot
When "persona_config.is_unrecognized_model_output()", "_process_safety.collect_descendant_tree_snapshot()", and "_process_safety.terminate_process_tree()" evaluate those inputs
Then "is_unrecognized_model_output" returns True only for the unrecognized-model sample and False for 401 and 429, protected Docker/VM PIDs are excluded from "live_pids" and "live_pgids", initial "ps" failure executes protected "os.killpg" fallback ("discovery_ok == False", "used_pgid_fallback == True"), and mid-grace re-snapshot failure preserves the previously captured "SIG_IGN" child target for Step 4 "SIGKILL" while returning "discovery_ok == False"

Scenario: [DSPF-FR-02] [Tier C - Integration] full_auto_mode.log_decision fails closed with schema hints and ALLOWED_DECISION_STAGES when stage or decided_by_persona is missing or misspelled
Given an armed Full Auto temporary repository for epic "demo-epic"
When "d3nexus full-auto log-decision --epic demo-epic" runs with (a) omitted "stage" and no "--stage", (b) misspelled "stage='principal-review'", and (c) omitted "decided_by_persona"
Then all three invocations exit non-zero, leave the decision ledger empty, and print error messages containing "Required keys:" and the canonical "ALLOWED_DECISION_STAGES" list

Scenario: [DSPF-FR-03] [Tier C - Integration] --min-free-disk aborts low-disk runs exit 1, pattern-kill 137/143 exits classify as self_kill_suspected, and ps discovery failure reports incomplete cleanup before release
Given "agy_dispatch.run_on_pool()" configured (a) with "min_free_disk_gb=999999.0" (or mocked "shutil.disk_usage" breach), (b) with a worker stub logging "pkill -f pytest" before exiting 143 ("-15") outside supervisor timeout, and (c) with a timed-out worker whose teardown receives "discovery_ok=False" ("used_pgid_fallback=True")
When all three dispatches execute via "dev_config.cmd_dispatch" / "agy_dispatch.run_on_pool()"
Then (a) reaps the child tree, logs "agy-low-disk-abort=1", and returns "status == 'low_disk'", "reason == 'low_disk'", and CLI exit code 1 (never quota exit 2), (b) returns "status == 'task_failure'" and "reason == 'self_kill_suspected'" advising "timeout <s> <cmd>" or "$!" PID targeting, and (c) records an explicit incomplete-descendant-discovery warning in "report" before releasing ownership

Scenario: [DSPF-FR-04] [Tier C - Integration] manage_worker_pool enforces dual metadata/branch EPIC_SLUG_MISMATCH guards, guards preserved failed slots on sync, and includes git merge stderr in MERGE_FAILED
Given an epic worktree ".worktrees/demo_epic" checked out on branch "epic/demo-epic" (tested both with frontmatter "epic: \"demo-epic\"", as a branch-only checkout without task files, and with conflicting frontmatter vs branch), plus a dirty "status='failed'" slot worktree
When (a) "_resolve_cli_epic(parser, args)" / "manage_worker_pool.py sync" runs with "--epic-slug wrong-slug" or conflicting metadata vs branch, (b) "sync" runs against the dirty "failed" slot without "--force-reset", and (c) "merge_slot()" encounters a conflicting edit on "epic/demo-epic"
Then (a) fails immediately with "EPIC_SLUG_MISMATCH" across frontmatter, branch-only, and metadata/branch conflict cases, (b) fails with "SLOT_PRESERVED_FAILED" leaving uncommitted slot files intact on disk, and (c) returns/raises "MERGE_FAILED" containing the concrete git conflict/stderr message

Scenario: [DSPF-FR-05] [Tier C - Integration] lifecycle_runner emits failed slot status and preserves specific last_error diagnostics across direct CLI sync and runner resume
Given a "LifecycleRunner" pool run where slot 1 fails verification after modifying "src/uncommitted.py" with specific error "Verification row V2 failed (exit 1)"
When task failure handling executes in "lifecycle_runner.py" (emitting "status='failed'" with "reset_worktree=False") and both a direct "manage_worker_pool.py sync" without "--force-reset" and a runner resume inspect slot 1
Then "runner.state.last_error" retains both "Verification row V2 failed (exit 1)" and the preserved slot path instead of overwriting with bare "Task execution failed: <task>"
And "src/uncommitted.py" inside slot 1 remains intact on disk across both CLI sync and runner resume rather than being wiped by an automatic hard reset
```

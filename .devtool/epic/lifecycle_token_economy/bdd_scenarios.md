# Lifecycle Token Economy — Adversarial BDD Scenarios

- **Epic**: `lifecycle_token_economy`
- **Prefix**: `LTE`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)
- **Host**: every scenario runs as hermetic Tier C1 inside pytest `tmp_path`; no scenario writes to the real `.devtool/` of this checkout, reads the real `~/.claude/projects`, or starts a real model CLI.
- **Fixture vocabulary**:
  - a "fixture repository" is a temporary git repository with one commit;
  - a "projects tree" is a temporary directory laid out like a Claude Code `projects/` directory, one sub-directory per project and one `<session-id>.jsonl` per session; an "assistant line" is a JSON line with `timestamp`, `cwd`, `sessionId` and `message` holding `role: "assistant"`, `id` and `usage` (`input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `output_tokens`); the context of a line is the sum of its three input counters;
  - a "stub dispatcher" is a callable passed where the runner or `run_on_pool` accepts a `launcher` or `pool_dispatcher`; it records its calls and returns scripted results without starting a process;
  - a "stub review runner" is a callable installed as the runner's `review_runner`; it receives the `run_external_review.py` command line and returns a scripted completed process;
  - a "fixture epic" is a fixture repository with `.devtool/epic/demo/` holding an HLD, a BDD file and two task files, driven by a stub dispatcher and a stub review runner;
  - a "test hook" is a Python file named by `D3NEXUS_RUNNER_TEST_HOOK` whose `configure(runner)` installs the stubs in a detached run; it is honoured only while `PYTEST_CURRENT_TEST` is set.

## Table of Contents

- [Dimension 1 Happy Path Scenarios](#dimension-1-happy-path-scenarios)
- [Dimension 2 Edge Cases and Boundary Conditions](#dimension-2-edge-cases-and-boundary-conditions)
- [Dimension 3 State Transitions and Idempotency](#dimension-3-state-transitions-and-idempotency)
- [Dimension 4 Architecture Isolation and Zero-Bloat Boundaries](#dimension-4-architecture-isolation-and-zero-bloat-boundaries)
- [Dimension 5 Fault Resilience and Fail-Closed Guards](#dimension-5-fault-resilience-and-fail-closed-guards)

## Dimension 1 Happy Path Scenarios

```gherkin
Scenario: [LTE-HP-01] [Tier C - Integration] The token report totals an epic by role
Given a fixture repository "repo" with a gate ledger holding two records for epic "demo" at 2026-01-01T00:00:00Z and 2026-01-02T00:00:00Z
And a projects tree with session A whose lines have cwd "repo", one tool input containing "--epic demo" and assistant contexts 100, 200 and 300 with cache_read 90, 190 and 240, cache_creation 0, 0 and 50, and output 5 each
And session B whose lines have cwd "repo/.worktrees/demo-slot-1" and assistant contexts 40 and 60, and session C with cwd "repo/.worktrees/demo" and one assistant context 80, all timestamps inside the ledger window
When "python3 scripts/token_report.py --epic demo --root repo --projects-dir <tree>" runs
Then the exit code is 0 and "repo/.devtool/epic/demo/token_report.json" has "schema_version" 1
And roles.orchestrator has sessions 1, calls 3, cache_read_tokens 520, cache_write_tokens 50, output_tokens 15, mean_context 200 and peak_context 300
And roles.headless has sessions 2, calls 3 and first_call_context_median 60
And totals has sessions 3 and calls 6

Scenario: [LTE-HP-02] [Tier C - Integration] Every dispatch is recorded and the report uses the record to name the persona
Given a fixture repository "repo" and run_on_pool called twice with a stub launcher: once with a "claude" binding for persona "programmer", mode "write", cwd "repo/.worktrees/demo-slot-1" and owner {"epic": "demo", "task": "task_01", "slot": 1}, and once with a "codex" binding for persona "ai_architect_reviewer", mode "read-only" and the same owner epic
When both calls return and the token report runs for epic "demo" over a projects tree holding one session with cwd "repo/.worktrees/demo-slot-1" whose first timestamp lies between the first record's ts_start and ts_end
Then "repo/.devtool/logs/dispatch_demo.jsonl" has exactly 2 lines, each with keys "ts_start", "ts_end", "epic", "task", "slot", "persona", "cli", "mode", "cwd", "status" and "exit_code"
And the report's personas.programmer has sessions 1
And the report's not_measured equals [{"cli": "codex", "persona": "ai_architect_reviewer", "dispatches": 1}]

Scenario: [LTE-HP-03] [Tier C - Integration] resume_context prints the compact summary by default and the full output on request
Given a fixture repository whose ".devtool/PROJECT_LEDGER.md" holds 40 milestone lines and one active epic state
When "python3 scripts/resume_context.py" runs there, then again with "--compact", then again with "--full"
Then the first two stdout values are identical and shorter than 2500 bytes
And the third stdout contains "PROJECT ARCHITECTURAL LEDGER", "ACTIVE EPIC STATE" and "RECENT PROGRAMMER ACTIVITY"
And the first stdout contains none of those three strings

Scenario: [LTE-HP-04] [Tier C - Integration] State-writing modes print one line
Given a fixture repository
When resume_context.py runs in turn with "--state --epic demo --status S", "--gate 1 --epic demo --approved A", "--checkpoint subagent_returned --epic demo", "--pending-decision D --decision-kind blocker --epic demo" and "--clear-decision --epic demo"
Then every invocation exits 0 and its stdout has exactly 1 line
And the "--state" invocation repeated with "--role orchestrator" prints exactly the 1 stdout line "Recorded state for epic 'demo'"

Scenario: [LTE-HP-05] [Tier C - Integration] The slimmed skills stay under their byte caps
Given the repository root of this checkout
When the byte sizes of "skills/task-observer/SKILL.md" and "skills/subagent-driven-development/SKILL.md" are read
Then the first is at most 6144 and the second at most 20480
And each file's frontmatter has exactly the keys "name" and "description"

Scenario: [LTE-HP-06] [Tier C - Integration] Configured headless flags are appended to the Claude command
Given a "claude" binding with model "m" and effort "high", and headless flags ["--strict-mcp-config", "--tools", "Bash,Read"]
When build_dispatch_argv(binding, "write", headless_flags=flags) and build_dispatch_argv(binding, "read-only", headless_flags=flags) run
Then the first result equals ["claude", "-p", "--model", "m", "--effort", "high", "--dangerously-skip-permissions", "--strict-mcp-config", "--tools", "Bash,Read"]
And the second equals ["claude", "-p", "--model", "m", "--effort", "high", "--permission-mode", "plan", "--strict-mcp-config", "--tools", "Bash,Read"]

Scenario: [LTE-HP-07] [Tier C - Integration] The session-start hook is silent for a headless dispatch
Given the environment variable D3NEXUS_HEADLESS set to "1"
When "bash hooks/session-start" runs with an empty stdin
Then the exit code is 0 and stdout parses as the JSON object {}

Scenario: [LTE-HP-08] [Tier C - Integration] A detached run returns at once and records itself
Given a fixture epic and a test hook whose stub dispatcher blocks on a file until released
When "lifecycle_runner.py --epic demo --root repo --detach" runs
Then it exits 0 within 5 seconds while the run is still alive
And "repo/.devtool/state/demo.runner.json" has integer "pid", a "log" path that exists, and "started_at", and has no "exit_code" key
And os.kill(pid, 0) succeeds

Scenario: [LTE-HP-09] [Tier C - Integration] The waiter returns the final block and the run's status
Given the detached run of LTE-HP-08 and a test hook whose stub dispatcher and stub review runner let every stage finish
When the block file is released and "lifecycle_runner.py --epic demo --root repo --wait" runs
Then it exits 0 and its stdout has at most 41 lines
And the last line equals "RUNNER_EXIT stage=awaiting_finish status=0"
And "demo.runner.json" now has "exit_code" 0 and "finished_at"

Scenario: [LTE-HP-10] [Tier C - Integration] RETRY re-runs the failed step once and the run continues
Given a fixture epic whose stub dispatcher fails task "task_01" once with last_error "Task execution failed: task_01" and succeeds afterwards, and a resolver stub returning {"action": "RETRY", "rationale": "transient"}
When the runner runs
Then the implementer for "task_01" is dispatched exactly 2 times and the resolver exactly 1 time
And the run reaches stage "awaiting_finish"
And the incident journal has 1 line with kind "implementation", action "RETRY" and outcome "resolved"

Scenario: [LTE-HP-11] [Tier C - Integration] DIAGNOSE_FIX dispatches a fixer inside the epic's files and re-runs the step
Given a fixture epic whose branch already changed "src/a.py" against the base branch, run_gate4(profile="pr") scripted to return (False, "format check failed") on its first call and (True, "Pre-Review Gate PASS") on its second, a resolver stub returning {"action": "DIAGNOSE_FIX", "rationale": "r", "fixer_brief": "Find the cause in src/a.py"} and a fixer stub that commits a change to "src/a.py" and adds the new file "tests/test_new.py"
When the runner runs
Then a "programmer" dispatch in "write" mode receives a prompt containing "Find the cause in src/a.py"
And run_gate4 is called exactly 2 times and the run reaches stage "awaiting_finish"
And the incident journal line has kind "pre_review_gate", last_error "format check failed", action "DIAGNOSE_FIX" and outcome "resolved"

Scenario: [LTE-HP-12] [Tier C - Integration] A fixture epic completes under the runner with no interactive input
Given a fixture epic at stage "principal_review", a test hook whose stub dispatcher and stub review runner pass every review, task and gate, and stdin closed
When "lifecycle_runner.py --epic demo --root repo --detach" runs followed by "--wait"
Then the waiter exits 0 with last line "RUNNER_EXIT stage=awaiting_finish status=0"
And the stub recorded no read from stdin and the pipeline state file has active_stage "awaiting_finish"
And the final block contains the line prefix "Incidents: 0" and the line prefix "Token report:"

Scenario: [LTE-HP-13] [Tier C - Integration] The lifecycle documents describe the runner-first AUTO MODE
Given the repository root of this checkout
When "skills/dev-lifecycle/SKILL.md", "skills/dev-lifecycle/references/autonomous-mode.md" and "rules/CRITICAL_RULES.md" are read
Then the dev-lifecycle skill contains "--detach" and "--wait" in its Handoff Choice section
And autonomous-mode.md contains "RETRY", "DIAGNOSE_FIX", "WAIT_HOST", "ESCALATE", "--status" and "incident_policy"
And section 5 of CRITICAL_RULES.md contains "lifecycle_runner.py" and does not contain "Stage 3 runs here"
```

## Dimension 2 Edge Cases and Boundary Conditions

```gherkin
Scenario: [LTE-EC-01] [Tier C - Integration] A message id repeated in a transcript is counted once
Given a projects tree with one orchestrator session for epic "demo" holding three assistant lines, two of which share message id "msg_1" and context 100, and one with id "msg_2" and context 300
When the token report runs for epic "demo"
Then roles.orchestrator has calls 2, mean_context 200 and peak_context 300

Scenario: [LTE-EC-02] [Tier C - Integration] Sessions outside the epic's time window are excluded
Given a gate ledger window for epic "demo" from 2026-01-01T00:00:00Z to 2026-01-02T00:00:00Z and two slot sessions, one whose lines are timestamped 2026-01-01T12:00:00Z and one timestamped 2026-01-05T00:00:00Z
When the token report runs for epic "demo", and again with "--until 2026-01-06T00:00:00Z"
Then the first report has roles.headless.sessions 1 and the second has roles.headless.sessions 2

Scenario: [LTE-EC-03] [Tier C - Integration] An epic whose name is a prefix of another is not mixed with it
Given sessions with cwd "repo/.worktrees/demo-slot-2", "repo/.worktrees/demo_v2" and "repo/.worktrees/demo_v2-slot-1", and two primary-checkout sessions whose tool inputs contain "--epic demo" and "--epic demo_v2" respectively
When the token report runs for epic "demo"
Then roles.headless.sessions is 1 and roles.orchestrator.sessions is 1

Scenario: [LTE-EC-04] [Tier C - Integration] The compact alias and the full flag cannot be combined
Given a fixture repository
When "python3 scripts/resume_context.py --full --compact" runs
Then the exit code is 2 and stderr contains "not allowed with argument"

Scenario: [LTE-EC-05] [Tier C - Integration] An empty flag list reproduces the previous Claude command exactly
Given a "claude" binding with model "m" and effort "none"
When build_dispatch_argv(binding, "write") and build_dispatch_argv(binding, "read-only", headless_flags=[]) run
Then the first result equals ["claude", "-p", "--model", "m", "--dangerously-skip-permissions"]
And the second equals ["claude", "-p", "--model", "m", "--permission-mode", "plan"]

Scenario: [LTE-EC-06] [Tier C - Integration] Headless flags are never added to another CLI
Given bindings for "agy", "codex" and "kiro" and headless flags ["--strict-mcp-config"]
When build_dispatch_argv runs for each binding in "write" mode with and without the flags
Then for each CLI the two results are equal and neither contains "--strict-mcp-config"

Scenario: [LTE-EC-07] [Tier C - Integration] A waiter that times out says so in one line and can be re-armed
Given a detached run that is still alive
When "lifecycle_runner.py --epic demo --root repo --wait --timeout 1" runs
Then it exits 124 and stdout is exactly one line starting with "RUNNER_WAIT_TIMEOUT stage="
And the detached run is still alive afterwards

Scenario: [LTE-EC-08] [Tier C - Integration] The status command is short and never blocks
Given a detached run that is still alive at stage "implementation"
When "lifecycle_runner.py --epic demo --root repo --status" runs
Then it exits 0 within 5 seconds and stdout has at most 15 lines
And stdout contains "stage: implementation" and "runner: alive"

Scenario: [LTE-EC-09] [Tier C - Integration] WAIT_HOST waits for a calm host and stops waiting at its cap
Given incident_policy with host_calm_load_per_cpu 0.5, wait_host_poll_seconds 0 and wait_host_max_seconds 30, a cpu count of 4 and a load provider returning 9.0, 9.0, 1.0, 1.0, 1.0, 1.0
And a resolver stub returning {"action": "WAIT_HOST", "rationale": "busy"} for a run_gate4(profile="pr") call scripted to return (False, "host busy") once and (True, "Pre-Review Gate PASS") afterwards
When the runner handles the incident
Then the load provider is read exactly 6 times before run_gate4 is called again and the run continues
And with a load provider that always returns 9.0 and an injected clock that passes 31 seconds, run_gate4 is still called a second time exactly once

Scenario: [LTE-EC-10] [Tier C - Integration] The incident budget escalates without asking the resolver
Given incident_policy with max_incidents_per_epic 2 and an incident journal that already holds 2 lines for epic "demo"
When a third step fails with a non-halting error
Then the resolver is dispatched 0 times
And the pipeline state has active_stage "halted" and halt_reason "INCIDENT_BUDGET_EXHAUSTED"
And a pending decision of kind "blocker" exists for epic "demo"

Scenario: [LTE-EC-11] [Tier C - Integration] The headless measurement selects the cheapest eligible flag set
Given a stub CLI that reports first-call context 49000 for candidate "baseline", 31000 for "mcp_off", 27000 for "mcp_off_tools" and 9000 for "bare"
When "python3 scripts/measure_headless_baseline.py --cli <stub> --out <file>" runs
Then the output file lists all four candidates with their context and "eligible" true for the first three and false for "bare"
And "selected" equals "mcp_off_tools"

Scenario: [LTE-EC-12] [Tier C - Integration] A stale gate ledger does not hide an explicit session
Given a projects tree with a session "s-9" in an unrelated project directory and no gate ledger records for epic "demo"
When the token report runs with "--epic demo --session s-9"
Then roles.orchestrator.sessions is 1 and the report's "reason" is null

Scenario: [LTE-EC-13] [Tier C - Integration] Calls are counted by their own timestamp, so a session that starts before the window is kept
Given a gate ledger whose records for epic "demo" are timestamped "2026-01-01T10:00:00.123456+00:00" and "2026-01-01T12:00:00.000000+00:00"
And one orchestrator session for epic "demo", its tool input written as --epic "demo" in double quotes, with assistant lines at 2026-01-01T09:00:00Z and 2026-01-01T09:30:00Z of context 500 each and at 2026-01-01T10:30:00Z, 2026-01-01T11:00:00Z and 2026-01-01T11:30:00Z of context 100 each
When the token report runs for epic "demo"
Then roles.orchestrator has sessions 1, calls 3 and mean_context 100
And with "--since 2026-01-01T08:00:00Z" roles.orchestrator has calls 5
```

## Dimension 3 State Transitions and Idempotency

```gherkin
Scenario: [LTE-ST-01] [Tier C - Integration] A second runner for the same epic refuses to start
Given a detached run that is still alive and the bytes of "demo.runner.json"
When "lifecycle_runner.py --epic demo --root repo --detach" runs again
Then it exits 3 and stderr contains "already running"
And "demo.runner.json" is byte-identical and only one runner process exists for the epic

Scenario: [LTE-ST-02] [Tier C - Integration] A dead runner is reported and can be replaced
Given "demo.runner.json" naming a pid that no longer exists and holding no "exit_code"
When "lifecycle_runner.py --epic demo --root repo --wait" runs
Then it exits 1 and its last line equals "RUNNER_EXIT stage=<stage from the pipeline state> status=died"
And a following "--detach" exits 0 and writes a "pid" different from the dead one

Scenario: [LTE-ST-03] [Tier C - Integration] The same step failing again after an action escalates
Given a fixture epic whose stub dispatcher fails task "task_01" on every attempt and a resolver stub returning {"action": "RETRY", "rationale": "transient"}
When the runner runs
Then the implementer for "task_01" is dispatched exactly 2 times and the resolver exactly 1 time
And the pipeline state has active_stage "halted" and halt_reason "INCIDENT_REPEATED"
And the incident journal has 2 lines for the same fingerprint, the second with action "ESCALATE"

Scenario: [LTE-ST-04] [Tier C - Integration] Resuming a halted run does not duplicate incident records
Given the halted run of LTE-ST-03 with 2 journal lines
When "lifecycle_runner.py --epic demo --root repo --status" runs and then the pipeline state is loaded again by a new LifecycleRunner
Then the incident journal still has exactly 2 lines

Scenario: [LTE-ST-05] [Tier C - Integration] Sections moved out of a skill exist once in its references and are linked
Given the repository root of this checkout
When the Markdown files under "skills/task-observer/references/" and "skills/subagent-driven-development/references/" are read
Then each of the headings "How to Log", "Session Start Protocol", "Surfacing Protocol" and "Acting on Observations" occurs in exactly one task-observer reference file
And each of the headings "Setup", "Model Selection" and "Example Workflow" occurs in exactly one subagent-driven-development reference file
And each SKILL.md contains a relative link to every reference file that holds one of those headings

Scenario: [LTE-ST-06] [Tier C - Integration] A halted run wakes the waiter with the decision to make
Given a fixture epic and a test hook whose stub review runner returns a triage output with the action "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)"
When the run is started with "--detach" and "--wait" runs
Then the waiter exits 1 and its last line equals "RUNNER_EXIT stage=halted status=1"
And the final block contains "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)"
And the resolver was dispatched 0 times

Scenario: [LTE-ST-07] [Tier C - Integration] The role documents name the new commands and forbid polling
Given the repository root of this checkout
When "skills/dev-lifecycle/references/orchestration-roles.md" and the Red Flags section of "skills/dev-lifecycle/SKILL.md" are read
Then orchestration-roles.md contains "--detach", "--wait", "--status" and "incident-resolver"
And the Red Flags section contains a bullet that includes "Polling" and "--wait"
```

## Dimension 4 Architecture Isolation and Zero-Bloat Boundaries

```gherkin
Scenario: [LTE-AR-01] [Tier C - Integration] The token report holds counts and no transcript text
Given a projects tree whose assistant and user lines all contain the text "SENTINEL-7f3a" in their message content and tool inputs
When the token report runs and the output file is read as text
Then the text does not contain "SENTINEL-7f3a"
And the top-level keys are exactly "schema_version", "epic", "window", "totals", "roles", "personas", "not_measured", "skipped_lines" and "reason"

Scenario: [LTE-AR-02] [Tier C - Integration] Recording a dispatch never writes into the kit under a test harness and never fails the dispatch
Given a kit stand-in whose ".devtool/logs/" holds known files, the environment variable PYTEST_CURRENT_TEST set, and run_on_pool called with cwd inside the stand-in and a stub launcher that succeeds
And a second call whose cwd is a fixture repository where ".devtool/logs" is a regular file, not a directory
When both calls return
Then no file was added or changed under the stand-in's ".devtool/"
And both DispatchResult values have status "ok"

Scenario: [LTE-AR-03] [Tier C - Integration] The session-start hook is unchanged for interactive sessions
Given the environment variable D3NEXUS_HEADLESS unset
When "bash hooks/session-start" runs with an empty stdin
Then stdout parses as JSON whose text contains "using-superpowers"

Scenario: [LTE-AR-04] [Tier C - Integration] Named stops never reach the resolver
Given a fixture epic and, in turn, a step that halts through _halt_with_decision with halt_reason "MODEL_UNAVAILABLE", "QUOTA_LOW", "LOW_QUOTA_STOP" and "LOW_DISK_SPACE", and a review that trips "CIRCUIT_BREAKER_HALT (FIX_LOOP)"
When the runner runs each case
Then the resolver is dispatched 0 times in every case
And the incident journal has 0 lines and halt_reason equals the value the step set

Scenario: [LTE-AR-05] [Tier C - Integration] The resolver is a fresh read-only Role 2.1 session with a bounded brief
Given a fixture epic whose task "task_01" lists Allowed files "src/a.py" and fails with last_error "Task task_01 returned verify 'FAIL'"
When the runner dispatches the resolver
Then the dispatch uses persona "ai_architect_reviewer" and mode "read-only"
And the prompt contains "Task task_01 returned verify 'FAIL'", "src/a.py", "RETRY", "DIAGNOSE_FIX", "WAIT_HOST" and "ESCALATE"
And the prompt is at most 6000 bytes

Scenario: [LTE-AR-09] [Tier C - Integration] Every review command the runner builds is accepted by the review script's own parser
Given a fixture epic, a runner configured with base branch "main" and a recording review runner
When step_principal_review and step_cross_model_review each run one round
Then every recorded command line whose script is "run_external_review.py" parses without error with that script's own argument parser
And each recorded "run" command contains "--base" followed by "main"

Scenario: [LTE-AR-06] [Tier C - Integration] Rule and skill size caps hold after the documentation change
Given the repository root of this checkout
When "rules/CRITICAL_RULES.md", "skills/dev-lifecycle/SKILL.md" and "skills/dev-implementation/SKILL.md" are read
Then CRITICAL_RULES.md is at most 8192 bytes and 1000 words
And dev-lifecycle/SKILL.md is at most 2500 words and dev-implementation/SKILL.md at most 4500 words

Scenario: [LTE-AR-07] [Tier C - Integration] Links and anchors resolve after the skill text moves
Given the repository root of this checkout
When "bash scripts/verify.sh --static-only --quiet" runs
Then the exit code is 0

Scenario: [LTE-AR-08] [Tier C - Integration] The detached run does not share the caller's session
Given a detached run started by a short-lived caller process
When the caller has exited
Then os.getsid(pid) for the run differs from the caller's session id
And os.kill(pid, 0) still succeeds
```

## Dimension 5 Fault Resilience and Fail-Closed Guards

```gherkin
Scenario: [LTE-FR-01] [Tier C - Integration] A missing or damaged transcript store yields a report, not an error
Given a "--projects-dir" path that does not exist
When the token report runs for epic "demo"
Then the exit code is 0, totals.sessions is 0 and "reason" equals "no_transcripts"
And given instead a projects tree with one matching session holding two assistant lines and one line that is not JSON, totals.calls is 2 and "skipped_lines" is 1

Scenario: [LTE-FR-02] [Tier C - Integration] A session id that is a path is rejected
Given a projects tree
When the token report runs with "--epic demo --session ../other/s-1"
Then the exit code is 2, stderr contains "invalid session id" and no report file is written

Scenario: [LTE-FR-03] [Tier C - Integration] An answer outside the closed action set escalates
Given a fixture epic with a failing step and, in turn, a resolver stub returning {"action": "REVISE_TASK"}, a resolver stub returning text with no fenced JSON block, and a resolver stub returning {"action": "DIAGNOSE_FIX"} with no "fixer_brief"
When the runner handles the incident in each case
Then the pipeline state has active_stage "halted" and halt_reason "INCIDENT_ESCALATED" in every case
And a pending decision of kind "blocker" exists and the failed step was not run again

Scenario: [LTE-FR-04] [Tier C - Integration] A fixer commit outside the epic's files escalates and is left in place
Given a fixture epic whose branch changed only "src/a.py", a resolver stub returning DIAGNOSE_FIX and a fixer stub that commits a change to "src/unrelated.py"
When the runner handles the incident
Then the pipeline state has halt_reason "INCIDENT_SCOPE_VIOLATION" and the failed step was not run again
And "git rev-parse HEAD" still names the fixer's commit
And the pending decision text contains "src/unrelated.py"
And given instead a fixer stub that modifies the existing file "tests/test_old.py", which the epic branch did not change, the halt reason is also "INCIDENT_SCOPE_VIOLATION"

Scenario: [LTE-FR-05] [Tier C - Integration] A resolver that cannot run is a model stop, not an escalation by guess
Given a fixture epic with a failing step and a dispatcher that reports "model_unavailable" for persona "ai_architect_reviewer"
When the runner handles the incident
Then halt_reason equals "MODEL_UNAVAILABLE" and no other persona or model is dispatched in its place
And the incident journal line has action null and outcome "resolver_unavailable"

Scenario: [LTE-FR-06] [Tier C - Integration] Waiting without a recorded run is a usage error
Given a fixture repository with no "demo.runner.json"
When "lifecycle_runner.py --epic demo --root repo --wait" runs
Then it exits 2 and stderr contains "no detached run recorded"

Scenario: [LTE-FR-07] [Tier C - Integration] A flag set the CLI rejects is recorded and never selected
Given a stub CLI that exits 2 for candidate "mcp_off_tools" and reports 31000 for "mcp_off" and 49000 for "baseline"
When the measurement script runs
Then "mcp_off_tools" has "eligible" false and an "error" string, and "selected" equals "mcp_off"
And with a stub CLI that exits 2 for every candidate the script exits 1 and "selected" is null

Scenario: [LTE-FR-08] [Tier C - Integration] An injected failure is resolved inside a full run and reported at the end
Given a fixture epic at stage "principal_review" and a test hook that scripts run_gate4(profile="pr") to return (False, "format check failed") on its first call and (True, "Pre-Review Gate PASS") on its second, with a resolver stub returning DIAGNOSE_FIX and a fixer stub that commits an in-scope change
When the run is started with "--detach" and "--wait" runs
Then the waiter exits 0 with last line "RUNNER_EXIT stage=awaiting_finish status=0"
And the final block contains the line prefix "Incidents: 1" and the text "DIAGNOSE_FIX"

Scenario: [LTE-FR-09] [Tier C - Integration] A principal review run that could not complete is a failure, while a completed review with findings still goes to triage
Given a fixture epic and a stub review runner that returns exit code 2 with stderr "error: boom" for the "run" command
When step_principal_review runs
Then it returns False and state.last_error contains "principal review run exited 2"
And the stub review runner received no "triage" command and no packaging command was run
And given instead a stub review runner that returns exit code 1 for the "run" command and a triage output with the action "AUTO_FIX_ELIGIBLE", the stub receives the "triage" command and state.last_error does not contain "principal review run exited"
```

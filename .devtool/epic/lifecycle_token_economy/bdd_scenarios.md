# Lifecycle Token Economy — Adversarial BDD Scenarios

- **Epic**: `lifecycle_token_economy`
- **Prefix**: `LTE`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)
- **Host**: every scenario runs as hermetic Tier C1 inside pytest `tmp_path`; no scenario writes to the real `.devtool/` of this checkout, reads the real `~/.claude/projects`, or starts a real model CLI.
- **Scope note**: the runner scenarios of the first draft moved to the follow-up epic (HLD `[SE-12]`); their identifiers are not reused here.
- **Fixture vocabulary**:
  - a "fixture repository" is a temporary git repository with one commit;
  - a "projects tree" is a temporary directory laid out like a Claude Code `projects/` directory, one sub-directory per project and one `<session-id>.jsonl` per session; an "assistant line" is a JSON line with `timestamp`, `cwd`, `sessionId` and `message` holding `role: "assistant"`, `id` and `usage` (`input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `output_tokens`); the context of a line is the sum of its three input counters;
  - a "stub launcher" is a callable passed where `run_on_pool` accepts a `launcher`; it records its calls and returns scripted results without starting a process.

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

Scenario: [LTE-HP-13] [Tier C - Integration] The governance checklist documents the token tools
Given the repository root of this checkout
When "skills/dev-lifecycle/references/governance-checklists.md" is read
Then it has a heading that contains "Token Economy Tools"
And the text under that heading contains "d3nexus token-report", "resume_context.py --full", "headless_flags" and "measure_headless_baseline.py"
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

Scenario: [LTE-ST-05] [Tier C - Integration] Sections moved out of a skill exist once in its references and are linked
Given the repository root of this checkout
When the Markdown files under "skills/task-observer/references/" and "skills/subagent-driven-development/references/" are read
Then each of the headings "How to Log", "Session Start Protocol", "Surfacing Protocol" and "Acting on Observations" occurs in exactly one task-observer reference file
And each of the headings "Setup", "Model Selection" and "Example Workflow" occurs in exactly one subagent-driven-development reference file
And each SKILL.md contains a relative link to every reference file that holds one of those headings

Scenario: [LTE-ST-07] [Tier C - Integration] The release notes say what changed and the checklist forbids polling
Given the repository root of this checkout
When "RELEASE_NOTES.md" and the Token Economy Tools section of "skills/dev-lifecycle/references/governance-checklists.md" are read
Then RELEASE_NOTES.md contains "lifecycle_token_economy", "headless_flags", "--full" and "token-report"
And the section contains the words "Never poll"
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

Scenario: [LTE-AR-06] [Tier C - Integration] Rule and skill size caps hold after the documentation change
Given the repository root of this checkout
When "rules/CRITICAL_RULES.md", "skills/dev-lifecycle/SKILL.md" and "skills/dev-implementation/SKILL.md" are read
Then CRITICAL_RULES.md is at most 8192 bytes and 1000 words
And dev-lifecycle/SKILL.md is at most 2500 words and dev-implementation/SKILL.md at most 4500 words

Scenario: [LTE-AR-07] [Tier C - Integration] Links and anchors resolve after the skill text moves
Given the repository root of this checkout
When "bash scripts/verify.sh --static-only --quiet" runs
Then the exit code is 0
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

Scenario: [LTE-FR-07] [Tier C - Integration] A flag set the CLI rejects is recorded and never selected
Given a stub CLI that exits 2 for candidate "mcp_off_tools" and reports 31000 for "mcp_off" and 49000 for "baseline"
When the measurement script runs
Then "mcp_off_tools" has "eligible" false and an "error" string, and "selected" equals "mcp_off"
And with a stub CLI that exits 2 for every candidate the script exits 1 and "selected" is null
```

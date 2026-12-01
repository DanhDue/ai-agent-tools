# Lifecycle Token Economy

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and CLI Interfaces](#module-contracts-and-cli-interfaces)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `lifecycle_token_economy`
- **Status**: Planned (Stage 2 design)
- **PIC**: `huynhminhtien0510`
- **Target release**: Next `d3nexus` plugin release
- **Platform**: Python 3 stdlib CLI tooling, Bash, JSON configuration and Markdown skills (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Lifecycle Token Economy Design Spec](2026-12-01-lifecycle-token-economy-design.md) (Gate 1 approved 2026-12-01)

## Background

An epic in AUTO MODE keeps one interactive session alive from Gate 2 to Gate 5 as Role 2.2
Orchestrator. Each model call re-reads the whole conversation, so the session's cost is the sum of
its context sizes. On the baseline epic `gate4_throughput` that session made 387 calls at an
average context of 533K tokens and read 205 M cached tokens, 71% of the epic's total; the 27
headless sessions together read 85 M, and each of them started at about 49K tokens before reading
its brief. The source spec holds the full measurements.

`lifecycle_runner.py` already drives principal review, the task waves, the Pre-Review Gate,
cross-model review and Gate 4 as a state machine, without model calls for coordination. It is not
the default path, and any failure outside its named circuit breakers ends the run.

## Goals and Non-Goals

### Goals

- **G1**: cache-read tokens of one epic fall by at least 50% against the baseline, measured by the
  token report on the next real epic.
- **G2**: between Gate 2 and Gate 5 the interactive session makes no orchestration calls; it
  starts the runner and is woken when the runner halts or finishes.
- **G3**: the first call of a headless Claude worker carries at most 30K tokens of context,
  measured on the reference host and reported at Gate 5.
- **G4**: savings are read from a per-epic token report, not estimated.
- **G5**: no quality gate is weakened; circuit breakers, model and quota stops, scope changes and
  Gate 5 still stop for Role 1.0.

### Non-Goals

- Per-repository Gate 4 plans for the consumer repositories.
- Changing models, personas or review round limits.
- Token accounting for `agy`, `codex` and `kiro`.
- Letting the decision step change task scope.
- Splitting `skills/dev-implementation/SKILL.md` (`[SE-01]`).
- Releasing the plugin.

## Architecture and Technical Design

```mermaid
flowchart TD
    G2["Gate 2: Role 1.0 chooses AUTO MODE"] --> DET["Session: lifecycle_runner.py --detach, then --wait in the background"]
    DET --> IDLE["Session stops calling tools"]
    DET --> STEP["Runner executes the next stage step"]
    STEP --> RES{"Step result"}
    RES -->|ok| MORE{"More stages?"}
    MORE -->|yes| STEP
    MORE -->|no| FIN["awaiting_finish: final report, incident list, token report line"]
    RES -->|"halted by a named stop"| HALT["halted: pending decision recorded"]
    RES -->|"failed without a named stop"| INC["Incident recorded in the journal"]
    INC --> GUARD{"Budget left and fingerprint not repeated?"}
    GUARD -->|no| HALT
    GUARD -->|yes| ASK["Fresh read-only ai_architect_reviewer dispatch"]
    ASK --> ACT{"Action"}
    ACT -->|RETRY| STEP
    ACT -->|WAIT_HOST| CALM["Bounded wait for a calm host"]
    CALM --> STEP
    ACT -->|DIAGNOSE_FIX| FIX["programmer fixer, then scope check"]
    FIX -->|"in scope"| STEP
    FIX -->|"out of scope"| HALT
    ACT -->|"ESCALATE or unreadable"| HALT
    FIN --> WAKE["--wait returns and wakes the session"]
    HALT --> WAKE
```

Design points:

- **Control flow stays in Python.** The runner's `run()` already calls one method per stage and
  returns on the first `False`. The decision step wraps those calls: a step that returns `False`
  without having set a named halt becomes an incident. Steps are re-entrant because the pipeline
  state file already supports `--resume`.
- **A named stop is recognised by state, not by text.** If, after the step, `active_stage` is
  `halted` or `awaiting_principal_confirmation`, or the step changed `halt_reason`, the existing
  behaviour applies and the resolver is never asked.
- **The session is woken, it does not poll.** `--wait` blocks on the detached run and exits with
  its status. A waiter timeout is one line and one re-arm.
- **Measurement comes first.** The token report and the dispatch ledger land in the first wave so
  every later change can be compared against the committed baseline.
- **Fixed overhead is configuration.** Headless flags live in `personas.default.json`; clearing
  the list restores today's command.

## Feature Maintenance Map

- **Canonical source paths and entry points**:
  - Token report: `scripts/token_report.py` (new; `main`, `build_report`), exposed through
    `bin/d3nexus` as `token-report`.
  - Dispatch ledger: `scripts/_state_envelope.py` (`append_dispatch_record`, new) called from
    `scripts/agy_dispatch.py` (`run_on_pool`).
  - Context summary: `scripts/resume_context.py` (`main`, mode flags).
  - Headless command: `scripts/persona_config.py` (`build_dispatch_argv`,
    `resolve_headless_flags` new), `scripts/agy_dispatch.py` (`_dispatch_direct_non_pool`),
    `scripts/personas.default.json` (`headless_flags`), `hooks/session-start`,
    `scripts/measure_headless_baseline.py` (new).
  - Runner: `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`main`, `run`,
    `_halt_with_decision`, `_dispatch_persona`, `render_final_executive_report`; new
    `resolve_incident`, `--detach`, `--wait`, `--status`). The report lines are added by Task 08.
  - Incident policy: `scripts/personas.default.json` (`incident_policy`) resolved through
    `scripts/persona_config.py`.
  - Resolver brief: `skills/dev-lifecycle/references/incident-resolver-brief.md` (new).
  - Slimmed skills: `skills/task-observer/SKILL.md`,
    `skills/subagent-driven-development/SKILL.md` and their `references/`.
- **Runtime files** (git-ignored, primary checkout):
  - `.devtool/logs/dispatch_<safe_slug>.jsonl`: one line per dispatch.
  - `.devtool/logs/incidents_<safe_slug>.jsonl`: one line per incident.
  - `.devtool/state/<epic>.runner.json` and `.devtool/logs/runner_<safe_slug>.log`: the detached
    run.
- **Host measurements**: taken at design time (`[SE-08]`) and repeated by the Gate 4 verifier for
  the Gate 5 report; they are not committed.
- **Documents to keep in step**: `skills/dev-lifecycle/SKILL.md`,
  `skills/dev-implementation/SKILL.md`, `skills/dev-lifecycle/references/autonomous-mode.md`,
  `orchestration-roles.md`, `governance-checklists.md`, `rules/CRITICAL_RULES.md`,
  `docs/lifecycles.en.md`, `skills/resume-context/SKILL.md`, `RELEASE_NOTES.md`.
- **Prompt to maintain**: "Read the Module Contracts table of
  `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`, then the test file named in
  the Boundary Matrix for the component you are changing. Do not change an action name, a halt
  reason or a JSON key without updating both."

## Module Contracts and CLI Interfaces

| Interface | Contract |
|---|---|
| `scripts/token_report.py --epic <slug> [--root <repo>] [--projects-dir <dir>] [--session <id>]... [--since <iso>] [--until <iso>] [--out <path>]` | Writes the report JSON (default `<root>/.devtool/epic/<epic_dir>/token_report.json`) and prints a text summary. Exit 0 whenever a report is written, 2 on a usage error (including a `--session` value containing a path separator). `--projects-dir` defaults to `$CLAUDE_CONFIG_DIR/projects`, else `~/.claude/projects` |
| Token report JSON | Top-level keys exactly `schema_version` (1), `epic`, `window` (`since`, `until`), `totals`, `roles` (`orchestrator`, `headless`), `personas`, `not_measured`, `skipped_lines`, `reason` (`null` or `"no_transcripts"`). A counter block holds `sessions`, `calls`, `cache_read_tokens`, `cache_write_tokens`, `input_tokens`, `output_tokens`, `mean_context`, `peak_context`; `roles.headless` adds `first_call_context_median`. Context of a call is the sum of its three input counters; calls are de-duplicated by `message.id` |
| Session attribution | By the transcript's `cwd` field. `<root>/.worktrees/<epic_dir>` or `<root>/.worktrees/<epic_dir>-slot-<n>`: headless. `<root>` with a tool input matching `--epic[ =]['"]?<slug>` not followed by a slug character: orchestrator. A `--session` id: orchestrator unless its `cwd` is a worktree of the epic |
| Report window | Calls are counted one by one: a call counts when its own timestamp lies inside the window, and a session counts when at least one of its calls does. The default window runs from the first to the last `GATE_LEDGER.md` record of the epic (`-` and `_` in the slug cell are treated as equal); `--since` and `--until` override a bound. Timestamps are parsed to aware datetimes (`Z` or an offset, with or without microseconds), never compared as strings. `--session` ids are attributed regardless of the window, but their calls are still filtered by it when a bound is given explicitly |
| `_state_envelope.append_dispatch_record(root, epic, record) -> None` | Appends one JSON line to `<primary root>/.devtool/logs/dispatch_<safe_slug>.jsonl`. No-op when `epic` is empty or `is_kit_telemetry_suppressed` is true for that `.devtool`. Never raises |
| Dispatch record | Keys `ts_start`, `ts_end`, `epic`, `task`, `slot`, `persona`, `cli`, `mode`, `cwd`, `status`, `exit_code`. Written by `run_on_pool` after every dispatch whose `owner` is a mapping with an `epic` |
| `scripts/resume_context.py` (no mode flag) | Prints the compact summary. `--compact` is an alias; `--full` prints the previous full output; `--full` with `--compact` exits 2 |
| `resume_context.py --state`, `--gate`, `--checkpoint`, `--pending-decision`, `--clear-decision` | Exit 0 and exactly one stdout line on success |
| `persona_config.build_dispatch_argv(binding, mode, headless_flags=None) -> list[str]` | For `cli == "claude"` the flags are appended after the permission flags. `None` or an empty sequence yields today's argv. Other CLIs ignore the argument |
| `persona_config.resolve_headless_flags(cli, project_root, real_home=None) -> list[str]` | Layered lookup of `headless_flags[cli]` with the same precedence as the other persona settings; missing key means `[]` |
| `D3NEXUS_HEADLESS=1` | Set in the child environment of every direct dispatch. `hooks/session-start` prints `{}` and exits 0 when it is set |
| `scripts/measure_headless_baseline.py [--cli <path>] [--cwd <dir>] --out <file>` | Runs each candidate flag set once with a fixed prompt and `--output-format json`, records `first_call_context`, `eligible` and `error` per candidate and `selected`. Candidates in fixed order: `baseline`, `mcp_off`, `tools`, `mcp_off_tools`, `no_slash_commands`, `bare`; the last two are measured and never eligible. The prompt goes on stdin because `--tools` is variadic. Selection: eligible candidate with the lowest context, ties to the later candidate in that order. Exit 1 when no candidate could be measured |
| `headless_flags` in `personas.default.json` | `{"claude": ["--strict-mcp-config", "--tools", "Bash,Read,Edit,Write,Glob,Grep,Skill"]}`, the `mcp_off_tools` candidate (`[SE-08]`). `headless_flags` and `incident_policy` join `_ALLOWED_TOP_KEYS` in `persona_config.py` |
| `lifecycle_runner.py --epic <slug> --detach` | Starts the run in a new session and process group with stdin closed and output appended to `.devtool/logs/runner_<safe_slug>.log`. The child is the only writer of `.devtool/state/<epic>.runner.json`: it writes `pid`, `log`, `started_at` and `argv` when it starts and adds `exit_code` and `finished_at` when it ends. The parent holds a lock file while it checks for a live run and until the child's file names the child's pid, then exits 0. Exit 3 with "already running" when the file names a live pid; a `PermissionError` from the liveness probe means alive, a pid of 0 or less means not running |
| `LifecycleRunner.review_runner` | A callable `(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]` used for every `run_external_review.py` invocation of the two review steps. The default calls `subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)` through the module attribute at call time |
| Review `run` commands | Both steps pass `--base <config.base_branch>`. `run_external_review.py run` exits 0 for a clean completed review, 1 for a completed review with blocking findings and 2 when the review did not complete. In the principal step exit codes 0 and 1 continue to triage as before; any other exit code sets `last_error` to `principal review run exited <rc>` plus the output tail and fails the step, and triage and packaging do not run |
| Kit script resolution | `step_principal_review`, `evaluate_circuit_breakers` and `_run_package_epic_revise` find kit scripts through `_resolve_kit_script` (the root first, then the kit) |
| `D3NEXUS_RUNNER_TEST_HOOK=<path>` | Honoured only while `PYTEST_CURRENT_TEST` is set: the run loads the file and calls its `configure(runner)` before `run()`. Ignored otherwise |
| `lifecycle_runner.py --epic <slug> --wait [--timeout <seconds>]` | Blocks until the detached run ends. Prints the last 40 log lines at most and a final line `RUNNER_EXIT stage=<stage> status=<exit_code or died>`; exits with the run's exit code, or 1 when the pid is gone without an `exit_code`. On timeout prints one line `RUNNER_WAIT_TIMEOUT stage=<stage>` and exits 124. Exit 2 with "no detached run recorded" when the file is absent |
| `lifecycle_runner.py --epic <slug> --status` | At most 15 lines including `stage: <stage>` and `runner: alive` or `runner: not running`; exit 0 |
| Incident record | Keys `ts`, `epic`, `kind` (`principal_review`, `implementation`, `pre_review_gate`, `cross_model_review`), `fingerprint`, `last_error`, `log_tail`, `action`, `rationale`, `outcome` (`resolved`, `escalated`, `resolver_unavailable`). The fingerprint is the kind plus the SHA-256 of `last_error`. A Pre-Review Gate failure stores the message `run_gate4` returned in `last_error` |
| `DIAGNOSE_FIX` scope | Epic-changed files are `git diff --name-only <config.base_branch>...<HEAD before the fixer>`. A path in `git diff --name-status <HEAD before the fixer>..HEAD` is in scope when it is an epic-changed file, or when its status is `A` and it lies under an integration test root of the HLD. Anything else halts `INCIDENT_SCOPE_VIOLATION` |
| Resolver answer | One fenced JSON block: `action` in `RETRY`, `DIAGNOSE_FIX`, `WAIT_HOST`, `ESCALATE`; `rationale`; `fixer_brief` (required for `DIAGNOSE_FIX`); `options` (2 to 4 strings, required for `ESCALATE`) |
| Incident halt reasons | `INCIDENT_ESCALATED`, `INCIDENT_REPEATED`, `INCIDENT_BUDGET_EXHAUSTED`, `INCIDENT_SCOPE_VIOLATION`; each records a pending decision of kind `blocker` through `_halt_with_decision` |
| `incident_policy` in `personas.default.json` | `max_incidents_per_epic` 6, `wait_host_max_seconds` 1800, `wait_host_poll_seconds` 15, `host_calm_load_per_cpu` 0.6, `host_calm_samples` 4 |
| Final executive report | Gains a line starting `Incidents: <n>` followed by one line per incident, and a line starting `Token report:` with the report's totals or the reason it is empty |

## Impact Analysis

- **Check 1** (`check_code_impact.py --base-ref main`): run in Step 3 before the tasks are frozen;
  the planned files are listed in the Feature Maintenance Map.
- **Tests that read `skills/dev-implementation/SKILL.md` as text**: more than 30 files. Its split
  is deferred (`[SE-01]`); this epic only keeps the file within its existing 4,500-word cap.
- **Tests that read the slimmed skills**: 3 files for `task-observer` and 7 for
  `subagent-driven-development`. Each is in the allowed files of Task 03 and is retargeted only
  where an asserted phrase moved.
- **`build_dispatch_argv` call sites**: `agy_dispatch.py` (2), `dev_config.py`,
  `resume_context.py` and `lifecycle_runner.py` (2). Only the direct-dispatch site and the two
  sites that print an argv for humans pass the resolved flags.
- **Caps with no headroom**: `rules/CRITICAL_RULES.md` is 8,192 of 8,192 bytes;
  `skills/dev-lifecycle/SKILL.md` is 2,498 of 2,500 words; `skills/dev-implementation/SKILL.md`
  is 4,395 of 4,500 words. Task 07 edits are net-zero or move text to references.
- **Suite registry**: `scripts/verify.sh` lists every test file and a test enforces it. Task 01
  registers all eight planned files in one edit (`[SE-06]`), so no later task touches the registry.
- **Pre-Review Gate retries**: `run_gate4` already retries up to four times with its own
  fast-track fixes. It returns a false value only when those are exhausted, so the decision step
  sees a Pre-Review Gate failure once per exhausted gate, not once per failed check.
- **Named stops and pending decisions**: stops raised through `_halt_with_decision` record a
  pending decision; circuit breakers raised by `evaluate_circuit_breakers` set the stage to
  `halted` with a `halt_reason` and no pending decision. Both wake the waiter with the reason in
  the final block.
- **Downstream callers of `resume_context.py` default output**: `scripts/test_resume_context.py`,
  `tests/test_fpg_checkpoint_and_briefs.py` and `skills/resume-context/SKILL.md`.

## Shared Contract Impact

None — self-contained feature. This repository has no `shared-contracts/` directory.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/check_quality.json, .devtool/epic/lifecycle_token_economy/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lifecycle-token-economy.xml tests/test_lte_token_report.py tests/test_lte_lean_output.py tests/test_lte_skill_mass.py tests/test_lte_headless_flags.py tests/test_lte_runner_detach.py tests/test_lte_incident_resolver.py tests/test_lte_docs_and_rules.py tests/test_lte_end_to_end_acceptance.py -> build/test-results/lifecycle-token-economy.xml

| Boundary | Proven by |
|---|---|
| Transcript store to report; dispatch to ledger | `tests/test_lte_token_report.py` |
| `resume_context.py` output modes | `tests/test_lte_lean_output.py` |
| Skill files, their references and size caps | `tests/test_lte_skill_mass.py` |
| Argv builder, hook, measurement script | `tests/test_lte_headless_flags.py` |
| Detached run, waiter, status | `tests/test_lte_runner_detach.py` |
| Runner stage loop to resolver, fixer and halts | `tests/test_lte_incident_resolver.py` |
| Lifecycle documents and rule caps | `tests/test_lte_docs_and_rules.py` |
| Whole run under the runner with a stub dispatcher | `tests/test_lte_end_to_end_acceptance.py` |

## Verification Environment

- **Data isolation**: every test builds its repositories, projects trees, state files and logs
  under pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null` and a fixed author identity. Runner
  tests pass a stub dispatcher; no test starts a model CLI.
- **Forbidden live stores**: the real `.devtool/` of this checkout and of its primary repository,
  the real `~/.claude/projects`, and any consumer repository.
- **Read-only use of the real checkout**: text tests read skill, rule and hook files of the
  repository root; `bash scripts/verify.sh --static-only --quiet` may run against it.
- **Detached processes**: every test that starts a detached run stops it in teardown and asserts
  the pid is gone.
- **Required `Needs` variables**: none. No task has a `MEASURE` row (`[SE-08]`); the two host
  measurements run outside the task contracts.

## Comprehensive BDD Scenario Coverage

The adversarial suite is in [bdd_scenarios.md](bdd_scenarios.md): 51 scenarios with prefix `LTE`
across the `HP`, `EC`, `ST`, `AR` and `FR` dimensions, each proven by one integration test under
`tests/`.

## Rollout Strategy and Mitigation

- **Order**: Tasks 01, 02, 03 and 05 have no blockers and run two at a time. Task 04 follows
  Tasks 01 and 02 (shared files), Task 06 follows Tasks 04 and 05, Task 07 documents the result
  and Task 08 adds the report lines and proves the whole run.
- **Self-hosting**: this epic's own Stage 3 cannot use the flags and the decision step it adds.
  It runs with the flow as it exists today (the interactive session, or the existing runner
  without the new flags); the runner-first flow is exercised by the fixture epic here and by the
  next real epic, which is the Gate 5 item for G1.
- **Backward compatibility**: `resume_context.py --full` restores the previous output; an empty
  `headless_flags` list restores the previous command; the runner without `--detach` behaves as
  today; interactive orchestration stays documented as manual mode.
- **Failure containment**: the decision step is bounded by `incident_policy`; every incident is
  in the final report; the ledger and journal are git-ignored and can never dirty a candidate.
- **Rollback**: revert the epic merge commit; delete the runtime files under `.devtool/logs/` and
  `.devtool/state/`.

## Kanban Tasks Breakdown

- **Wave 1 (parallel, disjoint files)**:
  - [Task 01](task_01_token_report_and_dispatch_ledger.md)
  - [Task 02](task_02_lean_tool_output.md)
- **Wave 2 (parallel, disjoint files, no blockers)**:
  - [Task 03](task_03_skill_mass_reduction.md)
  - [Task 05](task_05_runner_detach_wait_status.md)
- **Wave 3 (blocked by Tasks 01 and 02)**:
  - [Task 04](task_04_lean_headless_sessions.md)
- **Wave 4 (blocked by Tasks 04 and 05)**:
  - [Task 06](task_06_incident_decision_step.md)
- **Wave 5 (blocked by Tasks 03 and 06)**:
  - [Task 07](task_07_docs_rules_and_manual_mode.md)
- **Wave 6 (blocked by Tasks 06 and 07)**:
  - [Task 08](task_08_end_to_end_acceptance.md)

## Spec Errata

- **[SE-01] `dev-implementation` is not split in this epic**: (spec section 5 C5) more than 30
  test files assert its text, and once the runner is the default the file is loaded once per epic
  by a short session. The 20,480-byte target is dropped; the file must stay within its existing
  4,500-word cap. The manual orchestration procedure stays where it is.
- **[SE-02] The incident journal is a runtime file**: (spec section 5 C3) incidents are appended
  to `.devtool/logs/incidents_<safe_slug>.jsonl` in the primary checkout, not to the epic
  directory, so recording one never changes the candidate tree or a Gate 4 receipt. The final
  report renders the journal.
- **[SE-03] The dispatch log is a new ledger**: (spec section 5 C1) no per-dispatch record
  existed. `run_on_pool` now appends one to `.devtool/logs/dispatch_<safe_slug>.jsonl`; the
  report uses it for persona attribution and for `not_measured`.
- **[SE-04] Attribution reads the transcript `cwd` field**: (spec section 5 C1) every transcript
  line carries `cwd`, which is exact; the project directory name is lossy for names containing
  `_` or `.`.
- **[SE-05] Flag sets that disable skills are measured, never selected**: (spec section 5 C4)
  `--bare` and `--disable-slash-commands` remove the skills a worker brief names.
  `--no-session-persistence` is not a candidate at all, because it removes the transcripts the
  token report reads. `--bare` is also unusable with an OAuth login: the CLI exits 1 with
  "Not logged in".
- **[SE-06] One task registers all test files**: (spec section 7) Task 01 adds the eight planned
  files to the `scripts/verify.sh` registry; the scheduler skips entries whose file does not
  exist yet, so parallel tasks never edit the registry.
- **[SE-07] Incident kinds follow the stage**: (spec section 5 C3) the kind is the stage call
  that failed (`principal_review`, `implementation`, `pre_review_gate`, `cross_model_review`),
  and the record carries `last_error` verbatim. "The same step failing again" means the re-run
  fails with the same fingerprint.
- **[SE-08] Host measurements are taken at design time and at Gate 5, not by task rows**: (spec
  sections 5 C1, 5 C4 and 7) a `MEASURE` row would need the real transcript store or a real model
  CLI inside a worker. Instead the flag matrix was measured on 2026-12-01 (Claude Code 2.1.311,
  `claude-sonnet-5-5`, repository root as working directory, first-call context in tokens):
  `baseline` 48,166; `mcp_off` 45,721; `tools` 28,722; `mcp_off_tools` 28,722;
  `no_slash_commands` 37,073; `mcp_off_tools` with slash commands disabled 17,627. The shipped
  default is `mcp_off_tools`, which already meets G3. The Gate 4 verifier re-runs
  `measure_headless_baseline.py` and `token_report.py --epic gate4_throughput` on the reference
  host and the numbers go into the Gate 5 report; nothing host-specific is committed.
- **[SE-09] The runner's review steps are made runnable and testable in Task 05**: (spec section 5
  C2; Role 1.0 decision of 2026-12-02 to fix the missing `--base` in this epic) dogfooding showed
  that both `run_external_review.py run` commands omit the required `--base`, and Principal Review
  round 1 showed that the review steps cannot be driven in a temporary repository because they
  call `subprocess.run` directly and look for kit scripts under the root only. Task 05 adds
  `--base`, the check for a principal `run` that did not complete (exit code other than 0 or 1;
  exit code 1 is a completed review with findings and still goes to triage), the `review_runner` seam, kit script
  resolution and the test hook. Scenarios `LTE-AR-09` and `LTE-FR-09` cover them. Role 1.0 chose
  Task 08 for the `--base` fix; it moved to Task 05 because Task 05's own detached-run scenarios
  need it.
- **[SE-10] The report window filters calls, not sessions**: (spec section 5 C1 and acceptance
  criterion 2) an interactive session starts before its first gate record, so a window on the
  session start would drop the orchestrator. Calls are counted by their own timestamp
  (`LTE-EC-13`). A session that orchestrated two epics is attributed to both; the report cannot
  split it beyond the window. Acceptance criterion 2 is therefore checked with explicit bounds
  (`--since 2026-12-01T08:00:00Z --until 2026-12-01T16:30:00Z`, the measurement period of the
  spec) and a tolerance of 5%, not 1%.
- **[SE-11] The 6,144-byte cap needs more sections to move**: (spec section 5 C5) the blocks first
  required to stay in `skills/task-observer/SKILL.md` already exceed the cap. "Quick Reference",
  "Referencing Observations", "Taxonomy (quick version)", "What to Watch For", "Archival on
  Write" and the workspace-anchor prose of the title block may move as well; in
  `skills/subagent-driven-development/SKILL.md` "Common Rationalizations" may move. Text asserted
  by tests outside the task's allowed files stays in `SKILL.md`.

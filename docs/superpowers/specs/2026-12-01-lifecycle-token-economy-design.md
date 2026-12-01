# Lifecycle Token Economy Design Spec

- **Date**: 2026-12-01
- **Topic / Epic Slug**: `lifecycle_token_economy`
- **PIC**: `huynhminhtien0510`
- **Status**: Draft (awaiting Gate 1)
- **Target Runtime**: Python 3.11+ standard library across `d3nexus` (`ai-agent-tools`)

## Table of Contents

- [1 Problem Statement and Goals](#1-problem-statement-and-goals)
- [2 Shared Contract Warnings](#2-shared-contract-warnings)
- [3 Evidence](#3-evidence)
- [4 Alternatives Considered and Decision](#4-alternatives-considered-and-decision)
- [5 Component Design](#5-component-design)
- [6 Data Flow and Error Handling](#6-data-flow-and-error-handling)
- [7 Testing Strategy and Acceptance Criteria](#7-testing-strategy-and-acceptance-criteria)
- [8 Dependencies Risks and Scope Boundaries](#8-dependencies-risks-and-scope-boundaries)

## 1 Problem Statement and Goals

An epic run through `/d3nexus:dev-lifecycle` in AUTO MODE keeps one interactive session alive
from Gate 2 to Gate 5. That session acts as Role 2.2 Orchestrator: it dispatches workers, waits,
reads their summaries and records state. Every model call re-reads the whole conversation, so the
cost of the session is the sum of its context sizes over all calls. Checkpoints persist state but
do not shed context, so the context only grows until the runtime compacts it.

The second cost is fixed overhead. Every headless worker starts at about 49K tokens before it
reads its brief, and several skills that load unconditionally or on every lifecycle entry are
larger than the work they govern.

Goals, each measurable:

- **G1**: cache-read tokens for one epic fall by at least 50% against the `gate4_throughput`
  baseline in [section 3](#3-evidence), measured by the token report of C1 on the next real epic.
- **G2**: between Gate 2 and Gate 5 the interactive session makes no orchestration calls. It
  starts the runner, and it is woken when the runner halts or finishes.
- **G3**: the first model call of a headless Claude worker carries at most 30K tokens of context,
  measured on the reference host and reported at Gate 5.
- **G4**: every saving is read from a per-epic token report produced by the kit, not estimated.
- **G5**: no quality gate is weakened. Circuit breakers, model and quota stops, scope changes and
  Gate 5 still stop for Role 1.0.

Non-goals are listed in [section 8](#8-dependencies-risks-and-scope-boundaries).

## 2 Shared Contract Warnings

None. This repository has no `shared-contracts/` directory, physical or symlinked, so there is no
contract snapshot to check and no warning to decide.

## 3 Evidence

Measured on 2026-12-01 from Claude Code transcripts under the profile's `projects/` directory.
Context per call is `input_tokens + cache_read_input_tokens + cache_creation_input_tokens`;
calls are de-duplicated by message id.

**Baseline epic `gate4_throughput`** (8 tasks, 2 principal review rounds, 2 code review rounds):

| Source | Sessions | Calls | Cache-read tokens | Average context | Peak context |
|---|---|---|---|---|---|
| Interactive orchestrator session | 1 | 387 | 205.2 M | 533K | 965K |
| Headless workers, reviewers, verifiers | 27 | 749 | 85.1 M | 92K (mean of session means) | 177K (highest session mean) |

- The orchestrator session is 71% of the epic's cache-read tokens. By quarter of the session its
  average context was 285K, 639K, 833K and, after one runtime compaction, 373K.
- The first call of a headless session carried 48.9K tokens (median; range 47.1K to 51.5K).
- In that session Role 1.0 was asked for a decision six times. At least four further incidents
  were resolved by the orchestrator without a human: a Gate 4 formatting failure, a review round
  with no verdict, a final Gate 4 regression, and two post-rebase runs that failed under host load.

**All transcripts of this profile** (379 sessions, 11,595 calls, log review of 2026-12-01):

- 2.56 B cache-read, 50 M cache-write and 12.5 M output tokens; average context 221K per call.
- Ten sessions with more than 150 calls account for 60% of the cache-read tokens.
- 145 sessions started inside a worktree account for 0.61 B (24%).
- `scripts/resume_context.py` was invoked 275 times. Its default output is 25,307 bytes; the
  `--compact` output is 1,850 bytes.

**Text loaded into context** (bytes, words):

| File | Bytes | Words | Loaded when |
|---|---|---|---|
| `skills/subagent-driven-development/SKILL.md` | 38,538 | 5,438 | plan execution |
| `skills/dev-implementation/SKILL.md` | 36,374 | 4,395 | every Stage 3 entry |
| `skills/task-observer/SKILL.md` | 31,799 | 4,742 | every interactive session, by its own description |
| `skills/dev-lifecycle/SKILL.md` | 19,462 | 2,498 | every epic |
| `rules/CRITICAL_RULES.md` | 8,192 | 979 | every session of every project |

**State of the runner.** `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (4,560
lines) already implements the stages `principal_review`, `implementation` with the 2-slot pool,
the Pre-Review Gate, `cross_model_review` with `fix-planner` routing, Gate 4 and the final
executive report. It halts with a pending decision on quota, disk and model stops. Every other
failure path returns `False` and ends in `HALTED`. The recommended Gate 2 option still runs
Stage 3 in the interactive session.

**Headless command.** `build_dispatch_argv` in `scripts/persona_config.py` builds
`claude -p --model <id> <effort> <permission flags>` with no flag that limits slash commands, MCP
servers or tools. `hooks/session-start` injects the `using-superpowers` skill into every session,
including headless ones, although that skill tells subagents to ignore it.

## 4 Alternatives Considered and Decision

Three ways to stop the orchestrator's context from accumulating were considered.

| Approach | Saving on orchestration | Cost |
|---|---|---|
| A. Runner drives Stages 2 and 3; an LLM is consulted only at decision points | Largest: coordination, waiting and gating cost no tokens | Runner has seen little real use and needs hardening; a decision step must be added |
| B. Relay of headless orchestrator legs, each exiting at a context ceiling or checkpoint | About 60 to 70% | Still pays tokens for every coordination step; needs a new supervisor |
| C. Manual new session at every gate | Similar to B | Five to eight human actions per epic; AUTO MODE is lost |

**Decision (Role 1.0, 2026-12-01): approach A.** The runner becomes the default driver of AUTO
MODE and gains a bounded LLM decision step for failures outside its script. Interactive
orchestration remains as a documented manual mode.

Two further decisions by Role 1.0 on the same day:

- The decision step may not change task scope. Scope changes always stop for Role 1.0. A standing
  authorization for pinned tests, offered as an option, was not selected.
- Epic `gate4_throughput` is not released yet. This epic is developed on top of the local `main`.

## 5 Component Design

Seven components. Each is independently testable and has one owner file set.

### C1 Token report

A new script `scripts/token_report.py`, exposed as `d3nexus token-report`, reads Claude Code
transcripts and produces a per-epic report.

- **Input**: `--epic <slug>`, optional `--projects-dir` (default: the active profile's
  `projects/` directory), optional `--session <id>` (repeatable) and `--since` / `--until`.
- **Attribution**, in this order:
  1. a session whose project directory is the epic worktree or one of its slots is a headless
     session of that epic; its role comes from the dispatch log (`--task`, `--persona`) when one
     exists, otherwise `worktree`;
  2. a session in the primary checkout whose tool inputs name `--epic <slug>` is an orchestrator
     session of that epic;
  3. a session named with `--session` is attributed as given.
  The time window defaults to the epic's first and last records in `.devtool/GATE_LEDGER.md`.
- **Output**: `.devtool/epic/<epic_dir>/token_report.json` with, per role and in total: sessions,
  calls, cache-read, cache-write, input and output tokens, mean and peak context, and the median
  first-call context of headless sessions. A one-screen text summary is printed.
- The report holds counts only. No transcript text is copied.
- Transcripts of other CLIs (`agy`, `codex`, `kiro`) are out of scope; the report states which
  dispatches it could not see.

The baseline of [section 3](#3-evidence) is committed in the epic directory as the first report,
so later epics have a number to compare against.

### C2 Runner as the default AUTO MODE driver

- `lifecycle_runner.py` gains three flags:
  - `--detach`: start the run in its own session and process group, write its pid and log path
    to `.devtool/state/<epic>.runner.json`, and return at once;
  - `--wait [--timeout <seconds>]`: block until the detached run exits or halts, then print the
    final block (at most 40 lines) and exit with the run's status; on timeout print one line and
    exit with a distinct code so the caller can re-arm;
  - `--status`: print at most 15 lines from the pipeline state and heartbeat, and exit.
- Gate 2 option 1 (`Triển khai (tự động)`) changes meaning: the session records Gate 2, starts
  the runner with `--detach`, arms `--wait` in the background, and stops. It is woken by the
  waiter. It then presents either the Gate 5 report (`AWAITING_FINISH`) or the pending decision
  (`HALTED`).
- The runner is Role 2.2. The interactive session holds no orchestration role while the runner
  owns the epic; `orchestration-roles.md` and CRITICAL_RULES sections 5 and 8 are updated to say
  so.
- Interactive orchestration stays available as manual mode for runtimes that cannot run the
  runner. Its procedure moves out of `SKILL.md` (see C5).
- A second runner for the same epic refuses to start while `.runner.json` names a live pid.

### C3 Decision step for incidents

Today a failure outside the named circuit breakers ends the run. The runner instead records an
incident and asks a fresh, read-only Role 2.1 session what to do.

- **Incident record**: kind (`task_blocked`, `gate_failed`, `no_verdict`, `unparseable_summary`,
  `scope_violation`, `process_error`), step, task, attempt number, evidence paths and the last 25
  log lines. Appended to `.devtool/epic/<epic_dir>/incidents.jsonl`.
- **Never routed to the decision step**: the existing circuit breakers, `MODEL_UNAVAILABLE`,
  quota, low-quota and disk stops. They halt as today.
- **Resolver dispatch**: persona `ai_architect_reviewer`, read-only, with a brief built from a
  template in `skills/dev-lifecycle/references/`. The brief contains the incident record, the
  task's `Allowed files` and the closed action set.
- **Closed action set** returned as one fenced JSON block:

  | Action | Meaning | Runner behaviour |
  |---|---|---|
  | `RETRY` | The failure is not caused by the candidate | Re-run the step once with a fresh worker |
  | `DIAGNOSE_FIX` | The cause must be established or fixed inside the epic's files | Dispatch a Role 2.3 fixer with the resolver's brief, scope-check its commit, then re-run the step |
  | `WAIT_HOST` | The host is too busy for a trustworthy run | Wait, bounded, until load and foreign test jobs fall below thresholds, then re-run the step |
  | `ESCALATE` | A human decision is needed | Record a pending decision with the resolver's options and halt |

- **Guards enforced by the runner, not by the model**:
  - an unknown action or an unparseable answer is `ESCALATE`;
  - one resolver pass per incident; the same step failing again after the action is `ESCALATE`;
  - `incident_policy.max_incidents_per_epic` (default 6) caps the total; the next one is
    `ESCALATE`;
  - a fixer commit that touches a file outside the files the epic branch already changed, plus
    new files under the HLD's integration test roots, is `ESCALATE`; the commit is left in place
    for Role 1.0 to judge;
  - the resolver cannot edit task contracts. Any change to `Allowed files`, Verification rows or
    protected paths is `ESCALATE`.
- Every incident and its outcome is listed in the Gate 5 report.
- `incident_policy` lives in `scripts/personas.default.json` next to `checkpoint_policy` and is
  resolved through the same layered configuration.

### C4 Lean headless sessions

- **Measure first.** A new script runs `claude -p` with a fixed one-line prompt across a matrix
  of flag sets in a scratch directory and records the first-call context of each from the CLI's
  JSON output. The matrix covers: no change; no slash commands; strict empty MCP configuration; a
  restricted tool list; the session-start hook silenced; and combinations. The result is an
  evidence file in the epic directory.
- **Apply the best set that keeps workers functional.** A candidate that removes the worker's
  ability to load the kit skills its brief names is excluded.
- The chosen flags are configuration, not code: a `headless_flags` list per CLI in
  `scripts/personas.default.json`, appended by `build_dispatch_argv`. An empty list restores
  today's command.
- `hooks/session-start` emits nothing when the dispatcher marks the session as headless through
  an environment variable set in the child's environment.
- Only the `claude` CLI is changed. `agy`, `codex` and `kiro` commands are untouched.

### C5 Skill mass reduction

Text moves verbatim into `references/`; nothing is rewritten. Process order, HARD-GATE blocks and
frontmatter stay in `SKILL.md`.

| File | Today | Target |
|---|---|---|
| `skills/task-observer/SKILL.md` | 31,799 bytes | at most 6,144 bytes |
| `skills/dev-implementation/SKILL.md` | 36,374 bytes | at most 20,480 bytes |
| `skills/subagent-driven-development/SKILL.md` | 38,538 bytes | at most 20,480 bytes |

- `task-observer`: the always-loaded core keeps the observe, log and flush rules and the file
  format. Id allocation, archival, parked status, surfacing and the deferral argument move to its
  existing `references/`. The skill is vendored under CC BY 4.0; the change is recorded as a
  modification in its README.
- `dev-implementation`: with C2 the skill's main path is entry-point detection, starting the
  runner and Phase 4. The manual orchestration procedure (Phase 2 waves, pool commands, review
  routing) moves to `references/manual-orchestration.md`, read only in manual mode.
- `subagent-driven-development`: prompt templates and worked examples move to `references/`.
- New caps are pinned by one test. Existing caps are kept or tightened, never raised.
- Every test that asserts a moved phrase is retargeted to the reference file in the same task. It
  is found by searching tests for the asserted text, not for the file name.

### C6 Lean tool output

- `scripts/resume_context.py` with no mode flag prints the compact summary. The current full
  output moves behind `--full`. `--compact` stays as an accepted alias.
- State-writing invocations (`--state`, `--gate`, `--checkpoint`, `--pending-decision`,
  `--clear-decision`) print exactly one line on success.
- Skills and rules that tell the agent to run `resume_context.py` once at startup keep working:
  the compact summary is what they ask the agent to condense anyway.
- Callers that parse the full output are enumerated in Stage 2 and switched to `--full`.

### C7 Documentation and rules

- `dev-lifecycle/SKILL.md`, `dev-implementation/SKILL.md`, `references/autonomous-mode.md`,
  `references/orchestration-roles.md`, `references/governance-checklists.md` and
  `docs/lifecycles.en.md` describe the runner-first AUTO MODE, the decision step and manual mode.
- `rules/CRITICAL_RULES.md` sections 5 and 8 are updated within the existing 8,192-byte and
  1,000-word caps. Text that does not fit moves to `governance-checklists.md`.
- A Red Flag forbids polling a background job with repeated short waits.
- `RELEASE_NOTES.md` gains the entry for this epic.

## 6 Data Flow and Error Handling

```mermaid
flowchart TD
    G2["Gate 2: Role 1.0 chooses AUTO MODE"] --> START["Session starts runner with --detach and arms --wait"]
    START --> STOP["Session stops calling tools"]
    START --> RUN["Runner executes next step"]
    RUN --> OK{"Step succeeded?"}
    OK -->|yes| DONE{"More steps?"}
    DONE -->|yes| RUN
    DONE -->|no| FIN["AWAITING_FINISH: final report and token report"]
    OK -->|"no: breaker, model, quota or disk stop"| HALT["HALTED with pending decision"]
    OK -->|"no: other failure"| INC["Record incident"]
    INC --> BUD{"Budget left and first failure of this step?"}
    BUD -->|no| HALT
    BUD -->|yes| RES["Fresh read-only Role 2.1 resolver"]
    RES --> ACT{"Action"}
    ACT -->|RETRY| RUN
    ACT -->|WAIT_HOST| WAIT["Bounded wait for a calm host"]
    WAIT --> RUN
    ACT -->|DIAGNOSE_FIX| FIX["Role 2.3 fixer, then scope check"]
    FIX -->|"in scope"| RUN
    FIX -->|"out of scope"| HALT
    ACT -->|"ESCALATE or unreadable answer"| HALT
    FIN --> WAKE["--wait returns: session wakes"]
    HALT --> WAKE
    WAKE --> HUMAN["Session presents Gate 5 or the decision to Role 1.0"]
```

Error handling:

- **Runner dies** (crash, reboot): `.runner.json` names a dead pid. `--wait` reports it as a
  process error; `--resume` continues from `.devtool/state/<epic>.pipeline.json` as today.
- **Waiter times out** before the run ends: it prints one line and exits with its timeout code;
  the session re-arms it. This is one model call per timeout period, not a polling loop.
- **Resolver unavailable** (model or quota): handled as `MODEL_UNAVAILABLE` or `QUOTA_LOW`, which
  halt. There is no fallback model.
- **Token report cannot find transcripts**: it writes a report with zero sessions and a reason,
  and exits 0. A missing report never blocks a gate.
- **Headless flag rejected by an older CLI**: the dispatcher's existing model-unavailable path
  reports the CLI error. Clearing `headless_flags` restores the previous command.

## 7 Testing Strategy and Acceptance Criteria

Tier C integration tests live under `tests/` and carry their scenario identifiers. Tests call
production code directly and use stub dispatchers only for the model processes.

- **C1**: a fixture `projects/` tree with orchestrator, worker and unrelated sessions. Assertions:
  totals and per-role numbers equal hand-computed values; duplicate message ids are counted once;
  a session outside the time window is excluded; an empty tree yields a zero report with a reason.
- **C2**: `--detach` returns while a stub run is still alive and writes `.runner.json`; `--wait`
  returns the final block on finish and on halt, and the timeout code on timeout; a second
  runner refuses to start; `--status` prints at most 15 lines. A fixture epic runs from
  `principal_review` to `AWAITING_FINISH` with a stub dispatcher and no interactive input.
- **C3**: parametrized over the four actions and the guards: unknown action, unreadable answer,
  second failure of the same step, exhausted budget, fixer commit out of scope. Breakers and
  model, quota and disk stops never reach the resolver. `incidents.jsonl` holds one record per
  incident with its outcome.
- **C4**: `build_dispatch_argv` appends the configured flags for `claude` only; an empty list
  reproduces today's argv exactly; the hook prints an empty object when the headless marker is
  set and its normal payload otherwise. The measurement script is exercised with a stub CLI.
- **C5**: one test pins the three new byte caps and the existing caps; link and anchor checks of
  `scripts/verify.sh` pass; each retargeted phrase test still asserts the same text.
- **C6**: default output equals the compact output and is under 2,500 bytes on the fixture;
  `--full` reproduces the previous sections; each state-writing mode prints one line.
- **C7**: text tests on the four skill and rule files; the CRITICAL_RULES caps hold.

Acceptance criteria for the epic:

1. Gate 4 passes with profile `epic` on the final commit.
2. The token report reproduces the `gate4_throughput` baseline within 1% of the figures in
   [section 3](#3-evidence).
3. The fixture epic completes under the runner with zero interactive calls between Gate 2 and
   `AWAITING_FINISH`.
4. Measured, reported at Gate 5: first-call context of a headless Claude worker on the reference
   host, with the matrix as evidence. Target: at most 30K. A shortfall is reported with the
   per-flag breakdown; it does not fail the epic.
5. Reported at Gate 5, measured on the next real epic: G1. This epic cannot measure its own
   saving, because the runner it changes cannot drive its own implementation.

## 8 Dependencies Risks and Scope Boundaries

**Dependencies**

- Builds on the local `main` that contains `gate4_throughput` (merge `be65de4d`), not yet
  released. The Pre-Review Gate order of that epic is the order the runner follows.
- Component order: C1, then C6 and C5 (independent of each other), C4, C2, C3, then C7 and
  acceptance. C2 and C3 change the same runner file and must be sequential.

**Risks**

| Risk | Mitigation |
|---|---|
| The runner has seen little real use; defaulting to it may surface defects mid-epic | Fixture epic end-to-end test in this epic; manual mode stays documented; the first real epic under the runner is a Gate 5 item |
| The resolver makes a wrong call that nobody notices | Closed action set, one pass per incident, epic-wide budget, scope check, every incident listed at Gate 5 |
| A detached runner keeps running after the session is closed and nobody watches it | `.runner.json` pid and log, `--status`, the tasks dashboard, pending decisions on every halt |
| Moving skill text breaks tests that assert phrases | Stage 2 enumerates those tests by asserted text and puts them in the task's allowed files |
| `rules/CRITICAL_RULES.md` is exactly at its byte cap | Rule edits are net-zero or move text to `governance-checklists.md` |
| A headless flag removes something a worker needs | Measurement matrix first; candidates that drop skill loading are excluded; flags are configuration and can be cleared |
| The report covers only Claude Code transcripts | Stated in the report; dispatches through other CLIs are listed as not measured |
| `task-observer` diverges from its upstream | Verbatim moves only; the modification is recorded in its README as the licence requires |

**Out of scope**

- Per-repository Gate 4 plans for `D3Nexus`, `lyrics-sync`, `nexus`, `android_digital_wallet` and
  `ios_digital_wallet`.
- Changing models, personas or review round limits.
- Token accounting for `agy`, `codex` and `kiro`.
- Letting the decision step change task scope.
- Releasing the plugin.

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
- **Status**: In Progress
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
headless sessions together read 85 M, and each of them started at about 48K tokens before reading
its brief. The source spec holds the full measurements.

The spec planned to remove the orchestration cost by making `lifecycle_runner.py` the default
driver. Running this epic's own Stage 3 under that runner on 2026-12-02 showed that it cannot
drive a real epic yet (`[SE-12]`). Role 1.0 therefore split the work: this epic delivers the
measurement and the fixed-overhead savings, and the runner-first AUTO MODE moves to a follow-up
epic designed from the defects found.

## Goals and Non-Goals

### Goals

- **G3**: the first call of a headless Claude worker carries at most 30K tokens of context,
  measured on the reference host and reported at Gate 5.
- **G4**: token cost is read from a per-epic token report produced by the kit, not estimated.
- **G5**: no quality gate is weakened.
- **G6**: the text loaded unconditionally or on every lifecycle entry shrinks: two skills are cut
  to fixed byte caps and the default context summary to under 2,500 bytes.

### Non-Goals

- Runner-first AUTO MODE, the detached runner commands and the incident decision step (spec goals
  G1 and G2; `[SE-12]`).
- Per-repository Gate 4 plans for the consumer repositories.
- Changing models, personas or review round limits.
- Token accounting for `agy`, `codex` and `kiro`.
- Splitting `skills/dev-implementation/SKILL.md` (`[SE-01]`).
- Releasing the plugin.

## Architecture and Technical Design

```mermaid
flowchart TD
    DISP["dev_config.py dispatch or runner"] --> POOL["agy_dispatch.run_on_pool"]
    POOL -->|"claude"| DIRECT["_dispatch_direct_non_pool: argv plus headless_flags, D3NEXUS_HEADLESS=1"]
    DIRECT --> HOOK["hooks/session-start prints an empty object"]
    DIRECT --> WORKER["Headless worker: first call about 29K instead of 48K"]
    POOL --> LEDGER["append_dispatch_record: dispatch_<slug>.jsonl"]
    WORKER --> STORE["Claude Code transcript store"]
    SESSION["Interactive session"] --> STORE
    STORE --> REPORT["token_report.py --epic <slug>"]
    LEDGER --> REPORT
    GATES["GATE_LEDGER.md window"] --> REPORT
    REPORT --> OUT["token_report.json and a one-line summary"]
    SESSION --> RC["resume_context.py: compact by default, --full on request"]
```

Design points:

- **Measure first.** The token report and the dispatch ledger land in the first wave, so later
  changes and the follow-up epic can be compared against the same numbers.
- **One hook for every dispatch.** `run_on_pool` is the function all dispatches pass through, and
  `_dispatch_direct_non_pool` is where every Claude command is built, so the ledger and the
  headless flags each need one change.
- **Fixed overhead is configuration.** Headless flags live in `personas.default.json`; clearing
  the list restores today's command.
- **Text moves, it is not rewritten.** Skill sections move verbatim into `references/`, and the
  compact context summary already exists; only the default changes.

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
  - Slimmed skills: `skills/task-observer/SKILL.md`,
    `skills/subagent-driven-development/SKILL.md` and their `references/`.
  - User guidance: `skills/dev-lifecycle/references/governance-checklists.md` (Token Economy
    Tools section), `skills/resume-context/SKILL.md`, `RELEASE_NOTES.md`.
- **Runtime files** (git-ignored, primary checkout):
  `.devtool/logs/dispatch_<safe_slug>.jsonl`, one line per dispatch.
- **Host measurements**: taken at design time (`[SE-08]`) and repeated by the Gate 4 verifier for
  the Gate 5 report; they are not committed.
- **Prompt to maintain**: "Read the Module Contracts table of
  `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`, then the test file named in
  the Boundary Matrix for the component you are changing. Do not change a JSON key or a flag name
  without updating both."

## Module Contracts and CLI Interfaces

| Interface | Contract |
|---|---|
| `scripts/token_report.py --epic <slug> [--root <repo>] [--projects-dir <dir>] [--session <id>]... [--since <iso>] [--until <iso>] [--out <path>]` | Writes the report JSON (default `<root>/.devtool/epic/<epic_dir>/token_report.json`) and prints a text summary. Exit 0 whenever a report is written, 2 on a usage error (including a `--session` value containing a path separator). `--projects-dir` defaults to `$CLAUDE_CONFIG_DIR/projects`, else `~/.claude/projects` |
| Token report JSON | Top-level keys exactly `schema_version` (1), `epic`, `window` (`since`, `until`), `totals`, `roles` (`orchestrator`, `headless`), `personas`, `not_measured`, `skipped_lines`, `reason` (`null` or `"no_transcripts"`). A counter block holds `sessions`, `calls`, `cache_read_tokens`, `cache_write_tokens`, `input_tokens`, `output_tokens`, `mean_context`, `peak_context`; `roles.headless` adds `first_call_context_median`. Context of a call is the sum of its three input counters; calls are de-duplicated by `message.id` |
| Session attribution | By the transcript's `cwd` field. `<root>/.worktrees/<epic_dir>` or `<root>/.worktrees/<epic_dir>-slot-<n>`: headless. `<root>` with a tool input matching `--epic[ =]['"]?<slug>` not followed by a slug character: orchestrator. A `--session` id: orchestrator unless its `cwd` is a worktree of the epic |
| Report window | Calls are counted one by one: a call counts when its own timestamp lies inside the window, and a session counts when at least one of its calls does. The default window runs from the first to the last `GATE_LEDGER.md` record of the epic (`-` and `_` in the slug cell are treated as equal); `--since` and `--until` override a bound. Timestamps are parsed to aware datetimes (`Z` or an offset, with or without microseconds), never compared as strings. `--session` ids are attributed regardless of the window, but their calls are still filtered by it when a bound is given explicitly |
| `_state_envelope.append_dispatch_record(root, epic, record) -> None` | Appends one JSON line to `<primary root>/.devtool/logs/dispatch_<safe_slug>.jsonl`. No-op when `epic` is empty or `is_kit_telemetry_suppressed` is true for that `.devtool`. Never raises |
| Dispatch record | Keys `ts_start`, `ts_end`, `epic`, `task`, `slot`, `persona`, `cli`, `mode`, `cwd`, `status`, `exit_code`. Written by `run_on_pool` after every dispatch whose `owner` is a mapping with an `epic` |
| `scripts/resume_context.py` (no mode flag) | Prints the compact summary and keeps the side effects of the previous default (legacy migration, window title sync). `--compact` is an alias; `--full` prints the previous full output; `--full` with `--compact` exits 2 |
| `resume_context.py --state`, `--gate`, `--checkpoint`, `--pending-decision`, `--clear-decision` | Exit 0 and exactly one stdout line on success, also when `--role` is given |
| `persona_config.build_dispatch_argv(binding, mode, headless_flags=None) -> list[str]` | For `cli == "claude"` the flags are appended after the permission flags. `None` or an empty sequence yields today's argv. Other CLIs ignore the argument |
| `persona_config.resolve_headless_flags(cli, project_root, real_home=None) -> list[str]` | Layered lookup of `headless_flags[cli]` with the same precedence as the other persona settings; missing key means `[]` |
| `D3NEXUS_HEADLESS=1` | Set in the child environment of every direct dispatch. `hooks/session-start` prints `{}` and exits 0 when it is set |
| `scripts/measure_headless_baseline.py [--cli <path>] [--cwd <dir>] --out <file>` | Runs each candidate flag set once with a fixed prompt and `--output-format json`, records `first_call_context`, `eligible` and `error` per candidate and `selected`. Candidates in fixed order: `baseline`, `mcp_off`, `tools`, `mcp_off_tools`, `no_slash_commands`, `bare`; the last two are measured and never eligible. The prompt goes on stdin because `--tools` is variadic. Selection: eligible candidate with the lowest context, ties to the later candidate in that order. Exit 1 when no candidate could be measured |
| `headless_flags` in `personas.default.json` | `{"claude": ["--strict-mcp-config", "--tools", "Bash,Read,Edit,Write,Glob,Grep,Skill"]}`, the `mcp_off_tools` candidate (`[SE-08]`). `headless_flags` joins `_ALLOWED_TOP_KEYS` in `persona_config.py` |

## Impact Analysis

- **Check 1** (`check_code_impact.py --base-ref main`): clean against `main`, no bridge contracts.
- **Tests that read `skills/dev-implementation/SKILL.md` as text**: more than 30 files. Its split
  is deferred (`[SE-01]`) and the file is not edited in this epic.
- **Tests that read the slimmed skills**: 3 files for `task-observer` and 7 for
  `subagent-driven-development`. Eight are in the allowed files of Task 03 and are retargeted only
  where an asserted phrase moved; `tests/test_fpg_governance_text.py` is read-only, so the text it
  asserts stays in `SKILL.md`.
- **`build_dispatch_argv` call sites**: `agy_dispatch.py` (2), `dev_config.py`,
  `resume_context.py` and `lifecycle_runner.py` (2). Only the direct-dispatch site and the two
  sites that print an argv for humans pass the resolved flags.
- **Always-loaded files**: `rules/CRITICAL_RULES.md` (8,192 of 8,192 bytes),
  `skills/dev-lifecycle/SKILL.md` (2,498 of 2,500 words) and
  `skills/dev-implementation/SKILL.md` (4,395 of 4,500 words) are not edited; Task 05 asserts
  their caps.
- **Suite registry**: `scripts/verify.sh` lists every test file and a test enforces it. Task 01
  registers all five planned files in one edit (`[SE-06]`), so no later task touches the registry.
- **Files that fail `ruff format --check` on the base commit**: `scripts/dev_config.py` and
  `scripts/test_resume_context.py`. The tasks that touch them omit them from the format check and
  do not reformat them.
- **Downstream callers of `resume_context.py` default output**: `scripts/test_resume_context.py`,
  `tests/test_fpg_checkpoint_and_briefs.py` and `skills/resume-context/SKILL.md`.

## Shared Contract Impact

None — self-contained feature. This repository has no `shared-contracts/` directory.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/check_quality.json, .devtool/epic/lifecycle_token_economy/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lifecycle-token-economy.xml tests/test_lte_token_report.py tests/test_lte_lean_output.py tests/test_lte_skill_mass.py tests/test_lte_headless_flags.py tests/test_lte_docs_and_rules.py -> build/test-results/lifecycle-token-economy.xml

| Boundary | Proven by |
|---|---|
| Transcript store to report; dispatch to ledger | `tests/test_lte_token_report.py` |
| `resume_context.py` output modes | `tests/test_lte_lean_output.py` |
| Skill files, their references and size caps | `tests/test_lte_skill_mass.py` |
| Argv builder, hook, measurement script | `tests/test_lte_headless_flags.py` |
| User guidance and the caps of always-loaded files | `tests/test_lte_docs_and_rules.py` |

## Verification Environment

- **Data isolation**: every test builds its repositories, projects trees, state files and logs
  under pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null` and a fixed author identity. No test
  starts a model CLI.
- **Forbidden live stores**: the real `.devtool/` of this checkout and of its primary repository,
  the real `~/.claude/projects`, and any consumer repository.
- **Read-only use of the real checkout**: text tests read skill, rule and hook files of the
  repository root; `bash scripts/verify.sh --static-only --quiet` may run against it.
- **Required `Needs` variables**: none. No task has a `MEASURE` row (`[SE-08]`); the two host
  measurements run outside the task contracts.

## Comprehensive BDD Scenario Coverage

The adversarial suite is in [bdd_scenarios.md](bdd_scenarios.md): 27 scenarios with prefix `LTE`
across the `HP`, `EC`, `ST`, `AR` and `FR` dimensions, each proven by one integration test under
`tests/`.

## Rollout Strategy and Mitigation

- **Order**: Tasks 01, 02 and 03 have no blockers. Task 04 follows Tasks 01 and 02 (shared files).
  Task 05 documents the result and runs the whole suite.
- **Stage 3 of this epic** runs in a fresh interactive session (Role 1.0 decision of 2026-12-02),
  not under the runner.
- **Backward compatibility**: `resume_context.py --full` restores the previous output; an empty
  `headless_flags` list restores the previous command; the ledger is git-ignored and inert.
- **Follow-up epic**: runner-first AUTO MODE, with the defect list of `[SE-12]` as its input and
  this epic's token report as its measuring stick.
- **Rollback**: revert the epic merge commit; delete `.devtool/logs/dispatch_*.jsonl`.

## Kanban Tasks Breakdown

- **Wave 1 (parallel, disjoint files)**:
  - [Task 01](task_01_token_report_and_dispatch_ledger.md)
  - [Task 02](task_02_lean_tool_output.md)
- **Wave 2 (no blockers)**:
  - [Task 03](task_03_skill_mass_reduction.md)
- **Wave 3 (blocked by Tasks 01 and 02)**:
  - [Task 04](task_04_lean_headless_sessions.md)
- **Wave 4 (blocked by Tasks 03 and 04)**:
  - [Task 05](task_05_docs_and_acceptance.md)

## Spec Errata

- **[SE-01] `dev-implementation` is not split in this epic**: (spec section 5 C5) more than 30
  test files assert its text. The 20,480-byte target is dropped and the file is not edited.
- **[SE-02] Superseded by `[SE-12]`**: (spec section 5 C3) the incident journal location belongs to
  the follow-up epic.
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
- **[SE-06] One task registers all test files**: (spec section 7) Task 01 adds the five planned
  files to the `scripts/verify.sh` registry; the scheduler skips entries whose file does not
  exist yet, so parallel tasks never edit the registry.
- **[SE-07] Superseded by `[SE-12]`**: (spec section 5 C3) incident kinds belong to the follow-up
  epic.
- **[SE-08] Host measurements are taken at design time and at Gate 5, not by task rows**: (spec
  sections 5 C1, 5 C4 and 7) a `MEASURE` row would need the real transcript store or a real model
  CLI inside a worker. Instead the flag matrix was measured on 2026-12-01 (Claude Code 2.1.311,
  `claude-sonnet-5-5`, repository root as working directory, first-call context in tokens):
  `baseline` 48,166; `mcp_off` 45,721; `tools` 28,722; `mcp_off_tools` 28,722;
  `no_slash_commands` 37,073; `mcp_off_tools` with slash commands disabled 17,627. The shipped
  default is `mcp_off_tools`, which already meets G3. The Gate 4 verifier re-runs
  `measure_headless_baseline.py` and `token_report.py --epic gate4_throughput` on the reference
  host and the numbers go into the Gate 5 report; nothing host-specific is committed.
- **[SE-09] Superseded by `[SE-12]`**: (spec section 5 C2) the runner's review commands, the
  review runner seam and the test hook belong to the follow-up epic.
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
- **[SE-12] Runner-first AUTO MODE moves to a follow-up epic**: (spec goals G1 and G2, components
  C2, C3 and the runner part of C7; Role 1.0 decision of 2026-12-02) this epic's Stage 3 was
  started under the existing `lifecycle_runner.py` and stopped after 17 minutes. Defects found:
  both `run_external_review.py run` commands omit the required `--base` and the principal step
  ignores the result; the worker prompt is a short instruction, not the `task-implementer` brief,
  so workers never run `run_task_checks.py`, tick the Definition of Done or return the JSON
  summary, and the done gate refuses; a failed task resets and removes its slot, which destroyed
  a complete Task 01 implementation; reviewer output is not saved; the runner neither creates the
  epic worktree nor can run principal review beside a dirty primary checkout. The former Tasks 05
  (runner detach, wait and status), 06 (incident decision step), 07 (runner documents) and 08
  (end-to-end acceptance) and 24 scenarios are removed from this epic. Observations 2122 and 2123
  hold the evidence.

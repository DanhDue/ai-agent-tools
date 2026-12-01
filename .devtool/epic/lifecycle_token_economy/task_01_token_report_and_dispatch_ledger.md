---
id: "task_01_token_report_and_dispatch_ledger"
status: "done"
priority: "high"
assignee: null
epic: "lifecycle_token_economy"
dueDate: null
created: "2026-12-02T01:00:00+07:00"
modified: "2026-12-01T18:48:27Z"
completedAt: "2026-12-01T18:48:27Z"
labels: ["tooling", "telemetry", "measurement"]
order: "a01"
review_tier: "full"
---

# Task 01: Token Report and Dispatch Ledger

Epic: [lifecycle_token_economy](lifecycle_token_economy.md)

## Requirement Analysis

The kit cannot say what an epic costs in tokens. Add `scripts/token_report.py`, exposed as `d3nexus token-report`,
which reads Claude Code transcripts and writes a per-epic report by role, and add a dispatch ledger
so the report can name the persona of each headless session and list the dispatches it could not
measure (`[SE-03]`, `[SE-04]`). Register all five test files of this epic in the
`scripts/verify.sh` suite registry in this task (`[SE-06]`).

## Files

Allowed files:
- `scripts/token_report.py` (new)
- `bin/d3nexus`
- `scripts/agy_dispatch.py`
- `scripts/_state_envelope.py`
- `scripts/verify.sh`
- `tests/test_lte_token_report.py` (new)

Read-only context:
- `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`
- `.devtool/epic/lifecycle_token_economy/bdd_scenarios.md`
- `tests/test_fpg_agy_dispatch.py`
- `tests/test_g4t_telemetry_guard.py`
- `tests/test_g4t_verify_flags.py`
- `.devtool/GATE_LEDGER.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Every transcript line carries `cwd`, `timestamp` and `sessionId`, so attribution is exact without
  decoding the project directory name.
- `run_on_pool` is the one function every dispatch passes through, for both the `dev_config.py
  dispatch` command and the runner, so one hook there covers all dispatches.
- The ledger write must never change a dispatch result: recording is best-effort telemetry.
- Pre-registering test files is safe because the scheduler skips entries whose file does not exist,
  and the completeness test only requires every tracked test file to be registered exactly once.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/token_report.py` (new): `main`, `build_report`.
  - `bin/d3nexus` (57 lines): the `SUBCOMMANDS` mapping (`L11-L31`).
  - `scripts/agy_dispatch.py` (823 lines): `DispatchResult` (`L104-L112`), `_dispatch_direct_non_pool` (`L413-L484`),
    `run_on_pool` (`L661-L823`).
  - `scripts/_state_envelope.py` (1342 lines): `is_kit_telemetry_suppressed` (`L321-L334`), `_append_epic_event_stream`
    (`L549-L567`); add new `append_dispatch_record`.
  - `scripts/verify.sh`: the `SUITES` list, section 34 (`L569-L577`); add section 35.
  - `tests/test_lte_token_report.py` (new): Tier C1 tests for the eleven covered scenarios.
- **Downstream Callers**: `scripts/dev_config.py` (`_run_dispatch`), `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`ModelDispatcher._dispatch_via_pool`);
  suites `tests/test_fpg_agy_dispatch.py`, `tests/test_fpg_set_provider_model_profile.py`,
  `tests/test_awso_subprocess_env_isolation.py`, `tests/test_g4t_telemetry_guard.py`,
  `tests/test_rsdh_state_envelope.py`, `tests/test_g4t_verify_flags.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of the new report and ledger code.

### BDD SCENARIOS

Covers: LTE-HP-01, LTE-HP-02, LTE-EC-01, LTE-EC-02, LTE-EC-03, LTE-EC-12, LTE-EC-13, LTE-AR-01, LTE-AR-02, LTE-FR-01, LTE-FR-02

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

Scenario: [LTE-FR-01] [Tier C - Integration] A missing or damaged transcript store yields a report, not an error
Given a "--projects-dir" path that does not exist
When the token report runs for epic "demo"
Then the exit code is 0, totals.sessions is 0 and "reason" equals "no_transcripts"
And given instead a projects tree with one matching session holding two assistant lines and one line that is not JSON, totals.calls is 2 and "skipped_lines" is 1

Scenario: [LTE-FR-02] [Tier C - Integration] A session id that is a path is rejected
Given a projects tree
When the token report runs with "--epic demo --session ../other/s-1"
Then the exit code is 2, stderr contains "invalid session id" and no report file is written
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_token_report.py::TestLteTokenReport_Integration::test_lte_hp_01_report_totals_by_role` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_token_report.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_agy_dispatch.py tests/test_fpg_set_provider_model_profile.py tests/test_awso_subprocess_env_isolation.py tests/test_g4t_telemetry_guard.py tests/test_rsdh_state_envelope.py tests/test_g4t_verify_flags.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/token_report.py scripts/agy_dispatch.py && ruff format --check scripts/token_report.py scripts/agy_dispatch.py scripts/_state_envelope.py tests/test_lte_token_report.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/token_report.py scripts/agy_dispatch.py tests/test_lte_token_report.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_token_report.py --junitxml=build/test-results/lte_task_01.xml` | exit 0; results build/test-results/lte_task_01.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (transcript format, Claude Code 2.1.311)**: a session is one file
  `<projects dir>/<project dir>/<session id>.jsonl`. Each line is a JSON object with top-level
  `timestamp` (ISO 8601 with `Z`), `cwd`, `sessionId` and `message`. An assistant line has
  `message.role == "assistant"`, `message.id` and `message.usage` with integer `input_tokens`,
  `cache_read_input_tokens`, `cache_creation_input_tokens` and `output_tokens`. Tool calls appear in
  `message.content` as items with `type == "tool_use"` and an `input` object.
- **Source (`scripts/agy_dispatch.py` `L661-L690`)**: `run_on_pool(binding, mode, *, prompt_file, cwd, log, owner, real_home=None, extra_env=None, ..., timeout_seconds=None) -> DispatchResult`;
  `owner` is a mapping (`epic`, `task`, `slot`) or a string. A binding whose `cli` is not `"agy"`
  returns through `_dispatch_direct_non_pool`. `DispatchResult` has `status`, `profile_used`,
  `attempts`, `exit_code`, `reason`, `report`. `PersonaBinding` has `persona`, `cli`, `model_id`.
- **Source (`scripts/_state_envelope.py` `L321-L334`)**: `is_kit_telemetry_suppressed(devtool_dir, env=None) -> bool`.
- **Source (`bin/d3nexus` `L11-L31`)**: `SUBCOMMANDS` maps a subcommand name to a script path
  relative to the kit root.
- **Source (`scripts/verify.sh` `L569-L577`, `L579-L583`)**: each registry entry is
  `("<section>", "pytest", "<path>", <weight>, <quick>)`; `active_suites` keeps only entries whose
  path exists.
- **New contract — CLI**: `python3 scripts/token_report.py --epic <slug> [--root <repo>] [--projects-dir <dir>] [--session <id>]... [--since <iso>] [--until <iso>] [--out <path>]`.
  `--root` defaults to the current directory. `--projects-dir` defaults to
  `$CLAUDE_CONFIG_DIR/projects` when that variable is set, else `~/.claude/projects`. The epic
  directory is `<root>/.devtool/epic/<slug>`; `--out` defaults to `token_report.json` inside it and
  the directory is created when missing. Exit 0 whenever a report is written. Exit 2, with
  "invalid session id" on stderr and no report written, when a `--session` value contains `/`,
  `\` or `..`.
- **New contract — report JSON**: top-level keys exactly `schema_version` (1), `epic`, `window`
  (`since`, `until` as ISO strings or `null`), `totals`, `roles`, `personas`, `not_measured`,
  `skipped_lines`, `reason`. A counter block has `sessions`, `calls`, `cache_read_tokens`,
  `cache_write_tokens`, `input_tokens`, `output_tokens`, `mean_context`, `peak_context`
  (`mean_context` is the integer mean over calls, 0 when there are none). `roles` has
  `orchestrator` and `headless`; `roles.headless` also has `first_call_context_median` (integer
  median over sessions of the context of each session's first call). `personas` maps a persona
  name, or `unattributed`, to a counter block over headless sessions. `not_measured` is a list of
  `{"cli", "persona", "dispatches"}` for ledger records whose `cli` is not `"claude"`, sorted by
  `cli` then `persona`. `reason` is `"no_transcripts"` when the projects directory is missing or no
  session was attributed, else `null`.
- **New contract — counting**: the context of a call is `input_tokens + cache_read_input_tokens +
  cache_creation_input_tokens`; `cache_write_tokens` sums `cache_creation_input_tokens`. Within one
  session a `message.id` is counted once (first occurrence). A line that is not valid JSON is
  skipped and counted in `skipped_lines`.
- **New contract — attribution**: by the `cwd` of a session's first line that has one.
  `<root>/.worktrees/<slug>` or `<root>/.worktrees/<slug>-slot-<digits>` (exact match after
  resolving): headless. `<root>` itself, when any tool input string of the session matches the
  regular expression `--epic[ =]['"]?<slug>(?![A-Za-z0-9_-])`: orchestrator. A `--session` id is
  attributed wherever its file is found: headless when its `cwd` is one of the epic's worktrees,
  otherwise orchestrator. No other session is attributed.
- **New contract — window**: calls are filtered one by one. A call counts when its own timestamp
  lies inside the window; a session counts, and is listed, when at least one of its calls does.
  The default window runs from the first to the last record for the epic in
  `<root>/.devtool/GATE_LEDGER.md` (rows whose second cell equals the slug after treating `-` and
  `_` as the same character; the first cell is the timestamp). `--since` and `--until` each
  override one bound. With no ledger record and no override the window is open. Every timestamp,
  from the ledger (`+00:00` offset with microseconds) and from transcripts (`Z` suffix), is parsed
  into an aware `datetime` before comparison; strings are never compared. A `--session` id is
  attributed even when the window would exclude all of its calls; its calls are filtered only by
  bounds given explicitly on the command line.
- **New contract — shared sessions**: a session whose tool inputs name two epics is attributed to
  both. The report does not split it beyond the window; this is stated in the script's help text.
- **New contract — personas**: a headless session gets the `persona` of the ledger record with the
  same resolved `cwd` whose `ts_start <= first timestamp <= ts_end`; with no such record it is
  `unattributed`.
- **New contract — ledger**: `append_dispatch_record(root: Path, epic: str | None, record: Mapping[str, Any]) -> None`
  in `scripts/_state_envelope.py` appends one compact JSON line to `<primary root>/.devtool/logs/dispatch_<safe_slug>.jsonl`,
  using the same slug sanitising and primary-root resolution as the event stream. It returns
  without writing when `epic` is empty or `is_kit_telemetry_suppressed` is true for that
  `.devtool`, and it catches `OSError` and `ValueError` so it never raises.
- **New contract — ledger hook**: in `run_on_pool`, record the start time on entry and, on every
  return path, when `owner` is a mapping with a non-empty `epic`, call `append_dispatch_record`
  with `ts_start`, `ts_end` (ISO 8601 UTC), `epic`, `task`, `slot` (from `owner`, `null` when
  absent), `persona`, `cli`, `mode`, `cwd` (resolved string), `status` and `exit_code` (from the
  `DispatchResult`). The returned `DispatchResult` is unchanged.
- **New contract — subcommand**: add `"token-report": "scripts/token_report.py"` to `SUBCOMMANDS`, keeping the
  mapping sorted. `bin/d3nexus` is not reformatted.
- **New contract — suite registry**: append after section 34, inside `SUITES`:

  ```text
      # 35. Lifecycle Token Economy suites
      ("35", "pytest", "tests/test_lte_token_report.py", 15, False),
      ("35", "pytest", "tests/test_lte_lean_output.py", 15, False),
      ("35", "pytest", "tests/test_lte_skill_mass.py", 15, False),
      ("35", "pytest", "tests/test_lte_headless_flags.py", 15, False),
      ("35", "pytest", "tests/test_lte_docs_and_rules.py", 15, False),
  ```

  No other line of `scripts/verify.sh` changes.
- **New contract — summary text**: stdout ends with one line
  `Token report: sessions=<n> calls=<n> cache_read=<n> mean_context=<n> peak_context=<n>` built
  from `totals`.
- **New contract — tests**: every test is a method of the named `_Integration` class and its
  docstring starts with its bracketed scenario ID. Everything is built under `tmp_path` with
  `GIT_CONFIG_GLOBAL=/dev/null`; production modules are loaded by path under a private name so a
  patch cannot leak to other suites; no test starts a model CLI or reads the real
  `~/.claude/projects`.

## Definition of Done

- [x] The report totals a fixture projects tree by role with the exact counters of LTE-HP-01 (V2, V5) — exit 0, 28 passed
- [x] Duplicate message ids, the per-call time window, quoted and prefix-named epics, explicit sessions and damaged stores behave as specified (V2, V5) — exit 0, 28 passed
- [x] Every dispatch with an epic owner appends one ledger record; the report names personas and lists non-Claude dispatches (V2, V5) — exit 0, 28 passed
- [x] The ledger never writes into the kit under a test harness and never changes a dispatch result (V2, V3, V5) — exit 0, 28 passed; V3 101 passed
- [x] `d3nexus token-report` resolves to the new script and all five test files are registered once (V3, V4) — V3 exit 0, 101 passed; V4 exit 0, verify.sh --static-only PASS
- [x] Dispatch, state envelope and registry suites pass (V3) — exit 0, 101 passed
- [x] `ruff`, `ruff format --check`, `mypy` and the static verify sections pass (V4) — exit 0, PASS — safe to publish

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [lifecycle_token_economy.md](lifecycle_token_economy.md)
- Rollback: revert `scripts/agy_dispatch.py`, `scripts/_state_envelope.py`, `bin/d3nexus` and `scripts/verify.sh`; delete `scripts/token_report.py` and `tests/test_lte_token_report.py`.

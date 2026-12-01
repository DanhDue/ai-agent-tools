---
id: "task_04_lean_headless_sessions"
status: "done"
priority: "high"
assignee: null
epic: "lifecycle_token_economy"
dueDate: null
created: "2026-12-02T01:00:00+07:00"
modified: "2026-12-01T18:58:44Z"
completedAt: "2026-12-01T18:58:44Z"
labels: ["architecture", "dispatch", "token-economy"]
order: "a04"
review_tier: "full"
---

# Task 04: Lean Headless Sessions

Epic: [lifecycle_token_economy](lifecycle_token_economy.md)

## Requirement Analysis

Every headless Claude worker starts at about 48K tokens before it reads its brief. The design-time
measurement (`[SE-08]`) shows that restricting the built-in tools and skipping MCP servers brings
the first call to 28,722 tokens while skills stay loadable. Make headless flags a configuration
value applied at the single direct-dispatch site, silence the session-start hook for dispatched
sessions, and add the measurement script that produced the numbers so the Gate 4 verifier can
repeat them (`[SE-05]`).

## Files

Allowed files:
- `scripts/persona_config.py`
- `scripts/personas.default.json`
- `scripts/agy_dispatch.py`
- `scripts/dev_config.py`
- `scripts/resume_context.py`
- `hooks/session-start`
- `scripts/measure_headless_baseline.py` (new)
- `tests/test_lte_headless_flags.py` (new)

Read-only context:
- `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`
- `.devtool/epic/lifecycle_token_economy/bdd_scenarios.md`
- `tests/test_agy_effortless_models.py`
- `tests/test_fpg_agy_dispatch.py`
- `tests/test_fpg_persona_config.py`
- `scripts/agy_quota.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- All Claude dispatches, from the CLI command and from the runner, reach
  `_dispatch_direct_non_pool`, so resolving the flags there changes every worker without touching
  the callers.
- The prompt is passed on stdin, so the variadic `--tools` flag cannot swallow it.
- Flags are configuration: an empty list restores today's command without a code change.
- Flag sets that disable skills would save more but break briefs that name kit skills.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/persona_config.py` (1546 lines): `_ALLOWED_TOP_KEYS` (`L76-L91`), `_validate_policy_and_low_quota`
    (`L718-L748`), `_load_layers` (`L769-L777`), `build_dispatch_argv` (`L1298-L1359`),
    `build_dispatch_env` (`L1362-L1378`); add new `resolve_headless_flags`.
  - `scripts/personas.default.json`: top-level keys after `checkpoint_policy` (`L178-L180`).
  - `scripts/agy_dispatch.py` (823 lines): `_dispatch_direct_non_pool` (`L413-L484`).
  - `scripts/dev_config.py` (2578 lines): `cmd_resolve` (`L1560-L1585`).
  - `scripts/resume_context.py` (3597 lines): the brief renderer that prints the dispatch argv (`L2646-L2650`).
  - `hooks/session-start` (81 lines): `emit_nothing` and the guards before the payload is built (`L28-L32`).
  - `scripts/measure_headless_baseline.py` (new), `tests/test_lte_headless_flags.py` (new).
- **Downstream Callers**: `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`_dispatch_persona`, the probe in `run`) calls
  `build_dispatch_argv(binding, mode)` without flags and is unchanged; suites
  `tests/test_agy_effortless_models.py`, `tests/test_fpg_agy_dispatch.py`,
  `tests/test_fpg_persona_config.py`, `tests/test_fpg_dispatch_and_quota.py`,
  `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_urc_dev_config_cli.py`,
  `tests/test_awso_subprocess_env_isolation.py`, `tests/test_token_throttling_acceptance.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of the new flag resolution and selection code.

### BDD SCENARIOS

Covers: LTE-HP-06, LTE-HP-07, LTE-EC-05, LTE-EC-06, LTE-EC-11, LTE-AR-03, LTE-FR-07

```gherkin
Scenario: [LTE-HP-06] [Tier C - Integration] Configured headless flags are appended to the Claude command
Given a "claude" binding with model "m" and effort "high", and headless flags ["--strict-mcp-config", "--tools", "Bash,Read"]
When build_dispatch_argv(binding, "write", headless_flags=flags) and build_dispatch_argv(binding, "read-only", headless_flags=flags) run
Then the first result equals ["claude", "-p", "--model", "m", "--effort", "high", "--dangerously-skip-permissions", "--strict-mcp-config", "--tools", "Bash,Read"]
And the second equals ["claude", "-p", "--model", "m", "--effort", "high", "--permission-mode", "plan", "--strict-mcp-config", "--tools", "Bash,Read"]

Scenario: [LTE-HP-07] [Tier C - Integration] The session-start hook is silent for a headless dispatch
Given the environment variable D3NEXUS_HEADLESS set to "1"
When "bash hooks/session-start" runs with an empty stdin
Then the exit code is 0 and stdout parses as the JSON object {}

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

Scenario: [LTE-AR-03] [Tier C - Integration] The session-start hook is unchanged for interactive sessions
Given the environment variable D3NEXUS_HEADLESS unset
When "bash hooks/session-start" runs with an empty stdin
Then stdout parses as JSON whose text contains "using-superpowers"

Scenario: [LTE-FR-07] [Tier C - Integration] A flag set the CLI rejects is recorded and never selected
Given a stub CLI that exits 2 for candidate "mcp_off_tools" and reports 31000 for "mcp_off" and 49000 for "baseline"
When the measurement script runs
Then "mcp_off_tools" has "eligible" false and an "error" string, and "selected" equals "mcp_off"
And with a stub CLI that exits 2 for every candidate the script exits 1 and "selected" is null
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_headless_flags.py::TestLteHeadlessFlags_Integration::test_lte_hp_06_configured_flags_are_appended_for_claude` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_headless_flags.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_agy_effortless_models.py tests/test_fpg_agy_dispatch.py tests/test_fpg_persona_config.py tests/test_fpg_dispatch_and_quota.py tests/test_fpg_checkpoint_and_briefs.py tests/test_urc_dev_config_cli.py tests/test_awso_subprocess_env_isolation.py tests/test_token_throttling_acceptance.py tests/test_lte_token_report.py tests/test_lte_lean_output.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/persona_config.py scripts/agy_dispatch.py scripts/dev_config.py scripts/resume_context.py scripts/measure_headless_baseline.py && ruff format --check scripts/persona_config.py scripts/agy_dispatch.py scripts/resume_context.py scripts/measure_headless_baseline.py tests/test_lte_headless_flags.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/persona_config.py scripts/agy_dispatch.py scripts/dev_config.py scripts/resume_context.py scripts/measure_headless_baseline.py tests/test_lte_headless_flags.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_headless_flags.py --junitxml=build/test-results/lte_task_04.xml` | exit 0; results build/test-results/lte_task_04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/persona_config.py` `L1298-L1327`)**: `build_dispatch_argv(binding: PersonaBinding, mode: str) -> list[str]`.
  For `cli == "claude"` it returns `["claude", "-p", "--model", model_id, *effort_args, *perm_flags]`
  where `effort_args` is `[]` for effort `"none"` and `perm_flags` is
  `["--permission-mode", "plan"]` for `"read-only"` and `["--dangerously-skip-permissions"]` for
  `"write"`.
- **Source (`scripts/persona_config.py` `L76-L91`)**: `_ALLOWED_TOP_KEYS` is the whitelist of top-level configuration
  keys; an unknown key is rejected.
- **Source (`scripts/agy_dispatch.py` `L426-L432`)**: `_dispatch_direct_non_pool` builds
  `base_argv = _pc.build_dispatch_argv(binding, mode)`, then `base_env`, `_isolate_launch_env` and
  `launch_env = _pc.build_dispatch_env(argv, base_env)`, and passes the prompt as `stdin_text`.
- **Source (`hooks/session-start` `L28-L30`)**: `emit_nothing() { printf '{}\n'; exit 0; }` is already used
  when the skill file is missing.
- **Source (design-time measurement, `[SE-08]`)**: Claude Code 2.1.311 accepts
  `--strict-mcp-config`, `--tools <tools...>` (variadic), `--disable-slash-commands` and `--bare`.
  First-call context: no flags 48,166; `--strict-mcp-config` 45,721;
  `--tools Bash,Read,Edit,Write,Glob,Grep,Skill` 28,722; both 28,722. `--bare` exits 1 with "Not
  logged in" under an OAuth login.
- **Source (`scripts/dev_config.py` and `scripts/persona_config.py` are not uniformly formatted)**: `ruff format --check scripts/dev_config.py` fails
  on the base commit, so the TIER-B format check omits that file. Do not reformat it.
- **New contract — builder**: `build_dispatch_argv(binding, mode, headless_flags: Sequence[str] | None = None) -> list[str]`.
  For `cli == "claude"` the result is the previous list followed by `list(headless_flags or [])`.
  For every other CLI the argument is ignored.
- **New contract — configuration**: add `"headless_flags"` to `_ALLOWED_TOP_KEYS`. `headless_flags` must be an object mapping a CLI name to a list of strings;
  any other shape raises `PersonaConfigError`. In `scripts/personas.default.json` add
  `"headless_flags": {"claude": ["--strict-mcp-config", "--tools", "Bash,Read,Edit,Write,Glob,Grep,Skill"]}`
  after `checkpoint_policy`.
- **New contract — resolution**: `resolve_headless_flags(cli: str, project_root: Path, real_home: Path | str | None = None) -> list[str]`
  returns `headless_flags[cli]` from the layered configuration with the same precedence as the
  other top-level settings (a higher layer replaces the whole list for that CLI); a missing key or
  CLI yields `[]`.
- **Source (`scripts/agy_dispatch.py` `L413-L425`, `L689-L722`)**: `_dispatch_direct_non_pool` has no `real_home`
  parameter today, and `run_on_pool` calls it from two sites, the first of them before it
  resolves `real_home`.
- **New contract — dispatch site**: add the keyword parameter
  `real_home: Path | str | None = None` to `_dispatch_direct_non_pool` and forward the caller's
  `real_home` argument unchanged from both `run_on_pool` call sites. `_dispatch_direct_non_pool`
  passes `headless_flags=_pc.resolve_headless_flags(binding.cli, <project root of cwd_path>, real_home)`
  when `binding.cli == "claude"`, and sets `D3NEXUS_HEADLESS` to `"1"` in the launch environment
  for every CLI. The project root is the git top level of `cwd_path`, falling back to `cwd_path`.
  A test with an isolated `real_home` must never read the host's `~/.d3nexus/personas.json`.
- **New contract — printed argv**: `cmd_resolve` in `scripts/dev_config.py` and the brief renderer in `scripts/resume_context.py` pass
  the resolved flags too, so the argv shown to a human equals the argv that is run.
- **New contract — hook**: directly after the `emit_nothing` definition add
  `[ "${D3NEXUS_HEADLESS:-}" = "1" ] && emit_nothing`. Nothing else in the hook changes.
- **New contract — measurement script**:
  `python3 scripts/measure_headless_baseline.py [--cli <path>] [--cwd <dir>] [--model <id>] --out <file>`. Candidates in this
  fixed order: `baseline` (no flags), `mcp_off` (`--strict-mcp-config`), `tools`
  (`--tools Bash,Read,Edit,Write,Glob,Grep,Skill`), `mcp_off_tools` (both), `no_slash_commands`
  (`--disable-slash-commands`), `bare` (`--bare`). Each runs
  `<cli> -p --model <id> --permission-mode plan --output-format json <flags>` once with the prompt
  "Reply with the single word OK." on stdin and a 120-second timeout. `first_call_context` is the
  sum of `usage.input_tokens`, `usage.cache_read_input_tokens` and
  `usage.cache_creation_input_tokens` of the JSON result. A non-zero exit, unparseable output or
  `is_error` true records `error` (a string) and `eligible` false. `no_slash_commands` and `bare`
  are never eligible. The output JSON has `candidates` (a list of
  `{"name", "flags", "first_call_context", "eligible", "error"}`) and `selected` (the eligible
  candidate with the lowest context, ties to the later candidate, or `null`). Exit 1 when
  `selected` is `null`, else 0. `--cli` defaults to `claude`, `--model` to `claude-sonnet-5-5`.
- **New contract — tests**: every test is a method of the named `_Integration` class and its
  docstring starts with its bracketed scenario ID. Everything is built under `tmp_path` with
  `GIT_CONFIG_GLOBAL=/dev/null`; production modules are loaded by path under a private name so a
  patch cannot leak to other suites; no test starts a model CLI or reads the real
  `~/.claude/projects`. The measurement script is tested with a stub CLI: an executable script under
  `tmp_path` that prints a JSON result chosen by its arguments.

## Definition of Done

- [x] Configured flags follow the permission flags for Claude; an empty list reproduces the previous argv; other CLIs never receive them (V2, V5) — exit 0, 38 passed
- [x] The hook prints an empty JSON object when `D3NEXUS_HEADLESS` is 1 and its normal payload otherwise (V2, V5) — exit 0, 38 passed
- [x] The measurement script selects the cheapest eligible candidate and records rejected flag sets (V2, V5) — exit 0, 38 passed (stub CLI only)
- [x] Dispatch, persona configuration, brief and environment-isolation suites pass (V3) — exit 0
- [x] `ruff`, `ruff format --check`, `mypy` and the static verify sections pass (V4) — exit 0
- [x] First-call context of a headless Claude worker on the reference host, measured with the script (Gate 5) — script verified against a stub CLI (V2, V5: exit 0, 38 passed); the real-host run is the Gate 4 verifier's Gate 5 step and was not run by this task ([SE-08]; design-time `mcp_off_tools` 28,722)

## Dependencies & Blockers

- Blocked by [Task 01](task_01_token_report_and_dispatch_ledger.md) (same dispatch file) and [Task 02](task_02_lean_tool_output.md) (same context script).

## References & Rollback

- Reference HLD: [lifecycle_token_economy.md](lifecycle_token_economy.md)
- Rollback: set `headless_flags.claude` to `[]` in `scripts/personas.default.json` to restore the previous command at once; full rollback reverts the five production files and the hook and deletes `scripts/measure_headless_baseline.py` and `tests/test_lte_headless_flags.py`.

---
id: "task_05_runner_detach_wait_status"
status: "todo"
priority: "high"
assignee: null
epic: "lifecycle_token_economy"
dueDate: null
created: "2026-12-02T01:00:00+07:00"
modified: "2026-12-02T01:00:00+07:00"
completedAt: null
labels: ["architecture", "concurrency", "runner"]
order: "a05"
review_tier: "full"
---

# Task 05: Runner Detach, Wait and Status

Epic: [lifecycle_token_economy](lifecycle_token_economy.md)

## Requirement Analysis

For the runner to own Stages 2 and 3 while the interactive session stays idle, the session must be
able to start it and return at once, be woken when it ends, and ask for a short status. Add
`--detach`, `--wait` and `--status` to `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`. Also make the two review steps runnable and
testable: their `run_external_review.py run` commands omit the required `--base` today, the
principal step ignores a failed run, and neither step can be driven in a temporary repository
(`[SE-09]`). The stage order and the stage decisions are not changed in this task.

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_lte_runner_detach.py` (new)

Read-only context:
- `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`
- `.devtool/epic/lifecycle_token_economy/bdd_scenarios.md`
- `tests/test_lifecycle_runner.py`
- `tests/test_g4t_pre_review_gate.py`
- `scripts/_state_envelope.py`
- `skills/dev-lifecycle/references/autonomous-mode.md`
- `skills/dev-implementation/resources/scripts/run_external_review.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- A stubbed subprocess proves the caller's control flow, not that the command can run. The
  command line between the runner and the review script is a contract and gets its own test,
  which parses it with the review script's real argument parser.
- One writer for the runner file removes the race between the parent recording the pid and a
  child that ends at once.
- An epic takes hours; a background command owned by the session can be killed with it. A run in
  its own session and process group survives, and a small state file makes it observable.
- The waiter turns "is it done yet" into one blocking call, so the session never polls.
- The run writes its own exit code, because the waiter is not its parent and cannot reap it.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (4560 lines): `_tail_lines` (`L261-L268`), `LifecycleRunner.__init__`
    (`L773-L796`), `state_file` and `load_or_init_state` (`L1251-L1268`), `save_state`
    (`L1269-L1286`), `run` (`L1312-L1426`), `_run_package_epic_revise` (`L2416-L2453`),
    `evaluate_circuit_breakers` (`L2454-L2502`), `step_principal_review` (`L2523-L2652`),
    `_resolve_kit_script` (`L4016-L4022`), `step_cross_model_review` (`L4128-L4311`), `main`
    (`L4436-L4560`).
  - `tests/test_lte_runner_detach.py` (new): Tier C1 tests for the ten covered scenarios.
- **Downstream Callers**: `skills/dev-lifecycle/SKILL.md` and `references/autonomous-mode.md`
  (documented in Task 07); suites `tests/test_lifecycle_runner.py`,
  `tests/test_g4t_pre_review_gate.py`, `tests/test_fpg_runner_personas.py`,
  `tests/test_trc_runner_and_acceptance.py`, `tests/test_urc_lifecycle_runner_review_config.py`,
  `tests/test_gfhs_fast_path_and_runner.py`.
- **Cross-Platform Bridges**: none. POSIX only (`os.setsid`), as the rest of the runner.
- **Target Coverage Threshold**: 100% of the three new command paths.

### BDD SCENARIOS

Covers: LTE-HP-08, LTE-HP-09, LTE-EC-07, LTE-EC-08, LTE-ST-01, LTE-ST-02, LTE-AR-08, LTE-AR-09, LTE-FR-06, LTE-FR-09

```gherkin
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

Scenario: [LTE-AR-08] [Tier C - Integration] The detached run does not share the caller's session
Given a detached run started by a short-lived caller process
When the caller has exited
Then os.getsid(pid) for the run differs from the caller's session id
And os.kill(pid, 0) still succeeds

Scenario: [LTE-AR-09] [Tier C - Integration] Every review command the runner builds is accepted by the review script's own parser
Given a fixture epic, a runner configured with base branch "main" and a recording review runner
When step_principal_review and step_cross_model_review each run one round
Then every recorded command line whose script is "run_external_review.py" parses without error with that script's own argument parser
And each recorded "run" command contains "--base" followed by "main"

Scenario: [LTE-FR-06] [Tier C - Integration] Waiting without a recorded run is a usage error
Given a fixture repository with no "demo.runner.json"
When "lifecycle_runner.py --epic demo --root repo --wait" runs
Then it exits 2 and stderr contains "no detached run recorded"

Scenario: [LTE-FR-09] [Tier C - Integration] A principal review run that could not complete is a failure, while a completed review with findings still goes to triage
Given a fixture epic and a stub review runner that returns exit code 2 with stderr "error: boom" for the "run" command
When step_principal_review runs
Then it returns False and state.last_error contains "principal review run exited 2"
And the stub review runner received no "triage" command and no packaging command was run
And given instead a stub review runner that returns exit code 1 for the "run" command and a triage output with the action "AUTO_FIX_ELIGIBLE", the stub receives the "triage" command and state.last_error does not contain "principal review run exited"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_runner_detach.py::TestLteRunnerDetach_Integration::test_lte_hp_08_detach_returns_at_once_and_records_the_run` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_runner_detach.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_g4t_pre_review_gate.py tests/test_fpg_runner_personas.py tests/test_trc_runner_and_acceptance.py tests/test_urc_lifecycle_runner_review_config.py tests/test_gfhs_fast_path_and_runner.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py && ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_lte_runner_detach.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_lte_runner_detach.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_runner_detach.py --junitxml=build/test-results/lte_task_05.xml` | exit 0; results build/test-results/lte_task_05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L4436-L4560`)**: `main(argv=None) -> int` builds an `argparse` parser with
  `--epic` (required), `--resume`, `--config`, `--root`, `--reset-stage`, `--confirm-fixes`,
  `--reject-fixes`, `--base`, model overrides, `--max-rounds` and `--dry-run`, constructs a
  `LifecycleRunner` and returns `runner.run(...)`.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L1251-L1286`)**: the pipeline state lives at
  `<root>/.devtool/state/<epic>.pipeline.json`; `PipelineState` carries `active_stage`,
  `halt_reason` and `last_error`; stage values are the lower-case `StageName` values
  (`initialized`, `principal_review`, `awaiting_principal_confirmation`, `implementation`,
  `cross_model_review`, `awaiting_finish`, `completed`, `halted`).
- **Source (`scripts/_state_envelope.py`)**: the event stream uses `<root>/.devtool/logs/events_<safe_slug>.jsonl`;
  `.devtool/logs/` and `.devtool/state/` are git-ignored.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L2523-L2560`)**: `step_principal_review` builds
  `[sys.executable, <review script>, "run", "--kind", "principal", "--epic-dir", <slug>, "--auto-quota", "--max-rounds", <n>]`
  (plus `--provider-priority`), runs it with `subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, check=False)`,
  ignores the result and runs `triage`. The review script path is `self.root / "skills" / ...`.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L4128-L4190`)**: `step_cross_model_review` builds the same `run` command
  with `--kind code`, checks `returncode`, then runs `triage`.
- **Source (`run_external_review.py`)**: the `run` subcommand requires `--base`; without it the
  script exits 2 with "the following arguments are required: --base". A `run` that completes
  returns 0 when the review has no blocking finding and 1 when it has Critical or Important
  findings; it returns 2 when the review did not complete. Its parser is built by a
  function in that module and can parse a list of arguments without running a review.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L4016-L4022`, `L304`)**: `_resolve_kit_script(rel_path)` returns
  `self.root / rel_path` when that file exists and `KIT_ROOT / rel_path` otherwise;
  `RunnerConfig.base_branch` defaults to `"main"` and is set from `--base`.
- **New contract — review runner**: `LifecycleRunner.__init__` sets
  `self.review_runner: Callable[[list[str], Path], subprocess.CompletedProcess[str]]` to a default
  that returns `subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=False)`,
  looking `subprocess.run` up through the module at call time so tests that patch it keep
  working. Every `run_external_review.py` invocation in `step_principal_review` and
  `step_cross_model_review` (`run`, `triage`, `check`) goes through `self.review_runner`.
- **New contract — review commands**: both `run` commands gain `"--base", self.config.base_branch`.
  In `step_principal_review`, return codes 0 and 1 both mean a completed review and continue to
  `triage` exactly as today, so findings keep their existing remediation path. Any other return
  code sets `state.last_error` to `principal review run exited <rc>: <last 25 lines of its
  output>`, saves the state and returns `False` before any `triage` or packaging command. The code
  step's existing check is kept.
- **New contract — kit scripts**: `step_principal_review`, `evaluate_circuit_breakers` and
  `_run_package_epic_revise` obtain script paths from `_resolve_kit_script(<relative path>)`
  instead of joining `self.root` with `skills/...`.
- **New contract — test hook**: in the detached child only, when both `PYTEST_CURRENT_TEST` and
  `D3NEXUS_RUNNER_TEST_HOOK` are set, load the Python file the second names and call its
  `configure(runner)` after the `LifecycleRunner` is built and before `run()`. With
  `PYTEST_CURRENT_TEST` unset the variable is ignored. The hook is not mentioned in `--help`.
- **New contract — files**: runner file `<root>/.devtool/state/<epic>.runner.json` with `pid`
  (integer), `log` (absolute path), `started_at` (ISO 8601 UTC) and `argv` (the child's argument
  list), plus `exit_code` (integer) and `finished_at` once the run has ended. Lock file
  `<root>/.devtool/state/<epic>.runner.lock`. Log file
  `<root>/.devtool/logs/runner_<safe_slug>.log`, appended. The runner file is written atomically
  (temporary file and rename) and only by the child.
- **New contract — liveness**: a pid is alive when `os.kill(pid, 0)` succeeds or raises
  `PermissionError`; it is not running when the call raises `ProcessLookupError` or when the pid
  is not a positive integer.
- **New contract — `--detach`**: valid with every run flag. Take an exclusive `fcntl.flock` on
  the lock file. If the runner file names a live pid, print "runner already running (pid <pid>)"
  to stderr and return 3 without touching the runner file. Otherwise remove a stale runner file
  and start
  `[sys.executable, <this script>, <the same arguments without --detach>, "--detached-child"]`
  with `start_new_session=True`, stdin from `os.devnull`, stdout and stderr appended to the log.
  Wait, at most 10 seconds, until the runner file names the child's pid, then release the lock
  and return 0; if the child ends first without writing the file, return 1 with the log tail on
  stderr. `--detached-child` is an internal flag (hidden from help): the child writes the runner
  file first, with `exit_code` absent, then runs the normal `run()` and, in a `finally` block,
  rewrites the file with `exit_code` and `finished_at`. An exception in `run()` is recorded as
  exit code 1.
- **New contract — `--wait [--timeout <seconds>]`**: with no runner file, print "no detached run
  recorded for epic <slug>" to stderr and return 2. Otherwise poll once per second until the file
  has `exit_code` or the pid is gone. Then print the last 40 lines of the log at most, followed by
  the line `RUNNER_EXIT stage=<active_stage> status=<exit_code>`, and return the exit code. When
  the pid is gone and no `exit_code` was written, the last line is
  `RUNNER_EXIT stage=<active_stage> status=died` and the return value is 1. When `--timeout`
  elapses first, print exactly one line `RUNNER_WAIT_TIMEOUT stage=<active_stage>` and return 124;
  the run is left alone. `active_stage` is read from the pipeline state file, `unknown` when it is
  missing.
- **New contract — `--status`**: prints at most 15 lines and returns 0: `epic: <slug>`,
  `stage: <active_stage>`, `runner: alive (pid <pid>)` or `runner: not running`, `halt_reason`,
  `last_error` (first line only) and `log` when known. It never waits and never modifies a file.
- **New contract — exclusivity**: `--detach`, `--wait` and `--status` are mutually exclusive;
  `--timeout` without `--wait` is an argparse error (exit 2).
- **New contract — unchanged**: the stage order, the triage handling and every stage decision
  keep their behaviour. A run started without the new flags differs from before only in that its
  review commands now carry `--base` and a principal `run` that did not complete fails the step.
- **New contract — tests**: every test is a method of the named `_Integration` class and its
  docstring starts with its bracketed scenario ID. Everything is built under `tmp_path` with
  `GIT_CONFIG_GLOBAL=/dev/null`; production modules are loaded by path under a private name so a
  patch cannot leak to other suites; no test starts a model CLI or reads the real
  `~/.claude/projects`. A test that starts a detached run stops it in teardown (`os.killpg`) and asserts the
  pid is gone. The detached child in tests is the real script; a hook file written under
  `tmp_path` installs a stub dispatcher and a stub review runner. LTE-AR-09 imports
  `run_external_review.py` by path and feeds each recorded command line (without the interpreter
  and script path) to that module's own argument parser.

## Definition of Done

- [ ] `--detach` returns within 5 seconds, writes the runner file and leaves the run alive in its own session (V2, V5)
- [ ] `--wait` prints at most 40 log lines and the `RUNNER_EXIT` line, returns the run's exit code, 124 on timeout, 1 for a dead run and 2 with no recorded run (V2, V5)
- [ ] `--status` prints at most 15 lines with the stage and runner liveness (V2, V5)
- [ ] A second `--detach` refuses with exit 3 while a run is alive and replaces a stale file otherwise (V2, V5)
- [ ] Both review `run` commands carry `--base` and parse with the review script's own parser; a principal run that did not complete (exit code other than 0 or 1) fails the step before triage, and exit code 1 still goes to triage (V2, V5)
- [ ] A fixture epic in a temporary repository runs every stage through the review runner seam and the kit script fallback (V2, V5)
- [ ] Existing runner suites pass unchanged (V3)
- [ ] `ruff`, `ruff format --check`, `mypy` and the static verify sections pass (V4)

## Dependencies & Blockers

- None. Scheduled in Wave 2 beside Task 03 (disjoint files).

## References & Rollback

- Reference HLD: [lifecycle_token_economy.md](lifecycle_token_economy.md)
- Rollback: revert `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` and delete `tests/test_lte_runner_detach.py`; remove any `.devtool/state/*.runner.json` file.

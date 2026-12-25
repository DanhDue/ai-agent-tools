---
id: "task_08_dispatchers"
status: "done"
priority: "high"
assignee: null
epic: "reviewer_isolation"
dueDate: null
created: "2026-12-25T00:00:00Z"
modified: "2026-12-25T21:10:44Z"
completedAt: "2026-12-25T21:10:44Z"
labels: ["feature", "security"]
order: "a08"
review_tier: "full"
---

# Task 08: Read-Only Runs of Kiro Start in the Sandbox

Epic: [reviewer_isolation](../../epic/reviewer_isolation/reviewer_isolation.md)

## Requirement Analysis

Kiro has no read-only mode. The kit asks it in the prompt not to write, and starts it with every permission (Unit 1 of the spec). This task puts the sandbox under each read-only run of Kiro that the kit starts or prints.

1. **Direct dispatcher and lifecycle runner**: both use one function that decides which run is sandboxed.
2. **Printed commands**: `dev_config.py resolve` and the briefs print the command with the sandbox in front (`[SE-04]`).
3. **No fallback**: without a sandbox the run does not start and ends as `model_unavailable`.
4. **Unknown model**: the error texts of Kiro for a model that it lacks also give `model_unavailable` (Unit 6).

## Files

Allowed files:
- `scripts/agy_dispatch.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `scripts/persona_config.py`
- `scripts/dev_config.py`
- `scripts/resume_context.py`
- `tests/test_rvi_dispatch_integration.py` (new)

Read-only context:
- `.devtool/epic/reviewer_isolation/reviewer_isolation.md`
- `.devtool/epic/reviewer_isolation/bdd_scenarios.md`
- `.devtool/epic/reviewer_isolation/2026-12-25-reviewer-isolation-design.md`
- `scripts/reviewer_sandbox.py` (new)
- `scripts/reviewer_sandbox.sb` (new)
- `tests/rvi_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- One function, `read_only_box`, decides for both dispatchers. Only the mode `read-only` and the CLI Kiro go into the sandbox. A worker that writes code must write.
- Claude's read-only runs keep its own plan mode. Its reviews go through the review runner (Task 09).
- A launcher that a test puts in place is not a real start and is left alone.
- `model_unavailable` is the existing status that lets the caller take another provider or stop with a clear reason.
- The pattern for the sandbox is anchored at the start of a line, so that a worker who writes about a sandbox is not mistaken for one without it.
- The rules rest on `LCD-1`: a refused path that Kiro needs shows as an error of the run, and not as a wrong answer.
- The worker never prints, logs or returns the keychain password, an account address or the name of a host profile. It runs no `ag_run`, no `<profile>-cli` alias and no real agent CLI.

## Impact Analysis & Blast Radius

- **Target Files & Symbols** (line numbers at `a731ab5a`; an earlier task may have moved them, the symbol names stay):
  - `scripts/agy_dispatch.py`: the imports of sibling modules (`L67`), two new names before `_dispatch_direct_non_pool` (`L1721`), the call of `_execute_launch` in it (`L1722-L1892`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: `ModelDispatcher._dispatch_direct` (`L1424-L1668`), split into the preparation and the new method `_run_direct`.
  - `scripts/persona_config.py`: `_MODEL_FAILURE_PATTERNS` (`L158-L190`).
  - `scripts/dev_config.py`: the imports of sibling modules (`L66`), `cmd_resolve` (`L1992-L2022`).
  - `scripts/resume_context.py`: a loader behind `_load_persona_config` (`L121`), `emit_handoff_prompt` (`L4007-L4319`, the line that builds `dispatch_argv`).
- **Downstream Callers**: `_dispatch_direct_non_pool` is called by `dispatch` in `agy_dispatch.py`; `ModelDispatcher._dispatch_direct` by the runner; `classify_dispatch_failure` by `agy_dispatch.py`, `lifecycle_runner.py` and `dev_config.py`; `cmd_resolve` by the command line. Suites that name them: the ones in the rows V3 to V5. Suites that run the changed code: `tests/test_fpg_agy_dispatch.py`, `tests/test_dtf_worker_records_integration.py`, `tests/test_dtf_answers_integration.py`, `tests/test_dtf_scope_integration.py`, `tests/test_dtf_end_to_end_integration.py`, `tests/test_lte_headless_flags.py`, `tests/test_dspf_dispatch_supervision_and_telemetry_integration.py`, `tests/test_lifecycle_runner.py`, `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py`, `tests/test_fpg_runner_personas.py`, `scripts/test_resume_context.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_fpg_persona_config.py`, `tests/test_agy_effortless_models.py`, `tests/test_tto_bilingual_and_surgical.py`, `tests/test_fpg_governance_text.py`, `tests/test_dwpc_clean_tree_and_headless_env.py`, `tests/test_lfwh_runner_worktree_and_release_integration.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_dtf_review_fixes_integration.py`, `tests/test_erif_oauth_and_quota_preflight_integration.py`, `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: RVI-HP-10, RVI-AR-09, RVI-FR-09, RVI-FR-10, RVI-FR-11, RVI-FR-15

```gherkin
Scenario: [RVI-HP-10] [Tier C - Integration] a printed read-only command for Kiro starts the sandbox
Given a personal configuration that binds "ai_architect_reviewer" to "kiro-sol", and one that binds it to "claude-opus"
When "dev_config.py resolve ai_architect_reviewer --format argv" runs with "--mode read-only" and with "--mode write", and "resume_context.py --emit-prompt brief --brief-role task-reviewer --epic demo" runs, with each configuration
Then the read-only command for Kiro starts with "python3 <kit>/scripts/reviewer_sandbox.py -- kiro-cli chat", both in the answer and in the brief, and the other commands do not contain "reviewer_sandbox"

Scenario: [RVI-AR-09] [Tier C - Integration] the dispatchers put exactly the read-only runs of Kiro into the sandbox
Given a stub for each of "kiro-cli", "claude" and "codex" that writes a file to its working folder, the direct dispatcher and the direct dispatch of the lifecycle runner
When both dispatch each stub with the mode "read-only" and with the mode "write"
Then the file is missing after the two read-only runs of Kiro and exists after all other runs

Scenario: [RVI-FR-09] [Tier C - Integration] a model that Kiro does not know is a provider problem
Given the error texts "InvalidModelError: no such model", "Error: model gpt-5.6-sol is not available on your plan" and "sandbox unavailable: sandbox-exec is missing", and the test output "AssertionError: item is not available"
When "classify_dispatch_failure" judges each with exit code 1
Then the first three are "model_unavailable", and the last is "task_failure"

Scenario: [RVI-FR-10] [Tier C - Integration] a read-only run of Kiro does not start without the sandbox
Given a host whose sandbox cannot start, because "sandbox-exec" is missing and because the caller is already in a sandbox
When the direct dispatcher and the lifecycle runner dispatch a stub "kiro-cli" with the mode "read-only"
Then each dispatch ends as "model_unavailable", its report contains "sandbox unavailable", the stub has not started, and no option in the help of "dev_config.py dispatch" and of "reviewer_sandbox.py" has "sandbox" or "unsafe" in its name

Scenario: [RVI-FR-11] [Tier C - Integration] a read-only run of Kiro cannot write to the project
Given a stub "kiro-cli" that writes to its working folder, reads "src/app.py" and ".env" there, and prints both results
When the direct dispatcher starts it with the mode "read-only"
Then the working folder is unchanged, the output shows the content of "src/app.py", and it does not show the content of ".env"

Scenario: [RVI-FR-15] [Tier C - Integration] a missing Kiro program is reported by its name
Given a "PATH" without "kiro-cli", and a host whose sandbox can start
When the direct dispatcher and the lifecycle runner dispatch Kiro with the mode "read-only"
Then both runs are "model_unavailable", and the error text of each is "CLI binary 'kiro-cli' not found on PATH"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_dispatch_integration.py::test_rvi_hp_10_a_printed_read_only_command_for_kiro_starts_the_sandbox` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rvi_dispatch_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_agy_dispatch.py tests/test_dtf_worker_records_integration.py tests/test_dtf_answers_integration.py tests/test_dtf_scope_integration.py tests/test_dtf_end_to_end_integration.py tests/test_lte_headless_flags.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py tests/test_fpg_runner_personas.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_resume_context.py tests/test_fpg_checkpoint_and_briefs.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_fpg_dispatch_and_quota.py tests/test_fpg_persona_config.py tests/test_agy_effortless_models.py tests/test_tto_bilingual_and_surgical.py tests/test_fpg_governance_text.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dwpc_clean_tree_and_headless_env.py tests/test_lfwh_runner_worktree_and_release_integration.py tests/test_v142_task_contract_and_dispatch.py tests/test_dtf_review_fixes_integration.py tests/test_erif_oauth_and_quota_preflight_integration.py` | exit 0; contains "passed" | — |
| V7 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V8 | TIER-B | `ruff check scripts/agy_dispatch.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/persona_config.py scripts/dev_config.py scripts/resume_context.py tests/test_rvi_dispatch_integration.py && ruff format --check scripts/persona_config.py scripts/dev_config.py scripts/resume_context.py tests/test_rvi_dispatch_integration.py && mypy --ignore-missing-imports --follow-imports=silent scripts/agy_dispatch.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/persona_config.py scripts/dev_config.py scripts/resume_context.py tests/test_rvi_dispatch_integration.py` | exit 0 | — |
| V9 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rvi-task-08.xml tests/test_rvi_dispatch_integration.py` | exit 0; results build/test-results/rvi-task-08.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract (`scripts/agy_dispatch.py`)**: `_box` is `reviewer_sandbox`, loaded like the other sibling modules; `SandboxUnavailable = _box.SandboxUnavailable`; `read_only_box(mode: str, argv: list[str], env: dict[str, str], launcher: Any = None)` returns `_box.sandboxed(argv, env)` when the mode is `read-only`, no launcher is given and `_box.cli_of(argv[0])` is `kiro`, and `contextlib.nullcontext((argv, env))` otherwise.
- **New contract (`_dispatch_direct_non_pool`)**: each attempt runs `_execute_launch` inside `with read_only_box(mode, argv, launch_env, launcher) as (run_argv, run_env)`. `SandboxUnavailable` gives the return code `1`, no output and the text of the exception as stderr; `classify_dispatch_failure` then says `model_unavailable`.
- **New contract (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: `_dispatch_direct` builds command and environment as today, takes the mode from its context, enters `agy.read_only_box(mode, cmd, launch_env)` and calls the new method `_run_direct(cli, cmd, launch_env, prompt, ctx, direct_log_path) -> tuple[int, str, str]`, which holds the unchanged rest of the method. `SandboxUnavailable` returns `(1, "", <text>)`.
- **New contract (`_MODEL_FAILURE_PATTERNS`)**: three more patterns: `^sandbox unavailable`, `InvalidModelError` and `model [^\n]*is not available`. The flags of the list do not change.
- **New contract (printed commands)**: `cmd_resolve` with `--format argv` prints `shlex.join(printed_command(argv, mode))`, and `emit_handoff_prompt` does the same for `dispatch_argv` with its mode. The JSON answer of `cmd_resolve` keeps the bare command.
- **Source (`scripts/persona_config.py:1593`)**: `build_dispatch_argv(binding, mode, ...)` returns the command with the program first.
- **New contract (tests, direct dispatcher)**: `agy_dispatch._dispatch_direct_non_pool(binding, mode, prompt_text="hi", cwd_path=<folder>, log_path=<file>, extra_env=None, extra_agy_args=[], profile_label=None, launcher=None)` with `PersonaBinding(persona="ai_architect_reviewer", alias="kiro-sol", cli="kiro", model_id="gpt-5.6-sol", effort="high", quota_pool="provider", fallback_alias=None, sources={})`.
- **New contract (tests, lifecycle runner)**: `d = ModelDispatcher(<folder>, real_home=<home>)`, `d._ctx_local.context = {"mode": <mode>, "persona": "ai_architect_reviewer"}` and `d._dispatch_direct("kiro-cli", build_dispatch_argv(binding, <mode>)[1:], "hi")`.
- **New contract (`RVI-FR-10`)**: the missing program is a replaced `SANDBOX_EXEC` with a cleared cache of `unavailable_reason`. The caller inside a sandbox is a child process that the test starts with `/usr/bin/sandbox-exec -p '(version 1)(allow default)'`. The stub writes a file into the folder `Library/Caches/kiro-cli/` of the temporary home when it starts; the rules would let it.
- **New contract (`RVI-FR-11`)**: the stub prints what it reads. The output of the run is in the report of the dispatcher and in its log.
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_rvi_hp_10_...`) and in its docstring (`[RVI-HP-10] [Tier C - Integration] ...`), and each scenario id is on exactly one test function; the cases of a scenario are parametrised or run in a loop inside it. The module under test is imported inside the test function or a fixture, never at the top of the test file, so a missing module or function makes the test fail (exit `1`) and not the collection. Every test sets `REAL_HOME` and `HOME` to a folder under `tmp_path`. No test starts a real agent CLI, reads `~/.d3nexus/` of the host, or opens a keychain. A process that a test starts is ended by that test through its own process id, also when an assertion fails. No test file holds an address outside the reserved domains (`example.com`, `example.net`, `example.org`, `.example`, `.invalid`, `.test`).

## Definition of Done

- [x] The printed read-only command for Kiro starts with the sandbox, in `resolve` and in the brief; the others do not change (V2) - exit 0, 6 passed (HP-10)
- [x] Exactly the read-only runs of Kiro are sandboxed, in both dispatchers (V2) - exit 0, 6 passed (AR-09: 12 runs, file missing only after the 2 read-only Kiro runs)
- [x] The three provider errors are `model_unavailable`, and the failed test is `task_failure` (V2) - exit 0, 6 passed (FR-09)
- [x] Without a sandbox the stub does not start, and no option turns the sandbox off (V2) - exit 0, 6 passed (FR-10: sandbox-exec missing and nested sandbox, stub marker absent)
- [x] A read-only run reads the code, changes nothing and does not see `.env` (V2) - exit 0, 6 passed (FR-11, with a write-mode control run)
- [x] A missing `kiro-cli` is reported by its name in both dispatchers (V2) - exit 0, 6 passed (FR-15)
- [x] The suites of the dispatcher, of the runner and of the briefs pass (V3, V4, V5) - exit 0, V3 124 passed, V4 94 passed, V5 218 passed (V6 and V7 also exit 0)
- [x] The static checks pass on the files of this task (V8) - exit 0, ruff check, ruff format --check and mypy clean
- [x] The six assigned scenarios pass with a fresh JUnit report at `build/test-results/rvi-task-08.xml` (V9) - exit 0, 6 passed, 0 skipped, report written 2026-12-26 03:46

## Dependencies & Blockers

- Blocked by: [Task 06](../../epic/reviewer_isolation/task_06_provider_ready.md)
- Blocked by: [Task 07](../../epic/reviewer_isolation/task_07_sandbox.md)

## References & Rollback

- Reference HLD: [reviewer_isolation.md](../../epic/reviewer_isolation/reviewer_isolation.md)
- Reference BDD: [bdd_scenarios.md](../../epic/reviewer_isolation/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch, after the later tasks that use its modules; no data migration is needed.

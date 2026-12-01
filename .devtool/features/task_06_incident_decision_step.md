---
id: "task_06_incident_decision_step"
status: "todo"
priority: "high"
assignee: null
epic: "lifecycle_token_economy"
dueDate: null
created: "2026-12-02T01:00:00+07:00"
modified: "2026-12-02T01:00:00+07:00"
completedAt: null
labels: ["architecture", "runner", "governance"]
order: "a06"
review_tier: "full"
---

# Task 06: Incident Decision Step

Epic: [lifecycle_token_economy](lifecycle_token_economy.md)

## Requirement Analysis

Any failure outside the runner's named circuit breakers ends the run today. Wrap the stage calls
of `run()` so that such a failure becomes an incident: it is recorded, a fresh read-only Role 2.1
session chooses one of four actions, and deterministic guards in the runner bound what can happen
next (`[SE-02]`, `[SE-07]`). Named stops keep their current behaviour and never reach the
resolver.

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `scripts/persona_config.py`
- `scripts/personas.default.json`
- `skills/dev-lifecycle/references/incident-resolver-brief.md` (new)
- `tests/test_lte_incident_resolver.py` (new)

Read-only context:
- `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`
- `.devtool/epic/lifecycle_token_economy/bdd_scenarios.md`
- `tests/test_lifecycle_runner.py`
- `tests/test_g4t_pre_review_gate.py`
- `tests/test_lte_runner_detach.py`
- `scripts/_state_envelope.py`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `rules/CRITICAL_RULES.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:systematic-debugging` and
  `d3nexus:python-quality-check`.
- Stage methods already persist their progress and support `--resume`, so re-running a stage after
  an action continues from where it failed.
- A named stop is recognised by state (the stage became `halted`, or the step changed
  `halt_reason`), not by matching error text.
- The model only chooses among four actions; budgets, repetition, scope and unreadable answers are
  enforced in Python, so a wrong answer cannot widen scope or loop.
- The journal is a git-ignored runtime file, so recording an incident cannot change a candidate
  tree or invalidate a receipt.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (4560 lines before Task 05): `RunnerConfig.base_branch` (`L304`), `run_gate4`
    (`L3130-L3295`), `_extract_last_fenced_json` (`L149-L162`),
    `_halt_with_decision` (`L884-L916`), `_dispatch_persona` (`L1081-L1250`), `run`
    (`L1312-L1426`), `_resolve_epic_base_ref` (`L2698-L2720`), `_find_task_file`
    (`L1514-L1526`). Task 05 adds lines to `main` only; re-locate symbols by name.
  - `scripts/persona_config.py` (1546 lines before Task 04): `_validate_policy_and_low_quota` (`L718-L748`); add new
    `resolve_incident_policy`.
  - `scripts/personas.default.json` (219 lines): the `checkpoint_policy` block (`L178-L180`); the new `incident_policy`
    object goes after the key Task 04 adds below it.
  - `skills/dev-lifecycle/references/incident-resolver-brief.md` (new): the brief template. `tests/test_lte_incident_resolver.py` (new): Tier C1 tests for the eleven covered
    scenarios.
- **Downstream Callers**: `tests/test_lifecycle_runner.py`, `tests/test_g4t_pre_review_gate.py`,
  `tests/test_fpg_runner_personas.py`, `tests/test_trc_runner_and_acceptance.py`,
  `tests/test_urc_lifecycle_runner_review_config.py`, `tests/test_gfhs_fast_path_and_runner.py`,
  `tests/test_lte_runner_detach.py`, `tests/test_fpg_persona_config.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of the incident path and every guard.

### BDD SCENARIOS

Covers: LTE-HP-10, LTE-HP-11, LTE-EC-09, LTE-EC-10, LTE-ST-03, LTE-ST-04, LTE-AR-04, LTE-AR-05, LTE-FR-03, LTE-FR-04, LTE-FR-05

```gherkin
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
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_incident_resolver.py::TestLteIncidentResolver_Integration::test_lte_hp_10_retry_reruns_the_step_once` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_incident_resolver.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_g4t_pre_review_gate.py tests/test_fpg_runner_personas.py tests/test_trc_runner_and_acceptance.py tests/test_urc_lifecycle_runner_review_config.py tests/test_gfhs_fast_path_and_runner.py tests/test_lte_runner_detach.py tests/test_fpg_persona_config.py tests/test_lte_headless_flags.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/persona_config.py && ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/persona_config.py tests/test_lte_incident_resolver.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/persona_config.py tests/test_lte_incident_resolver.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_incident_resolver.py --junitxml=build/test-results/lte_task_06.xml` | exit 0; results build/test-results/lte_task_06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L1312-L1426`)**: `run()` executes, in order and guarded by
  `state.active_stage`: `step_principal_review()`; `step_implementation()` followed by
  `run_gate4(profile="pr")` (the Pre-Review Gate, returning `(ok, message)`); and
  `step_cross_model_review()`. Each returns a false value on failure and `run()` then returns 1.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L884-L916`)**: `_halt_with_decision(*, halt_reason, checkpoint_event, decision_kind, decision_reason, persona="orchestrator", wave=None, tasks_in_flight=None)`
  writes a checkpoint, records a pending decision, sets `active_stage` to `halted`, sets
  `halt_reason` and `last_error`, and saves the state.
- **Source (failure sites)**: named stops set `halt_reason` (`QUOTA_LOW`, `LOW_QUOTA_STOP`,
  `LOW_DISK_SPACE`, `MODEL_UNAVAILABLE`, `FIX_PLAN_ESCALATE`, `CIRCUIT_BREAKER_HALT (...)`) and the
  stage becomes `halted` or `awaiting_principal_confirmation`. Every other failure sets only
  `state.last_error` (for example "Task execution failed: <task>") and leaves the stage unchanged.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L1081-L1250`)**: `_dispatch_persona(persona, mode, prompt, *, brief_role="", task_id="", ...)`
  resolves a persona binding, builds the argv, dispatches through `self.dispatcher` and returns
  the 4-tuple `(exit_code, stdout, stderr, disp_ok)`; it halts with `MODEL_UNAVAILABLE` or
  `QUOTA_LOW` itself when the dispatch reports those, and then `disp_ok` is `False`.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L3130-L3295`)**: `run_gate4(profile)` dispatches a `gate4-verifier` up to
  `max(4, <code review rounds> + 1)` times and applies its own fast-track fixes between
  attempts. It returns `(True, "Pre-Review Gate PASS")` or `(False, <message>)`; `run()` reads
  only the boolean (`gate4_ok, _ = self.run_gate4(profile="pr")`) and leaves `state.last_error`
  as it was. An incident at the Pre-Review Gate therefore means that those attempts are
  exhausted.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L2698-L2720`, `L304`)**: `_resolve_epic_base_ref` returns the epic branch
  (`epic/<slug>` or `HEAD`), not the base branch; the base branch is `self.config.base_branch`.
- **Source (instance overrides)**: `step_implementation` already checks
  `"_execute_single_task" not in self.__dict__`, so tests replace step methods on the instance.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` `L149-L162`)**: `_extract_last_fenced_json(text) -> dict | None`.
- **New contract — policy**: `incident_policy` in `scripts/personas.default.json`:
  `{"max_incidents_per_epic": 6, "wait_host_max_seconds": 1800, "wait_host_poll_seconds": 15, "host_calm_load_per_cpu": 0.6, "host_calm_samples": 4}`.
  `resolve_incident_policy(project_root, real_home=None) -> dict` in `scripts/persona_config.py` returns the layered
  values with these defaults; a non-object value, a non-integer or negative count, or a
  non-positive load factor raises `PersonaConfigError`. The key was whitelisted by Task 04.
- **New contract — incident detection**: `run()` calls each of the four step sites through one
  helper that looks the step up on the instance at call time (`self.step_principal_review`,
  `self.step_implementation`, `self.run_gate4`, `self.step_cross_model_review`). When
  `run_gate4(profile="pr")` returns a false value without a named stop, the helper stores the
  returned message in `state.last_error` first. Before the call it remembers `state.halt_reason`. An incident exists when the step
  returns a false value, `state.active_stage` is neither `halted` nor
  `awaiting_principal_confirmation`, and `state.halt_reason` is unchanged. Otherwise the existing
  return path is taken untouched. The kind is `principal_review`, `implementation`,
  `pre_review_gate` or `cross_model_review` by call site.
- **New contract — journal**: `<root>/.devtool/logs/incidents_<safe_slug>.jsonl`, one JSON line per
  incident with `ts`, `epic`, `kind`, `fingerprint` (`<kind>:` plus the SHA-256 hex of
  `last_error`), `last_error`, `log_tail` (at most 25 lines), `action`, `rationale` and `outcome`
  (`resolved`, `escalated` or `resolver_unavailable`). A line is appended once, when the incident's
  outcome is known; loading or resuming a run never writes to the journal.
- **New contract — guards before the resolver**, in this order:
  1. the journal already holds `max_incidents_per_epic` lines for the epic: halt
     `INCIDENT_BUDGET_EXHAUSTED`;
  2. the incident's fingerprint equals the fingerprint of the incident whose action was applied
     immediately before this re-run: halt `INCIDENT_REPEATED`, journal action `ESCALATE`.
- **New contract — resolver dispatch**: `resolve_incident` renders `skills/dev-lifecycle/references/incident-resolver-brief.md` with the incident record
  as JSON, the task's `Allowed files` when `last_error` names a task file that `_find_task_file`
  resolves, and the four action names, truncates `log_tail` so the prompt is at most 6,000 bytes,
  and dispatches persona `ai_architect_reviewer` in `read-only` mode through `_dispatch_persona`,
  unpacking all four return values. If `disp_ok` is `False` and the run is halted (model or
  quota), the journal line has `action` null and outcome `resolver_unavailable` and the halt
  reason set by `_dispatch_persona` is kept.
- **New contract — answer**: the last fenced JSON block of the output. `action` must be one of
  `RETRY`, `DIAGNOSE_FIX`, `WAIT_HOST`, `ESCALATE`; `DIAGNOSE_FIX` needs a non-empty string
  `fixer_brief`; `ESCALATE` needs `options`, a list of 2 to 4 strings. Anything else, including no
  JSON block, is treated as `ESCALATE` with halt reason `INCIDENT_ESCALATED`.
- **New contract — actions**:
  - `RETRY`: call the same step once more.
  - `WAIT_HOST`: read the 1-minute load (`os.getloadavg()[0]`, injectable) every
    `wait_host_poll_seconds` until `host_calm_samples` consecutive readings are below
    `host_calm_load_per_cpu * cpu_count` or `wait_host_max_seconds` have passed (clock
    injectable), then call the same step once more. `cpu_count` is injectable and defaults to
    `os.cpu_count() or 1`.
  - `DIAGNOSE_FIX`: in the epic worktree, remember `HEAD` and compute the epic-changed files as
    `git diff --name-only <self.config.base_branch>...<remembered HEAD>`. Dispatch persona
    `programmer` in `write` mode with a prompt that contains `fixer_brief` verbatim plus the fixed
    lines "Change only files this epic branch already changed, or add new test files under the
    integration test roots. Commit as `[<EPIC>] Fix <what>` with no trailer lines. Never push.".
    Then read `git diff --name-status <remembered HEAD>..HEAD`. A path is in scope when it is an
    epic-changed file, or when its status is `A` and it lies under one of the HLD's `Integration
    test roots:` (default `tests`). Any other path, including a modified or deleted existing test
    that the epic had not changed, halts `INCIDENT_SCOPE_VIOLATION` with the offending paths in
    the decision text; the commit is not reverted. Otherwise call the same step once more. A
    fixer that makes no commit is in scope.
  - `ESCALATE`: halt `INCIDENT_ESCALATED` with the rationale and the options in the decision text.
- **New contract — after the action**: if the re-run succeeds, the journal outcome is `resolved`
  and `run()` continues with the next step. If it fails, the detection and the guards run again
  (guard 2 catches the same fingerprint).
- **New contract — halts**: the four incident halt reasons go through `_halt_with_decision` with
  `checkpoint_event="subagent_returned"` and `decision_kind="blocker"`.
- **New contract — brief template**: `skills/dev-lifecycle/references/incident-resolver-brief.md` is plain Markdown with a table of contents, the
  placeholders `{incident_json}`, `{allowed_files}` and `{actions}`, the rule that scope
  changes are always `ESCALATE`, and the answer format.
- **New contract — tests**: every test is a method of the named `_Integration` class and its
  docstring starts with its bracketed scenario ID. Everything is built under `tmp_path` with
  `GIT_CONFIG_GLOBAL=/dev/null`; production modules are loaded by path under a private name so a
  patch cannot leak to other suites; no test starts a model CLI or reads the real
  `~/.claude/projects`. Runner tests reuse the stub-dispatcher approach of `tests/test_lifecycle_runner.py`
  and script a step by assigning a callable to the runner instance; the load provider, the clock
  and the cpu count are passed in, never patched globally.

## Definition of Done

- [ ] A non-halting step failure is recorded and resolved by `RETRY`, `WAIT_HOST` or an in-scope `DIAGNOSE_FIX`, and the run continues (V2, V5)
- [ ] A repeated fingerprint, an exhausted budget, an answer outside the action set and an out-of-scope fixer commit each halt with their own reason and a blocker decision (V2, V5)
- [ ] Named stops never reach the resolver; a resolver that cannot run is a model stop with no fallback (V2, V5)
- [ ] The resolver is `ai_architect_reviewer` in read-only mode with a prompt of at most 6000 bytes (V2, V5)
- [ ] Existing runner and persona configuration suites pass (V3)
- [ ] `ruff`, `ruff format --check`, `mypy` and the static verify sections pass (V4)

## Dependencies & Blockers

- Blocked by [Task 04](task_04_lean_headless_sessions.md) (configuration whitelist and files) and [Task 05](task_05_runner_detach_wait_status.md) (same runner file).

## References & Rollback

- Reference HLD: [lifecycle_token_economy.md](lifecycle_token_economy.md)
- Rollback: revert `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `scripts/persona_config.py` and `scripts/personas.default.json`; delete `skills/dev-lifecycle/references/incident-resolver-brief.md` and `tests/test_lte_incident_resolver.py`.

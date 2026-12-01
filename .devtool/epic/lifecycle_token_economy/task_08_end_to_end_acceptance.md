---
id: "task_08_end_to_end_acceptance"
status: "todo"
priority: "high"
assignee: null
epic: "lifecycle_token_economy"
dueDate: null
created: "2026-12-02T01:00:00+07:00"
modified: "2026-12-02T01:00:00+07:00"
completedAt: null
labels: ["acceptance", "integration", "runner"]
order: "a08"
review_tier: "full"
---

# Task 08: End-to-End Acceptance

Epic: [lifecycle_token_economy](lifecycle_token_economy.md)

## Requirement Analysis

Make the final executive report show what the run cost and what went wrong on the way, then prove
the whole path: a fixture epic goes from `principal_review` to `awaiting_finish` under a detached
runner with a stub dispatcher and no interactive input; a named stop wakes the waiter with the
decision to make; and a failure injected mid-run is resolved by the incident step and shows up in
the final report.

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_lte_end_to_end_acceptance.py` (new)

Read-only context:
- `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`
- `.devtool/epic/lifecycle_token_economy/bdd_scenarios.md`
- `tests/test_lifecycle_runner.py`
- `tests/test_lte_runner_detach.py`
- `tests/test_lte_incident_resolver.py`
- `scripts/token_report.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:verification-before-completion`.
- Tasks 05 and 06 test their parts with a runner object in process; only a run started with
  `--detach` and observed with `--wait` proves that the session-facing contract holds end to end.
- The report is the one place the woken session reads, so the incident list and the token line
  belong there.
- If a scenario cannot pass without a production change outside the report method, that is a
  defect of an earlier task: stop and report instead of editing it here.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: `render_final_executive_report` (`L4368-L4435` before Tasks 05 and 06; re-locate
    by name) and `_collect_report_findings` (`L4312-L4366`, read-only).
  - `tests/test_lte_end_to_end_acceptance.py` (new): Tier C1 tests for the three covered scenarios, reusing the fixture-epic and
    stub-dispatcher helpers of `tests/test_lte_runner_detach.py` by import.
- **Downstream Callers**: `tests/test_lifecycle_runner.py`, `tests/test_trc_runner_and_acceptance.py`
  and `tests/test_g4t_pre_review_gate.py` assert parts of the final report; the test file is
  already registered in `scripts/verify.sh` (`[SE-06]`).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: not applicable (tests only).

### BDD SCENARIOS

Covers: LTE-HP-12, LTE-ST-06, LTE-FR-08

```gherkin
Scenario: [LTE-HP-12] [Tier C - Integration] A fixture epic completes under the runner with no interactive input
Given a fixture epic at stage "principal_review", a test hook whose stub dispatcher and stub review runner pass every review, task and gate, and stdin closed
When "lifecycle_runner.py --epic demo --root repo --detach" runs followed by "--wait"
Then the waiter exits 0 with last line "RUNNER_EXIT stage=awaiting_finish status=0"
And the stub recorded no read from stdin and the pipeline state file has active_stage "awaiting_finish"
And the final block contains the line prefix "Incidents: 0" and the line prefix "Token report:"

Scenario: [LTE-ST-06] [Tier C - Integration] A halted run wakes the waiter with the decision to make
Given a fixture epic and a test hook whose stub review runner returns a triage output with the action "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)"
When the run is started with "--detach" and "--wait" runs
Then the waiter exits 1 and its last line equals "RUNNER_EXIT stage=halted status=1"
And the final block contains "CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)"
And the resolver was dispatched 0 times

Scenario: [LTE-FR-08] [Tier C - Integration] An injected failure is resolved inside a full run and reported at the end
Given a fixture epic at stage "principal_review" and a test hook that scripts run_gate4(profile="pr") to return (False, "format check failed") on its first call and (True, "Pre-Review Gate PASS") on its second, with a resolver stub returning DIAGNOSE_FIX and a fixer stub that commits an in-scope change
When the run is started with "--detach" and "--wait" runs
Then the waiter exits 0 with last line "RUNNER_EXIT stage=awaiting_finish status=0"
And the final block contains the line prefix "Incidents: 1" and the text "DIAGNOSE_FIX"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_end_to_end_acceptance.py::TestLteEndToEndAcceptance_Integration::test_lte_hp_12_fixture_epic_completes_under_the_runner` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_end_to_end_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_token_report.py tests/test_lte_lean_output.py tests/test_lte_skill_mass.py tests/test_lte_headless_flags.py tests/test_lte_runner_detach.py tests/test_lte_incident_resolver.py tests/test_lte_docs_and_rules.py tests/test_lifecycle_runner.py tests/test_trc_runner_and_acceptance.py tests/test_g4t_pre_review_gate.py tests/test_g4t_verify_flags.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py && ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_lte_end_to_end_acceptance.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_lte_end_to_end_acceptance.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lifecycle-token-economy.xml tests/test_lte_token_report.py tests/test_lte_lean_output.py tests/test_lte_skill_mass.py tests/test_lte_headless_flags.py tests/test_lte_runner_detach.py tests/test_lte_incident_resolver.py tests/test_lte_docs_and_rules.py tests/test_lte_end_to_end_acceptance.py` | exit 0; results build/test-results/lifecycle-token-economy.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (Task 05)**: `lifecycle_runner.py --epic <slug> --root <repo> --detach` returns 0 once
  the child has written `<repo>/.devtool/state/<slug>.runner.json`; `--wait` prints at most 40 log
  lines and the line `RUNNER_EXIT stage=<stage> status=<code>` and returns the run's exit code. A
  detached run under `PYTEST_CURRENT_TEST` calls `configure(runner)` of the file named by
  `D3NEXUS_RUNNER_TEST_HOOK`; reviews go through `runner.review_runner`.
- **Source (Task 06)**: incidents are journal lines in
  `<root>/.devtool/logs/incidents_<safe_slug>.jsonl` with `kind`, `action` and `outcome`. Incident
  halts and stops raised through `_halt_with_decision` record a pending decision; a circuit
  breaker raised by `evaluate_circuit_breakers` sets the stage to `halted` with a `halt_reason`
  and records none. A Pre-Review Gate incident exists only when `run_gate4(profile="pr")` returns
  a false value, which the hook scripts by assigning a callable to `runner.run_gate4`.
- **Source (Task 01)**: `scripts/token_report.py --epic <slug> --root <repo>` ends its stdout with
  one line starting `Token report:`.
- **New contract — report**: `render_final_executive_report` gains a line `Incidents: <n>`
  followed by one line per journal entry (`- <kind>: <action> -> <outcome>`), and a line starting
  `Token report:` that holds the summary line of `scripts/token_report.py` for the epic, or
  `Token report: unavailable (<reason>)` when the script cannot be run. A failure here never fails
  the report.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: a run that reaches `awaiting_finish` prints the final executive report and
  returns 0; a run that is `halted` prints "Pipeline halted: <halt_reason>" and returns 1.
- **New contract — fixture epic**: a temporary git repository with `.devtool/epic/demo/` holding a
  minimal HLD with a valid Status line, a BDD file and two task files that pass the runner's own
  parsing, on a branch with one commit after the base. Each scenario writes its own hook file
  under `tmp_path`; the hook installs a stub dispatcher and a stub review runner and, for
  LTE-FR-08, the scripted `run_gate4`.
- **New contract — scenarios**: LTE-HP-12 runs with stdin closed and asserts the last line, the
  state file and the two report line prefixes. LTE-ST-06 scripts a review finding that trips
  `CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)` through the stub review runner's triage
  output and asserts exit 1, the last line, the halt text in the final block and that no resolver
  dispatch was recorded. LTE-FR-08 scripts `run_gate4(profile="pr")` to return a false value once,
  a `DIAGNOSE_FIX` answer and an in-scope fixer commit, and asserts exit 0, `Incidents: 1` and the
  text `DIAGNOSE_FIX` in the final block.
- **New contract — scope**: the only production change is in `render_final_executive_report`.
  No document or other test file changes in this task.
- **New contract — tests**: every test is a method of the named `_Integration` class and its
  docstring starts with its bracketed scenario ID. Everything is built under `tmp_path` with
  `GIT_CONFIG_GLOBAL=/dev/null`; production modules are loaded by path under a private name so a
  patch cannot leak to other suites; no test starts a model CLI or reads the real
  `~/.claude/projects`. Every detached run is stopped in teardown and its pid asserted gone.

## Definition of Done

- [ ] The final executive report lists incidents and the token report line and never fails because of them (V2, V5)
- [ ] A fixture epic completes under a detached runner with stdin closed and the waiter reports `awaiting_finish` with status 0 (V2, V5)
- [ ] A named stop wakes the waiter with exit 1, the halt text and no resolver dispatch (V2, V5)
- [ ] An injected Pre-Review Gate failure is resolved by `DIAGNOSE_FIX` and listed in the final report (V2, V5)
- [ ] All eight suites of the epic and the runner and registry suites pass together (V3, V5)
- [ ] `ruff`, `ruff format --check`, `mypy` and the static verify sections pass (V4)
- [ ] Token report for `gate4_throughput` on the reference host reproduces the baseline of the spec within 1% (Gate 5)
- [ ] The first real epic after release runs under the runner and its token report is compared with the baseline (Gate 5)

## Dependencies & Blockers

- Blocked by [Task 06](task_06_incident_decision_step.md) (same runner file) and [Task 07](task_07_docs_rules_and_manual_mode.md).

## References & Rollback

- Reference HLD: [lifecycle_token_economy.md](lifecycle_token_economy.md)
- Rollback: revert the report method in `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` and delete `tests/test_lte_end_to_end_acceptance.py`.

---
id: "task_10_critic_design_pass_and_overrule"
status: "todo"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T23:55:00+07:00"
completedAt: null
labels: ["architecture", "contract"]
order: "a10"
review_tier: "full"
---

# Task 10: Critic Design Pass, the First-Review-Provider Exclusion and the Overrule Command

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

Under Full Auto Mode the critic also reads the HLD and the BDD suite before any task file exists. This task adds the design target to the kind `critic`, keeps the provider that will run the Principal Review out of the design pass, connects the outcome to Full Auto Mode, and adds the command by which Role 1.0 overrules an `oppose`.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/dtrp_support.py`
- `tests/test_dtrp_critic_design_pass_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/critic_review.py` (new)
- `scripts/full_auto_mode.py`
- `scripts/persona_config.py`
- `tests/test_dtrp_critic_run_integration.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The design pass and the Principal Review read the same documents. If the same provider ran both, the design would again have one outside viewpoint, so the derived order drops the provider the review would pick first.
- A design pass run by hand informs and halts nothing; only an armed Full Auto run gives it a consequence.
- Exit code 4 lets a caller tell a halt from a missing record (HLD SE-10).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (6122 lines): `select_provider_by_quota` (L600-L625), `main` (L5981-L6122); new `critic_decision`. The functions that Task 09 adds for the kind `critic` are extended.
  - `tests/dtrp_support.py`: helpers to arm Full Auto Mode in a fixture and to read its state.
  - `tests/test_dtrp_critic_design_pass_integration.py` (new).
- **Downstream Callers**: `tests/test_dtrp_critic_run_integration.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_urc_external_review_integration.py`, `tests/test_dtrp_full_auto_design_pass_integration.py`, `tests/test_fam_state_and_ledger.py`.
- **Cross-Platform Bridges**: `.devtool/epic/<epic_dir>/critic_design.json`; the line `DESIGN_CRITIC_OPPOSE:` and exit code 4; the Full Auto state, ledger and pending decisions written through `full_auto_mode.apply_design_critic_outcome`.
- **Target Coverage Threshold**: the halt, the overrule and its reuse, the exclusion in both of its outcomes, and the unarmed run have a test.

### BDD SCENARIOS

Covers: DTRP-ST-04, DTRP-ST-06, DTRP-AR-03, DTRP-AR-04

```gherkin
Scenario: [DTRP-ST-04] [Tier C - Integration] A design oppose under Full Auto Mode disarms and stops
Given the fixture repository with a valid feature HLD, no task file, Full Auto Mode armed for "demo" and the stub provider replying "oppose" with strongest_objection "two services own the same table"
When "run_external_review.py run --kind critic --target design --epic-dir demo --base main --auto-quota" runs
Then it exits with code 4 and stdout contains a line beginning "DESIGN_CRITIC_OPPOSE: provider="
And ".devtool/epic/demo/critic_design.json" has "position" "oppose" and a "design_sha"
And the Full Auto state has "armed" false and "disarmed_reason" "DESIGN_CRITIC_OPPOSE"
And the state envelope holds a pending decision of kind "blocker" for "demo" whose text contains "two services own the same table"

Scenario: [DTRP-ST-06] [Tier C - Integration] An overruled oppose does not halt a re-armed run
Given the state after DTRP-ST-04 with the record committed
When "run_external_review.py critic-decision --epic-dir demo --decision \"Proceed: the table split is planned in the next epic\"" runs
Then it exits with code 0 and the record has "overrule.words" equal to that text and "overrule.design_sha" equal to the record's "design_sha"
When Full Auto Mode is armed again, the stub provider list of calls is cleared and the design pass command runs again
Then it exits with code 0, the list of calls is empty and Full Auto Mode is still armed
And "run_external_review.py critic-report --epic-dir demo --base main" prints a line containing "overruled by Role 1.0" and "Proceed: the table split is planned in the next epic"

Scenario: [DTRP-AR-03] [Tier C - Integration] The design pass leaves the first review provider alone
Given the fixture repository with a valid feature HLD, the review settings with every quota sufficient, no "critic_priority" and the stub provider replying "no-objection"
When the design pass runs with "--target design --auto-quota"
Then the only provider called is "codex" and the record has "provider" "codex"
Given the same repository with "review.provider_priority" set to ["codex", "claude", "kiro"]
When the design pass runs again with "--force"
Then it exits with code 3, no provider is called and stdout contains a line beginning "CRITIC_REVIEW: missing"

Scenario: [DTRP-AR-04] [Tier C - Integration] A design pass run by hand halts nothing
Given the fixture repository with a valid feature HLD, no Full Auto state file and the stub provider replying "oppose"
When the design pass runs with "--target design --auto-quota"
Then it exits with code 0, "critic_design.json" has "position" "oppose", no decision ledger file exists and the state envelope holds no pending decision for "demo"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_design_pass_integration.py::test_dtrp_st_04_a_design_oppose_under_full_auto_mode_disarms_and_stops` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_design_pass_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_run_integration.py skills/dev-implementation/resources/scripts/test_run_external_review.py tests/test_urc_external_review_integration.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_fam_state_and_ledger.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/run_external_review.py tests/dtrp_support.py tests/test_dtrp_critic_design_pass_integration.py && ruff format --check tests/dtrp_support.py tests/test_dtrp_critic_design_pass_integration.py && mypy skills/dev-implementation/resources/scripts/run_external_review.py tests/dtrp_support.py tests/test_dtrp_critic_design_pass_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-10.xml tests/test_dtrp_critic_design_pass_integration.py` | exit 0; results build/test-results/dtrp-task-10.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: Task 09 left `run_critic(args)` handling the code target. `select_provider_by_quota` returns the provider a review round would use first for `review.provider_priority`. `full_auto_mode.is_full_auto_armed` and `apply_design_critic_outcome` (Task 07) are loaded by path from `scripts/full_auto_mode.py`. `critic_review.design_fingerprint`, `read_design_record` and `DESIGN_RECORD` come from Task 06.
- **New contract — target**: `run` gains `--target code|design`, default `code`; `--target design` with a kind other than `critic` is a usage error, exit code 2. For the design target `run_critic` skips the production-change check, renders the prompt with `target="design"`, binds the record to `design_sha = critic_review.design_fingerprint(root, epic_dir)`, writes `.devtool/epic/<epic_dir>/critic_design.json` and prints `CRITIC_REVIEW: position=<position> provider=<provider> family=<family> design=<sha12>`. A design record whose `design_sha` equals the current fingerprint is reused when `--force` is absent: its line is printed and no provider is called. The dirty-tree refusal, the candidate walk, the exit codes 0, 2 and 3 and the `missing` lines are those of the code target.
- **New contract — exclusion**: for the design target with a derived order, pass `exclude_provider=` the provider that `select_provider_by_quota` returns for the review priority. An explicit `review.critic_priority` is followed as written, with no exclusion. `critic-eligibility` gains `--target code|design`; with `design` it applies the same exclusion and therefore reads quota (HLD SE-12).
- **New contract — Full Auto consequence**: after the design target has produced, reused or failed to produce a record, and only when `full_auto_mode.is_full_auto_armed` is true for the epic, call `apply_design_critic_outcome` with the record's `position` (or `None` when there is no record), its `provider`, its `strongest_objection`, the `design_sha` and `overruled=True` when the record holds an `overrule`. When it returns `halt`, print `DESIGN_CRITIC_OPPOSE: provider=<provider> family=<family> design=<sha12>` and exit 4. Otherwise keep the exit code the pass already has. When Full Auto Mode is not armed nothing else happens, whatever the position: no ledger file is created and no pending decision is recorded.
- **New contract — overrule**: `critic-decision --epic-dir <dir> --decision "<Role 1.0's words>"` adds `overrule: {"words", "design_sha", "recorded_at"}` to a design record whose `position` is `oppose`, with `design_sha` copied from the record, and exits 0. For a missing record, a record with another position, or empty words it writes nothing and exits 2. The command never commits. A new provider call replaces the record and with it the overrule, so an overrule covers only the design it was given for.
- **New contract — `tests/dtrp_support.py`**: add helpers that arm Full Auto Mode for `demo` in a fixture repository through `full_auto_mode.arm_full_auto` and read its state, ledger and pending decisions, all inside `tmp_path`.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [ ] A design `oppose` under armed Full Auto Mode writes the record, disarms with `DESIGN_CRITIC_OPPOSE`, records a `blocker` pending decision that holds the objection and exits 4 (V2)
- [ ] `critic-decision` records the overrule, a re-armed run reuses the record without a call and stays armed, and `critic-report` shows the overrule (V2)
- [ ] The derived order never uses the first review provider, and exits 3 with a `missing` line when no other provider is eligible (V2)
- [ ] An unarmed design pass with `oppose` exits 0 and writes neither a ledger nor a pending decision (V2)
- [ ] The code pass suite, the review suites and the Full Auto suites still pass (V3)
- [ ] Lint and type checks pass on all three files and the format check passes on the two test files (V4)
- [ ] The assigned scenarios pass with a fresh JUnit report (V5)

## Dependencies & Blockers

- Blocked by [Task 07](task_07_full_auto_design_pass.md) and [Task 09](task_09_critic_code_pass_and_eligibility.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/run_external_review.py` and `tests/dtrp_support.py` to their state after Task 09; delete `tests/test_dtrp_critic_design_pass_integration.py`.

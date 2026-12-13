---
id: "task_11_runner_critic_step_and_gate5_reports"
status: "todo"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T23:55:00+07:00"
completedAt: null
labels: ["architecture", "concurrency"]
order: "a11"
review_tier: "full"
---

# Task 11: Lifecycle Runner: Critic Step Before Gate 4, the Sixth Hard-Halt Code and Both Gate 5 Reports

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

The autonomous runner must run the critic at the one moment it is due, after the Cross-Model Review converges and before Gate 4, and must show Role 1.0 the critic's position and the three least-confident decisions at Gate 5. This task adds the critic step, the `--critic-not-due` flag on the Pre-Review audit, the hard-halt code `DESIGN_CRITIC_OPPOSE` and the block in both reports.

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `scripts/resume_context.py`
- `tests/dtrp_support.py`
- `tests/test_dtrp_runner_critic_and_reports_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/critic_review.py` (new)
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_vint_reports_and_briefs_integration.py`
- `tests/test_lifecycle_runner.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The critic step never stops the runner: a missing record is reported by the audit as `critic-missing`, and Role 1.0 decides at Gate 5.
- A record that is current costs no provider call, so a Gate 4 re-run after a metadata commit does not spend quota.
- The runner is Role 2.2: it runs a script and commits one record file under `.devtool/`. It reads no source and edits none.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (7546 lines): `HARD_HALT_SAFETY_FLOOR_CODES` (L49-L57), `_hard_halt_full_auto` (L1309-L1341), `_build_gate4_verifier_prompt` (L4288-L4384, step `3b` at L4347), `_try_fast_path_gate4_rebind` (L5702-L5777), `_complete_post_review_gate4` (L5778-L5802), `_human_read_line` (L6401-L6411), `render_final_executive_report` (L6413-L6495), `render_unified_gate5_report` (L6808-L6879); new `_run_critic_step`.
  - `scripts/resume_context.py`: `_BRIEF_ROLE_CONTRACTS["gate4-verifier"]` (L3138-L3145).
  - `tests/dtrp_support.py`: a helper that builds a runner on the fixture repository.
- **Downstream Callers**: `tests/test_lifecycle_runner.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_fam_end_to_end_acceptance.py`, `tests/test_fam_skill_contracts.py`, `tests/test_fpg_runner_personas.py`, `tests/test_fpg_acceptance.py`, `tests/test_urc_lifecycle_runner_review_config.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_trc_runner_and_acceptance.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_token_throttling_acceptance.py`, `scripts/test_resume_context.py`.
- **Cross-Platform Bridges**: the `gate4-verifier` prompt and brief contract; the final executive report and the unified Gate 5 report shown to Role 1.0.
- **Target Coverage Threshold**: the step on exit codes 0 and 3, the reuse of a current record, the flag on profile `pr` only, and the block in both reports have a test.

### BDD SCENARIOS

Covers: DTRP-HP-10, DTRP-ST-08, DTRP-FR-09

```gherkin
Scenario: [DTRP-HP-10] [Tier C - Integration] Both Gate 5 reports show the critic block and the LCD titles
Given a runner on the fixture repository with a valid feature HLD, an audit receipt whose reasons are ["critic-concerns"] and the record of DTRP-HP-09
When "render_final_executive_report()" and "render_unified_gate5_report()" are called
Then in the final report the line after the blank line that follows "HUMAN_READ_REQUIRED: yes reasons=critic-concerns" is "**Critic**"
And both reports contain "position=concerns provider=codex family=openai", "Strongest objection: src/calc.py:4 retries forever" and the three lines "- LCD-1: Cache key shape", "- LCD-2: Retry budget" and "- LCD-3: Log format"
And the unified report contains the heading "## Critic Positions and Least-Confident Decisions"

Scenario: [DTRP-ST-08] [Tier C - Integration] The runner runs the critic before Gate 4 only when the record is not current
Given a runner on the fixture repository after Cross-Model Review convergence, with a production change, no critic record and a recorded list of subprocess commands
When "_complete_post_review_gate4()" runs with a critic subprocess stub that writes a valid record and exits 0
Then the command list holds one command containing "--kind critic" that precedes every Gate 4 command
And HEAD is a commit with the subject "[DEMO] Record critic review" that changes only ".devtool/epic/demo/critic_review.json"
When "_complete_post_review_gate4()" runs again with the record current
Then no new commit is created by the critic step

Scenario: [DTRP-FR-09] [Tier C - Integration] The runner reaches Gate 4 when the critic produces no record
Given the runner state of DTRP-ST-08 with a critic subprocess stub that exits 3 and writes nothing
When "_complete_post_review_gate4()" runs
Then the Gate 4 commands are still issued after the critic command and no critic commit is created
And with an audit receipt whose reasons are ["critic-missing"], "render_final_executive_report()" contains the sentence "No critic covers this code tree; read the diff as the critic would."
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_runner_critic_and_reports_integration.py::test_dtrp_hp_10_both_gate_5_reports_show_the_critic_block_and_the_lcd_titles` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_runner_critic_and_reports_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_vint_reports_and_briefs_integration.py tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py tests/test_fam_skill_contracts.py tests/test_fpg_runner_personas.py tests/test_fpg_acceptance.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_urc_lifecycle_runner_review_config.py tests/test_rpe_review_exhaustion.py tests/test_trc_runner_and_acceptance.py tests/test_g4t_pre_review_gate.py tests/test_token_throttling_acceptance.py scripts/test_resume_context.py tests/test_dtrp_critic_run_integration.py tests/test_dtrp_critic_design_pass_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/resume_context.py tests/dtrp_support.py tests/test_dtrp_runner_critic_and_reports_integration.py && ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/resume_context.py tests/dtrp_support.py tests/test_dtrp_runner_critic_and_reports_integration.py && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/resume_context.py tests/dtrp_support.py tests/test_dtrp_runner_critic_and_reports_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-11.xml tests/test_dtrp_runner_critic_and_reports_integration.py` | exit 0; results build/test-results/dtrp-task-11.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: `_complete_post_review_gate4` checks the Full Auto TTL, tries `_try_fast_path_gate4_rebind`, and otherwise calls `run_gate4`. `_build_gate4_verifier_prompt(attempt_num, profile)` lists the verifier's steps; step `3b` is the `audit_epic.py ... --require-proof` command. `_human_read_line` returns the `HUMAN_READ_REQUIRED:` line of a current `epic_audit.json`. `render_final_executive_report` prints that line (L6440); `render_unified_gate5_report` prints no such line. The base reference is `self.config.base_branch`; commit subjects use `f"[{self.epic_slug.upper()}] ..."`. `HARD_HALT_SAFETY_FLOOR_CODES` lists the five codes that Full Auto Mode may never rule on.
- **New contract — critic step**: `_run_critic_step()` runs first in `_complete_post_review_gate4`, after the TTL check and before the fast-path rebind. It runs `run_external_review.py run --kind critic --epic-dir <epic_slug> --base <base_branch> --auto-quota` as a subprocess through the runner's existing subprocess helper. On exit code 0, when `git status --porcelain -- .devtool/epic/<epic_dir>/critic_review.json` is not empty, it stages that one file and commits it with the subject `[<EPIC_SLUG upper>] Record critic review`. On exit code 3 it continues with no commit. On any other exit code it stores the last output line in `last_error` and continues. It returns nothing and never stops the runner; Gate 4 follows in every case.
- **New contract — Pre-Review flag**: `_build_gate4_verifier_prompt` appends ` --critic-not-due` to the step `3b` command when `profile == "pr"`, and leaves it unchanged for profile `epic`. In `scripts/resume_context.py` the `gate4-verifier` brief contract states that the Pre-Review Gate (`--profile pr`) runs the audit with `--critic-not-due` and that Gate 4 does not.
- **New contract — hard halt**: `HARD_HALT_SAFETY_FLOOR_CODES` gains `DESIGN_CRITIC_OPPOSE`.
- **New contract — reports**: `render_final_executive_report` inserts, after the `HUMAN_READ_REQUIRED:` line, a blank line and the lines of `critic_review.render_gate5_block(self.root, <epic_dir>, self.config.base_branch)`. `render_unified_gate5_report` adds the section `## Critic Positions and Least-Confident Decisions` with, for each epic of the report, its name as a bold label and its block (HLD SE-11). Load `critic_review.py` by path the way the runner loads its other sibling scripts.
- **New contract — `tests/dtrp_support.py`**: add a helper that builds a `LifecycleRunner` on the fixture repository in the state after Cross-Model Review convergence, with a recorded list of subprocess commands and a replaceable critic subprocess. Model it on the runner fixtures of `tests/test_vint_reports_and_briefs_integration.py`.
- The runner step commits; `run_external_review.py` never does. The scenario test for DTRP-ST-08 asserts that the commit changes only the record file.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [ ] The critic command precedes every Gate 4 command, and a record it writes is committed alone as `[DEMO] Record critic review` (V2)
- [ ] A current record produces no new commit, and exit code 3 still reaches the Gate 4 commands (V2)
- [ ] The Pre-Review prompt carries `--critic-not-due` and the Gate 4 prompt does not (V2)
- [ ] The final report shows `**Critic**` after the `HUMAN_READ_REQUIRED:` line, and both reports show the position, the objection and the three LCD titles (V2)
- [ ] `DESIGN_CRITIC_OPPOSE` is a hard-halt safety-floor code (V2)
- [ ] Every existing runner, Full Auto and brief suite passes (V3, V4)
- [ ] Lint, format and type checks pass on all four files (V5)
- [ ] The assigned scenarios pass with a fresh JUnit report (V6)

## Dependencies & Blockers

- Blocked by [Task 10](task_10_critic_design_pass_and_overrule.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `scripts/resume_context.py` and `tests/dtrp_support.py` to their state after Task 10; delete `tests/test_dtrp_runner_critic_and_reports_integration.py`.

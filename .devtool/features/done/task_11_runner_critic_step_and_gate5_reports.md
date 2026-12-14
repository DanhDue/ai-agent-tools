---
id: "task_11_runner_critic_step_and_gate5_reports"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-14T00:53:38Z"
completedAt: "2026-12-14T00:53:38Z"
labels: ["architecture", "concurrency"]
order: "a11"
review_tier: "full"
---

# Task 11: Lifecycle Runner: Critic Step Before Each Gate 4 Attempt, the Sixth Hard-Halt Code and Both Gate 5 Reports

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

The autonomous runner must run the critic at the one moment it is due, after the Cross-Model Review converges and before every Gate 4 verification attempt, and must show Role 1.0 the critic's position and the three least-confident decisions at Gate 5. This task adds the critic step and its one halt, the `--critic-not-due` flag on the Pre-Review audit, the hard-halt code `DESIGN_CRITIC_OPPOSE` and the block in both reports. It also makes the final report's `HUMAN_READ_REQUIRED:` line take its critic code from the record at `HEAD`, so a receipt written with `--critic-not-due` cannot hide a due critic at Gate 5.

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `scripts/resume_context.py`
- `tests/dtrp_support.py`
- `tests/test_dtrp_runner_critic_and_reports_integration.py` (new)
- `tests/test_g4t_pre_review_gate.py`

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `skills/dev-implementation/resources/scripts/critic_review.py` (new)
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/test_vint_reports_and_briefs_integration.py`
- `tests/test_lifecycle_runner.py`
- `tests/test_urc_lifecycle_runner_review_config.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- An advisory outcome never stops the runner: a missing record is reported by the audit as `critic-missing`, and Role 1.0 decides at Gate 5. A refused run is not an outcome: exit code 2 means a dirty tree or a reviewer that modified the working tree, and Gate 4 must not grade that tree (HLD SE-16).
- `run_gate4` applies production fixes between attempts, so a step that ran only on entry would leave Gate 5 with a stale record while providers were available.
- A record that is current costs no subprocess and no provider call, so the step is free on every attempt that follows no code change.
- The runner is Role 2.2: it runs a script and commits one record file under `.devtool/`. It reads no source and edits none.
- An audit run with `--critic-not-due` (the Pre-Review Gate and the fact gathering of every review round) writes a receipt with no critic code that stays current until the Gate 4 code-tree fingerprint changes, and a `docs/**` commit leaves the receipt current while the critic record goes stale. A flag line that trusted the receipt for the critic would then say `no` at Gate 5 while a critic is due, so the critic code comes from the record at `HEAD`, and a failed evaluation counts as missing (HLD SE-21).
- Where git finds no repository there is no merge base and no `HEAD` tree, so no critic can be due or recorded there, and a real run never reaches the step in such a root. The step does nothing there, and Gate 5 still reports the critic as missing (HLD SE-22).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (7546 lines): `HARD_HALT_SAFETY_FLOOR_CODES` (L49-L57), `_halt_on_mid_review_disarm` (L1201-L1218), `_hard_halt_full_auto` (L1309-L1341), `_halt_with_decision` (L1419-L1461), `_build_gate4_verifier_prompt` (L4288-L4384, step `3b` at L4347), `run_gate4` (L4412-L4595, the attempt loop at L4422), `_try_fast_path_gate4_rebind` (L5702-L5777), `_complete_post_review_gate4` (L5778-L5802), `_human_read_line` (L6401-L6411), `render_final_executive_report` (L6413-L6495), `render_unified_gate5_report` (L6808-L6879); new `_run_critic_step`.
  - `scripts/resume_context.py`: `_BRIEF_ROLE_CONTRACTS["gate4-verifier"]` (L3235-L3242).
  - `tests/dtrp_support.py`: a helper that builds a runner on the fixture repository, appended to the module of `make_design_repo` and `readiness` (Task 03).
  - `tests/test_g4t_pre_review_gate.py`: `fake_subprocess` inside `_runner_run` (L459-L479), two inserted lines between L461 and L462.
- **Downstream Callers**: `tests/test_lifecycle_runner.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_fam_end_to_end_acceptance.py`, `tests/test_fam_skill_contracts.py`, `tests/test_fpg_runner_personas.py`, `tests/test_fpg_acceptance.py`, `tests/test_urc_lifecycle_runner_review_config.py`, `tests/test_rpe_review_exhaustion.py`, `tests/test_trc_runner_and_acceptance.py`, `tests/test_g4t_pre_review_gate.py`, `tests/test_token_throttling_acceptance.py`, `scripts/test_resume_context.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_phase3_watchdog_se12_and_c7.py`.
- **Cross-Platform Bridges**: the `gate4-verifier` prompt and brief contract; the final executive report and the unified Gate 5 report shown to Role 1.0.
- **Target Coverage Threshold**: the step on exit codes 0, 2 and 3, the reuse of a current record, the refresh inside the Gate 4 retry loop, the flag on profile `pr` only, the block in both reports, and the critic code of the flag line taken at `HEAD` after an audit run with `--critic-not-due`, the step's no-op where git finds no repository and its boundary when `GIT_DIR` names one have a test.

### BDD SCENARIOS

Covers: DTRP-HP-10, DTRP-ST-08, DTRP-ST-09, DTRP-FR-09, DTRP-FR-10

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
Then no further command containing "--kind critic" is issued and no new commit is created by the critic step

Scenario: [DTRP-ST-09] [Tier C - Integration] A production fix inside the Gate 4 retry loop refreshes the critic before the next attempt
Given the runner state of DTRP-ST-08 with a current critic record, a Gate 4 verifier stub that fails its first attempt and passes its second, and a fixer stub that commits a change to "src/calc.py" between them
When "run_gate4()" runs with profile "epic"
Then no command containing "--kind critic" is issued before the first verifier dispatch
And one command containing "--kind critic" is issued after the fix commit and before the second verifier dispatch
And "run_gate4()" with profile "pr" on the same state issues no command containing "--kind critic"

Scenario: [DTRP-FR-09] [Tier C - Integration] The runner reaches Gate 4 when the critic produces no record
Given the runner state of DTRP-ST-08 with a critic subprocess stub that exits 3 and writes nothing
When "_complete_post_review_gate4()" runs
Then the Gate 4 commands are still issued after the critic command and no critic commit is created
And with an audit receipt whose reasons are ["critic-missing"], "render_final_executive_report()" contains the sentence "No critic covers this code tree; read the diff as the critic would."

Scenario: [DTRP-FR-10] [Tier C - Integration] The runner stops when the critic run reports a dirty or modified tree
Given the runner state of DTRP-ST-08 with a critic subprocess stub that exits 2 and prints "reviewer modified working tree"
When "_complete_post_review_gate4()" runs
Then it returns False and no Gate 4 command is issued
And the runner state holds a halt reason containing "critic" and a pending decision of kind "blocker" is recorded for "demo"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_runner_critic_and_reports_integration.py::test_dtrp_hp_10_both_gate_5_reports_show_the_critic_block_and_the_lcd_titles` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_runner_critic_and_reports_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_vint_reports_and_briefs_integration.py tests/test_fam_runner_arbiter.py tests/test_fam_end_to_end_acceptance.py tests/test_fam_skill_contracts.py tests/test_fpg_runner_personas.py tests/test_fpg_acceptance.py tests/test_gfhs_fast_path_and_runner.py tests/test_rpe_lifecycle_and_docs.py tests/test_phase3_watchdog_se12_and_c7.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_urc_lifecycle_runner_review_config.py tests/test_rpe_review_exhaustion.py tests/test_trc_runner_and_acceptance.py tests/test_g4t_pre_review_gate.py tests/test_token_throttling_acceptance.py scripts/test_resume_context.py tests/test_dtrp_critic_run_integration.py tests/test_dtrp_critic_design_pass_integration.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/resume_context.py tests/dtrp_support.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_g4t_pre_review_gate.py && ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/resume_context.py tests/dtrp_support.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_g4t_pre_review_gate.py && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/resume_context.py tests/dtrp_support.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_g4t_pre_review_gate.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-11.xml tests/test_dtrp_runner_critic_and_reports_integration.py` | exit 0; results build/test-results/dtrp-task-11.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`)**: `_complete_post_review_gate4` checks the Full Auto TTL, tries `_try_fast_path_gate4_rebind`, and otherwise calls `run_gate4`. `run_gate4(profile)` loops over attempts: each attempt builds the prompt, dispatches a `gate4-verifier`, and on failure applies fixes through `_apply_code_fixes` before the next attempt; it returns `(False, self.state.halt_reason or ...)` when a halt was recorded. `_halt_with_decision(halt_reason=..., checkpoint_event=..., decision_kind=..., decision_reason=...)` disarms Full Auto Mode when armed, writes the checkpoint and the pending decision and sets the halt reason; `_halt_on_mid_review_disarm` calls it with `checkpoint_event="runner_halted"` and `decision_kind="blocker"`. `_build_gate4_verifier_prompt(attempt_num, profile)` lists the verifier's steps; step `3b` is the `audit_epic.py ... --require-proof` command. `_human_read_line` returns the `HUMAN_READ_REQUIRED:` line of a current `epic_audit.json`. `render_final_executive_report` prints that line (L6440); `render_unified_gate5_report` prints no such line. The base reference is `self.config.base_branch`; commit subjects use `f"[{self.epic_slug.upper()}] ..."`. `HARD_HALT_SAFETY_FLOOR_CODES` lists the five codes that Full Auto Mode may never rule on.
- **New contract — critic step**: `_run_critic_step() -> bool` returns `True` when the runner may go on and `False` after it has halted. (1) It computes the merge base of `self.config.base_branch` and `HEAD` and calls `critic_review.evaluate_code_record(self.root, <epic_dir>, merge_base)` in process. Unless the reason code is `critic-missing` it returns `True` with no subprocess: a record that is current, or a change that needs none. (2) When `critic_review.critic_tree_fingerprint(self.root)` equals the fingerprint this runner object remembered from an earlier exit code 3, it returns `True` with no subprocess. (3) Otherwise it runs `run_external_review.py run --kind critic --epic-dir <epic_slug> --base <base_branch> --auto-quota` as a subprocess through the runner's existing subprocess helper. Exit code 0: when `git status --porcelain -- .devtool/epic/<epic_dir>/critic_review.json` is not empty, stage that one file and commit it with the subject `[<EPIC_SLUG upper>] Record critic review`; return `True`. Exit code 3: remember the fingerprint, commit nothing, return `True`. Any other exit code: call `_halt_with_decision` with `checkpoint_event="runner_halted"`, `decision_kind="blocker"`, a `halt_reason` that begins `critic run refused` and a `decision_reason` that holds the last output line of the subprocess; return `False`.
- **New contract — call sites**: `_complete_post_review_gate4` calls the step after the TTL check and before the fast-path rebind, and returns `False` when the step does. `run_gate4` calls it at the top of every attempt, before the prompt is built, only when `profile == "epic"`, and returns `(False, self.state.halt_reason or last_detail)` when the step returns `False`. Profile `pr` never calls it. After a fix commit inside the retry loop the step therefore runs the critic again and commits the new record before the next verifier is dispatched; when no code changed it does nothing.
- **New contract — Pre-Review flag**: `_build_gate4_verifier_prompt` appends ` --critic-not-due` to the step `3b` command when `profile == "pr"`, and leaves it unchanged for profile `epic`. In `scripts/resume_context.py` the `gate4-verifier` brief contract states that the Pre-Review Gate (`--profile pr`) runs the audit with `--critic-not-due` and that Gate 4 does not.
- **New contract — hard halt**: `HARD_HALT_SAFETY_FLOOR_CODES` gains `DESIGN_CRITIC_OPPOSE`.
- **New contract — reports**: `render_final_executive_report` inserts, after the `HUMAN_READ_REQUIRED:` line, a blank line and the lines of `critic_review.render_gate5_block(self.root, <epic_dir>, self.config.base_branch)`. `render_unified_gate5_report` adds the section `## Critic Positions and Least-Confident Decisions` with, for each epic of the report, its name as a bold label and its block (HLD SE-11). Load `critic_review.py` by path the way the runner loads its other sibling scripts.
- **New contract — flag line**: `_human_read_line` keeps its missing-receipt form for a receipt that is absent, stale or malformed, as today. For a current receipt it builds the reasons from the receipt's codes other than `critic-concerns` and `critic-missing`, in their order, followed by the code `critic_review.evaluate_code_record(self.root, <epic_dir>, merge_base)` returns, with the merge base computed as step 1 of the critic step computes it. An `OSError` or `RuntimeError` raised while computing the merge base or the code counts as `critic-missing`. The flag is `yes` when that list is not empty or the receipt's `human_read` is true, and the line keeps its format. The audit's own output and receipt are not changed. `tests/test_vint_reports_and_briefs_integration.py` renders the report on a repository with no production change, so the code it gets is none and every line it expects is unchanged.
- **New contract — `tests/dtrp_support.py`**: add a helper that builds a `LifecycleRunner` on the fixture repository in the state after Cross-Model Review convergence, with a recorded list of subprocess commands and a replaceable critic subprocess. Model it on the runner fixtures of `tests/test_vint_reports_and_briefs_integration.py`.
- The runner step commits; `run_external_review.py` never does. The scenario test for DTRP-ST-08 asserts that the commit changes only the record file. The critic subprocess stub of the tests writes a schema-valid record bound to `critic_tree_fingerprint`, so the in-process evaluation of the next call finds it current. The fixtures of DTRP-HP-10 and DTRP-FR-09 hold a production change and, for HP-10, the committed record bound to the current tree, so the code the flag line takes at `HEAD` agrees with the receipt each scenario writes.
- **Test — a not-due receipt never hides a due critic**: `test_dtrp_fr_09_a_not_due_audit_receipt_never_hides_a_due_critic`, docstring `[DTRP-FR-09] [Tier C - Integration] ...`, parametrized over three states of `ds.audit_fixture_epic(tmp_path)` (Task 08): no record, a committed current record with position `concerns`, and one with `no-objection`, each committed with `ds.commit_critic_record` before the audit runs. It runs `audit_epic.py --epic-dir demo --base main --critic-not-due` as a subprocess in the fixture's worktree, with `HOME` and `REAL_HOME` inside `tmp_path`, asserts that this run printed `HUMAN_READ_REQUIRED: no reasons=none`, then builds a `LifecycleRunner` on that worktree with base branch `main` and asserts the line after the report title: `HUMAN_READ_REQUIRED: yes reasons=critic-missing`, `HUMAN_READ_REQUIRED: yes reasons=critic-concerns` and `HUMAN_READ_REQUIRED: no reasons=none`. A fourth case builds the runner with a base branch that does not exist and asserts that `_human_read_line()` returns `HUMAN_READ_REQUIRED: yes reasons=critic-missing`.
- **Decision — the runner fake of `tests/test_g4t_pre_review_gate.py`**: `_runner_run` drives `run()` on the repository that `_make_repo` builds (L68-L97), an `epic/demo` branch with a production change and no critic record, so the step of this task launches the critic run. Its `fake_subprocess` (L459-L479) counts every `run_external_review.py … run` call as a review round (`events.append("review")` at L463), and the critic run adds `review` events to the lists that `test_g4t_hp_11_runner_runs_profile_pr_before_review_and_profile_epic_once_after` (L503-L507) and `test_g4t_fr_06_failing_gate_4_after_convergence_does_not_finish_the_stage` (L535-L539) assert. Insert two lines after L461, inside the `run_external_review.py` branch and before `if "run" in parts:` at L462: `if "--kind" in parts and parts[parts.index("--kind") + 1] == "critic":` at the indentation of L462, and under it `return MagicMock(returncode=3, stdout="", stderr="")`. Change or remove no other line of the file, and leave `_make_repo` alone, because most tests of the file build on it. Exit `3` is the outcome of a pass that no provider answered: the step remembers the tree, `run_gate4` issues no second critic run for it, and the runner reaches Gate 4. After the insertion HP-11 and FR-06 still assert the exact order `brief:pr`, `review`, `brief:epic` of the two verifier dispatches and the one code review round, with the exit code and the stage they assert today, and `test_g4t_st_07_pre_review_gate_is_a_state_update_and_gate_4_is_recorded_once` still asserts the Pre-Review save before that round and one Gate 4 ledger entry after the epic brief. The critic run is told apart by its `--kind critic` argument, is neither a review round nor a rewrite of `review_results.md`, and its place before Gate 4 is proved by DTRP-ST-08 (V2).
- **New contract — a root where git finds no repository**: before step (1), `_run_critic_step` returns `True` and starts no subprocess when neither the root nor any of its parents holds a `.git` entry (a directory or a file) and `GIT_DIR` is unset or empty. The check reads the filesystem and the environment, never git. In every other root the step runs steps (1) to (3): a git command that fails there counts as `critic-missing` and leads to the critic run and its exit code. A real run never reaches the no-op. The step runs from `_complete_post_review_gate4`, which follows a code review round and an `AUTO_PASS_*` triage, and from `run_gate4(profile="epic")`, which only `_complete_post_review_gate4` calls; `run_external_review.py run` and `triage` both stop when `git rev-parse --show-toplevel` fails. Where the no-op fires, no critic can be due or recorded, because due means a production change between the merge base and `HEAD`, and the record binds to the tree of `HEAD`. Gate 5 still reports the critic as missing there: `_human_read_line` counts a failed evaluation as `critic-missing`, and when `render_gate5_block` raises `OSError` or `RuntimeError` both reports print `**Critic**`, a `- Code pass: unavailable — <error>` line and the `critic-missing` sentence. `GIT_DIR` belongs to the condition because git reads it before it looks for `.git`; without it the no-op would skip a due critic in a work tree that git can read. The no-op leaves unchanged the tests that reach the step in temporary directories that are not repositories and feed `subprocess.run` a fixed sequence of results, or none: `test_alr_ec_03`, `test_alr_hp_04`, `test_alr_st_02`, `test_scoped_tests_protocol_intermediate_rounds`, `test_tto_fr_03_tail_lines_caps_gate4_and_intermediate_errors`, `test_tto_hp_07_streamlined_code_fix_and_real_executive_report` and `test_tto_st_04_cross_model_escalation_on_contract_or_ambiguity` in `tests/test_lifecycle_runner.py`, and `test_urc_hp_05_kit_defaults_and_step_subprocess_arguments` and `test_urc_ar_03_runner_isolates_principal_and_cross_model_circuit_breaker_caps` in `tests/test_urc_lifecycle_runner_review_config.py` (HLD SE-22).
- **Test — the no-op and its boundary**: `test_dtrp_fr_09_b_the_critic_step_does_nothing_only_where_git_finds_no_repository`, docstring `[DTRP-FR-09] [Tier C - Integration] ...`, parametrized over two cases. `no-repository`: a runner with base branch `main` on a directory under `tmp_path` that is not a repository and holds `.devtool/epic/demo/`, with `GIT_DIR` unset and the `subprocess.run` of the runner module recording every command. `_run_critic_step()` returns `True`, the recorded list is empty right after that call, and `render_final_executive_report()` contains `**Critic**` and "No critic covers this code tree; read the diff as the critic would." `git-dir-from-environment`: `ds.make_critic_runner(tmp_path)` with `critic_exit = 3`, the `.git` directory of its repository moved to `tmp_path / "elsewhere.git"`, and `GIT_DIR` and `GIT_WORK_TREE` set to that directory and to the repository. Inside the `with` block `_run_critic_step()` returns `True` and `critic_commands` holds one entry.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] The critic command precedes every Gate 4 command, and a record it writes is committed alone as `[DEMO] Record critic review` (V2) — exit 0, 17 passed (ST-08, FR-09)
- [x] A current record issues no critic command and no new commit, and exit code 3 still reaches the Gate 4 commands (V2) — exit 0, 17 passed (ST-08 second call, FR-09 exit 3)
- [x] A fix commit between two `epic` verification attempts is followed by one critic command before the second attempt, and profile `pr` issues none (V2) — exit 0, 17 passed (ST-09)
- [x] Exit code 2 from the critic run stops the runner before any Gate 4 command, with a halt reason naming the critic and a `blocker` pending decision (V2) — exit 0, 17 passed (FR-10)
- [x] The Pre-Review prompt carries `--critic-not-due` and the Gate 4 prompt does not (V2) — exit 0, 17 passed (ST-09 prompt flag, both profiles)
- [x] The final report shows `**Critic**` after the `HUMAN_READ_REQUIRED:` line, and both reports show the position, the objection and the three LCD titles (V2) — exit 0, 17 passed (HP-10)
- [x] `DESIGN_CRITIC_OPPOSE` is a hard-halt safety-floor code (V2) — exit 0, 17 passed (FR-10 hard-halt code)
- [x] After an audit run with `--critic-not-due`, the final report's flag line is `yes reasons=critic-missing` with no record and `yes reasons=critic-concerns` with a current `concerns` record, and a failed critic evaluation counts as `critic-missing` (V2) — exit 0, 17 passed (FR-09 not-due receipt, 4 cases)
- [x] The critic step starts no subprocess where no `.git` entry and no `GIT_DIR` exist, the final report there still prints the `critic-missing` sentence, and with `GIT_DIR` naming the repository the step runs the critic (V2) — exit 0, 17 passed (FR-09 b, no-repository and git-dir-from-environment)
- [x] Every existing runner, Full Auto and brief suite passes (V3, V4) — exit 0, V3 237 passed and 4 subtests passed, V4 125 passed
- [x] `tests/test_g4t_pre_review_gate.py` differs from its state after Task 10 only by the two inserted lines that answer the critic run with exit 3, and its runner-order tests pass, with `git diff --numstat` showing 2 added and 0 removed (V4) — exit 0, 125 passed; `git diff --numstat` shows 2 added, 0 removed
- [x] Lint, format and type checks pass on all five files (V5) — exit 0, ruff check, ruff format --check and mypy on 5 files
- [x] The assigned scenarios pass with a fresh JUnit report (V6) — exit 0, 17 passed, build/test-results/dtrp-task-11.xml fresh

## Dependencies & Blockers

- Blocked by [Task 10](task_10_critic_design_pass_and_overrule.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `scripts/resume_context.py` and `tests/dtrp_support.py` to their state after Task 10; delete `tests/test_dtrp_runner_critic_and_reports_integration.py`; remove the two inserted lines from `tests/test_g4t_pre_review_gate.py`.

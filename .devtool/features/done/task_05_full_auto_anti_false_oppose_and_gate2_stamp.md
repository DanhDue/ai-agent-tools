---
id: "task_05_full_auto_anti_false_oppose_and_gate2_stamp"
status: "done"
priority: "high"
assignee: null
epic: "merged_red_team_review_consolidation"
dueDate: null
created: "2026-12-16T10:35:00+07:00"
modified: "2026-12-16T07:17:34Z"
completedAt: "2026-12-16T07:17:34Z"
labels: ["architecture", "concurrency", "full_auto"]
order: "a05"
review_tier: "full"
---

# Task 05: Enforce Full Auto Anti-False-Oppose Guard, Drop Runner Critic Commits, and Simplify Gate 2 Stamp

Epic: [merged_red_team_review_consolidation](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)

## Requirement Analysis

At Stage 2 on `project_charter_backpressure`, standalone Design Critic locked Full Auto Mode on `Position: oppose` even without `Critical` defects, while at Stage 3/4 `lifecycle_runner.py` committed `critic_review.json` after Cross-Model Review convergence, invalidating certified Gate 4 receipts. Under `ADR 0002` (`docs/adr/0002-fold-critic-into-cross-family-reviews.md`) Decision 4 & Decision 5, this task implements the **Anti-False-Oppose Guard** in `scripts/full_auto_mode.py` and `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`Position: oppose` triggers Hard-Halt Safety Floor `REVIEW_OPPOSE_CRITICAL` **if and only if** accompanied by `>= 1` `[Critical]` finding; otherwise `REVIEW_OPPOSE_NON_CRITICAL` / `REVIEW_CONCERNS_RECORDED` rule entries are logged and execution continues), removes post-convergence `_run_critic_step` execution from `lifecycle_runner.py`, removes the pre-Gate-2 `critic_design.json` requirement from `scripts/resume_context.py --gate 2 --by full-auto` (preserving `client-production` load-bearing refusal and historical `DESIGN_CRITIC_*` report rendering), and amends the five pre-existing runner/Full Auto suites.

## Files

Allowed files:
- `scripts/full_auto_mode.py`
- `scripts/resume_context.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_urc_lifecycle_runner_review_config.py` (amend) — ADR 0002 lowers kit default _resolve_external_review_bounds for principal and code from 3 to 2
- `tests/test_fam_runner_arbiter.py` (amend) — ADR 0002 lowers default review cap from 3 to 2 and halts open Important findings at max_rounds with MAX_ROUNDS_BLOCKERS_REMAINING while Minor-only rounds converge without consuming the +1 extra pass
- `tests/test_dtrp_full_auto_design_pass_integration.py` (amend) — ADR 0002 removes pre-Gate-2 critic_design.json refusal from resume_context.py --gate 2 --by full-auto while preserving historical DESIGN_CRITIC_* decision ledger report rendering
- `tests/test_dtrp_runner_critic_and_reports_integration.py` (amend) — ADR 0002 removes post-convergence _run_critic_step (--kind critic commits before Gate 4) from lifecycle_runner.py while retaining Gate 5 Red-Team Review + LCD reporting and historical critic_review.json fallback
- `tests/test_pcb_runner_integration.py` (amend) — ADR 0002 updates render_unified_gate5_report heading from '## Critic Positions and Least-Confident Decisions' to '## Red-Team Review Positions and Least-Confident Decisions'
- `tests/test_mrtr_full_auto_oppose_and_stamp_integration.py` (new)

Read-only context:
- `.devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md`
- `.devtool/epic/merged_red_team_review_consolidation/bdd_scenarios.md`
- `docs/adr/0002-fold-critic-into-cross-family-reviews.md`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `tests/test_fam_state_and_ledger.py`
- `tests/test_fam_lifecycle_hooks.py`
- `tests/test_pcb_full_auto_stamp_integration.py`
- `tests/test_gfhs_fast_path_and_runner.py`
- `tests/test_vint_reports_and_briefs_integration.py`
- `tests/test_lifecycle_runner.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Removing `_design_pass_refusal` from `resume_context.py:validate_full_auto_gate_approval` while keeping `_load_bearing_stamp_refusal` intact preserves strict `client-production` human Gate 2 governance (`test_pcb_full_auto_stamp_integration.py` passes untouched) while eliminating the retired pre-Gate-2 `critic_design.json` ceremony.
- Eliminating `self._run_critic_step()` from `lifecycle_runner.py:run_gate4` and `_complete_post_review_gate4` guarantees zero git commits occur between Cross-Model Review convergence and Gate 4 certification.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/full_auto_mode.py` (1849 lines): `apply_review_position_outcome` (new, alongside historical `apply_design_critic_outcome` at `L1174-L1252`), `render_decisions_report` (`L1350-L1530`).
  - `scripts/resume_context.py` (4880 lines): `validate_full_auto_gate_approval` (`L2221-L2295`, removing `_design_pass_refusal` call at `L2280-L2286` while keeping `_load_bearing_stamp_refusal` at `L2288-L2292`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (7901 lines): `HARD_HALT_SAFETY_FLOOR_CODES` (`L50-L60`), `_critic_gate5_block` (`L195-L206`), `evaluate_circuit_breakers` & `_evaluate_armed_circuit_breaker` (`L3302-L3401`), `step_principal_review` (`L3422-L3640`), `_critic_reason_code` / `_run_critic_step` / `run_gate4` (`L4497-L4730`), `_complete_post_review_gate4` & `step_cross_model_review` (`L6090-L6450`), `_human_read_line` & `render_final_executive_report` (`L6722-L6790`), `render_unified_gate5_report` (`L7199-L7215`).
  - `tests/test_urc_lifecycle_runner_review_config.py` (460 lines): `L100-L101` default bounds `3` -> `2`.
  - `tests/test_fam_runner_arbiter.py` (3686 lines): seed explicit `3`-round `personas.json` in tests explicitly exercising 4-round (`3 + 1`) trajectories (`L451`, `L1404`, `L1564`, `L2644`) and update `L3188-L3365` so open `Important` at `max_rounds` is tested as `MAX_ROUNDS_BLOCKERS_REMAINING` while `Minor`-only at `max_rounds` (`AUTO_PASS_FINAL_MINOR_SWEEP`) does not consume the extra round.
  - `tests/test_dtrp_full_auto_design_pass_integration.py` (710 lines): update Gate 2 `--by full-auto` assertions to succeed without `critic_design.json` while testing historical `DESIGN_CRITIC_*` report rendering.
  - `tests/test_dtrp_runner_critic_and_reports_integration.py` (481 lines): update runner Gate 4 assertions to confirm zero `--kind critic` subprocess invocations while preserving Gate 5 `**Red-Team Review**` + `**Least-Confident Decisions**` and `_human_read_line` tests.
  - `tests/test_pcb_runner_integration.py` (855 lines): update `L36` `UNIFIED_HEADING` from `"## Critic Positions and Least-Confident Decisions"` to `"## Red-Team Review Positions and Least-Confident Decisions"`.
- **Downstream Callers**: `scripts/test_resume_context.py`, `tests/test_fam_state_and_ledger.py`, `tests/test_fam_lifecycle_hooks.py`, `tests/test_fam_end_to_end_acceptance.py`, `tests/test_pcb_full_auto_stamp_integration.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_lifecycle_runner.py`, `tests/test_fpg_runner_personas.py`, `tests/test_g4t_pre_review_gate.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage on `apply_review_position_outcome`, `validate_full_auto_gate_approval` Gate 2 path, `_evaluate_armed_circuit_breaker` (`REVIEW_OPPOSE_CRITICAL` & `MAX_ROUNDS_BLOCKERS_REMAINING`), and `_human_read_line`.

### BDD SCENARIOS

Covers: MRTR-HP-04, MRTR-EC-04, MRTR-ST-04, MRTR-AR-03

```gherkin
Scenario: [MRTR-HP-04] [Tier C - Integration] Armed Full Auto stamps Gate 2 without critic_design.json, records Post-Sweep-SHA on minor sweeps, and runs Gate 4 with zero post-convergence critic commits
Given a git repository on charter tier "oss" with armed Full Auto Mode for epic "demo", an approved Gate 1 spec, a valid Stage 2 HLD + BDD + task mirrors, and no "critic_design.json" file
When "resume_context.py --gate 2 --epic demo --by full-auto --approved '[FULL-AUTO] Gate 2 ready'" runs, a minor-only "review_results.md" round sweeps via "LifecycleRunner._apply_code_fixes" and "LifecycleRunner._record_review_decisions", and "LifecycleRunner._complete_post_review_gate4" executes with a current Gate 4 receipt
Then "resume_context.py --gate 2" exits with code 0 and records Gate 2 in ".devtool/GATE_LEDGER.md"
And "review_results.md" records "- **Post-Sweep-SHA**:" matching the minor-fix commit so "critic_review.evaluate_review_record" returns "(current)" with zero "review-missing" codes
And "LifecycleRunner._complete_post_review_gate4" invokes zero "--kind critic" subprocesses, creates zero "critic_review.json" commits, and leaves "HEAD" unchanged

Scenario: [MRTR-EC-04] [Tier C - Integration] Armed Full Auto logs rule entries and continues without halting when Position is oppose or concerns with zero Critical findings
Given a git repository with armed Full Auto Mode for epic "demo"
And Round 1 of "principal_review.md" completes with "Position: oppose", "Strongest-Objection: Prefer SQLite WAL table over JSONL file.", 0 Critical findings, 0 Important findings, and "Verdict: PASS"
When "LifecycleRunner.step_principal_review" evaluates the round
Then Full Auto Mode remains armed (zero hard-halt, zero "disarmed_reason")
And ".devtool/state/full_auto_decisions.demo.jsonl" records exactly one "rule" entry with trigger "REVIEW_OPPOSE_NON_CRITICAL" containing the strongest objection, and Stage 2 advances cleanly to "implementation"

Scenario: [MRTR-ST-04] [Tier C - Integration] Armed Full Auto immediately hard-halts and disarms on Position oppose accompanied by at least one Critical finding
Given a git repository with armed Full Auto Mode for epic "demo"
And Round 1 of "review_results.md" completes with "- **Position**: oppose", "- **Strongest-Objection**: Unauthenticated write endpoint corrupts tenant ledger.", 1 Critical finding, and "- **Verdict**: CHANGES REQUIRED"
When "run_external_review.py triage --epic-dir demo" and "LifecycleRunner.step_cross_model_review" run
Then "triage" emits "- **Action**: CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)" and "- **Oppose-Hard-Halt**: yes"
And "step_cross_model_review" returns False without dispatching Role 2.1 Arbiter, disarms Full Auto with "disarmed_reason" equal to "REVIEW_OPPOSE_CRITICAL", and records a "blocker" pending decision; and "full_auto_mode.render_decisions_report" still renders pre-existing historical "DESIGN_CRITIC_CONCERNS" entries cleanly

Scenario: [MRTR-AR-03] [Tier C - Integration] Armed Full Auto post-cap +1 Arbiter Convergence Pass operates at the 2-round default cap and halts after Round 3 if blockers persist
Given a git repository with armed Full Auto Mode for epic "demo" using the kit default 2-round review cap
And Cross-Model Review Round 2 completes with 1 unresolved Important (or Critical) finding triggering "CIRCUIT_BREAKER_HALT"
When "LifecycleRunner.step_cross_model_review" consumes the single "+1" Arbiter extra round, applies the Role 2.1 plan via Role 2.3, runs Round 3 with "--force", and Round 3 still reports an open blocker
Then Round 3 runs with "--force", zero Round 4 attempt is made, and the runner hard-halts and disarms Full Auto with "PIVOT_EXHAUSTED_FIX_LOOP"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_full_auto_oppose_and_stamp_integration.py::test_mrtr_hp_04_full_auto_stamps_gate2_without_critic_json_and_skips_runner_critic` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_full_auto_oppose_and_stamp_integration.py tests/test_urc_lifecycle_runner_review_config.py tests/test_fam_runner_arbiter.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dtrp_runner_critic_and_reports_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_resume_context.py tests/test_fam_state_and_ledger.py tests/test_fam_lifecycle_hooks.py tests/test_fam_end_to_end_acceptance.py tests/test_pcb_full_auto_stamp_integration.py tests/test_pcb_runner_integration.py tests/test_gfhs_fast_path_and_runner.py tests/test_vint_reports_and_briefs_integration.py tests/test_lifecycle_runner.py tests/test_fpg_runner_personas.py tests/test_g4t_pre_review_gate.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/full_auto_mode.py scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_urc_lifecycle_runner_review_config.py tests/test_fam_runner_arbiter.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_pcb_runner_integration.py tests/test_mrtr_full_auto_oppose_and_stamp_integration.py && ruff format --check tests/test_urc_lifecycle_runner_review_config.py tests/test_fam_runner_arbiter.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_pcb_runner_integration.py tests/test_mrtr_full_auto_oppose_and_stamp_integration.py && mypy scripts/full_auto_mode.py scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_urc_lifecycle_runner_review_config.py tests/test_fam_runner_arbiter.py tests/test_dtrp_full_auto_design_pass_integration.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_pcb_runner_integration.py tests/test_mrtr_full_auto_oppose_and_stamp_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/mrtr-task-05.xml tests/test_mrtr_full_auto_oppose_and_stamp_integration.py` | exit 0; results build/test-results/mrtr-task-05.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **New contract — `full_auto_mode.apply_review_position_outcome`**:
  - Signature: `apply_review_position_outcome(root: Path, epic_slug: str, *, kind: str, round_num: int, sha: str, position: str | None, critical_count: int, provider: str | None, strongest_objection: str = "", now_utc: datetime | None = None) -> dict[str, Any]`.
  - Compute `norm_slug = _require_epic_slug(epic_slug)` and `location = f"{kind}-round{round_num}@{sha[:12]}"`.
  - Return `{"action": "continue", "decision_id": None}` when `position in (None, "", "approve", "no-objection")`.
  - When `position == "oppose" and critical_count >= 1`: disarm Full Auto (`reason="REVIEW_OPPOSE_CRITICAL"`), update checkpoint `event="full_auto_review_oppose_critical"`, record `blocker` pending decision containing `Strongest objection`, and return `{"action": "halt", "halt_code": "REVIEW_OPPOSE_CRITICAL", "decision_id": None}`.
  - When `position in ("oppose", "concerns") and critical_count == 0` (or `position == "concerns"`): set `trigger = "REVIEW_OPPOSE_NON_CRITICAL" if position == "oppose" else "REVIEW_CONCERNS_RECORDED"`; call `log_rule_entry` with `reported_location=location` and rationale naming `provider`, `kind`, `round_num`, and `strongest_objection`, returning `{"action": "continue", "decision_id": entry["decision_id"]}`.
  - Keep `apply_design_critic_outcome` and `DESIGN_CRITIC_*` rendering in `render_decisions_report` intact for historical ledgers.
- **Source (`scripts/resume_context.py`, `validate_full_auto_gate_approval`, `L2280-L2292`)**:
  - Remove the `if gate == 2 and check_gate_approval(...) is None: refusal = _design_pass_refusal(...)` block so `resume_context.py --gate 2 --by full-auto` requires no `critic_design.json` file; keep `if gate == 2: refusal = _load_bearing_stamp_refusal(...)` unchanged.
- **Source (`lifecycle_runner.py`)**:
  - Add `"MAX_ROUNDS_BLOCKERS_REMAINING"` and `"REVIEW_OPPOSE_CRITICAL"` to `HALT_CRITERIA` (`L43-L49`), and add `"REVIEW_OPPOSE_CRITICAL"` to `HARD_HALT_SAFETY_FLOOR_CODES` (`L50-L60`, keeping `"DESIGN_CRITIC_OPPOSE"` in the frozenset so historical halt checks remain safe).
  - Remove `if profile == "epic" and not self._run_critic_step():` (`L4726`) and `if not self._run_critic_step():` (`L6094`), making `_run_critic_step` a no-op returning `True`.
  - In `_record_review_decisions` (`L5594-L5659`), when writing `"fixed in <sha>"` decision cells into `review_results.md` on a sweep round (`0` `Critical` and `0` `Important` findings in that target round), upsert `- **Post-Sweep-SHA**: <full_head_sha>` in the target round's metadata block (immediately after `- **SHA**:`) so post-`AUTO_PASS_FINAL_MINOR_SWEEP` Gate 4 `audit_epic.py` evaluates the code tree as current rather than stale.
  - In `evaluate_circuit_breakers` and `_evaluate_armed_circuit_breaker` (`L3302-L3401`), recognize `"CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)"` and `"CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)"` (and at `round_num >= max_rounds`, when parsed `Action` is not `AUTO_PASS_CLEAN` or `AUTO_PASS_FINAL_MINOR_SWEEP`, inspect open findings via `_extract_review_findings` — never bare `"Critical" in content` which false-matches `"0 Critical"` — mapping open `Critical` -> `MAX_ROUNDS_CRITICAL_REMAINING` and open `Important` -> `MAX_ROUNDS_BLOCKERS_REMAINING`).
  - In `step_principal_review` (`L3500-L3635`) and `step_cross_model_review` (`L6292-L6430`):
    - Extract round `Position`, `Strongest-Objection`, `CLI`, `SHA`, and `Critical` count from the latest round / `triage_stdout`.
    - When `is_armed`: if `cb == "CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)"` or (`position == "oppose"` and `critical_count >= 1`), call `self._hard_halt_full_auto("REVIEW_OPPOSE_CRITICAL", ...)` immediately and return `False` without dispatching Role 2.1 Arbiter. Otherwise, if `position in ("oppose", "concerns")` and `critical_count == 0`, call `fam.apply_review_position_outcome(...)` to log the rule entry before continuing.
  - In `_critic_gate5_block` (`L195-L206`), update the fallback lines on `OSError`/`RuntimeError` from `"**Critic**"` / `critic.REASON_SENTENCES['critic-missing']` to `"**Red-Team Review**"` / `critic.REVIEW_REASON_SENTENCES['review-missing']`. In `_human_read_line` (`L6722-L6745`), replace `_critic_reason_code` with `_review_reason_codes() -> list[str]` calling `_critic_review().evaluate_review_record(self.root, self.epic_slug, self._critic_merge_base())[1]` (defaulting to `["review-missing"]` on `OSError`/`RuntimeError`), stripping stale review/critic codes (`review-concerns`, `same-family-review`, `review-missing`, `critic-concerns`, `critic-missing`) from the receipt before appending live `_review_reason_codes()`. Update `L7199` heading to `"## Red-Team Review Positions and Least-Confident Decisions"`.
- **Amended `tests/test_pcb_runner_integration.py` (`L36`)**:
  - Update `UNIFIED_HEADING = "## Red-Team Review Positions and Least-Confident Decisions"` so `test_pcb_hp_14_the_unified_gate_5_report_names_the_load_bearing_paths_of_each_epic` (`L260`, `L286`) splits `render_unified_gate5_report` on the `ADR 0002` heading; leave all other assertions in `test_pcb_runner_integration.py` untouched (and leave `tests/test_gfhs_fast_path_and_runner.py` and `tests/test_vint_reports_and_briefs_integration.py` untouched, verifying them in `V3` once `_run_critic_step` is removed from `run_gate4` and `_complete_post_review_gate4`).

## Definition of Done

- [x] `resume_context.py --gate 2 --by full-auto` succeeds without `critic_design.json` while keeping `client-production` load-bearing refusal intact, `LifecycleRunner._record_review_decisions` upserts `- **Post-Sweep-SHA**:` on minor-sweep fixes so `evaluate_review_record` evaluates `(current)`, and `lifecycle_runner.py` invokes zero post-convergence `--kind critic` commits (V2, V3) — PASS (exit 0)
- [x] Under armed Full Auto Mode, `Position: oppose` hard-halts with `REVIEW_OPPOSE_CRITICAL` if and only if `>= 1` `Critical` finding is present, logging `REVIEW_OPPOSE_NON_CRITICAL` / `REVIEW_CONCERNS_RECORDED` rule entries and continuing when `Critical == 0` (V2) — PASS (exit 0)
- [x] Armed Full Auto `+1` Arbiter Convergence Pass operates cleanly at the 2-round default cap and halts after Round 3 if blockers persist (V2) — PASS (exit 0)
- [x] Amended and untouched runner, Full Auto, and Gate 4 suites pass cleanly (V2, V3) — PASS (exit 0)
- [x] Lint, format, and type checks pass across all Allowed files (V4) — PASS (ruff check/format + mypy exit 0)
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/mrtr-task-05.xml` (V5) — PASS (8 passed, XML verified)

## Dependencies & Blockers

- Blocked by [Task 02](../../epic/merged_red_team_review_consolidation/task_02_single_record_audit_flags_and_legacy_fallback.md) and [Task 04](../../epic/merged_red_team_review_consolidation/task_04_two_phase_prompts_and_round2_symmetry.md).

## References & Rollback

- Reference HLD: [merged_red_team_review_consolidation.md](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)
- Rollback: Revert `scripts/full_auto_mode.py`, `scripts/resume_context.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, and the five amended test files; delete `tests/test_mrtr_full_auto_oppose_and_stamp_integration.py`.

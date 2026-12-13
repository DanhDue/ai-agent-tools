---
id: "task_07_full_auto_design_pass"
status: "todo"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T23:55:00+07:00"
completedAt: null
labels: ["architecture", "concurrency"]
order: "a07"
review_tier: "full"
---

# Task 07: Full Auto Design Pass: Rule Ledger Entries, the DESIGN_CRITIC_OPPOSE Halt and the Gate 2 Precondition

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

Under Full Auto Mode no human reads the HLD before tasks are written. This task gives the design critic's outcome a consequence there: `concerns` and a missing pass are logged and the run continues, an unresolved `oppose` disarms Full Auto Mode and stops, and Gate 2 cannot be stamped `--by full-auto` with no outcome on record. It carries the HLD's LCD-3: the assumption that the Gate 2 stamp is the one place every Full Auto path passes through.

## Files

Allowed files:
- `scripts/full_auto_mode.py`
- `scripts/resume_context.py`
- `skills/full-auto-on/SKILL.md`
- `skills/full-auto-on/arbiter-and-queue-protocol.md`
- `tests/test_fam_lifecycle_hooks.py`
- `tests/test_fam_end_to_end_acceptance.py`
- `tests/test_dtrp_full_auto_design_pass_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `tests/test_fam_state_and_ledger.py`
- `tests/test_fam_skill_contracts.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The autonomous runner starts at the Principal Review and never executes Stage 2, so no runner step can start the pass; the stamp is the enforcement point (HLD SE-07).
- `log_decision` accepts only decisions made by `ai_architect_reviewer`. A continuation decided by a rule is a different fact and gets its own function, so the validation of real decisions is not loosened (HLD SE-09).
- This task does not call a provider. Task 10 calls `apply_design_critic_outcome` from the review runner.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/full_auto_mode.py` (1688 lines): `arm_full_auto` (L355), `disarm_full_auto` (L518-L539), `is_full_auto_armed` (L555), `enforce_ttl_or_halt` (L574-L668), `_validate_and_normalize_decision_payload` (L923-L1060), `log_decision` (L1062-L1089), `render_decisions_report` (L1241-L1356); new `RULE_PERSONA`, `log_rule_entry`, `apply_design_critic_outcome`.
  - `scripts/resume_context.py`: `validate_full_auto_gate_approval` (L1955-L2014).
  - `tests/test_fam_lifecycle_hooks.py` (Gate 2 stamps at L271-L317 and L733) and `tests/test_fam_end_to_end_acceptance.py` (L337): inserted lines only.
- **Downstream Callers**: `tests/test_fam_state_and_ledger.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_fam_lifecycle_hooks.py`, `tests/test_fam_end_to_end_acceptance.py`, `tests/test_fam_skill_contracts.py`, `scripts/test_resume_context.py`, and `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`.
- **Cross-Platform Bridges**: the Full Auto state file, the decision ledger and the state envelope's pending decisions; the command `resume_context.py --gate 2 --by full-auto`.
- **Target Coverage Threshold**: each row of the outcome table and each branch of the Gate 2 precondition have a test.

### BDD SCENARIOS

Covers: DTRP-ST-05, DTRP-ST-07, DTRP-FR-08

```gherkin
Scenario: [DTRP-ST-05] [Tier C - Integration] A concerns outcome writes one rule entry and is not repeated
Given a repository with Full Auto Mode armed for "demo" and an empty decision ledger
When "apply_design_critic_outcome" is called with position "concerns", provider "codex", strongest_objection "the retry budget is unbounded" and design_sha "abc123abc123abc1"
Then it returns action "continue" and the ledger holds one record with "decision_id" "FAD-01", "trigger" "DESIGN_CRITIC_CONCERNS", "decided_by_persona" "rule", "selected_option" "continue" and "reported_location" "design@abc123abc123"
And Full Auto Mode is still armed
When it is called again with the same arguments
Then the ledger still holds exactly one record

Scenario: [DTRP-ST-07] [Tier C - Integration] Gate 2 cannot be stamped by full-auto without a design pass outcome
Given a repository with Full Auto Mode armed for "demo", Gate 1 recorded and no "critic_design.json"
When "resume_context.py --gate 2 --epic demo --by full-auto --approved \"[FULL-AUTO] tasks locked\"" runs
Then it exits with a non-zero code, stderr names "--kind critic --target design" and Gate 2 is not recorded
When a ledger entry with trigger "DESIGN_CRITIC_MISSING" is written for "demo" and the stamp runs again
Then it exits with code 0 and Gate 2 is recorded by "full-auto"
Given a second repository in the same state with a "critic_design.json" whose position is "oppose" and which has no "overrule"
When the stamp runs
Then it exits with a non-zero code and stderr contains "DESIGN_CRITIC_OPPOSE"
And in a third repository with no Full Auto state, "resume_context.py --gate 2 --epic demo --approved \"tasks confirmed\"" exits with code 0

Scenario: [DTRP-FR-08] [Tier C - Integration] A missing design pass is recorded and does not halt
Given a repository with Full Auto Mode armed for "demo" and an empty decision ledger
When "apply_design_critic_outcome" is called with position None, provider None and design_sha "abc123abc123abc1"
Then it returns action "continue", Full Auto Mode is still armed and the ledger holds one record with "trigger" "DESIGN_CRITIC_MISSING" and "decided_by_persona" "rule"
And the state envelope holds no pending decision for "demo"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_full_auto_design_pass_integration.py::test_dtrp_st_05_a_concerns_outcome_writes_one_rule_entry_and_is_not_repeated` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_full_auto_design_pass_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_state_and_ledger.py tests/test_fam_runner_arbiter.py tests/test_fam_lifecycle_hooks.py tests/test_fam_end_to_end_acceptance.py tests/test_fam_skill_contracts.py scripts/test_resume_context.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/full_auto_mode.py scripts/resume_context.py tests/test_fam_lifecycle_hooks.py tests/test_fam_end_to_end_acceptance.py tests/test_dtrp_full_auto_design_pass_integration.py && ruff format --check scripts/full_auto_mode.py scripts/resume_context.py tests/test_fam_lifecycle_hooks.py tests/test_fam_end_to_end_acceptance.py tests/test_dtrp_full_auto_design_pass_integration.py && mypy scripts/full_auto_mode.py scripts/resume_context.py tests/test_fam_lifecycle_hooks.py tests/test_fam_end_to_end_acceptance.py tests/test_dtrp_full_auto_design_pass_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/full-auto-on/SKILL.md skills/full-auto-on/arbiter-and-queue-protocol.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-07.xml tests/test_dtrp_full_auto_design_pass_integration.py` | exit 0; results build/test-results/dtrp-task-07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/full_auto_mode.py`)**: `log_decision` appends a ledger record with the next `FAD-<NN>` id under a lock, after `_validate_and_normalize_decision_payload` has required `decided_by_persona == "ai_architect_reviewer"` and two or three options. `render_decisions_report` prints whatever persona a record holds. `enforce_ttl_or_halt` is the pattern for a halt: it disarms, records a checkpoint and a `blocker` pending decision through the state envelope. `disarm_full_auto` stores `disarmed_reason`.
- **New contract — rule entries**: `RULE_PERSONA = "rule"`. `log_rule_entry(root, epic_slug, *, trigger, rationale, reported_location, stage="design_critic", now_utc=None) -> dict` appends one record under the existing lock with the next `FAD-<NN>` id, the same keys as a record written by `log_decision`, `decided_by_persona: "rule"`, `decided_by_model: None`, the two options `continue` and `halt`, and `selected_option: "continue"`. When the ledger already holds a record with the same `trigger` and `reported_location` it appends nothing and returns that record. `log_decision` and its validation are not changed. A ledger that holds a rule entry renders through `render_decisions_report` without error.
- **New contract — outcome**: `apply_design_critic_outcome(root, epic_slug, *, position, provider, strongest_objection, design_sha, overruled, now_utc=None) -> dict` returns `{"action": "continue" | "halt", "decision_id": <id or None>}`. `no-objection`: `continue`, no entry. `concerns`: `log_rule_entry(trigger="DESIGN_CRITIC_CONCERNS")` whose rationale holds the provider and the objection, `continue`. `position is None`: `log_rule_entry(trigger="DESIGN_CRITIC_MISSING")`, `continue`. `oppose` with `overruled=True`: `continue`, no entry. `oppose` not overruled: disarm with `disarmed_reason="DESIGN_CRITIC_OPPOSE"`, record a checkpoint with `event: "full_auto_design_critic_oppose"` and a pending decision of kind `blocker` for the epic whose text holds the objection and names `critic-decision --decision` as the way to overrule, exactly as `enforce_ttl_or_halt` writes its own; return `halt`. `reported_location` is `design@<first 12 characters of design_sha>` in both entries.
- **New contract — Gate 2 precondition**: in `validate_full_auto_gate_approval`, for `gate == 2`, after the existing checks, the stamp is refused unless the epic directory holds a `critic_design.json` whose `position` is `no-objection` or `concerns`, or `oppose` with an `overrule` object that has non-empty `words`, or the epic's decision ledger holds a record whose `trigger` is `DESIGN_CRITIC_MISSING`. An unreadable record counts as absent. The refusal for a missing outcome names the command `run_external_review.py run --kind critic --target design --epic-dir <epic_dir> --base <base>`; the refusal for an unresolved `oppose` contains `DESIGN_CRITIC_OPPOSE` and names `critic-decision`. Stamps `--by developer` and every other gate are untouched.
- **Decision — pre-existing tests (LCD-3)**: `tests/test_fam_lifecycle_hooks.py` and `tests/test_fam_end_to_end_acceptance.py` stamp Gate 2 `--by full-auto` on fixtures with no design-pass outcome and expect success. Before each such stamp insert lines that write `.devtool/epic/<epic_dir>/critic_design.json` holding `{"schema_version": 1, "target": "design", "position": "no-objection"}` (a small helper function added to the file is an insertion too). Do not change or remove an existing line of either file. A stamp that cannot be repaired by insertion alone, or a Full Auto path that reaches Stage 3 without this stamp, is a stop: report the file and the line.
- **New contract — prose**: `skills/full-auto-on/SKILL.md` lists `DESIGN_CRITIC_OPPOSE` beside the five existing hard-halt codes in one added line of at most 13 words (the file holds 437 of its 450 words; `tests/test_fam_skill_contracts.py` enforces the cap, which is not raised). `arbiter-and-queue-protocol.md` gains one section, linked from its table of contents, that states the outcome table, the two rule triggers, the halt and how Role 1.0 overrules it.
- The new test file builds its own repository, state directory and ledger with helpers it defines itself; it does not import `tests/dtrp_support.py`, which this task is not ordered after.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [ ] A `concerns` outcome writes one rule entry with `decided_by_persona` `rule` and `reported_location` `design@<sha12>`, and a repeated call writes none (V2)
- [ ] A missing pass writes a `DESIGN_CRITIC_MISSING` entry, leaves Full Auto Mode armed and records no pending decision (V2)
- [ ] An unresolved `oppose` disarms with `DESIGN_CRITIC_OPPOSE`, records the checkpoint and a `blocker` pending decision, and returns `halt` (V2)
- [ ] The Gate 2 stamp `--by full-auto` is refused with no outcome and with an unresolved `oppose`, accepted with a `DESIGN_CRITIC_MISSING` entry, and a developer stamp is unaffected (V2)
- [ ] Every Full Auto suite and `scripts/test_resume_context.py` pass, with inserted lines only in the two pre-existing test files (V3)
- [ ] Lint, format, type and document checks pass (V4)
- [ ] The assigned scenarios pass with a fresh JUnit report (V5)

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `scripts/full_auto_mode.py`, `scripts/resume_context.py`, the two `full-auto-on` documents and the two pre-existing test files; delete `tests/test_dtrp_full_auto_design_pass_integration.py`.

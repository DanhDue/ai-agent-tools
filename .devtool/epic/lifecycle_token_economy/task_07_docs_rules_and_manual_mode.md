---
id: "task_07_docs_rules_and_manual_mode"
status: "todo"
priority: "high"
assignee: null
epic: "lifecycle_token_economy"
dueDate: null
created: "2026-12-02T01:00:00+07:00"
modified: "2026-12-02T01:00:00+07:00"
completedAt: null
labels: ["docs", "governance", "contract"]
order: "a07"
review_tier: "full"
---

# Task 07: Documents, Rules and Manual Mode

Epic: [lifecycle_token_economy](lifecycle_token_economy.md)

## Requirement Analysis

Make the documents say what the code now does: AUTO MODE starts the runner detached and waits for
it, the runner is Role 2.2, incidents are decided by a bounded resolver, and interactive
orchestration is the manual mode. Three of the files have no size headroom, so every addition is
paid for by moving existing text to a reference.

## Files

Allowed files:
- `skills/dev-lifecycle/SKILL.md`
- `skills/dev-implementation/SKILL.md`
- `skills/dev-lifecycle/references/autonomous-mode.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `skills/dev-lifecycle/references/governance-checklists.md`
- `rules/CRITICAL_RULES.md`
- `docs/lifecycles.en.md`
- `RELEASE_NOTES.md`
- `scripts/test_lifecycle_document_contract.py`
- `tests/test_g4t_pre_review_gate.py`
- `tests/test_gfhs_end_to_end_acceptance.py`
- `tests/test_lte_docs_and_rules.py` (new)

Read-only context:
- `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`
- `.devtool/epic/lifecycle_token_economy/bdd_scenarios.md`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `skills/dev-lifecycle/references/incident-resolver-brief.md`
- `scripts/personas.default.json`
- `CLAUDE.md`
- `tests/test_fpg_governance_text.py`
- `tests/test_trc_reviewer_briefs_and_governance.py`
- `tests/test_urc_end_to_end_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:writing-skills` and `d3nexus:doc_quality_check`.
- `rules/CRITICAL_RULES.md` loads into every session of every project, so it stays within its
  8,192-byte and 1,000-word caps; detail belongs in `governance-checklists.md`.
- The documents describe behaviour that Tasks 05 and 06 implemented; they must use the exact flag,
  action and halt-reason names from the Module Contracts table.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `rules/CRITICAL_RULES.md` (8,192 bytes, 979 words): section 5 item 1 (Option 1 text) and
    section 8 items 2 and 3 (Role 2.2, session map).
  - `skills/dev-lifecycle/SKILL.md` (2,498 words): "Handoff Choice", "Autonomous Mode", "Stage 3",
    "Red Flags".
  - `skills/dev-implementation/SKILL.md` (4,395 words): the Phase 2 introduction.
  - `skills/dev-lifecycle/references/autonomous-mode.md`, `orchestration-roles.md`,
    `governance-checklists.md`, `docs/lifecycles.en.md`, `RELEASE_NOTES.md`.
  - `scripts/test_lifecycle_document_contract.py` (487 lines): the AUTO MODE literals (`L100-L108`,
    `L325-L375`).
  - `tests/test_g4t_pre_review_gate.py` (621 lines):
    `test_g4t_ar_07_skills_and_rules_state_the_new_order_within_their_size_caps` (`L556-L571`).
  - `tests/test_gfhs_end_to_end_acceptance.py` (429 lines):
    `test_gfhs_hp_05_skills_sync_verify_section_28_and_caps` (`L136-L354`).
  - `tests/test_lte_docs_and_rules.py` (new): Tier C1 text tests for the three covered scenarios.
- **Downstream Callers**: text tests `scripts/test_lifecycle_document_contract.py`,
  `tests/test_g4t_pre_review_gate.py`, `tests/test_gfhs_end_to_end_acceptance.py` (in Allowed
  files), `tests/test_fpg_governance_text.py`, `tests/test_tto_docs_and_slimming.py`,
  `tests/test_token_throttling_acceptance.py`, `tests/test_trc_reviewer_briefs_and_governance.py`,
  `tests/test_urc_end_to_end_acceptance.py`, `scripts/test_verifiable_handoff_text.py`
  (read-only); `scripts/verify.sh` sections 1 to 10.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: not applicable (documentation).

### BDD SCENARIOS

Covers: LTE-HP-13, LTE-ST-07, LTE-AR-06

```gherkin
Scenario: [LTE-HP-13] [Tier C - Integration] The lifecycle documents describe the runner-first AUTO MODE
Given the repository root of this checkout
When "skills/dev-lifecycle/SKILL.md", "skills/dev-lifecycle/references/autonomous-mode.md" and "rules/CRITICAL_RULES.md" are read
Then the dev-lifecycle skill contains "--detach" and "--wait" in its Handoff Choice section
And autonomous-mode.md contains "RETRY", "DIAGNOSE_FIX", "WAIT_HOST", "ESCALATE", "--status" and "incident_policy"
And section 5 of CRITICAL_RULES.md contains "lifecycle_runner.py" and does not contain "Stage 3 runs here"

Scenario: [LTE-ST-07] [Tier C - Integration] The role documents name the new commands and forbid polling
Given the repository root of this checkout
When "skills/dev-lifecycle/references/orchestration-roles.md" and the Red Flags section of "skills/dev-lifecycle/SKILL.md" are read
Then orchestration-roles.md contains "--detach", "--wait", "--status" and "incident-resolver"
And the Red Flags section contains a bullet that includes "Polling" and "--wait"

Scenario: [LTE-AR-06] [Tier C - Integration] Rule and skill size caps hold after the documentation change
Given the repository root of this checkout
When "rules/CRITICAL_RULES.md", "skills/dev-lifecycle/SKILL.md" and "skills/dev-implementation/SKILL.md" are read
Then CRITICAL_RULES.md is at most 8192 bytes and 1000 words
And dev-lifecycle/SKILL.md is at most 2500 words and dev-implementation/SKILL.md at most 4500 words
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py::TestLteDocsAndRules_Integration::test_lte_hp_13_documents_describe_runner_first_auto_mode` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest scripts/test_lifecycle_document_contract.py scripts/test_verifiable_handoff_text.py && env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_pre_review_gate.py tests/test_gfhs_end_to_end_acceptance.py tests/test_fpg_governance_text.py tests/test_tto_docs_and_slimming.py tests/test_token_throttling_acceptance.py tests/test_lte_skill_mass.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_urc_end_to_end_acceptance.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py && ruff format --check scripts/test_lifecycle_document_contract.py tests/test_g4t_pre_review_gate.py tests/test_gfhs_end_to_end_acceptance.py tests/test_lte_docs_and_rules.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/test_lifecycle_document_contract.py tests/test_g4t_pre_review_gate.py tests/test_gfhs_end_to_end_acceptance.py tests/test_lte_docs_and_rules.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py --junitxml=build/test-results/lte_task_07.xml` | exit 0; results build/test-results/lte_task_07.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`rules/CRITICAL_RULES.md` section 5 item 1)**: Option 1 ends with "Stage 3 runs here as
  Role 2.2 (`orchestrator`)."
- **Source (`skills/dev-lifecycle/SKILL.md` "Handoff Choice")**: option 1 says "Stage 3 uses this
  session's model (state `orchestrator` binding)".
- **Source (`scripts/test_lifecycle_document_contract.py` `L100-L108`, `L325-L375`)**: the tests
  assert the literals "Triển khai (tự động)" in the skill and the lifecycle document and
  "1. **Triển khai (tự động)**" in a reference. These literals stay.
- **Source (size tests)**: `tests/test_g4t_pre_review_gate.py` and
  `tests/test_gfhs_end_to_end_acceptance.py` assert `rules/CRITICAL_RULES.md` at most 8,192 bytes
  and 1,000 words, `skills/dev-lifecycle/SKILL.md` at most 2,500 words and
  `skills/dev-implementation/SKILL.md` at most 4,500 words. These limits are not changed.
- **Source (Tasks 05 and 06)**: flags `--detach`, `--wait [--timeout]`, `--status`; exit codes 3
  (already running), 124 (wait timeout); actions `RETRY`, `DIAGNOSE_FIX`, `WAIT_HOST`, `ESCALATE`;
  halt reasons `INCIDENT_ESCALATED`, `INCIDENT_REPEATED`, `INCIDENT_BUDGET_EXHAUSTED`,
  `INCIDENT_SCOPE_VIOLATION`; configuration `incident_policy` and `headless_flags`.
- **Source (`tests/test_fpg_governance_text.py` `L140-L163`, read-only)**: section 8 of
  `rules/CRITICAL_RULES.md` must contain the tokens `ai_architect_reviewer`, `orchestrator`,
  `programmer`, `dev-config`, `--checkpoint`, `gate2_tasks_locked`, `subagent_returned`,
  `wave_merged`, `model_unavailable`, `turn_budget`, `low_quota_stop`, `quota_low`, `low-quota`,
  `quota-check` and the words "session map" (any case); section 5 must contain "Role 2.2" and
  "orchestrator"; section 6 must contain "Role 2.1", "Role 2.3" and "fix-planner".
  `tests/test_trc_reviewer_briefs_and_governance.py` (`L323-L473`) and
  `tests/test_urc_end_to_end_acceptance.py` assert further substrings of the rules and skills.
- **New contract — CRITICAL_RULES section 5 item 1**: Option 1 states that the session starts
  `lifecycle_runner.py --epic <slug> --detach`, arms `--wait`, and stops until the runner halts or
  reaches Gate 5, and that the runner is Role 2.2 (`orchestrator`). The sentence "Stage 3 runs
  here as Role 2.2 (`orchestrator`)." is replaced, so section 5 still contains "Role 2.2",
  "orchestrator" and the literal `lifecycle_runner.py`.
- **New contract — CRITICAL_RULES section 8**: Role 2.2 is described as the runner in AUTO MODE
  and as the session only in manual mode. Every token and substring that a read-only test asserts
  in sections 5, 6 and 8 stays in its section: before moving or rewording a sentence, search the
  three read-only governance suites for its words. Text displaced to stay within the caps moves
  verbatim to `governance-checklists.md` under a heading that the rule links to, and only text
  that no read-only test asserts may be displaced.
- **New contract — dev-lifecycle skill**: "Handoff Choice" option 1 names `--detach` and `--wait`
  and says the session makes no orchestration calls while the runner owns the epic. "Autonomous
  Mode" becomes the description of the default path and names the incident step in one sentence
  with a link to `references/autonomous-mode.md`. "Red Flags" gains one bullet that starts with
  "Polling" and tells the reader to use `--wait` instead of repeated short waits. The file stays
  within 2,500 words by moving displaced text verbatim to `references/`.
- **New contract — dev-implementation skill**: the Phase 2 introduction states in one sentence
  that Phase 2 as written is the manual mode and that AUTO MODE runs the same steps inside
  `lifecycle_runner.py`. No section is moved (`[SE-01]`); the file stays within 4,500 words.
- **New contract — autonomous-mode.md**: documents the three flags with their exit codes, the
  runner and log files, the incident flow with the four actions, the four halt reasons, the guards
  and `incident_policy` with its defaults, and `--status`. The state diagram gains the incident
  loop.
- **New contract — orchestration-roles.md**: the role matrix states that in AUTO MODE the runner
  is Role 2.2, lists `--detach`, `--wait` and `--status` as the session's only runner commands,
  and adds `incident-resolver` as a Role 2.1 read-only dispatch.
- **New contract — docs and release notes**: `docs/lifecycles.en.md` shows the runner-first
  Stage 3; `RELEASE_NOTES.md` gains an entry for this epic that names `headless_flags`,
  `resume_context.py --full`, the token report and the manual mode. No `.vi.md` file is opened or
  changed.
- **New contract — existing text tests**: a test in the three Allowed test files that asserts a
  sentence this task rewrites is updated to the new sentence, or retargeted to the reference file
  when the sentence moved verbatim. Size assertions are not changed. No other assertion is removed
  or weakened.
- **New contract — tests**: every test is a method of the named `_Integration` class and its
  docstring starts with its bracketed scenario ID. Everything is built under `tmp_path` with
  `GIT_CONFIG_GLOBAL=/dev/null`; production modules are loaded by path under a private name so a
  patch cannot leak to other suites; no test starts a model CLI or reads the real
  `~/.claude/projects`.

## Definition of Done

- [ ] The lifecycle skill, the autonomous-mode reference and CRITICAL_RULES describe the runner-first AUTO MODE with the exact flag and action names (V2, V5)
- [ ] The role matrix names the session's runner commands and the incident resolver; Red Flags forbids polling (V2, V5)
- [ ] CRITICAL_RULES stays within 8192 bytes and 1000 words, dev-lifecycle within 2500 words and dev-implementation within 4500 words (V2, V3, V5)
- [ ] Existing document-contract and governance text suites pass (V3)
- [ ] Links, anchors and frontmatter checks pass (V4)
- [ ] The release notes entry reads correctly to a consumer of the plugin (Gate 5)

## Dependencies & Blockers

- Blocked by [Task 03](task_03_skill_mass_reduction.md) and [Task 06](task_06_incident_decision_step.md).

## References & Rollback

- Reference HLD: [lifecycle_token_economy.md](lifecycle_token_economy.md)
- Rollback: revert the eight documents and the three existing test files; delete `tests/test_lte_docs_and_rules.py`.

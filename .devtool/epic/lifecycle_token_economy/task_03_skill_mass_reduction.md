---
id: "task_03_skill_mass_reduction"
status: "done"
priority: "high"
assignee: null
epic: "lifecycle_token_economy"
dueDate: null
created: "2026-12-02T01:00:00+07:00"
modified: "2026-12-01T18:51:00Z"
completedAt: "2026-12-01T18:51:00Z"
labels: ["docs", "skills", "token-economy"]
order: "a03"
---

# Task 03: Skill Mass Reduction

Epic: [lifecycle_token_economy](lifecycle_token_economy.md)

## Requirement Analysis

`skills/task-observer/SKILL.md` (31,799 bytes) is loaded at the start of every interactive session
and `skills/subagent-driven-development/SKILL.md` (38,538 bytes) for every plan execution. Move
whole sections verbatim into each skill's `references/` so the first is at most 6,144 bytes and the
second at most 20,480 bytes, leaving a short stub with a link and a "read when" hint for each moved
section. `skills/dev-implementation/SKILL.md` is not touched (`[SE-01]`).

## Files

Allowed files:
- `skills/task-observer/SKILL.md`
- `skills/task-observer/references/*.md`
- `skills/task-observer/README.md`
- `skills/subagent-driven-development/SKILL.md`
- `skills/subagent-driven-development/references/*.md` (new)
- `tests/test_tto_docs_and_slimming.py`
- `tests/test_task_observer_id_allocator.py`
- `tests/test_token_throttling_acceptance.py`
- `tests/test_ohk2_skill_docs.py`
- `tests/test_awso_end_to_end_acceptance.py`
- `tests/test_ohk_docs_and_acceptance.py`
- `tests/test_trc_reviewer_briefs_and_governance.py`
- `tests/test_tto_external_review.py`
- `tests/test_lte_skill_mass.py` (new)

Read-only context:
- `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`
- `.devtool/epic/lifecycle_token_economy/bdd_scenarios.md`
- `CLAUDE.md`
- `skills/writing-skills/SKILL.md`
- `tests/test_fpg_governance_text.py`
- `hooks/session-start`

## Design Rationale & Applicable Skills

- Apply `d3nexus:writing-skills` and `d3nexus:doc_quality_check`.
- A skill loaded unconditionally is part of the base prompt; both runtimes load references by
  progressive disclosure, so bulk belongs there.
- Moving whole sections verbatim keeps every instruction; only where it lives changes.
- A phrase asserted by a test that is not in Allowed files must stay in `SKILL.md`, because that
  test cannot be retargeted in this task.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/task-observer/SKILL.md` (531 lines): sections "Session Start Protocol" (4,819 bytes),
    "What to Watch For" (3,176), "How to Log" (9,611), "Archival on Write" (639), "Surfacing
    Protocol" (2,299), "Acting on Observations" (2,462).
  - `skills/subagent-driven-development/SKILL.md`: sections "Setup" (4,350 bytes), "Model
    Selection" (2,798), "3. Review the task" (5,519), "4. The fix loop" (3,441), "Example
    Workflow" (2,403).
  - `tests/test_tto_docs_and_slimming.py` (256 lines):
    `test_tto_hp_05_slimmed_rules_and_skills_caps` (`L31-L87`),
    `test_tto_hp_05_lifecycle_word_caps` (`L90-L144`).
  - `tests/test_token_throttling_acceptance.py` (1222 lines):
    `test_tto_fr_04_quantitative_byte_caps_and_fail_loud` (`L1030-L1199`).
  - `tests/test_awso_end_to_end_acceptance.py` (608 lines):
    `test_awso_ar_05_skill_docs_and_verify_section_29` (`L354-L415`).
  - `tests/test_ohk_docs_and_acceptance.py` (419 lines):
    `test_ohk_hp_06_skill_contracts_and_directives` (`L124-L270`).
  - `tests/test_trc_reviewer_briefs_and_governance.py` (473 lines):
    `test_trc_ar_01_governance_exceptions_and_caps` (`L323-L473`).
  - `tests/test_tto_external_review.py` (734 lines): the module-level skill path constants
    (`L15-L30`).
  - `tests/test_lte_skill_mass.py` (new): Tier C1 tests for the three covered scenarios.
- **Downstream Callers**: the eight pinned test files in Allowed files; `scripts/verify.sh`
  sections 1 to 10 (frontmatter, links, anchors, size checks);
  `tests/test_fpg_governance_text.py` (read-only; it reads the subagent skill).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: not applicable (documentation).

### BDD SCENARIOS

Covers: LTE-HP-05, LTE-ST-05, LTE-AR-07

```gherkin
Scenario: [LTE-HP-05] [Tier C - Integration] The slimmed skills stay under their byte caps
Given the repository root of this checkout
When the byte sizes of "skills/task-observer/SKILL.md" and "skills/subagent-driven-development/SKILL.md" are read
Then the first is at most 6144 and the second at most 20480
And each file's frontmatter has exactly the keys "name" and "description"

Scenario: [LTE-ST-05] [Tier C - Integration] Sections moved out of a skill exist once in its references and are linked
Given the repository root of this checkout
When the Markdown files under "skills/task-observer/references/" and "skills/subagent-driven-development/references/" are read
Then each of the headings "How to Log", "Session Start Protocol", "Surfacing Protocol" and "Acting on Observations" occurs in exactly one task-observer reference file
And each of the headings "Setup", "Model Selection" and "Example Workflow" occurs in exactly one subagent-driven-development reference file
And each SKILL.md contains a relative link to every reference file that holds one of those headings

Scenario: [LTE-AR-07] [Tier C - Integration] Links and anchors resolve after the skill text moves
Given the repository root of this checkout
When "bash scripts/verify.sh --static-only --quiet" runs
Then the exit code is 0
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_skill_mass.py::TestLteSkillMass_Integration::test_lte_hp_05_slimmed_skills_stay_under_their_caps` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_skill_mass.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_tto_docs_and_slimming.py tests/test_task_observer_id_allocator.py tests/test_token_throttling_acceptance.py tests/test_ohk2_skill_docs.py tests/test_awso_end_to_end_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_tto_external_review.py tests/test_fpg_governance_text.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py && ruff format --check tests/test_tto_docs_and_slimming.py tests/test_task_observer_id_allocator.py tests/test_token_throttling_acceptance.py tests/test_ohk2_skill_docs.py tests/test_awso_end_to_end_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_tto_external_review.py tests/test_lte_skill_mass.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_tto_docs_and_slimming.py tests/test_task_observer_id_allocator.py tests/test_token_throttling_acceptance.py tests/test_ohk2_skill_docs.py tests/test_awso_end_to_end_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_tto_external_review.py tests/test_lte_skill_mass.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_skill_mass.py --junitxml=build/test-results/lte_task_03.xml` | exit 0; results build/test-results/lte_task_03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`CLAUDE.md`)**: `SKILL.md` frontmatter is exactly `name` and `description`; bulk
  material belongs in the skill's `references/`.
- **Source (`skills/task-observer/`)**: `references/` already holds `environments.md`,
  `migration.md`, `observation-log.md`, `signals.md`, `skill-authoring.md` and `weekly-review.md`,
  and `SKILL.md` has a section "Reference files — load on demand, not up front". The skill is
  vendored under CC BY 4.0 (`LICENSE.txt`).
- **Source (existing size tests)**: `test_tto_hp_05_slimmed_rules_and_skills_caps` and
  `test_tto_fr_04_quantitative_byte_caps_and_fail_loud` already pin size caps and the position of
  `<SUBAGENT-STOP>` for these skills. Their limits are kept or tightened, never raised.
- **Source (`skills/subagent-driven-development/`)**: the directory holds `implementer-prompt.md`,
  `task-reviewer-prompt.md`, `re-review-prompt.md` and `scripts/`; it has no `references/` yet.
- **Source (sizes)**: in `skills/task-observer/SKILL.md` the frontmatter is 1,052 bytes, the
  title block (`L24-L62`) 2,348 bytes of which the workspace-anchor prose (`L43-L61`) is 1,253,
  the reference index (`L63-L92`) 1,680, "When to Observe" 491, "Quick Reference" 2,003,
  "Referencing Observations" 428 and "Taxonomy (quick version)" 586. In
  `skills/subagent-driven-development/SKILL.md` "Common Rationalizations" is 1,492 bytes.
- **Source (`tests/test_fpg_governance_text.py` `L165-L190`, read-only)**:
  `skills/subagent-driven-development/SKILL.md` must still match the regular expression
  `Role 2\.[123]`, and must contain "fix-planner" if it contains "plan-first".
- **New contract — task-observer**: move the sections "Session Start Protocol", "How to Log",
  "Surfacing Protocol" and "Acting on Observations" whole and verbatim, each keeping its heading
  text, into files under `skills/task-observer/references/` (a new file per section, or an
  existing reference file when its topic matches). Each heading must then occur in exactly one
  reference file. "What to Watch For", "Archival on Write", "Quick Reference", "Referencing
  Observations", "Taxonomy (quick version)" and the workspace-anchor prose of the title block may
  move the same way, as many as needed to reach the cap. `SKILL.md` keeps the frontmatter
  unchanged, the `<SUBAGENT-STOP>` block directly after it (a test asserts that position), the
  title heading with its opening paragraph, "When to Observe" and the reference index. The stub
  for each moved section is one line in the reference index: a relative link to the file and a
  "read when" hint. `SKILL.md` is at most 6,144 bytes.
- **New contract — subagent-driven-development**: create `references/` and move the sections
  "Setup", "Model Selection" and "Example Workflow" whole and verbatim, each keeping its heading
  text, each into exactly one reference file; "3. Review the task", "4. The fix loop" and "Common
  Rationalizations" may move the same way when needed to reach the cap. `SKILL.md` keeps the
  frontmatter, "When to Use", "The Process", "The Task Loop" with its numbered steps (a moved
  step keeps its heading and a stub), "Final Review" and "Finish", and is at most 20,480 bytes.
  After the moves `SKILL.md` must still name at least one of "Role 2.1", "Role 2.2" or "Role 2.3":
  the stub line of a moved section that named a role names that role. The three prompt files stay
  where they are.
- **New contract — verbatim**: moved text is not reworded. The only new prose is the stub lines
  and, in `skills/task-observer/README.md`, one sentence under a "Modifications" heading stating
  that sections were moved to `references/` on 2026-12-02 without changing their wording.
- **New contract — pinned phrases**: before moving a section, search every test under `tests/` and
  `scripts/` for string literals that occur in it. For a test in Allowed files, change only the
  path it reads so the same literal is asserted against the reference file. For a test outside
  Allowed files (`tests/test_fpg_governance_text.py` among them), leave the asserted sentence in
  `SKILL.md`. No assertion is removed or weakened.
- **New contract — links**: every relative link and anchor in the moved text is adjusted for its
  new directory so `bash scripts/verify.sh --static-only --quiet` passes.
- **New contract — tests**: every test is a method of the named `_Integration` class and its
  docstring starts with its bracketed scenario ID. Everything is built under `tmp_path` with
  `GIT_CONFIG_GLOBAL=/dev/null`; production modules are loaded by path under a private name so a
  patch cannot leak to other suites; no test starts a model CLI or reads the real
  `~/.claude/projects`.

## Definition of Done

- [x] `skills/task-observer/SKILL.md` is at most 6144 bytes and `skills/subagent-driven-development/SKILL.md` at most 20480 bytes, each with exactly `name` and `description` in frontmatter (V2, V5) — task-observer/SKILL.md 5295 bytes, subagent-driven-development/SKILL.md 19663 bytes, frontmatter name+description; V2 exit 0, 3 passed; V5 exit 0
- [x] Each moved heading named in LTE-ST-05 occurs in exactly one reference file and is linked from its SKILL.md (V2, V5) — 4 task-observer and 3 subagent headings each once in one reference file, linked from SKILL.md; V2 exit 0, 3 passed; V5 exit 0
- [x] Links, anchors and frontmatter checks pass (V4) — V4 exit 0 (ruff, ruff format, mypy, verify.sh --static-only --quiet)
- [x] Every pinned suite passes with no assertion removed or weakened (V3) — V3 exit 0, 83 passed; pinned literals retargeted to the reference file, none removed
- [x] The task-observer README records the modification (Gate 5) — README.md '## Modifications' sentence added; for Gate 5 review

## Dependencies & Blockers

- None.

## References & Rollback

- Reference HLD: [lifecycle_token_economy.md](lifecycle_token_economy.md)
- Rollback: revert both `SKILL.md` files, the README and the pinned tests; delete the new reference files and `tests/test_lte_skill_mass.py`.

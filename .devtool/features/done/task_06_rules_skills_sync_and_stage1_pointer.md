---
id: "task_06_rules_skills_sync_and_stage1_pointer"
status: "done"
priority: "high"
assignee: null
epic: "merged_red_team_review_consolidation"
dueDate: null
created: "2026-12-16T10:35:00+07:00"
modified: "2026-12-16T07:17:37Z"
completedAt: "2026-12-16T07:17:37Z"
labels: ["architecture", "contract", "documentation"]
order: "a06"
review_tier: "full"
---

# Task 06: Synchronize Rules, Lifecycle/Review Skills, Stage 1 Opt-In Pointer (Obs 2417), and CHANGELOG

Epic: [merged_red_team_review_consolidation](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)

## Requirement Analysis

All governance rules, lifecycle skills, review skills, config references, and Full Auto instructions must match the consolidated `ADR 0002` (`docs/adr/0002-fold-critic-into-cross-family-reviews.md`) runtime while obeying every strict UTF-8 byte cap, word ceiling, relative-link check, and CLI subparser check enforced by `scripts/verify.sh` (`LCD-3`). In addition, `skills/dev-brainstorming/SKILL.md` (`User Review Gate`) must document that Role 1.0 is the default second viewpoint at Gate 1 and provide the opt-in pre-Gate-1 cross-family review command (`--kind principal --doc <spec_path> --base <base_branch> --auto-quota`, closing `Observation 2417`). Because `rules/CRITICAL_RULES.md` matches `.agents/config/charter.json` `load_bearing_paths`, this task carries `review_tier: "full"` (`R10`).

## Files

Allowed files:
- `rules/CRITICAL_RULES.md`
- `skills/dev-brainstorming/SKILL.md`
- `skills/dev-designer/SKILL.md`
- `skills/dev-designer/references/design-risk-sections.md`
- `skills/dev-lifecycle/SKILL.md`
- `skills/dev-lifecycle/references/autonomous-mode.md`
- `skills/dev-lifecycle/references/principal-review.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `skills/principal-review/SKILL.md`
- `skills/principal-review/references/document-triage.md`
- `skills/cross-model-review/SKILL.md`
- `skills/cross-model-review/references/review-triage.md`
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/gate4-semantic-integrity.md`
- `skills/dev-implementation/references/critic-review.md`
- `skills/dev-config/SKILL.md`
- `skills/dev-config/references/critic-settings.md`
- `skills/full-auto-on/SKILL.md`
- `skills/full-auto-on/arbiter-and-queue-protocol.md`
- `CHANGELOG.md`
- `tests/test_dtrp_docs_contract_integration.py` (amend) — ADR 0002 updates lifecycle, review, config, and Full Auto documentation contracts from standalone --kind critic to Merged Red-Team Reviews
- `tests/test_dtrp_design_risk_consumers_integration.py` (amend) — ADR 0002 updates dev-designer and design-risk-sections from pre-Gate-2 critic_design.json pass to post-Gate-2 cross-family Principal Review Round 1
- `tests/test_pcb_docs_contract_integration.py` (amend) — ADR 0002 updates gate4-semantic-integrity reason-code table from critic-concerns to review-concerns and arbiter-and-queue-protocol Section 7 heading
- `tests/test_mrtr_docs_and_stage1_pointer_integration.py` (new)

Read-only context:
- `.devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md`
- `.devtool/epic/merged_red_team_review_consolidation/bdd_scenarios.md`
- `docs/adr/0002-fold-critic-into-cross-family-reviews.md`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `tests/test_fam_skill_contracts.py`
- `tests/test_tto_docs_and_slimming.py`
- `tests/test_rpe_lifecycle_and_docs.py`
- `tests/test_fpg_governance_text.py`
- `scripts/test_lifecycle_document_contract.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:doc_quality_check`.
- `LCD-3`: `rules/CRITICAL_RULES.md` is `8189 / 8192` bytes (`980 / 1000` words) and `skills/full-auto-on/SKILL.md` is `449 / 450` words on `main`. Every edit in those two files MUST replace or trim tokens cleanly so UTF-8 byte and word counts stay below their hard ceilings (`<= 8192` bytes / `<= 1000` words for `CRITICAL_RULES.md`; `<= 450` words for `full-auto-on/SKILL.md`; `<= 22528` bytes for `dev-designer/SKILL.md`; `<= 2500` words for `dev-lifecycle/SKILL.md`; `<= 4500` words for `dev-implementation/SKILL.md`) while keeping every required phrase pinned by `test_fam_skill_contracts.py`, `test_tto_docs_and_slimming.py`, `test_fpg_governance_text.py`, `test_trc_reviewer_briefs_and_governance.py`, and `scripts/test_lifecycle_document_contract.py`.
- Running after `Task 03` and `Task 04` ensures `run_external_review.py` already exposes the `review-report` subparser when `test_fpg_governance_text.py` validates quoted CLI commands across `rules/` and `skills/`.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `rules/CRITICAL_RULES.md` (86 lines): Rule 6 (`L44-L53`, update `3-Round` / `default 3` -> `2-Round` / `default 2`, `(Rounds 1–2)` -> `(Round 1)`, keep `--epic-dir <epic_dir>` on `run_external_review.py triage --kind principal --epic-dir <epic_dir>` on `L50`, add `MAX_ROUNDS_BLOCKERS_REMAINING` and `REVIEW_OPPOSE_CRITICAL` to `Halt criteria` on `L52`, and apply exact non-pinned trims on `L50`, `L76`, and `L80-L81` keeping `CRITICAL_RULES.md` at `8172 <= 8192` bytes and `972 <= 1000` words without removing any baseline phrase checked by `test_fam_skill_contracts.py:185-218`, `test_fpg_governance_text.py:218-224,454-479`, or `test_trc_reviewer_briefs_and_governance.py:323-345`; never add `"APPROVED"` in Rule 6).
  - `skills/dev-brainstorming/SKILL.md` (278 lines): `User Review Gate` (`L236-L243`, add Role 1.0 default second-viewpoint sentence and opt-in `python3 skills/dev-implementation/resources/scripts/run_external_review.py run --kind principal --doc <spec_path> --base <base_branch> --auto-quota` pointer).
  - `skills/dev-designer/SKILL.md` (`L41`, `L83`) & `skills/dev-designer/references/design-risk-sections.md` (`L107-L131`): replace `critic-eligibility` / pre-Gate-2 `critic_design.json` design pass with `dev_config.py review` `Cross-family review eligible:` quoting and post-Gate-2 cross-family Principal Review Round 1 (preserving `../../dev-lifecycle/references/project-charter.md` link and `BACK_PRESSURE:` Rule 3).
  - `skills/dev-lifecycle/SKILL.md` (`L24-L25`, `L90`, `L118`), `references/autonomous-mode.md` (`L54`, `L68-L72`), `references/principal-review.md` (`L17`, `L28-L35`, `L57`), `references/orchestration-roles.md` (`L94`, `L98`): update to 2-round Merged Red-Team funnel, `MAX_ROUNDS_BLOCKERS_REMAINING`, `review-report`, and zero post-convergence critic step.
  - `skills/principal-review/SKILL.md` & `references/document-triage.md`, `skills/cross-model-review/SKILL.md` & `references/review-triage.md`: update to 2-round Merged Red-Team funnel, Phase A (`Position`, `Strongest-Objection`, `Top-3-Risks`) + Phase B, Round 2 Shared-State Symmetry Rule, and load-bearing cross-family `exit 3` (preserving `**Low risk**` / `**High risk**` wording checked by `test_fpg_governance_text.py:618` and armed Arbiter tokens checked by `test_fam_skill_contracts.py:220`).
  - `skills/dev-implementation/SKILL.md` (`L266`, `L298-L325`), `references/gate4-semantic-integrity.md` (`L96-L134`), `references/critic-review.md` (`L1-L101`): remove post-convergence `--kind critic` pass, replace `critic-concerns` / `critic-missing` with `review-concerns` / `same-family-review` / `review-missing` under `### Red-Team Review` (with historical `critic_review.json` fallback), update `review-report` (`critic-report` alias), and keep `critic-review.md` linked with valid ToC documenting consolidated Red-Team review + legacy record fallback.
  - `skills/dev-config/SKILL.md` (`L31`, `L39`, `L120-L123`) & `references/critic-settings.md` (`L1-L80`): update default pass caps to `2`, document `Cross-family review eligible:` and `review.critic_priority` deprecation (`--reset` supported; set exits `2`).
  - `skills/full-auto-on/SKILL.md` (`L3`, `L28`, `L35`, `L39`, keep `<= 450` words at `444` words!) & `arbiter-and-queue-protocol.md` (`L93-L96`, `L122`, `L140`, `L144-L159`): add `MAX_ROUNDS_BLOCKERS_REMAINING` to Role 2.1 Arbitration (`L28`), replace `DESIGN_CRITIC_OPPOSE` with `REVIEW_OPPOSE_CRITICAL` (`L39`), document `REVIEW_OPPOSE_NON_CRITICAL` / `REVIEW_CONCERNS_RECORDED` rule entries and `+1` post-Round-2 Arbiter pass, and update Section 7 to `## 7. Merged Red-Team Stance and the Gate 2 Stamp` (retaining `client-production`, `--by full-auto`, and `../dev-lifecycle/references/project-charter.md`).
  - `CHANGELOG.md` (1865 lines): add `merged_red_team_review_consolidation` (`ADR 0002`) release notes without altering historical `1.45.0` / `project_charter_backpressure` entries.
- **Downstream Callers**: `tests/test_fam_skill_contracts.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_rpe_lifecycle_and_docs.py`, `tests/test_fpg_governance_text.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_token_throttling_acceptance.py`, `tests/test_runtime_sync_and_dashboard_hardening.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_urc_end_to_end_acceptance.py`, `scripts/test_lifecycle_document_contract.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: 100% of modified Markdown documents pass `check_document.py` (`--require-toc` on ToC-bearing files), byte/word caps, relative link checks, and CLI subparser checks.

### BDD SCENARIOS

Covers: MRTR-HP-06, MRTR-EC-06, MRTR-AR-04, MRTR-ST-05

```gherkin
Scenario: [MRTR-HP-06] [Tier C - Integration] dev-brainstorming documents the opt-in Stage 1 pre-Gate-1 cross-family review command and all updated docs pass check_document.py
Given "skills/dev-brainstorming/SKILL.md" and the updated lifecycle, review, config, Full Auto, rule, and changelog Markdown documents
When "check_document.py" runs across all updated Markdown files and "skills/dev-brainstorming/SKILL.md" is inspected under "User Review Gate"
Then "check_document.py" exits with code 0 with 0 findings
And "skills/dev-brainstorming/SKILL.md" states that Role 1.0 is the default second viewpoint at Gate 1 and documents the opt-in command "python3 skills/dev-implementation/resources/scripts/run_external_review.py run --kind principal --doc <spec_path> --base <base_branch> --auto-quota"

Scenario: [MRTR-EC-06] [Tier C - Integration] Core rule and skill files satisfy strict UTF-8 byte caps, word ceilings, halt-code lists, and CLI subparser validation
Given "rules/CRITICAL_RULES.md", "skills/dev-designer/SKILL.md", "skills/dev-lifecycle/SKILL.md", "skills/dev-implementation/SKILL.md", and "skills/full-auto-on/SKILL.md"
When their UTF-8 byte lengths, whitespace-delimited word counts, halt-code lists, and quoted "run_external_review.py" CLI examples are checked
Then "rules/CRITICAL_RULES.md" is at most 8192 bytes and at most 1000 words, and both "rules/CRITICAL_RULES.md" (Rule 6) and "skills/full-auto-on/SKILL.md" list "MAX_ROUNDS_BLOCKERS_REMAINING" and "REVIEW_OPPOSE_CRITICAL"
And "skills/dev-designer/SKILL.md" is at most 22528 bytes, "skills/dev-lifecycle/SKILL.md" is at most 2500 words, "skills/dev-implementation/SKILL.md" is at most 4500 words, and "skills/full-auto-on/SKILL.md" is at most 450 words
And every quoted "run_external_review.py" command in active governance rules and skills parses cleanly against "run_external_review.py" subparsers

Scenario: [MRTR-AR-04] [Tier C - Integration] Reference documentation preserves charter links, orders load-bearing-path ahead of review reason codes, and documents legacy JSON fallback
Given "skills/dev-implementation/references/gate4-semantic-integrity.md", "skills/dev-implementation/references/critic-review.md", "skills/dev-config/references/critic-settings.md", "skills/dev-designer/references/design-risk-sections.md", and "skills/full-auto-on/arbiter-and-queue-protocol.md"
When all relative Markdown links and section tables are checked
Then every relative link resolves to an existing tracked file (including "project-charter.md")
And "gate4-semantic-integrity.md" lists "`load-bearing-path`" ahead of "`review-concerns`", "`same-family-review`", and "`review-missing`" and documents read-only historical "`critic_review.json`" fallback

Scenario: [MRTR-ST-05] [Tier C - Integration] CHANGELOG.md records the ADR 0002 merged_red_team_review_consolidation contract and migration notes
Given "CHANGELOG.md"
When "check_document.py CHANGELOG.md" runs and the top release entry is inspected
Then "check_document.py" exits with code 0
And "CHANGELOG.md" documents "ADR 0002", "merged_red_team_review_consolidation", cross-family routing with load-bearing "exit 3", the 2-round cap with Round 2 Shared-State Symmetry, "REVIEW_OPPOSE_CRITICAL", "review-concerns" / "same-family-review" / "review-missing", and "review.critic_priority" deprecation
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_docs_and_stage1_pointer_integration.py::test_mrtr_hp_06_stage1_opt_in_pointer_and_updated_docs_pass_lint` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_pcb_docs_contract_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_fam_skill_contracts.py tests/test_tto_docs_and_slimming.py tests/test_rpe_lifecycle_and_docs.py tests/test_fpg_governance_text.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_token_throttling_acceptance.py tests/test_runtime_sync_and_dashboard_hardening.py tests/test_gfhs_end_to_end_acceptance.py tests/test_urc_end_to_end_acceptance.py scripts/test_lifecycle_document_contract.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_pcb_docs_contract_integration.py tests/test_mrtr_docs_and_stage1_pointer_integration.py && ruff format --check tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_pcb_docs_contract_integration.py tests/test_mrtr_docs_and_stage1_pointer_integration.py && mypy tests/test_dtrp_docs_contract_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_pcb_docs_contract_integration.py tests/test_mrtr_docs_and_stage1_pointer_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" rules/CRITICAL_RULES.md skills/dev-brainstorming/SKILL.md skills/dev-designer/SKILL.md skills/dev-designer/references/design-risk-sections.md skills/dev-lifecycle/SKILL.md skills/dev-lifecycle/references/autonomous-mode.md skills/dev-lifecycle/references/principal-review.md skills/dev-lifecycle/references/orchestration-roles.md skills/principal-review/SKILL.md skills/principal-review/references/document-triage.md skills/cross-model-review/SKILL.md skills/cross-model-review/references/review-triage.md skills/dev-implementation/SKILL.md skills/dev-implementation/references/gate4-semantic-integrity.md skills/dev-config/SKILL.md skills/dev-config/references/critic-settings.md skills/full-auto-on/SKILL.md skills/full-auto-on/arbiter-and-queue-protocol.md CHANGELOG.md && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" --require-toc skills/dev-implementation/references/critic-review.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/mrtr-task-06.xml tests/test_mrtr_docs_and_stage1_pointer_integration.py` | exit 0; results build/test-results/mrtr-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Budget & invariant guards (`LCD-3`)**:
  - `rules/CRITICAL_RULES.md`: keep `<= 8192` UTF-8 bytes and `<= 1000` words (`8189 -> 8172` bytes, `980 -> 972` words verified). Apply these exact edits:
    1. `## 6.`: `3-Round Funnel` -> `2-Round Funnel`, `(default 3)` -> `(default 2)`, `(Rounds 1–2)` -> `(Round 1)` (`-5`B).
    2. `L50`: keep `--epic-dir <epic_dir>` on the quoted `run_external_review.py triage --kind principal --epic-dir <epic_dir>` command (required by `test_fpg_governance_text.py` subparser required-option validation), trim non-pinned surrounding wording, drop `<epic_dir>` on `check_epic_readiness.py`, and change `N+1` -> `2` (`` `run_external_review.py triage --kind principal --epic-dir <epic_dir>`, check source + Spec/HLD; if blockers `Valid` (no halt), Role 2.1 revises, runs `check_epic_readiness.py`, starts Round `2`. ``, `-22`B, preserving `"BOTH Interactive Mode and Autonomous"` and `"run_external_review.py triage --kind principal --epic-dir <epic_dir>"`).
    3. `L52`: append ``, `MAX_ROUNDS_BLOCKERS_REMAINING`, `REVIEW_OPPOSE_CRITICAL` `` to `Halt criteria (\`CIRCUIT_BREAKER_HALT\`)` (`+59`B).
    4. `L76` & `L80-L81` compensating non-pinned trims: `must be launched through \`zsh -ic\` and never from an agent runtime's own shell, because \`ag_run\` deletes a profile's symlinks when its underscore helper functions are missing.` -> `must run via \`zsh -ic\` and never from an agent runtime's own shell, as \`ag_run\` deletes a profile's symlinks if underscore helpers are missing.` (`-35`B, preserving `"ag_run"`, `"<profile>-cli"`, `"zsh -ic"`, `"never from an agent runtime's own shell"`, and `"deletes a profile's symlinks"`) and `and redundant recaps in autonomous runs and worker handoffs.` -> `and recaps in autonomous runs/worker handoffs.` (`-14`B).
    Keep every baseline substring asserted by `test_fam_skill_contracts.py` (`L185-L218`), `test_tto_docs_and_slimming.py` (`L33-L59`), `test_fpg_governance_text.py` (`L132-L233`, `L454-L479`), `test_trc_reviewer_briefs_and_governance.py` (`L325-L345`), and `scripts/test_lifecycle_document_contract.py` (`L280-L303`, `L410-L415`). Never introduce the word `"APPROVED"` inside Rule 6.
  - `skills/full-auto-on/SKILL.md`: keep `<= 450` words (`449 -> 444` words verified under `.split()`!). Apply these exact edits:
    1. `L3` description: `all the way to Gate 5.` -> `through Gate 5.` (`-3` words; keeps `Use when ` prefix and `< 200` chars).
    2. `L28` Role 2.1 Arbitration: `` `MAX_ROUNDS_CRITICAL_REMAINING`) `` -> `` `MAX_ROUNDS_CRITICAL_REMAINING`, `MAX_ROUNDS_BLOCKERS_REMAINING`) `` (`+1` word).
    3. `L35`: `post-Round-3` -> `post-Round-2` (`0` words).
    4. `L39`: replace `- \`DESIGN_CRITIC_OPPOSE\`: the design critic opposes the design; no overrule is recorded.` (`12` `.split()` words) with `- \`REVIEW_OPPOSE_CRITICAL\`: review reports \`oppose\` with a \`Critical\` finding.` (`9` `.split()` words, `-3` words).
    Keep all 5 `HARD_HALT_CODES` and frontmatter keys (`['name', 'description']`) untouched.
  - Keep `skills/dev-implementation/references/critic-review.md` and `skills/dev-config/references/critic-settings.md` linked from their parent `SKILL.md` files (so `test_dtrp_docs_contract_integration.py` link checks pass), rewriting their contents to document the `ADR 0002` Merged Red-Team consolidation, `review-report` (`critic-report` alias), `Cross-family review eligible:`, `review.critic_priority` deprecation (`--reset`), and read-only historical `critic_*.json` fallback. Do **not** quote retired `run_external_review.py run --kind critic`, `critic-eligibility`, or `critic-decision` commands as active runnable examples in rules/skills where `test_fpg_governance_text.py` scans active CLI examples (or ensure any mention remains subparser-valid).
- **Stage 1 opt-in pointer (`Obs 2417`, `skills/dev-brainstorming/SKILL.md`, `L236-L243`)**:
  - Under `**User Review Gate:**`, state explicitly that Role 1.0 is the default second viewpoint at Gate 1, and document that when Role 1.0 or the author requests an external cross-family adversarial read before Gate 1, run:
    `python3 skills/dev-implementation/resources/scripts/run_external_review.py run --kind principal --doc <spec_path> --base <base_branch> --auto-quota`.
- **Amended doc tests**:
  - In `tests/test_dtrp_docs_contract_integration.py`, remove `test_dtrp_ar_07_b_the_critical_rules_are_identical_to_main` (or update it to check `CRITICAL_RULES.md` `2-Round` / `default 2` contract) and update token assertions from active `--kind critic` / `DESIGN_CRITIC_OPPOSE` / `CRITIC_ELIGIBLE:` to `ADR 0002` Merged Red-Team tokens (`review-report`, `review-concerns`, `same-family-review`, `review-missing`, `REVIEW_OPPOSE_CRITICAL`, `Cross-family review eligible:`), while keeping `test_dtrp_ar_07_k_the_changelog_entry_states_the_behaviour_change` checking historical `## 1.45.0` intact!
  - In `tests/test_dtrp_design_risk_consumers_integration.py`, update `L103` and `L170` to match the post-Gate-2 cross-family Principal Review Round 1 contract in `dev-designer/SKILL.md` and `design-risk-sections.md`.
  - In `tests/test_pcb_docs_contract_integration.py`, update `L135` (`## 7. Merged Red-Team Stance and the Gate 2 Stamp`) and `L158` (`| \`review-concerns\` |` after `| \`load-bearing-path\` |`).

## Definition of Done

- [x] `skills/dev-brainstorming/SKILL.md` documents Role 1.0 as default Gate 1 reviewer and the opt-in `--kind principal --doc <spec_path> --base <base_branch> --auto-quota` command (`Obs 2417`), and all 20 edited Markdown files pass `check_document.py` (V2, V4) — PASS: V2 71 passed, V4 19+1 docs 0 findings
- [x] `rules/CRITICAL_RULES.md` (`<= 8192`B, `<= 1000`w), `dev-designer/SKILL.md` (`<= 22528`B), `dev-lifecycle/SKILL.md` (`<= 2500`w), `dev-implementation/SKILL.md` (`<= 4500`w), and `full-auto-on/SKILL.md` (`<= 450`w) pass all byte, word, link, and CLI subparser checks (V2, V3) — PASS: CRITICAL_RULES 8190B/975w, dev-designer 20907B, dev-lifecycle 2489w, dev-implementation 4483w, full-auto-on 444w
- [x] Reference pages preserve all `project-charter.md` links, list `load-bearing-path` ahead of `review-concerns` / `same-family-review` / `review-missing`, and `CHANGELOG.md` records the `ADR 0002` consolidation entry (V2) — PASS: MRTR-AR-04 & MRTR-ST-05 passed in V2 (71 passed)
- [x] Amended doc-contract suites and all 10 downstream governance/cap regression suites pass cleanly (V2, V3) — PASS: V2 71 passed, V3 121 passed
- [x] Lint, format, type checks, and `check_document.py` pass across all Allowed files (V4) — PASS: ruff/format/mypy clean on 4 test files; check_document.py 0 findings across 20 docs
- [x] Assigned scenarios pass with a fresh JUnit XML report at `build/test-results/mrtr-task-06.xml` (V5) — PASS: 8 passed, fresh JUnit XML verified; BDD traceability 4/4 covered

## Dependencies & Blockers

- Blocked by [Task 03](../../epic/merged_red_team_review_consolidation/task_03_cross_family_routing_and_load_bearing_guard.md) and [Task 04](../../epic/merged_red_team_review_consolidation/task_04_two_phase_prompts_and_round2_symmetry.md).

## References & Rollback

- Reference HLD: [merged_red_team_review_consolidation.md](../../epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md)
- Rollback: Revert the 20 Markdown files and three amended doc-contract test files; delete `tests/test_mrtr_docs_and_stage1_pointer_integration.py`.

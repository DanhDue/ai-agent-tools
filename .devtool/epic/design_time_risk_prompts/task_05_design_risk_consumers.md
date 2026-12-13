---
id: "task_05_design_risk_consumers"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T22:30:04Z"
completedAt: "2026-12-13T22:30:04Z"
labels: ["docs", "prompt"]
order: "a05"
review_tier: "full"
---

# Task 05: Design-Risk Consumers: Principal Review Prompt, Handoff Pointer and dev-designer

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

The `DESIGN_RISKS` block is useful only if someone reads it. This task makes the Principal Review attack the three least-confident decisions first and check the change kind and oracle, points the handoff at the same section, and teaches `dev-designer` to write the new HLD lines and to quote the block at Gate 2.

## Files

Allowed files:
- `skills/principal-review/references/principal-review-prompt.md`
- `skills/principal-review/references/principal-review-rules.md`
- `skills/dev-lifecycle/references/handoff-template.md`
- `skills/dev-designer/SKILL.md`
- `skills/dev-designer/references/task-template-examples.md`
- `skills/dev-designer/references/design-risk-sections.md` (new)
- `tests/test_dtrp_design_risk_consumers_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `tests/dtrp_support.py` (new)
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `skills/dev-implementation/references/principal-review-prompt.md`
- `skills/dev-implementation/references/principal-review-rules.md`
- `tests/test_tto_docs_and_slimming.py`
- `tests/test_fpg_governance_text.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:writing-skills` and `d3nexus:doc_quality_check`.
- The reviewer already receives the readiness output as `$readiness_output`; once Task 03 lands the block is inside it, so the prompt needs an instruction and no new variable.
- `skills/dev-designer/SKILL.md` gains pointers only; the grammar lives in the new reference file, which both runtimes load on demand.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/principal-review/references/principal-review-prompt.md` (65 lines): `## Readiness facts` (L20-L22), `## Checklist` (L39), items `P1` to `P8` (L41-L48).
  - `skills/principal-review/references/principal-review-rules.md` (22 lines): the rule range on L9.
  - `skills/dev-lifecycle/references/handoff-template.md`: `## Read First` (L32-L37).
  - `skills/dev-designer/SKILL.md`: Step 1 item 1 (HLD), the task-breakdown checkpoint, Step 3 item 4 (Gate 2 prompt).
  - `skills/dev-designer/references/task-template-examples.md`: section 5, HLD document structure.
- **Downstream Callers**: `run_external_review.py` (`principal_prompt_path`, `principal_rules_path`, L703-L724), `package_epic.py` (copies the handoff template), and the documentation suites in V2 and V3.
- **Cross-Platform Bridges**: the rendered Principal Review prompt sent to every review provider; the Gate 2 prompt written by Role 2.1.
- **Target Coverage Threshold**: the three prompt properties of DTRP-HP-04, the untouched pointer, and the link and tokens of the new reference file have a test.

### BDD SCENARIOS

Covers: DTRP-HP-04

```gherkin
Scenario: [DTRP-HP-04] [Tier C - Integration] The Principal Review prompt carries the block, the LCD paragraph and P9
Given the readiness output of DTRP-HP-02 as the value of "readiness_output"
When the template "skills/principal-review/references/principal-review-prompt.md" is rendered with that value
Then the rendered prompt contains the line "DESIGN_RISKS: kind=feature design_model=claude-opus-5-5 lcd=3 oracle=n/a unpinned=n/a"
And it contains the sentence beginning "Attack the least-confident decisions first" before the first checklist item "P1"
And it contains a checklist item beginning "P9 (Change kind and oracle)"
And "skills/dev-implementation/references/principal-review-prompt.md" contains the link target "../../principal-review/references/principal-review-prompt.md" and no line beginning "- **P"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_design_risk_consumers_integration.py` | exit 0; contains "passed" | — |
| V2 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_phase1a_review_and_streaming.py tests/test_tto_docs_and_slimming.py tests/test_fpg_english_only_text.py tests/test_fpg_governance_text.py tests/test_assistant_orchestrator_handoff.py tests/test_runtime_sync_and_dashboard_hardening.py tests/test_rsdh_orchestration.py tests/test_tto_bilingual_and_surgical.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_ohk2_skill_docs.py tests/test_plq_end_to_end_acceptance.py tests/test_slqr_end_to_end_acceptance.py tests/test_ohk_docs_and_acceptance.py tests/test_v142_task_contract_and_dispatch.py tests/test_cqra_external_review_proposed.py tests/test_tto_external_review.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 scripts/test_lifecycle_signals.py scripts/test_resume_context.py scripts/test_verifiable_handoff_text.py skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py skills/dev-implementation/resources/scripts/test_run_external_review.py && python3 scripts/test_lifecycle_document_contract.py` | exit 0 | — |
| V4 | TIER-B | `ruff check tests/test_dtrp_design_risk_consumers_integration.py && ruff format --check tests/test_dtrp_design_risk_consumers_integration.py && mypy tests/test_dtrp_design_risk_consumers_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/principal-review/references/principal-review-prompt.md skills/principal-review/references/principal-review-rules.md skills/dev-lifecycle/references/handoff-template.md skills/dev-designer/SKILL.md skills/dev-designer/references/task-template-examples.md skills/dev-designer/references/design-risk-sections.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-05.xml tests/test_dtrp_design_risk_consumers_integration.py` | exit 0; results build/test-results/dtrp-task-05.xml | — |

RED: n/a — prompt template and skill prose only; no executable behaviour changes

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: `run_external_review.py` renders the prompt with `string.Template(...).safe_substitute(...)` and the variable `readiness_output` (L4155-L4162), so new prompt text must not contain a `$` character. `principal_prompt_path()` resolves `skills/principal-review/references/principal-review-prompt.md` first. The files of the same names under `skills/dev-implementation/references/` are three-line pointers pinned by `tests/test_tto_docs_and_slimming.py`; they are not edited (HLD SE-14).
- **New contract — prompt**: directly above the `## Checklist` heading add one paragraph that begins `**Attack the least-confident decisions first.**` and tells the reviewer that the readiness facts end with a `DESIGN_RISKS` block naming the change kind and the decisions `LCD-1` to `LCD-3` with the tasks that carry them; that the reviewer reads those decisions in the HLD's `## Least-Confident Decisions` section before anything else, tests each assumption against the source, and reports a finding for every assumption that does not hold. After item `P8` add `- **P9 (Change kind and oracle)**:` asking whether the declared change kind matches what the tasks do and, for a `migration` or `refactor` epic, whether the named oracle would fail if behaviour changed and whether every unpinned file of the block is covered by an oracle task.
- **New contract — rules and handoff**: in `principal-review-rules.md` the rule range on L9 becomes `R1`–`R9`, keeping the existing dash. In `handoff-template.md` append one item to the numbered list of `## Read First` that points at the HLD's `## Least-Confident Decisions` section; do not renumber the existing items.
- **New contract — `dev-designer`**: `SKILL.md` gains at most 70 words. Step 1 item 1 names the Meta Data lines `- **Change kind**: feature|migration|refactor` and `- **Design model**: <model id>`, the section `## Least-Confident Decisions` (exactly three entries) and, for a `migration` or `refactor`, `## Behaviour Oracle`, with a link to `references/design-risk-sections.md`. The checkpoint section states that under Full Auto Mode Role 2.1 runs the critic's design pass before it writes task files, by the sequence in `references/design-risk-sections.md`. Step 3 item 4 states that the Gate 2 prompt quotes verbatim the `DESIGN_RISKS` block of the readiness output and the critic's `CRITIC_ELIGIBLE:` line, by the Gate 2 quoting rules of `references/design-risk-sections.md`. Neither sentence names a command.
- **New contract — references**: `design-risk-sections.md` holds the grammar of the two Meta Data lines, of an LCD entry (`### LCD-<n>: <title>`, `- **Assumption**:`, `- **If wrong**:`, `- **Tasks**:`) and of the oracle section (`- **Oracle**:`, `- **Oracle tasks**:`, `- **Pinned by**:`); the rules a named task must meet (`review_tier: "full"`, the token `LCD-<n>` in its text, the label `oracle` for an oracle task); one complete example; the `R9` messages; the two Gate 2 quoting rules, the second of which names the `CRITIC_ELIGIBLE:` line and not the command that prints it; the rule that `Tasks` and `Oracle tasks` values are code spans and stay code spans after the task files exist, because those lines are part of the design fingerprint; and the design pass sequence under Full Auto Mode: (1) commit the spec, the HLD and the BDD suite of the checkpoint, staging only the epic directory, because the pass refuses a dirty tree; (2) run the critic's design pass, stated in words with no command; (3) commit `critic_design.json` when the pass wrote it; (4) repeat the pass when the HLD outside its `## Kanban Tasks Breakdown` section or the BDD suite changes before the first Gate 2 stamp, which is otherwise refused. `task-template-examples.md` section 5 gains the two Meta Data lines and the two section headings in its HLD skeleton.
- **Decision — no critic command before the parser has it (HLD SE-20)**: at this task's merge `run_external_review.py` has no kind `critic`, no `--target` option and no `critic-eligibility` command, and its `run` requires `--base`. `tests/test_fpg_governance_text.py` (L454-L478, run by V2 directly and through `scripts/verify.sh --full`) parses every backticked `run_external_review.py run` command that shows an option in `skills/*/SKILL.md` and `skills/*/references/*.md` with that parser. No file of this task therefore holds a `run_external_review.py` command of the critic, whole or split across code spans, nor an option fragment of one such as `--kind critic` or `--target design`. Name the design pass and the source of the `CRITIC_ELIGIBLE:` line in words, for example "the critic's design pass". Task 12, which runs after Tasks 09 to 11, writes both commands into `design-risk-sections.md`, where the parser that accepts them checks them. This task does not run either command.
- **Test**: the scenario test builds the fixture repository with `tests/dtrp_support.py`, runs readiness, renders the canonical template with that output through `string.Template.safe_substitute` and asserts the three properties and the untouched pointer. A second test asserts that `skills/dev-designer/SKILL.md` links `references/design-risk-sections.md` and names `DESIGN_RISKS` and `CRITIC_ELIGIBLE`, and that the reference file's design pass sequence states the commit of the checkpoint before the pass and the commit of `critic_design.json` after it. It asserts nothing about the command of step (2), neither its presence nor its absence: Task 12 adds that command and tests it.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] The rendered Principal Review prompt carries the block, the LCD paragraph before `P1`, and item `P9`; the pointer copy is unchanged (V1) — exit 0, 7 passed
- [x] `dev-designer` names the new HLD lines and the Gate 2 quoting rules and links the new reference file, which states the commit-first design pass sequence (V1) — exit 0, 7 passed
- [x] Every existing suite that reads the edited documents passes (V2, V3) — V2 exit 0, 163 passed; V3 exit 0, 123 passed, 7 subtests passed
- [x] Lint, type, document and static checks pass (V4) — exit 0, ruff/format/mypy/check_document/verify.sh --static-only clean
- [x] The assigned scenario passes with a fresh JUnit report (V5) — exit 0, 7 passed, build/test-results/dtrp-task-05.xml

## Dependencies & Blockers

- Blocked by [Task 03](task_03_design_risk_parsers_and_readiness_r9.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert the five edited Markdown files; delete `skills/dev-designer/references/design-risk-sections.md` and `tests/test_dtrp_design_risk_consumers_integration.py`.

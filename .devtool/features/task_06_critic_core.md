---
id: "task_06_critic_core"
status: "todo"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T23:55:00+07:00"
completedAt: null
labels: ["architecture", "contract"]
order: "a06"
review_tier: "full"
---

# Task 06: Critic Core: Prompt, Reply Parser, Records, Outcome and the Gate 5 Block

Epic: [design_time_risk_prompts](design_time_risk_prompts.md)

## Requirement Analysis

Both existing reviews ask whether the work matches its contract. Nothing asks whether the change should have been built this way. This task adds the module `critic_review.py` and its prompt template: everything about the critic that does not call a provider. Tasks 08 to 11 wire it into the audit, the review runner and the lifecycle runner.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/critic_review.py` (new)
- `skills/dev-implementation/references/critic-review-prompt.md` (new)
- `tests/dtrp_support.py`
- `tests/test_dtrp_critic_core_unit.py` (new)
- `tests/test_dtrp_critic_record_integration.py` (new)

Read-only context:
- `.devtool/epic/design_time_risk_prompts/design_time_risk_prompts.md`
- `.devtool/epic/design_time_risk_prompts/bdd_scenarios.md`
- `.devtool/epic/design_time_risk_prompts/2026-12-13-design-time-risk-prompts-design.md`
- `skills/dev-implementation/resources/scripts/design_risks.py` (new)
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `scripts/persona_config.py`
- `skills/dev-implementation/references/external-review-prompt.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The logic lives in its own module so `run_external_review.py` (6122 lines) gains wiring only (HLD SE-04), and so the audit and the lifecycle runner can read a record without importing the review runner.
- The record is bound to the code-tree fingerprint, not to the commit, so committing the record under `.devtool/` does not make it stale.
- The prompt gives the critic the work and none of the gate results. A critic that sees a passing audit argues from the audit.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/critic_review.py` (new): `POSITIONS`, `CODE_RECORD`, `DESIGN_RECORD`, `design_families`, `production_paths_changed`, `design_fingerprint`, `render_prompt`, `parse_reply`, `build_record`, `evaluate_code_record`, `read_design_record`, `render_gate5_block`.
  - `skills/dev-implementation/references/critic-review-prompt.md` (new): the template `render_prompt` fills.
  - `tests/dtrp_support.py`: new helpers `production_change` and `commit_critic_record`.
- **Downstream Callers**: none yet; Tasks 08, 09, 10 and 11 import the module.
- **Cross-Platform Bridges**: `.devtool/epic/<epic_dir>/critic_review.json` and `critic_design.json`; the Gate 5 block printed by `critic-report` and by both runner reports.
- **Target Coverage Threshold**: every reason of `parse_reply`, every state of `evaluate_code_record` and both targets of `render_prompt` have a test.

### BDD SCENARIOS

Covers: DTRP-EC-12, DTRP-ST-02, DTRP-AR-01

```gherkin
Scenario: [DTRP-EC-12] [Tier A - Unit] A critic reply is accepted only with a valid final JSON block
Given the commit "0123456789abcdef0123456789abcdef01234567" as the expected sha
When "parse_reply" is called on output with no fenced json block, with position "maybe", with candidate_sha "ffffffff", and with candidate_sha "0123456789ab" and position "oppose"
Then the first three calls return (None, reason) with reasons containing "no json block", "position" and "candidate_sha"
And the fourth returns a mapping whose "position" is "oppose"

Scenario: [DTRP-ST-02] [Tier C - Integration] A code commit makes the record stale and a metadata commit does not
Given the fixture repository with a production change and a committed "critic_review.json" bound to the current code tree with position "no-objection"
When a commit that changes only ".devtool/epic/demo/demo.md" is added
Then "evaluate_code_record" returns a line ending in "(current)" and the reason code None
When a commit that changes "src/calc.py" is added
Then "evaluate_code_record" returns a line beginning "stale — recorded for code tree " and the reason code "critic-missing"

Scenario: [DTRP-AR-01] [Tier C - Integration] The critic prompt omits every gate result
Given the fixture repository with a valid feature HLD, a design spec "2026-01-01-demo-design.md" in the epic directory and a production change
When "critic_review.render_prompt" is called for target "code" and for target "design"
Then neither prompt contains "audit_epic", "EPIC_AUDIT", "NEGATIVE_PROOF", "review_results.md", "principal_review.md" or "Result:"
And both contain the sentence "Contract conformance and evidence quality are not your subject."
And the code prompt contains the diff hunk header of "src/calc.py" and the paths of the spec and the HLD
And the design prompt contains the paths of the spec, the HLD and "bdd_scenarios.md" and no diff hunk header
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_core_unit.py::test_dtrp_ec_12_a_critic_reply_is_accepted_only_with_a_valid_final_json_block` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_core_unit.py tests/test_dtrp_critic_record_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py skills/dev-implementation/resources/scripts/test_audit_epic.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/critic_review.py tests/dtrp_support.py tests/test_dtrp_critic_core_unit.py tests/test_dtrp_critic_record_integration.py && ruff format --check skills/dev-implementation/resources/scripts/critic_review.py tests/dtrp_support.py tests/test_dtrp_critic_core_unit.py tests/test_dtrp_critic_record_integration.py && mypy skills/dev-implementation/resources/scripts/critic_review.py tests/dtrp_support.py tests/test_dtrp_critic_core_unit.py tests/test_dtrp_critic_record_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/dev-implementation/references/critic-review-prompt.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dtrp-task-06.xml tests/test_dtrp_critic_core_unit.py tests/test_dtrp_critic_record_integration.py` | exit 0; results build/test-results/dtrp-task-06.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: `audit_epic.code_tree_fingerprint(root)` (L343) is the fingerprint the audit receipt stores; a commit that touches only `.devtool/` does not change it. `design_risks.parse_design_models` and `parse_lcds` (Task 03) read the HLD. `persona_config.model_family_for` (Task 01) maps a model identifier to a family, and `persona_config.resolve_persona` resolves the `ai_architect_reviewer` binding. `_stack_lifecycle_registry.is_test_path` with `test_path_globs` is the definition of a test path.
- **New contract — reply**: the critic ends its reply with one fenced `json` block holding `candidate_sha`, `position` (`no-objection`, `concerns` or `oppose`), `strongest_objection`, `assumptions_introduced` (a list of objects with `assumption` and `breaks_if_wrong`), `maintainability_cost`, `simpler_alternative`, `would_a_stranger_understand` (`yes` or `no`) and `stranger_missing`. `parse_reply(out, expected_sha) -> tuple[dict | None, str]` reads the last fenced `json` block and returns `(None, reason)` with the reason `no json block`, `json block is not an object`, `position '<value>' is not valid`, `strongest_objection is empty`, or `candidate_sha <value> is not HEAD` (the value must equal `expected_sha` or be a prefix of it of seven characters or more). On success it returns the mapping and an empty reason.
- **New contract — record**: `build_record(reply, *, target, bound_sha, head_sha, candidate, design_models, design_family, design_model_source)` returns the reply fields plus `schema_version: 1`, `target` (`code` or `design`), `code_tree_sha` for the code target or `design_sha` for the design target (the value of `bound_sha`), `head_sha`, `provider`, `profile`, `model` and `family` (from the `CriticCandidate`), `design_model` (list), `design_family` (list), `design_model_source` and `recorded_at` (UTC, ISO 8601). `CODE_RECORD = "critic_review.json"` and `DESIGN_RECORD = "critic_design.json"` are file names inside `.devtool/epic/<epic_dir>/`. The module never commits.
- **New contract — design family**: `design_families(root, hld_text) -> tuple[list[str], list[str], str]` returns the identifiers of the HLD's `Design model` line, their families without duplicates, and `"hld"`; when the line is absent it returns the model identifier and family of the resolved `ai_architect_reviewer` binding and `"binding"`. An identifier with no family contributes no family.
- **New contract — change detection**: `production_paths_changed(root, merge_base) -> list[str]` lists the paths of `git diff --name-only <merge_base> HEAD` that are outside `.devtool/`, are not test paths and do not end in `.md`, `.mdx`, `.rst`, `.txt` or `.adoc`. `design_fingerprint(root, epic_dir) -> str` is the SHA-256 hex digest of the HLD bytes, one zero byte and the bytes of `bdd_scenarios.md`, read from the working tree. Resolve the HLD as `<epic_dir>.md`, else the legacy `<epic_dir>.en.md`.
- **New contract — prompt**: `render_prompt(target, *, sha, base, epic_dir, root, diff_limit=None) -> str` fills the template with `string.Template.safe_substitute`. For `target="code"` the subject is the output of `git diff <base>...<sha>` with `.devtool/` and `*.vi.md` excluded, plus the paths of the spec (the one `*-design.md` file of the epic directory) and of the HLD; when `diff_limit` is set and the diff is longer, the subject is the `--stat` summary and the exact `git diff` command, as `run_external_review.py` does for kind `code`. For `target="design"` the subject is the paths of the spec, the HLD and `bdd_scenarios.md`, and no diff. The template states the task (argue against the change: the strongest objection, the unstated assumptions, the cost to maintain, a simpler alternative, whether a stranger would understand it), the reply schema, that the critic must not modify any file, and the sentence `Contract conformance and evidence quality are not your subject.` Neither rendered prompt contains `audit_epic`, `EPIC_AUDIT`, `NEGATIVE_PROOF`, `review_results.md`, `principal_review.md` or `Result:`.
- **New contract — outcome**: `evaluate_code_record(root, epic_dir, merge_base) -> tuple[str, str | None, list[str]]` returns `(line, reason_code, detail_lines)` exactly as the state table of the HLD section `Critic Core`: `not required — no production change in <base12>..HEAD` and `None`; `missing — required: <n> production paths changed` and `critic-missing`; `invalid — <reason>` and `critic-missing` for a record that is unreadable, is not an object, fails the schema (`schema_version` 1, `target` `code`, a valid `position`, non-empty `strongest_objection`, string `provider`, `family` and `code_tree_sha`), or whose `family` is one of the design families (the reason names the family); `stale — recorded for code tree <sha12>` and `critic-missing`; `position=<position> provider=<provider> family=<family> (current)` with `None` for `no-objection`, and with `critic-concerns` and the detail line `strongest objection: <text>` for `concerns` and `oppose`. `read_design_record(root, epic_dir)` returns the design record as a mapping, or `None` when it is absent, unreadable or its `target` is not `design`.
- **New contract — Gate 5 block**: `render_gate5_block(root, epic_dir, base) -> list[str]` returns the lines of the HLD section `Critic Core`: the bold label `**Critic**`; `- Code pass: <line of evaluate_code_record for the merge base of base and HEAD>`, with the four indented sub-bullets `Strongest objection:`, `Assumptions:` (each as `<assumption> — breaks if wrong: <text>`, joined by `; `, or `none`), `Simpler alternative:` and `Stranger test: <yes|no> — <stranger_missing>` for `concerns` and `oppose` only; `- Design pass: position=<position> provider=<provider> family=<family> at <candidate_sha12>` when a design record exists, followed by ` — overruled by Role 1.0: "<words>"` when it holds an `overrule`; one sentence per reason code (`A critic from another model family argues against this change; read its objection before the diff.` for `critic-concerns`, `No critic covers this code tree; read the diff as the critic would.` for `critic-missing`); a blank line; `**Least-Confident Decisions**` and `- LCD-<n>: <title>` for each entry, or `- not declared (legacy HLD)`.
- **New contract — `tests/dtrp_support.py`**: add `production_change(repo)` (one commit on the epic branch that modifies `src/calc.py`) and `commit_critic_record(repo, *, position="no-objection", provider="codex", family="openai", target="code", strongest_objection="none", **overrides)` (builds a schema-valid record bound to the current code tree with `critic_review.build_record`, writes it and commits it as `[DEMO] Record critic review`).
- Import `audit_epic` inside the functions that need it, not at module top: Task 08 makes `audit_epic` import this module.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [ ] `parse_reply` returns each of the five reasons and accepts a twelve-character prefix of the expected commit (V2)
- [ ] `evaluate_code_record` returns each state of the table, and a commit that touches only `.devtool/` leaves the record current (V2)
- [ ] Neither rendered prompt names a gate result, both carry the required sentence, and only the code prompt carries a diff (V2)
- [ ] `render_gate5_block` prints the code pass, the design pass with an overrule, the reason sentences and the LCD titles (V2)
- [ ] The design-risk suites and the audit suite still pass (V3)
- [ ] Lint, format, type and document checks pass (V4)
- [ ] The assigned scenarios pass with a fresh JUnit report (V5)

## Dependencies & Blockers

- Blocked by [Task 01](task_01_model_family_and_critic_priority.md) and [Task 03](task_03_design_risk_parsers_and_readiness_r9.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `tests/dtrp_support.py`; delete `skills/dev-implementation/resources/scripts/critic_review.py`, `skills/dev-implementation/references/critic-review-prompt.md`, `tests/test_dtrp_critic_core_unit.py` and `tests/test_dtrp_critic_record_integration.py`.

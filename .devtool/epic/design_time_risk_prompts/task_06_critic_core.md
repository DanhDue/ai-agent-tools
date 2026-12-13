---
id: "task_06_critic_core"
status: "done"
priority: "high"
assignee: null
epic: "design_time_risk_prompts"
dueDate: null
created: "2026-12-13T23:55:00+07:00"
modified: "2026-12-13T21:59:17Z"
completedAt: "2026-12-13T21:59:17Z"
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
- `skills/dev-implementation/resources/scripts/_epic_docs.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `scripts/persona_config.py`
- `skills/dev-implementation/references/external-review-prompt.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The logic lives in its own module so `run_external_review.py` (6122 lines) gains wiring only (HLD SE-04), and so the audit and the lifecycle runner can read a record without importing the review runner.
- The record is bound to a fingerprint of the tree the critic was shown, which is the tree outside `.devtool/`. The Gate 4 fingerprint cannot serve: it includes the record file itself, so the commit that stores a record would make it stale (HLD SE-15).
- The prompt gives the critic the work and none of the gate results. A critic that sees a passing audit argues from the audit. The reviewed diff itself is never filtered: a diff of this kit names `audit_epic.py`.
- One validator checks a provider's reply and a stored record, so nothing that fails it can reach a renderer.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/critic_review.py` (new): `POSITIONS`, `CODE_RECORD`, `DESIGN_RECORD`, `design_families`, `production_paths_changed`, `critic_tree_fingerprint`, `design_fingerprint`, `validate_reply`, `validate_record`, `render_prompt`, `parse_reply`, `build_record`, `evaluate_code_record`, `read_design_record`, `render_gate5_block`.
  - `skills/dev-implementation/references/critic-review-prompt.md` (new): the template `render_prompt` fills.
  - `tests/dtrp_support.py`: new `production_change` and new `commit_critic_record`, which act on the repository that `make_design_repo` (Task 03) builds.
- **Downstream Callers**: none yet; Tasks 08, 09, 10 and 11 import the module.
- **Cross-Platform Bridges**: `.devtool/epic/<epic_dir>/critic_review.json` and `critic_design.json`; the Gate 5 block printed by `critic-report` and by both runner reports.
- **Target Coverage Threshold**: every reason of `validate_reply`, `validate_record` and `parse_reply`, every state of `evaluate_code_record`, both fingerprints, both targets of `render_prompt` and the legacy document names have a test.

### BDD SCENARIOS

Covers: DTRP-EC-12, DTRP-ST-02, DTRP-AR-01

```gherkin
Scenario: [DTRP-EC-12] [Tier A - Unit] A critic reply is accepted only with a valid final JSON block
Given the commit "0123456789abcdef0123456789abcdef01234567" as the expected sha
When "parse_reply" is called on output with no fenced json block, with position "maybe", with candidate_sha "ffffffff", and with candidate_sha "0123456789ab" and position "oppose"
Then the first three calls return (None, reason) with reasons containing "no json block", "position" and "candidate_sha"
And the fourth returns a mapping whose "position" is "oppose"

Scenario: [DTRP-ST-02] [Tier C - Integration] A code commit makes the record stale and a record or review-log commit does not
Given the fixture repository with a production change and a "critic_review.json" with position "no-objection" bound to the critic fingerprint of HEAD and then committed in a commit of its own
Then "evaluate_code_record" returns a line ending in "(current)" and the reason code None
When a commit that changes only ".devtool/epic/demo/review_results.md" and the HLD ".devtool/epic/demo/demo.md" is added
Then "evaluate_code_record" still returns a line ending in "(current)" and the reason code None
When a commit that changes "src/calc.py" is added
Then "evaluate_code_record" returns a line beginning "stale — recorded for code tree " and the reason code "critic-missing"

Scenario: [DTRP-AR-01] [Tier C - Integration] The critic prompt supplies no gate result as context
Given the fixture repository with a valid feature HLD, a design spec "2026-01-01-demo-design.md" in the epic directory and a production change that adds the comment line "# see audit_epic.py" to "src/calc.py"
When "critic_review.render_prompt" is called for target "code" and for target "design"
Then outside its fenced "diff" block neither prompt contains "audit_epic", "EPIC_AUDIT", "NEGATIVE_PROOF", "review_results.md", "principal_review.md" or "Result:"
And both contain the sentence "Contract conformance and evidence quality are not your subject."
And the fenced "diff" block of the code prompt contains the diff hunk header of "src/calc.py" and the line "+# see audit_epic.py", and the prompt names the paths of the spec and the HLD
And the design prompt contains the paths of the spec, the HLD and "bdd_scenarios.md" and no fenced "diff" block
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

- **Source**: `audit_epic.code_tree_fingerprint(root)` (L343) delegates to `verify_polyglot_registry.compute_code_tree_fingerprint`, which hashes `git ls-tree -r -z HEAD` and leaves out only the ledgers, `.devtool/state/**`, `.devtool/logs/**`, `docs/**` and, inside an epic directory, `review_results.md`, `principal_review.md` and `fix_plan_round*.md`. The HLD, the task files and any JSON file of the epic directory are inside it, so it is not used for the critic record. `_epic_docs.resolve_epic_doc(directory, stem)` returns `<stem>.md`, else the legacy `<stem>.en.md`, and never a Vietnamese mirror; `_epic_docs.resolve_design_specs(directory)` lists `*-design.md` then `*-design.en.md`. `design_risks.parse_design_models` and `parse_lcds` (Task 03) read the HLD. `persona_config.model_family_for` (Task 01) maps a model identifier to a family, and `persona_config.resolve_persona` resolves the `ai_architect_reviewer` binding. `_stack_lifecycle_registry.is_test_path` with `test_path_globs` is the definition of a test path.
- **New contract — reply**: the critic ends its reply with one fenced `json` block holding `candidate_sha`, `position` (`no-objection`, `concerns` or `oppose`), `strongest_objection`, `assumptions_introduced` (a list of objects with `assumption` and `breaks_if_wrong`), `maintainability_cost`, `simpler_alternative`, `would_a_stranger_understand` (`yes` or `no`) and `stranger_missing`. `validate_reply(reply) -> str` returns an empty string when the reply passes, else the first reason of: `json block is not an object`; `position '<value>' is not valid`; `strongest_objection is empty`; `field '<name>' is missing or has the wrong type` for `candidate_sha` (a non-empty string), `assumptions_introduced` (a list whose every item is an object with a non-empty string `assumption` and a string `breaks_if_wrong`; an empty list passes), `maintainability_cost`, `simpler_alternative` and `stranger_missing` (strings), and `would_a_stranger_understand` (`yes` or `no`). `parse_reply(out, expected_sha) -> tuple[dict | None, str]` reads the last fenced `json` block and returns `(None, reason)` with the reason `no json block`, `json block is not valid JSON` when the block does not parse, the reason of `validate_reply`, or `candidate_sha <value> is not HEAD` (the value must equal `expected_sha` or be a prefix of it of seven characters or more). On success it returns the mapping and an empty reason. It never raises on provider output.
- **New contract — record**: `build_record(reply, *, target, bound_sha, head_sha, candidate, profile, design_models, design_family, design_model_source)` returns the reply fields plus `schema_version: 1`, `target` (`code` or `design`), `code_tree_sha` for the code target or `design_sha` for the design target (the value of `bound_sha`), `head_sha`, `provider`, `model` and `family` (from the `CriticCandidate`), `profile` (the argument: the profile the review walker ran the candidate on, `default` for a provider with no pinned profile and the leased pool profile for `agy`; never `candidate.profile`, which is `None` for an unpinned entry), `design_model` (list), `design_family` (list), `design_model_source` and `recorded_at` (UTC, ISO 8601). `validate_record(record, target) -> str` returns an empty string, else the first reason of `validate_reply` and of the bindings: `record is not an object`; `schema_version is not 1`; `target is not <target>`; `field '<name>' is missing or has the wrong type` for `provider`, `profile`, `model`, `family`, `head_sha` and the bound fingerprint (non-empty strings) and for `design_model` and `design_family` (lists of strings). `CODE_RECORD = "critic_review.json"` and `DESIGN_RECORD = "critic_design.json"` are file names inside `.devtool/epic/<epic_dir>/`. The module never commits.
- **New contract — design family**: `design_families(root, hld_text) -> tuple[list[str], list[str], str]` returns the identifiers of the HLD's `Design model` line, their families without duplicates, and `"hld"`; when the line is absent it returns the model identifier and family of the resolved `ai_architect_reviewer` binding and `"binding"`. An identifier with no family contributes no family.
- **New contract — change detection and fingerprints**: `production_paths_changed(root, merge_base) -> list[str]` lists the paths of `git diff --name-only <merge_base> HEAD` that are outside `.devtool/`, are not test paths and do not end in `.md`, `.mdx`, `.rst`, `.txt` or `.adoc`. `critic_tree_fingerprint(root, ref="HEAD") -> str` is the SHA-256 hex digest over the entries of `git ls-tree -r -z <ref>` whose path is not under `.devtool/` and does not end in `.vi.md`, sorted by path, each entry followed by one zero byte. `design_fingerprint(root, epic_dir) -> str` is the SHA-256 hex digest of the HLD text with its `## Kanban Tasks Breakdown` section removed (from the heading line up to, and not including, the next line that begins with `## `, or to the end of the file), one zero byte, and the bytes of the BDD suite, both read from the working tree; a file that does not exist contributes no byte. Resolve the HLD and the BDD suite with `_epic_docs.resolve_epic_doc` (stems `<epic_dir>` and `bdd_scenarios`) and the spec with `_epic_docs.resolve_design_specs`; load `_epic_docs.py` as a sibling module. Never read a `*.vi.md` file.
- **New contract — prompt**: `render_prompt(target, *, sha, base, epic_dir, root, diff_limit=None) -> str` fills the template with `string.Template.safe_substitute`. For `target="code"` the subject is the output of `git diff <base>...<sha>` with `.devtool/` and `*.vi.md` excluded, placed inside the prompt's one fenced `diff` block, plus the paths of the spec (the first path of `resolve_design_specs`) and of the HLD; when `diff_limit` is set and the diff is longer, the block holds the `--stat` summary and the exact `git diff` command, as `run_external_review.py` does for kind `code`. For `target="design"` the subject is the paths of the spec, the HLD and the BDD suite, and the prompt has no fenced `diff` block. The template states the task (argue against the change: the strongest objection, the unstated assumptions, the cost to maintain, a simpler alternative, whether a stranger would understand it), the reply schema, that the critic must not modify any file, and the sentence `Contract conformance and evidence quality are not your subject.` No gate result is supplied as context: outside the fenced `diff` block neither rendered prompt contains `audit_epic`, `EPIC_AUDIT`, `NEGATIVE_PROOF`, `review_results.md`, `principal_review.md` or `Result:`. The diff is reproduced as git prints it and may contain any of those strings.
- **New contract — outcome**: `evaluate_code_record(root, epic_dir, merge_base) -> tuple[str, str | None, list[str]]` returns `(line, reason_code, detail_lines)` exactly as the state table of the HLD section `Critic Core`: `not required — no production change in <base12>..HEAD` and `None`; `missing — required: <n> production paths changed` and `critic-missing`; `invalid — <reason>` and `critic-missing` for a record that is unreadable or not JSON, that `validate_record(record, "code")` rejects (the reason is its reason), or whose `family` is one of the design families (the reason names the family); `stale — recorded for code tree <sha12>` and `critic-missing` when `code_tree_sha` differs from `critic_tree_fingerprint(root)`; `position=<position> provider=<provider> family=<family> (current)` with `None` for `no-objection`, and with `critic-concerns` and the detail line `strongest objection: <text>` for `concerns` and `oppose`. `read_design_record(root, epic_dir)` returns the design record as a mapping, or `None` when it is absent, unreadable or rejected by `validate_record(record, "design")`; an `overrule` key is permitted. Neither function raises on a malformed record, and `render_gate5_block` renders only records these two functions accepted.
- **New contract — Gate 5 block**: `render_gate5_block(root, epic_dir, base) -> list[str]` returns the lines of the HLD section `Critic Core`: the bold label `**Critic**`; `- Code pass: <line of evaluate_code_record for the merge base of base and HEAD>`, with the four indented sub-bullets `Strongest objection:`, `Assumptions:` (each as `<assumption> — breaks if wrong: <text>`, joined by `; `, or `none`), `Simpler alternative:` and `Stranger test: <yes|no> — <stranger_missing>` for `concerns` and `oppose` only; `- Design pass: position=<position> provider=<provider> family=<family> at <candidate_sha12>` when a design record exists, followed by ` — overruled by Role 1.0: "<words>"` when it holds an `overrule`; one sentence per reason code (`A critic from another model family argues against this change; read its objection before the diff.` for `critic-concerns`, `No critic covers this code tree; read the diff as the critic would.` for `critic-missing`); a blank line; `**Least-Confident Decisions**` and `- LCD-<n>: <title>` for each entry, or `- not declared (legacy HLD)`.
- **New contract — `tests/dtrp_support.py`**: add `production_change(repo)` (one commit on the epic branch that modifies `src/calc.py`) and `commit_critic_record(repo, *, position="no-objection", provider="codex", profile="default", family="openai", target="code", strongest_objection="none", **overrides)` (builds a schema-valid record with `critic_review.build_record`, bound to `critic_tree_fingerprint` for the code target and to `design_fingerprint` for the design target, writes it and commits it as `[DEMO] Record critic review`).
- **Tests beyond the scenarios**: for a `CriticCandidate` with `profile=None` and `build_record(..., profile="default")`, and for one with `profile="poolA"` and `build_record(..., profile="poolA")`, `validate_record(build_record(...), target)` returns an empty string for both targets, and `validate_record` rejects a record whose `profile` is `None`; `validate_reply` rejects `assumptions_introduced: 17`, an item without `assumption`, and `would_a_stranger_understand: "maybe"`; `parse_reply` returns `json block is not valid JSON` for a block that does not parse; `evaluate_code_record` returns `invalid — ` for a stored record with `assumptions_introduced: 17` and `render_gate5_block` does not raise on it; `design_fingerprint` is unchanged by a rewrite of the Kanban section and changed by an edit to any other section or to the BDD suite; a fixture whose documents are named `demo.en.md`, `bdd_scenarios.en.md` and `2026-01-01-demo-design.en.md` renders both prompts with those paths and yields a fingerprint.
- Import `audit_epic` inside the functions that need it, not at module top: Task 08 makes `audit_epic` import this module.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_dtrp_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[DTRP-EC-09] [Tier A - Unit]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [x] `parse_reply` returns each of its reasons, including invalid JSON and a wrongly typed field, and accepts a twelve-character prefix of the expected commit (V2) — exit 0, 147 passed
- [x] A record built for a candidate with no pinned profile and for a pinned agy candidate passes `validate_record` for both targets (V2) — exit 0, 147 passed
- [x] `evaluate_code_record` returns each state of the table; the record's own commit and a commit of the HLD and a review log leave it current; a commit to `src/calc.py` makes it stale; a malformed stored record is `invalid` and never raises (V2) — exit 0, 147 passed
- [x] Outside its `diff` block neither rendered prompt names a gate result, both carry the required sentence, only the code prompt carries a diff, and that diff keeps a line naming `audit_epic.py` (V2) — exit 0, 147 passed
- [x] Both fingerprints and both prompts work on an epic whose documents use the legacy `.en.md` names (V2) — exit 0, 147 passed
- [x] `render_gate5_block` prints the code pass, the design pass with an overrule, the reason sentences and the LCD titles (V2) — exit 0, 147 passed
- [x] The design-risk suites and the audit suite still pass (V3) — exit 0, 88 passed, 10 subtests passed
- [x] Lint, format, type and document checks pass (V4) — exit 0, ruff check, ruff format --check, mypy and check_document clean
- [x] The assigned scenarios pass with a fresh JUnit report (V5) — exit 0, 147 passed, build/test-results/dtrp-task-06.xml written

## Dependencies & Blockers

- Blocked by [Task 01](task_01_model_family_and_critic_priority.md) and [Task 03](task_03_design_risk_parsers_and_readiness_r9.md).

## References & Rollback

- Reference HLD: [design_time_risk_prompts.md](design_time_risk_prompts.md)
- Rollback: Revert `tests/dtrp_support.py`; delete `skills/dev-implementation/resources/scripts/critic_review.py`, `skills/dev-implementation/references/critic-review-prompt.md`, `tests/test_dtrp_critic_core_unit.py` and `tests/test_dtrp_critic_record_integration.py`.

---
id: "task_05_docs_and_acceptance"
status: "done"
priority: "high"
assignee: null
epic: "lifecycle_token_economy"
dueDate: null
created: "2026-12-02T01:00:00+07:00"
modified: "2026-12-01T19:07:50Z"
completedAt: "2026-12-01T19:07:50Z"
labels: ["docs", "acceptance", "governance"]
order: "a05"
review_tier: "full"
---

# Task 05: Documents and Acceptance

Epic: [lifecycle_token_economy](lifecycle_token_economy.md)

## Requirement Analysis

Tell lifecycle users what Tasks 01 to 04 delivered and close the epic: document the token tools in
the governance checklist, add the release notes entry, and prove that the always-loaded rule and
skill files did not grow. The runner-first AUTO MODE and its documents moved to a follow-up epic
(`[SE-12]`), so `rules/CRITICAL_RULES.md` and the lifecycle skills are not edited here.

## Files

Allowed files:
- `skills/dev-lifecycle/references/governance-checklists.md`
- `RELEASE_NOTES.md`
- `tests/test_lte_docs_and_rules.py` (new)

Read-only context:
- `.devtool/epic/lifecycle_token_economy/lifecycle_token_economy.md`
- `.devtool/epic/lifecycle_token_economy/bdd_scenarios.md`
- `scripts/token_report.py`
- `scripts/measure_headless_baseline.py`
- `scripts/personas.default.json`
- `rules/CRITICAL_RULES.md`
- `skills/dev-lifecycle/SKILL.md`
- `skills/dev-implementation/SKILL.md`
- `CLAUDE.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:writing-skills` and `d3nexus:doc_quality_check`.
- The checklist reference is loaded on demand, so documenting the tools there costs nothing in
  sessions that do not need them; the always-loaded files stay as they are.
- Polling a background job with repeated short waits was the single largest avoidable token cost
  found in the log review; the rule against it belongs next to the tools that replace it.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/references/governance-checklists.md` (22,444 bytes): add one `##` section at the end and its entry in the table of
    contents.
  - `RELEASE_NOTES.md`: add the entry for this epic in the file's existing style.
  - `tests/test_lte_docs_and_rules.py` (new): Tier C1 text tests for the three covered scenarios.
- **Downstream Callers**: `scripts/verify.sh` sections 1 to 10 check links, anchors and tables of
  contents; `tests/test_g4t_pre_review_gate.py` and `tests/test_gfhs_end_to_end_acceptance.py`
  assert the size caps of the rule and skill files (read-only here).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: not applicable (documentation).

### BDD SCENARIOS

Covers: LTE-HP-13, LTE-ST-07, LTE-AR-06

```gherkin
Scenario: [LTE-HP-13] [Tier C - Integration] The governance checklist documents the token tools
Given the repository root of this checkout
When "skills/dev-lifecycle/references/governance-checklists.md" is read
Then it has a heading that contains "Token Economy Tools"
And the text under that heading contains "d3nexus token-report", "resume_context.py --full", "headless_flags" and "measure_headless_baseline.py"

Scenario: [LTE-ST-07] [Tier C - Integration] The release notes say what changed and the checklist forbids polling
Given the repository root of this checkout
When "RELEASE_NOTES.md" and the Token Economy Tools section of "skills/dev-lifecycle/references/governance-checklists.md" are read
Then RELEASE_NOTES.md contains "lifecycle_token_economy", "headless_flags", "--full" and "token-report"
And the section contains the words "Never poll"

Scenario: [LTE-AR-06] [Tier C - Integration] Rule and skill size caps hold after the documentation change
Given the repository root of this checkout
When "rules/CRITICAL_RULES.md", "skills/dev-lifecycle/SKILL.md" and "skills/dev-implementation/SKILL.md" are read
Then CRITICAL_RULES.md is at most 8192 bytes and 1000 words
And dev-lifecycle/SKILL.md is at most 2500 words and dev-implementation/SKILL.md at most 4500 words
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py::TestLteDocsAndRules_Integration::test_lte_hp_13_checklist_documents_the_token_tools` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_g4t_pre_review_gate.py tests/test_gfhs_end_to_end_acceptance.py tests/test_g4t_verify_flags.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py && ruff format --check tests/test_lte_docs_and_rules.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_lte_docs_and_rules.py --ignore-missing-imports --follow-imports=silent && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lifecycle-token-economy.xml tests/test_lte_token_report.py tests/test_lte_lean_output.py tests/test_lte_skill_mass.py tests/test_lte_headless_flags.py tests/test_lte_docs_and_rules.py` | exit 0; results build/test-results/lifecycle-token-economy.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-lifecycle/references/governance-checklists.md`)**: the file has a linked table of contents covering every `##` section;
  `scripts/verify.sh` fails when an anchor or a table-of-contents entry is missing.
- **Source (Tasks 01 to 04)**: `d3nexus token-report --epic <slug>` writes
  `.devtool/epic/<slug>/token_report.json` and ends its output with a `Token report:` line;
  `python3 scripts/resume_context.py` prints the compact summary and `--full` the complete
  harvest; `headless_flags` in `scripts/personas.default.json` holds the flags appended to
  headless Claude commands, and an empty list restores the previous command;
  `python3 scripts/measure_headless_baseline.py --out <file>` measures the first-call context of
  each candidate flag set.
- **Source (size tests)**: `rules/CRITICAL_RULES.md` at most 8,192 bytes and 1,000 words,
  `skills/dev-lifecycle/SKILL.md` at most 2,500 words, `skills/dev-implementation/SKILL.md` at
  most 4,500 words. None of the three files is edited in this epic.
- **New contract — checklist section**: add a `##` section whose heading contains "Token Economy
  Tools" at the end of `skills/dev-lifecycle/references/governance-checklists.md`, with its table-of-contents entry. It names, each with one sentence
  on when to use it: `d3nexus token-report`, `resume_context.py --full`, `headless_flags` (and how
  to clear it) and `measure_headless_baseline.py`. It ends with a rule that starts with "Never
  poll" and tells the agent to wait on a background job with one blocking command or its
  completion notice instead of repeated short waits.
- **New contract — release notes**: the entry names the epic slug `lifecycle_token_economy`, the
  token report (`token-report`), the compact default of `resume_context.py` with `--full`, the
  `headless_flags` setting with the measured first-call figures of `[SE-08]`, and the slimmed
  skills. It states that the runner-first AUTO MODE is not part of this release.
- **New contract — scope**: no other file changes. No `.vi.md` file is opened or changed.
- **New contract — tests**: every test is a method of the named `_Integration` class and its
  docstring starts with its bracketed scenario ID. Everything is built under `tmp_path` with
  `GIT_CONFIG_GLOBAL=/dev/null`; production modules are loaded by path under a private name so a
  patch cannot leak to other suites; no test starts a model CLI or reads the real
  `~/.claude/projects`.

## Definition of Done

- [x] The governance checklist has a Token Economy Tools section naming the four tools and the rule against polling (V2, V5) — exit 0, 3 passed / 79 passed
- [x] The release notes entry names the epic, the report, the compact default, the headless flags and the slimmed skills (V2, V5) — exit 0, 3 passed / 79 passed
- [x] CRITICAL_RULES and the two lifecycle skills are within their existing caps (V2, V3, V5) — exit 0, 3 passed / 33 passed / 79 passed
- [x] All five suites of the epic pass together with JUnit XML at `build/test-results/lifecycle-token-economy.xml` (V5) — exit 0, 79 passed, 0 failures
- [x] Links, anchors and tables of contents pass (V4) — exit 0, PASS — safe to publish
- [x] First-call context of a headless Claude worker on the reference host, measured with the script (Gate 5) — NOT measured by this task; deferred to the Gate 4 verifier's Gate 5 step per [SE-08]
- [x] Token report for `gate4_throughput` with the bounds of `[SE-10]` is within 5% of the spec figures (Gate 5) — NOT measured by this task; deferred to the Gate 4 verifier's Gate 5 step per [SE-10]

## Dependencies & Blockers

- Blocked by [Task 03](task_03_skill_mass_reduction.md) and [Task 04](task_04_lean_headless_sessions.md).

## References & Rollback

- Reference HLD: [lifecycle_token_economy.md](lifecycle_token_economy.md)
- Rollback: revert `skills/dev-lifecycle/references/governance-checklists.md` and `RELEASE_NOTES.md`; delete `tests/test_lte_docs_and_rules.py`.

---
id: "task_02_kit_charter_template_and_reference"
status: "done"
priority: "high"
assignee: null
epic: "project_charter_backpressure"
dueDate: null
created: "2026-12-14T16:30:00+07:00"
modified: "2026-12-15T09:33:13Z"
completedAt: "2026-12-15T09:33:13Z"
labels: ["charter", "docs", "architecture"]
order: "a02"
review_tier: "full"
---

# Task 02: The Kit's Own Charter, the Charter Template and the Reference Page

Epic: [project_charter_backpressure](../../epic/project_charter_backpressure/project_charter_backpressure.md)

## Requirement Analysis

The rules of this epic apply to a repository only when it has a charter. This task gives the kit its own charter, ships a template that other repositories copy, and writes the one reference page that explains the keys, the tiers, the Silence Is Stop rule and the queue check.

## Files

Allowed files:
- `.agents/config/charter.json` (new)
- `templates/charter.json` (new)
- `skills/dev-lifecycle/references/project-charter.md` (new)
- `tests/test_pcb_kit_charter_integration.py` (new)

Read-only context:
- `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md`
- `.devtool/epic/project_charter_backpressure/bdd_scenarios.md`
- `scripts/project_charter.py` (new)
- `tests/pcb_support.py` (new)
- `.devtool/epic/project_charter_backpressure/2026-12-14-project-charter-backpressure-design.md`
- `skills/dev-designer/references/design-risk-sections.md`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The charter lands in its own task so that a faulty list can be reverted without touching code.
- `.agents/config/charter.json` is itself load-bearing once it exists, which is why this task is `review_tier: "full"`.
- The reference page is the single place that explains the charter; other pages link to it (Task 09). No `SKILL.md` is edited.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `.agents/config/charter.json` (new): the kit's charter.
  - `templates/charter.json` (new): the template.
  - `skills/dev-lifecycle/references/project-charter.md` (new): the reference page.
- **Downstream Callers**: `check_epic_readiness.py` (Task 03), `critic_review.py` and `design_risks.py` (Task 04), `audit_epic.py` (Task 05), `back_pressure.py` (Task 06) read the kit's charter when they run on this repository.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: both JSON files parse with `parse_charter`, and every glob of the kit's charter matches a tracked file.

### BDD SCENARIOS

Covers: PCB-HP-11

```gherkin
Scenario: [PCB-HP-11] [Tier C - Integration] The kit's own charter and the template are valid
Given the files ".agents/config/charter.json" and "templates/charter.json" of the kit repository
When "project_charter.parse_charter" reads each of them
Then the kit charter has tier "oss", "max_epics_awaiting_finish" 3, the load-bearing globs "rules/**", ".agents/**", "hooks/**", "hooks.json", "plugin.json", ".claude-plugin/**", ".codex-plugin/**" and "scripts/verify.sh", and the behaviour globs "skills/**/*.md" and "rules/**/*.md"
And every glob of the kit charter matches at least one path of "git ls-files"
And the template has tier "greenfield" and two empty lists
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_kit_charter_integration.py::test_pcb_hp_11_the_kits_own_charter_and_the_template_are_valid` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_kit_charter_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py tests/test_lte_skill_mass.py tests/test_fam_skill_contracts.py tests/test_dtrp_docs_contract_integration.py && python3 scripts/test_lifecycle_document_contract.py` | exit 0 | — |
| V4 | TIER-B | `ruff check tests/test_pcb_kit_charter_integration.py && ruff format --check tests/test_pcb_kit_charter_integration.py && mypy tests/test_pcb_kit_charter_integration.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/dev-lifecycle/references/project-charter.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/pcb-task-02.xml tests/test_pcb_kit_charter_integration.py` | exit 0; results build/test-results/pcb-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Decision — `.agents/config/charter.json`**, confirmed by Role 1.0 at Gate 1: `{"schema_version": 1, "tier": "oss", "load_bearing_paths": ["rules/**", ".agents/**", "hooks/**", "hooks.json", "plugin.json", ".claude-plugin/**", ".codex-plugin/**", "scripts/verify.sh"], "behaviour_doc_paths": ["skills/**/*.md", "rules/**/*.md"], "max_epics_awaiting_finish": 3}`, written with two-space indentation and a final newline.
- **Decision — `templates/charter.json`**: `{"schema_version": 1, "tier": "greenfield", "load_bearing_paths": [], "behaviour_doc_paths": [], "max_epics_awaiting_finish": 3}`, same formatting.
- **Decision — the reference page** starts with a `Read when:` paragraph like its sibling references and holds these `##` sections: `Keys` (the table of the spec's File and Schema section), `Tiers` (the four meanings and the two effects of `client-production`), `Silence Is Stop` (the three clauses), `Load-Bearing Paths` (the `review_tier` rule, the audit section, the reason code `load-bearing-path`, the Gate 5 sentence), `Behaviour-Bearing Documents`, `The Queue Check` (the `BACK_PRESSURE:` line with its six fields, the status table, the three points where it runs, `--release` with `--confirm-text`), `Adopting a Charter` (copy `templates/charter.json` to `.agents/config/charter.json`, keep `load_bearing_paths` short). It names `tier`, `load_bearing_paths`, `behaviour_doc_paths`, `max_epics_awaiting_finish`, `BACK_PRESSURE:` and `--release` literally. The source of every statement is the HLD section Module Contracts and Interfaces; quote its lines, do not restate them from memory.
- **Decision — the test** loads the module with `pcb_support.charter_module()`, reads the two JSON files from `pcb_support.KIT_ROOT`, lists tracked files with `git ls-files` in `KIT_ROOT`, and matches each glob with the module's matcher. This is the only test of the epic that reads the kit's real charter.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_pcb_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[PCB-EC-04] [Tier C - Integration]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies and give read-only git fixtures module scope.

## Definition of Done

- [x] The kit's charter parses, has tier `oss`, limit 3 and the two lists of the decision above (V2) — exit 0, 1 passed
- [x] Every glob of the kit's charter matches at least one tracked file (V2) — exit 0, 1 passed
- [x] The template parses, has tier `greenfield` and two empty lists (V2) — exit 0, 1 passed
- [x] The documentation suites still pass (V3) — exit 0, regression suites passed
- [x] The reference page passes the document check and the static part of `scripts/verify.sh` passes (V4) — exit 0, ruff/mypy/check_document/verify.sh static-only passed
- [x] The assigned scenario passes with a fresh JUnit report (V5) — exit 0, `build/test-results/pcb-task-02.xml` written

## Dependencies & Blockers

- Blocked by [Task 01](task_01_charter_module.md).

## References & Rollback

- Reference HLD: [project_charter_backpressure.md](../../epic/project_charter_backpressure/project_charter_backpressure.md)
- Rollback: Delete `.agents/config/charter.json`, `templates/charter.json`, `skills/dev-lifecycle/references/project-charter.md` and `tests/test_pcb_kit_charter_integration.py`.

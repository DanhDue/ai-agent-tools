---
id: "task_04_shared_production_classifier"
status: "done"
priority: "high"
assignee: null
epic: "project_charter_backpressure"
dueDate: null
created: "2026-12-14T16:30:00+07:00"
modified: "2026-12-15T11:16:44Z"
completedAt: "2026-12-15T11:16:44Z"
labels: ["architecture", "charter"]
order: "a04"
review_tier: "full"
---

# Task 04: One Production-Path Classifier for Critic Eligibility and Oracle Ordering

Epic: [project_charter_backpressure](../../epic/project_charter_backpressure/project_charter_backpressure.md)

## Requirement Analysis

The critic's eligibility test and the oracle-ordering rule each drop every path with a documentation suffix, so a change made only in skill or prompt files is invisible to both. This task makes both call `project_charter.is_production_path`, so that a document the charter declares as behaviour-bearing counts as production. This task carries LCD-2: declared documents enter oracle ordering through the same classifier as the critic.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/critic_review.py`
- `skills/dev-implementation/resources/scripts/design_risks.py`
- `tests/test_pcb_classifier_integration.py` (new)

Read-only context:
- `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md`
- `.devtool/epic/project_charter_backpressure/bdd_scenarios.md`
- `scripts/project_charter.py` (new)
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `tests/pcb_support.py` (new)
- `tests/dtrp_support.py`
- `tests/vint_support.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- One classifier for two checks: the objection the critic raised on the previous epic was that the same rule existed in two places.
- With no charter, or an empty `behaviour_doc_paths`, both functions must return exactly what they return at 1.45.0; the `dtrp` suites in the REGRESSION rows prove it and are not edited.
- The negative proof is out of scope: `audit_epic.DOC_SUFFIXES` and `unproven_production_change` are not touched.
- LCD-2: a declared document is production for oracle ordering and stays out of the unpinned list. If the `unpinned` warnings of a refactor fixture change for any path, or a negative-proof suite changes its result, stop and report.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/critic_review.py` (473 lines): `production_paths_changed` (L111-L124).
  - `skills/dev-implementation/resources/scripts/design_risks.py` (591 lines): `DOC_SUFFIXES` (L44), `_resolve` (L296-L302), `_production_files` (L305-L321), `evaluate` (L561-L591, the call of `_production_files` near L583).
- **Downstream Callers**: `audit_epic.audit_critic` and `run_external_review.py` (through `critic_review.evaluate_code_record`), `check_epic_readiness.check_design_risks` (through `design_risks.evaluate`).
- **Cross-Platform Bridges**: the `CRITIC_REVIEW:` and `Critic` lines, the `R9` findings and the `unpinned=` value of the `DESIGN_RISKS` block.
- **Target Coverage Threshold**: each function has a test with the key set, with the key empty, with no charter and with an invalid charter.

### BDD SCENARIOS

Covers: PCB-HP-05, PCB-AR-01, PCB-AR-06, PCB-FR-06

```gherkin
Scenario: [PCB-HP-05] [Tier C - Integration] A declared behaviour document makes the critic required
Given the audit fixture epic with the oss charter, whose task changed only "skills/demo/SKILL.md"
When "critic_review.production_paths_changed" runs for the merge base of "main" and "HEAD"
Then it returns ["skills/demo/SKILL.md"]
When "audit_epic.py --epic-dir demo --base main" runs
Then the "Critic" section holds the line "missing — required: 1 production paths changed" and the "HUMAN_READ_REQUIRED:" line names "critic-missing"

Scenario: [PCB-AR-01] [Tier C - Integration] Without the behaviour key the classification is the one of 1.45.0
Given the audit fixture epic with no charter, whose task changed "skills/demo/SKILL.md" and "src/calc.py"
When "critic_review.production_paths_changed" runs for the merge base of "main" and "HEAD"
Then it returns ["src/calc.py"]
Given the same epic with a charter whose "behaviour_doc_paths" is empty
When the function runs again
Then it returns ["src/calc.py"]

Scenario: [PCB-AR-06] [Tier C - Integration] Oracle ordering sees a declared document as production
Given the fixture repository with a refactor HLD whose oracle task is "task_01_alpha.md", where "task_03_gamma.md" allows the existing file "skills/demo/SKILL.md" and is not blocked by "task_01_alpha.md"
When "check_epic_readiness.py demo" runs with the oss charter
Then stdout contains "R9 FAIL task_03_gamma edits existing production code and is not blocked by oracle task task_01_alpha"
And stdout contains no line with "unpinned: skills/demo/SKILL.md"
When it runs with no charter
Then stdout contains no line with "task_03_gamma edits existing production code"
Given the same repository, where "task_03_gamma.md" allows "skills/*" in place of the file
When "check_epic_readiness.py demo" runs with the oss charter
Then stdout contains no line with "task_03_gamma edits existing production code"

Scenario: [PCB-FR-06] [Tier C - Integration] An invalid charter reaches the critic and R9 as an error, never as defaults
Given the audit fixture epic whose charter at HEAD is the text "not json"
When "critic_review.production_paths_changed" runs for the merge base of "main" and "HEAD"
Then it raises "RuntimeError" whose message begins "charter: "
Given the fixture repository with a refactor HLD whose charter is the text "not json"
When "check_epic_readiness.py demo" runs
Then stdout contains "R9 FAIL charter: charter is not valid JSON"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_classifier_integration.py::test_pcb_hp_05_a_declared_behaviour_document_makes_the_critic_required` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_classifier_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_critic_core_unit.py tests/test_dtrp_critic_record_integration.py tests/test_dtrp_audit_critic_integration.py tests/test_dtrp_critic_run_integration.py tests/test_dtrp_critic_design_pass_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_dtrp_e2e_acceptance.py skills/dev-implementation/resources/scripts/test_audit_epic.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py` | exit 0; contains "passed" | — |
| V5 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/critic_review.py skills/dev-implementation/resources/scripts/design_risks.py tests/test_pcb_classifier_integration.py && ruff format --check skills/dev-implementation/resources/scripts/critic_review.py skills/dev-implementation/resources/scripts/design_risks.py tests/test_pcb_classifier_integration.py && mypy skills/dev-implementation/resources/scripts/critic_review.py skills/dev-implementation/resources/scripts/design_risks.py tests/test_pcb_classifier_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V6 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/pcb-task-04.xml tests/test_pcb_classifier_integration.py` | exit 0; results build/test-results/pcb-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`critic_review.py`)**: `production_paths_changed(root, merge_base)` lists `git diff --name-only --no-renames -z <merge_base> HEAD` and keeps a name that does not start with `.devtool/`, whose lower-cased form does not end with `design_risks.DOC_SUFFIXES`, and that `slr.is_test_path(name, test_globs)` rejects; it returns the sorted list. Its callers handle `RuntimeError`: `audit_epic.audit_critic` renders it as `missing — the critic state could not be read: <error>` with the code `critic-missing`.
- **Source (`design_risks.py`)**: `_production_files(root, mirrors, tracked)` keeps, per task, the tracked names resolved from `_allowed_existing(text)` that do not start with `.devtool/`, do not end with `DOC_SUFFIXES` and are not test paths. `evaluate` returns `(findings, block)` where a finding is `(severity, message)`; the oracle message is `<stem> edits existing production code and is not blocked by oracle task <oracle>`.
- **New contract — `production_paths_changed`**: load the charter at `HEAD` with `design_risks.project_charter_module().load_charter(root, "HEAD")` and keep a name when `is_production_path(name, charter, lambda path: slr.is_test_path(path, test_globs))` is true. A `CharterError` is re-raised as `RuntimeError(f"charter: {error}")`. The signature and the sorted return value do not change.
- **New contract — `_production_files`**: load the charter from the working tree with `load_charter(root)` and apply the same function. It lets `CharterError` propagate. `evaluate` calls it only when the change kind is `migration` or `refactor`; there a `CharterError` adds the finding `("FAIL", f"charter: {error}")` and the oracle and unpinned checks do not run. As with any `FAIL`, the `DESIGN_RISKS` block is then empty. For a `feature` the classifier is not called and `R10` (Task 03) reports the charter. In the same branch, `_unpinned` receives only the names whose lower-cased form does not end with `DOC_SUFFIXES`: `find_paired_test` pairs a file only with a test of the same suffix, so a declared document would be reported as `unpinned` for ever. Oracle ordering still receives every production file.
- **New contract — `_resolve(entry, tracked)`**: for an entry that holds `*`, `?` or `[`, keep the tracked names for which `project_charter_module().path_matches(path, name)` is true, in place of `fnmatch.fnmatchcase`; the literal and directory-prefix branch does not change. `R9` and `R10` then read `Allowed files` in the dialect that enforces them. If a `dtrp` suite depends on the `fnmatch` behaviour, stop and report.
- **New contract — `design_risks.DOC_SUFFIXES`**: the name stays and is bound to `project_charter_module().DOC_SUFFIXES`, because `critic_review.py` and existing tests read it.
- **Decision — fixtures**: `pcb_support.audit_epic(tmp_path, main_charter=..., files={...})` for the critic scenarios, loading `critic_review` with `vint_support.load_script_module("critic_review")` and computing the merge base with `vint_support.git(epic.worktree, "merge-base", "main", "HEAD")`; `pcb_support.design_repo` with `dtrp_support.refactor_hld()` and `dtrp_support.refactor_tasks(gamma_allowed=["skills/demo/SKILL.md"])` for the oracle scenario. For PCB-FR-06 commit the text `not json` as the charter on the epic branch for the critic half, and use `dtrp_support.refactor_hld()` with `dtrp_support.refactor_tasks()` and `charter="not json"` for the readiness half.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_pcb_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[PCB-EC-04] [Tier C - Integration]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies and give read-only git fixtures module scope.

## Definition of Done

- [x] A change in a declared document makes `production_paths_changed` return it and the audit print `missing — required: 1 production paths changed` (V2) — exit 0, 9 passed
- [x] With no charter and with an empty key the function returns only the code path (V2) — exit 0, 9 passed
- [x] A refactor task that edits a declared document and is not blocked by the oracle task fails `R9`, and no `unpinned` warning names the document; without a charter it does not fail; an entry `skills/*` does not reach a nested file (V2) — exit 0, 9 passed
- [x] An invalid charter raises `RuntimeError` beginning `charter: ` in the critic and prints `R9 FAIL charter: ...` in readiness (V2) — exit 0, 9 passed
- [x] Every critic, design-risk, audit and readiness suite of the previous epic passes unchanged (V3, V4) — V3 exit 0 (228 passed), V4 exit 0 (127 passed, 14 subtests passed)
- [x] Lint, format and type checks pass on the three files (V5) — exit 0, ruff check/format and mypy clean
- [x] The assigned scenarios pass with a fresh JUnit report (V6) — exit 0, 9 passed, build/test-results/pcb-task-04.xml fresh

## Dependencies & Blockers

- Blocked by [Task 01](task_01_charter_module.md).

## References & Rollback

- Reference HLD: [project_charter_backpressure.md](../../epic/project_charter_backpressure/project_charter_backpressure.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/critic_review.py` and `skills/dev-implementation/resources/scripts/design_risks.py`; delete `tests/test_pcb_classifier_integration.py`.

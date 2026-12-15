---
id: "task_10_end_to_end_acceptance_and_suite_registration"
status: "done"
priority: "high"
assignee: null
epic: "project_charter_backpressure"
dueDate: null
created: "2026-12-14T16:30:00+07:00"
modified: "2026-12-15T13:41:09Z"
completedAt: "2026-12-15T13:41:09Z"
labels: ["acceptance", "quality_gate"]
order: "a10"
review_tier: "full"
---

# Task 10: End-to-End Acceptance and Registration of the Suites in the Verification Script

Epic: [project_charter_backpressure](../../epic/project_charter_backpressure/project_charter_backpressure.md)

## Requirement Analysis

Each earlier task proves its own piece. This task proves the chain: a load-bearing change is caught at readiness, reported by the audit and printed by the runner; the wrapper reaches the queue check. It registers every suite of the epic in `scripts/verify.sh`, which is itself a load-bearing path of the kit's charter.

## Files

Allowed files:
- `scripts/verify.sh`
- `tests/test_pcb_e2e_acceptance.py` (new)

Read-only context:
- `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md`
- `.devtool/epic/project_charter_backpressure/bdd_scenarios.md`
- `tests/pcb_support.py` (new)
- `tests/dtrp_support.py`
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `scripts/back_pressure.py` (new)
- `bin/d3nexus`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `tests/test_dtrp_e2e_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The acceptance test drives the real scripts as subprocesses on one fixture, so a mismatch between two tasks' contracts shows here.
- `scripts/verify.sh` is the kit's own gate; a suite that is not registered there is not run before a release.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/verify.sh`: the `SUITES` list, whose last block is `# 47. Design-Time Risk Prompts suites` (L663-L678); one new block `# 48. Project Charter and Back-Pressure suites`.
- **Downstream Callers**: `bash scripts/verify.sh` in every mode; the release procedure.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: the chain readiness to audit to report, and the wrapper, each have one end-to-end test; all eleven suites are registered.

### BDD SCENARIOS

Covers: PCB-HP-12, PCB-HP-13

```gherkin
Scenario: [PCB-HP-12] [Tier C - Integration] A load-bearing change is carried from readiness to the Gate 5 report
Given the fixture repository with the oss charter, where "task_02_beta.md" has no review_tier and its Allowed files name "src/pay/ledger.py"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R10 FAIL task_02_beta: may edit load-bearing path src/pay/ledger.py and is not review_tier \"full\""
Given the audit fixture epic with the oss charter, whose task changed "src/pay/ledger.py"
When "audit_epic.py --epic-dir demo --base main --critic-not-due" runs and a runner on that worktree renders its final executive report
Then the audit prints "HUMAN_READ_REQUIRED: yes reasons=load-bearing-path" and the report holds the same line followed by the sentence "This epic changed load-bearing paths; read these diffs line by line:" and "- src/pay/ledger.py"

Scenario: [PCB-HP-13] [Tier C - Integration] The wrapper exposes the back-pressure command
Given the queue fixture with the oss charter
When "bin/d3nexus back-pressure --epic demo" runs with the queue fixture as its working directory
Then it exits with code 0 and stdout is exactly the line "BACK_PRESSURE: status=warn awaiting=3 limit=3 tier=oss epics=alpha,beta,gamma release=none"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_e2e_acceptance.py::test_pcb_suites_are_registered_in_verify_script` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_e2e_acceptance.py tests/test_vint_e2e_acceptance.py tests/test_lte_docs_and_rules.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check tests/test_pcb_e2e_acceptance.py && ruff format --check tests/test_pcb_e2e_acceptance.py && mypy tests/test_pcb_e2e_acceptance.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/dev-implementation/resources/scripts/check_bdd_traceability.py" plan --scenarios .devtool/epic/project_charter_backpressure/bdd_scenarios.md --tasks .devtool/epic/project_charter_backpressure/task_*.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/project-charter-backpressure.xml tests/test_pcb_charter_unit.py tests/test_pcb_charter_git_integration.py tests/test_pcb_kit_charter_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_pcb_classifier_integration.py tests/test_pcb_audit_load_bearing_integration.py tests/test_pcb_back_pressure_integration.py tests/test_pcb_full_auto_stamp_integration.py tests/test_pcb_runner_integration.py tests/test_pcb_docs_contract_integration.py tests/test_pcb_e2e_acceptance.py` | exit 0; results build/test-results/project-charter-backpressure.xml | — |
| V6 | TIER-C | `bash scripts/verify.sh --quiet` | exit 0; contains "PASS — safe to publish" | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/verify.sh`)**: the embedded Python list `SUITES` holds tuples `(section, runner, path, timeout, quick)`, for example `("47", "pytest", "tests/test_dtrp_e2e_acceptance.py", 20, False),`, under a comment line per section such as `# 47. Design-Time Risk Prompts suites`. A suite whose path does not exist is skipped.
- **Decision — registration**: after the block of section 47 add the comment `# 48. Project Charter and Back-Pressure suites` and one tuple `("48", "pytest", "<path>", 20, False),` for each of the eleven files, in this order: `tests/test_pcb_charter_unit.py`, `tests/test_pcb_charter_git_integration.py`, `tests/test_pcb_kit_charter_integration.py`, `tests/test_pcb_readiness_r10_integration.py`, `tests/test_pcb_classifier_integration.py`, `tests/test_pcb_audit_load_bearing_integration.py`, `tests/test_pcb_back_pressure_integration.py`, `tests/test_pcb_full_auto_stamp_integration.py`, `tests/test_pcb_runner_integration.py`, `tests/test_pcb_docs_contract_integration.py`, `tests/test_pcb_e2e_acceptance.py`.
- **Decision — `test_pcb_suites_are_registered_in_verify_script`** reads `scripts/verify.sh` from `pcb_support.KIT_ROOT` and asserts that each of the eleven paths appears in a tuple of section `48`. It is the RED test of this task.
- **Decision — PCB-HP-12** uses `pcb_support.design_repo` with `dtrp_support.task_text("task_02_beta", allowed=["src/pay/ledger.py"], review_tier=None)` for the readiness half, and `pcb_support.audit_epic(tmp_path, main_charter=pcb_support.charter_text(), files={"src/pay/ledger.py": ...})` with `pcb_support.run_audit(epic, "--critic-not-due")` for the second half; the runner is built on the epic worktree the way `tests/test_dtrp_runner_critic_and_reports_integration.py` builds one, and renders its final executive report from the receipt the audit just wrote.
- **Decision — PCB-HP-13** runs `bin/d3nexus` of the kit with the current interpreter, `back-pressure --epic demo`, `cwd` the queue fixture and the home directories inside `tmp_path`.
- **Decision — load**: before row V6, look at the host load; do not start it while another session runs browser tests. The timing suites of earlier epics fail under load, not because of this epic.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_pcb_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[PCB-EC-04] [Tier C - Integration]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies and give read-only git fixtures module scope.

## Definition of Done

- [x] A task below the full tier fails readiness, and the same change is reported by the audit and printed by the runner's report (V2) — exit 0, 3 passed (`test_pcb_hp_12_load_bearing_change_carried_from_readiness_to_gate5_report`)
- [x] `bin/d3nexus back-pressure` prints the line of the queue check (V2) — exit 0, 3 passed (`test_pcb_hp_13_wrapper_exposes_back_pressure_command`)
- [x] All eleven suites are registered in section 48 of `scripts/verify.sh` (V2) — exit 0, 3 passed (`test_pcb_suites_are_registered_in_verify_script`)
- [x] The end-to-end suites of the two previous epics pass unchanged (V3) — exit 0, 8 passed
- [x] Lint, format and type checks pass on the test file, the traceability plan passes and the static part of `scripts/verify.sh` passes (V4) — exit 0, 57/57 BDD plan covered, static verify PASS
- [x] All eleven suites pass with the epic's JUnit report (V5) — exit 0, 160 passed, fresh `build/test-results/project-charter-backpressure.xml`
- [x] `bash scripts/verify.sh --quiet` prints `PASS — safe to publish` (V6) — exit 0, 238 test suites passed, `PASS — safe to publish`

## Dependencies & Blockers

- Blocked by [Task 09](task_09_lifecycle_prose_and_changelog.md).

## References & Rollback

- Reference HLD: [project_charter_backpressure.md](../../epic/project_charter_backpressure/project_charter_backpressure.md)
- Rollback: Revert `scripts/verify.sh`; delete `tests/test_pcb_e2e_acceptance.py`.

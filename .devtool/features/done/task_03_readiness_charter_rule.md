---
id: "task_03_readiness_charter_rule"
status: "done"
priority: "high"
assignee: null
epic: "project_charter_backpressure"
dueDate: null
created: "2026-12-14T16:30:00+07:00"
modified: "2026-12-15T10:49:18Z"
completedAt: "2026-12-15T10:49:18Z"
labels: ["quality_gate", "charter"]
order: "a03"
review_tier: "full"
---

# Task 03: Readiness Rule R10: Charter Validity and the Review Tier of Load-Bearing Tasks

Epic: [project_charter_backpressure](../../epic/project_charter_backpressure/project_charter_backpressure.md)

## Requirement Analysis

The designer sets `review_tier` task by task; nothing checks it against the repository's load-bearing paths. This task adds readiness rule `R10`: it fails on an invalid charter, states the charter in one line, warns about a glob that matches nothing, and fails when a task that may edit a load-bearing path is not `review_tier: "full"`. This task carries LCD-3: the new lines are inserted where no existing test is assumed to look.

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `tests/test_pcb_readiness_r10_integration.py` (new)

Read-only context:
- `.devtool/epic/project_charter_backpressure/project_charter_backpressure.md`
- `.devtool/epic/project_charter_backpressure/bdd_scenarios.md`
- `scripts/project_charter.py` (new)
- `skills/dev-implementation/resources/scripts/design_risks.py`
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `tests/pcb_support.py` (new)
- `tests/dtrp_support.py`
- `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- The kit does not rewrite task files; the designer sets the tier and the gate checks it, the pattern `R9` uses for least-confident decisions.
- `R10` is a new rule with its own lines, so no line of `R1` to `R9` changes and the `DESIGN_RISKS` block stays directly above `Result:`.
- LCD-3: existing tests assert `R9 PASS` by membership, `DESIGN_RISKS:` by prefix and `Result:` as the last line. If a REGRESSION row shows a test that needs a changed line, stop and report; do not edit that test.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (1184 lines): `Finding` (L45-L49), `_is_task_done` (L455-L459), `check_design_risks` (L915-L929), `CHECKS` (L932-L942), `render_report` (L976-L1023); new `check_charter`.
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`, `package_epic.py` (runs readiness as a preflight), the `dtrp` readiness suites, and every suite that runs readiness or packaging on a fixture (rows V3 to V6).
- **Cross-Platform Bridges**: the readiness report on standard output, quoted in the Gate 2 prompt.
- **Target Coverage Threshold**: each line of the R10 table has a test, in each form of an `Allowed files` entry.

### BDD SCENARIOS

Covers: PCB-HP-02, PCB-HP-03, PCB-EC-04, PCB-EC-05, PCB-EC-10, PCB-FR-01

```gherkin
Scenario: [PCB-HP-02] [Tier C - Integration] Readiness reports a valid charter in rule R10
Given the fixture repository with the oss charter
When "check_epic_readiness.py demo" runs
Then it exits with code 0 and stdout contains the lines "R10 PASS" and "R10 NOTE charter: tier=oss load_bearing_paths=2 behaviour_doc_paths=1 max_epics_awaiting_finish=3"
And both lines come after the line "R9 PASS" and before the line that begins "DESIGN_RISKS:"
And the last stdout line is "Result: 0 FAIL, 0 WARN — PASS"

Scenario: [PCB-HP-03] [Tier C - Integration] A full-tier task may edit a load-bearing path
Given the fixture repository with the oss charter, where "task_02_beta.md" has review_tier "full" and its Allowed files name "src/pay/ledger.py"
When "check_epic_readiness.py demo" runs
Then stdout contains "R10 PASS" and no line that begins "R10 FAIL"

Scenario: [PCB-EC-04] [Tier C - Integration] A task below the full tier that may edit a load-bearing path fails R10 in every entry form
Given the fixture repository with the oss charter, where "task_02_beta.md" has no review_tier line
When its Allowed files name, in turn, "src/pay/ledger.py", the glob "src/pay/*.py", the new file "src/pay/refund.py (new)" and ".agents/config/charter.json", and "check_epic_readiness.py demo" runs each time
Then each run exits with code 1
And stdout holds, in turn, a line "R10 FAIL task_02_beta: may edit load-bearing path <path> and is not review_tier \"full\"" with <path> equal to "src/pay/ledger.py", "src/pay/ledger.py", "src/pay/refund.py" and ".agents/config/charter.json"

Scenario: [PCB-EC-05] [Tier C - Integration] A glob that matches no tracked file is a warning
Given the fixture repository with the oss charter extended by the load-bearing glob "db/migrations/**"
When "check_epic_readiness.py demo" runs
Then it exits with code 0, stdout contains "R10 WARN charter: glob matches no tracked file: db/migrations/**" and the last line is "Result: 0 FAIL, 1 WARN — PASS"

Scenario: [PCB-EC-10] [Tier C - Integration] Without a charter readiness passes R10 and says the charter is absent
Given the fixture repository with no charter, where "task_02_beta.md" has no review_tier line and its Allowed files name "src/pay/ledger.py"
When "check_epic_readiness.py demo" runs
Then stdout contains the lines "R10 PASS" and "R10 NOTE charter: absent" and no line that begins "R10 FAIL"

Scenario: [PCB-FR-01] [Tier C - Integration] An invalid charter fails readiness
Given the fixture repository whose charter holds the unknown key "load_bearing_path"
When "check_epic_readiness.py demo" runs
Then it exits with code 1 and stdout contains "R10 FAIL charter: unknown key 'load_bearing_path'"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_readiness_r10_integration.py::test_pcb_hp_02_readiness_reports_a_valid_charter_in_rule_r10` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_pcb_readiness_r10_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_epic_readiness.py skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py skills/dev-implementation/resources/scripts/test_package_and_revise_epic.py skills/dev-implementation/resources/scripts/test_replay_and_measure.py skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_execution_infra_acceptance.py tests/test_fpg_acceptance.py tests/test_fpg_english_only_and_ownership.py tests/test_fpg_runner_personas.py tests/test_lifecycle_runner.py tests/test_multi_epic_governance_acceptance.py tests/test_ohk_revise_and_replay.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 -k "not test_tto_ec_06" tests/test_phase2a_validator_parity.py tests/test_phase2b_cli_and_stage4.py tests/test_rsdh_orchestration.py tests/test_runtime_sync_and_dashboard_hardening.py tests/test_token_throttling_acceptance.py tests/test_tto_bilingual_and_surgical.py tests/test_tto_external_review.py tests/test_urc_lifecycle_runner_review_config.py` | exit 0; contains "passed" | — |
| V6 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dtrp_design_risks_unit.py tests/test_dtrp_readiness_r9_integration.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_dtrp_e2e_acceptance.py` | exit 0; contains "passed" | — |
| V7 | TIER-B | `ruff check skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_pcb_readiness_r10_integration.py && ruff format --check tests/test_pcb_readiness_r10_integration.py && mypy skills/dev-implementation/resources/scripts/check_epic_readiness.py tests/test_pcb_readiness_r10_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V8 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/pcb-task-03.xml tests/test_pcb_readiness_r10_integration.py` | exit 0; results build/test-results/pcb-task-03.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`check_epic_readiness.py`)**: `Finding(check, severity, message)` with the severities `FAIL`, `WARN`, `SKIP`, `NOTE` and, for the block of `R9`, `BLOCK`. `CHECKS` is a tuple of `(id, function)` pairs ending with `("R9", check_design_risks)`. `render_report` prints `R1` to `R7`, then `R8`, then `R9 PASS` when `R9` has no `FAIL`, the `R9` findings other than `BLOCK`, the `BLOCK` messages, and last `Result: <n> FAIL, <m> WARN — <verdict>`, where the counts are taken over all findings. The file is written at a width that does not pass `ruff format --check` at HEAD; do not reformat it.
- **Source (`design_risks.py`)**: `project_charter_module()` (Task 01) returns the charter module; `_frontmatter(text)` (L240-L274) returns `(review_tier, labels)`; `_tracked_files(root)` (L282-L293) returns the paths of `git ls-files`. `check_epic_readiness.py` already imports `design_risks`.
- **Source (`task_contract.py`)**: `parse_allowed_files(text)` returns entries with `.pattern` and `.new`.
- **New contract — `check_charter(ctx: Context) -> list[Finding]`**, registered as `("R10", check_charter)` after `R9`. It loads the charter from the working tree with `load_charter(ctx.root)`. Absent: one `Finding("R10", "NOTE", "charter: absent")`. `CharterError`: one `Finding("R10", "FAIL", f"charter: {error}")` and nothing else. Valid: `Finding("R10", "NOTE", summary(charter))`; for each glob of `load_bearing_paths` then `behaviour_doc_paths`, in list order, that matches no tracked file, `Finding("R10", "WARN", f"charter: glob matches no tracked file: {glob}")`; for each task mirror of `ctx.tasks` in sorted order that is not done (`_is_task_done`) and whose `first_load_bearing` over `[(entry.pattern, entry.new) ...]` and the tracked files is not None while its `review_tier` is not `full`, `Finding("R10", "FAIL", f'{stem}: may edit load-bearing path {path} and is not review_tier "full"')`.
- **New contract — `render_report`**: after the `R9` finding lines and before the `BLOCK` messages, print `R10 PASS` when `R10` has no `FAIL`, then each `R10` finding as `R10 <severity> <message>`. No other line moves.
- **Decision — a suite left out on purpose**: `tests/test_ohk_docs_and_acceptance.py` is in no REGRESSION row, because outside `scripts/verify.sh` it runs `bash scripts/verify.sh --full` itself. Task 10 runs the script, and so do the Pre-Review Gate and Gate 4.
- **Decision — fixtures**: build repositories with `pcb_support.design_repo` and tasks with `dtrp_support.task_text(stem, allowed=..., review_tier=...)`; run readiness with `dtrp_support.readiness`. `review_tier=None` drops the line.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_pcb_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID and tier, for example `[PCB-EC-04] [Tier C - Integration]`. Build every repository, home directory and state directory inside `tmp_path`, with `HOME` and `REAL_HOME` pointing into it; use `@pytest.mark.parametrize` instead of copied test bodies and give read-only git fixtures module scope.

## Definition of Done

- [x] A valid charter prints `R10 PASS` and the summary line between the `R9` lines and the `DESIGN_RISKS` block, and the result stays `0 FAIL, 0 WARN` (V2) — PASS (11 passed)
- [x] A task below the full tier that may edit a load-bearing path fails `R10` for a literal entry, a glob entry, a `(new)` entry and the charter file; the same task at the full tier passes (V2) — PASS (11 passed)
- [x] A glob that matches no tracked file is one `WARN` and does not fail readiness (V2) — PASS (11 passed)
- [x] Without a charter `R10` passes and says `charter: absent`; an invalid charter fails `R10` with the parser's message (V2) — PASS (11 passed)
- [x] Every existing suite that runs readiness or packaging passes unchanged (V3, V4, V5, V6) — PASS (V3: 110 passed, 7 subtests; V4: 146 passed, 4 subtests; V5: 81 passed, 2 deselected; V6: 91 passed)
- [x] Lint and type checks pass on both files and the format check passes on the test file (V7) — PASS (ruff check, ruff format --check, mypy clean)
- [x] The assigned scenarios pass with a fresh JUnit report (V8) — PASS (11 passed, `build/test-results/pcb-task-03.xml` fresh)

## Dependencies & Blockers

- Blocked by [Task 01](task_01_charter_module.md).

## References & Rollback

- Reference HLD: [project_charter_backpressure.md](../../epic/project_charter_backpressure/project_charter_backpressure.md)
- Rollback: Revert `skills/dev-implementation/resources/scripts/check_epic_readiness.py`; delete `tests/test_pcb_readiness_r10_integration.py`.

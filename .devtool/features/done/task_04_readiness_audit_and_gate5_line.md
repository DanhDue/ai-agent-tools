---
id: "task_04_readiness_audit_and_gate5_line"
status: "done"
priority: "high"
assignee: null
epic: "observation_closure_loop"
dueDate: null
created: "2026-12-23T17:40:00+07:00"
modified: "2026-12-23T12:16:58Z"
completedAt: "2026-12-23T12:16:58Z"
labels: ["feature", "readiness", "architecture"]
order: "a04"
review_tier: "full"
---

# Task 04: Readiness Validates the Table, the Audit Prints It, Gate 5 Shows It

Epic: [observation_closure_loop](../../epic/observation_closure_loop/observation_closure_loop.md)

## Requirement Analysis

Make the table visible at design time and at Gate 5 (`#2505`):

1. **Readiness (`R7`)**: `check_epic_readiness.py` warns when a current HLD has no `## Observations Addressed` section, fails on each malformed row and on an id that is in neither directory of the log, warns for an id that is already archived unless the HLD is `Done`, and gives one note when the log cannot be resolved. A legacy HLD gets no finding (`[SE-02]`).
2. **Audit**: `audit_epic.py` prints one `OBSERVATIONS_ADDRESSED:` line directly before `Result:` and stores it in `build/quality/epic_audit.json` (`[SE-03]`). It never reads the observation log and the line never changes the result.
3. **Gate 5 report**: `render_final_executive_report` of `lifecycle_runner.py` shows the line, rebuilt from a current receipt.
4. **Skill text**: the Gate 4 and Phase 4.1 steps of `skills/dev-implementation/SKILL.md` name the line among those quoted to Role 1.0.
5. **Fixtures**: the two builders of fixture HLDs behind every pinned readiness count get the section with `None.`, so every pinned count stays (`LCD-2`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `skills/dev-implementation/resources/scripts/audit_epic.py`
- `skills/dev-implementation/resources/scripts/design_risks.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `skills/dev-implementation/SKILL.md`
- `tests/dtrp_support.py` (amend) — the shared fixture HLD gains the section `## Observations Addressed` with `None.` and its contents entry, so the pinned readiness counts stay
- `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py` (amend) — same section in the fixture HLD of `build_ready_epic`, which `tests/test_rpcph_e2e_acceptance_integration.py` and `skills/dev-implementation/resources/scripts/test_run_external_review.py` import
- `tests/test_ocl_readiness_and_audit_integration.py` (new)

Read-only context:
- `.devtool/epic/observation_closure_loop/observation_closure_loop.md`
- `.devtool/epic/observation_closure_loop/bdd_scenarios.md`
- `.devtool/epic/observation_closure_loop/2026-12-23-observation-closure-loop-design.md`
- `scripts/observation_log_tools.py`
- `skills/dev-implementation/resources/scripts/test_audit_epic.py`
- `tests/test_vint_audit_and_flag_integration.py`
- `tests/test_vint_reports_and_briefs_integration.py`
- `skills/dev-implementation/resources/scripts/_epic_docs.py`
- `tests/test_token_throttling_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- One parser: both scripts call `parse_observations_addressed` of `scripts/observation_log_tools.py`, loaded by path through `design_risks.py`, which already loads `scripts/project_charter.py` the same way.
- The audit line is printed before `Result:` because the position of the last two lines (`HUMAN_READ_REQUIRED:`, `EPIC_AUDIT:`) is a contract (`skills/dev-implementation/resources/scripts/audit_epic.py:7-8`).
- The readiness warning is limited to an HLD that the design-risk check treats as current, so the suites that run readiness on older fixtures keep their output.
- The token-throttling acceptance suite also reads the final report. It takes nine minutes, so it is read-only context here and runs with the full suite at the Pre-Review Gate, not in a row of this task.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/check_epic_readiness.py`: `check_metadata` (`L1230-L1300`), plus new `_check_observations_addressed`.
  - `skills/dev-implementation/resources/scripts/audit_epic.py`: `write_audit_receipt` (`L932-L956`), the report loop and the three closing lines of the CLI entry point (`L1017-L1029`), plus new `observations_addressed_summary`.
  - `skills/dev-implementation/resources/scripts/design_risks.py`: new `OBSERVATION_LOG_TOOLS_PATH` beside the charter path (`L33`) and new `observation_log_module` beside the charter loader (`L554-L556`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`: `render_final_executive_report` (`L8016-L8046`), plus new `_observations_addressed_line` beside the human-read line helper (`L7988-L8014`).
  - `skills/dev-implementation/SKILL.md`: Phase 4 Step 5 (`L255`), Phase 4.1 Step 2 (`L309`).
  - `tests/dtrp_support.py`: the fixture HLD text (`L71-L112`).
  - `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`: the fixture HLD text (`L138-L195`).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`, `skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py`, `tests/test_dtrp_readiness_r9_integration.py`, `tests/test_pcb_readiness_r10_integration.py`, `tests/test_vlh_host_gate_and_contract_warn_integration.py`, `tests/test_rpcph_e2e_acceptance_integration.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `skills/dev-implementation/resources/scripts/test_audit_epic.py`, `tests/test_vint_audit_and_flag_integration.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_dtrp_runner_critic_and_reports_integration.py`, `tests/test_pcb_runner_integration.py`, `tests/test_lifecycle_runner.py`, `tests/test_fam_runner_arbiter.py`, `tests/test_pcb_e2e_acceptance.py`, `tests/test_urc_lifecycle_runner_review_config.py`, `tests/test_fam_skill_contracts.py` (word cap of `skills/dev-implementation/SKILL.md`), and every suite that builds its HLD with the shared support module of the design-risk tests.
- **Cross-Platform Bridges**: none.

### BDD SCENARIOS

Covers: OCL-HP-04, OCL-EC-04, OCL-ST-04, OCL-AR-04, OCL-FR-04

```gherkin
Scenario: [OCL-HP-04] [Tier C - Integration] readiness accepts a valid table and the audit prints the declared outcomes before the Result line
Given a temporary epic whose current HLD holds the table rows "2600 | resolved |" and "2601 | partial | Only Python is covered.", a temporary log holding open entries 2600 and 2601, and a completed fixture epic for the audit with the same table
When "check_epic_readiness.py demo" and "audit_epic.py --epic-dir demo --base main" run
Then readiness prints no line that contains "observations addressed" and exits 0, the audit prints "OBSERVATIONS_ADDRESSED: resolved=2600 partial=2601" on the line directly before the line that starts with "Result:", the last two audit lines start with "HUMAN_READ_REQUIRED:" and "EPIC_AUDIT:", and "build/quality/epic_audit.json" holds "observations_addressed" equal to {"state": "declared", "resolved": [2600], "partial": [2601]}

Scenario: [OCL-EC-04] [Tier C - Integration] a missing table is a warning on a current HLD, nothing on a legacy HLD, and None is clean
Given three temporary epics: "current" (HLD with a "Change kind" line and no Observations Addressed section), "legacy" (packaged, HLD without a "Change kind" line and without the section) and "declared" (current HLD whose section body is "None.")
When "check_epic_readiness.py" runs on each epic and "audit_epic.py --epic-dir <epic> --base main" runs on a completed copy of "current" and of "declared"
Then readiness on "current" prints "R7 WARN observations addressed: the HLD has no `## Observations Addressed` section", readiness on "legacy" and on "declared" prints no line that contains "observations addressed", the audit of "current" prints "OBSERVATIONS_ADDRESSED: section missing", and the audit of "declared" prints "OBSERVATIONS_ADDRESSED: none declared"

Scenario: [OCL-ST-04] [Tier C - Integration] an archived id is a warning before the epic is Done and silent after, and the final report shows the audit line
Given a temporary epic whose current HLD lists "2600 | resolved |" while entry 2600 is in "archive/" of the temporary log, and a "build/quality/epic_audit.json" bound to HEAD that holds "observations_addressed" equal to {"state": "declared", "resolved": [2600], "partial": []}
When "check_epic_readiness.py demo" runs with the HLD Status "Draft (Stage 2)", runs again after the Status is changed to "Done", and "render_final_executive_report" of the lifecycle runner is called
Then the first run prints "R7 WARN observations addressed: #2600 is already archived", the second run prints no line that contains "observations addressed", and the report text contains the line "OBSERVATIONS_ADDRESSED: resolved=2600 partial=none"

Scenario: [OCL-AR-04] [Tier C - Integration] readiness degrades to one note when the log cannot be resolved and the audit never needs the log
Given a temporary epic whose current HLD lists "2600 | resolved |" and "D3NEXUS_OBS_DIR" set to a folder that does not exist
When "check_epic_readiness.py demo" and "audit_epic.py --epic-dir demo --base main" run
Then readiness prints "R7 NOTE observations addressed: observation log not found; ids not checked", prints no "R7 FAIL" line, and its Result line counts 0 FAIL, and the audit prints "OBSERVATIONS_ADDRESSED: resolved=2600 partial=none"

Scenario: [OCL-FR-04] [Tier C - Integration] readiness fails on each malformed row and on an unknown id, and the audit marks the table malformed
Given a temporary epic with a current HLD and a temporary log holding the open entry 2600, with one variant per case: the rows "abc | resolved |", "2600 | resolved |" twice, "2600 | fixed |", "2600 | partial |", "2600 | resolved | Some text.", and "2999 | resolved |"
When "check_epic_readiness.py demo" runs for each variant and "audit_epic.py --epic-dir demo --base main" runs on a completed copy of the "2600 | fixed |" variant
Then every readiness run exits 1 and prints a line that starts with "R7 FAIL observations addressed:", the line of the last variant contains "#2999 is not in the observation log", and the audit prints "OBSERVATIONS_ADDRESSED: malformed"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_readiness_and_audit_integration.py::test_ocl_hp_04_readiness_accepts_table_and_audit_prints_line` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ocl_readiness_and_audit_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 skills/dev-implementation/resources/scripts/test_check_epic_readiness.py skills/dev-implementation/resources/scripts/test_inter_epic_dependencies.py tests/test_dtrp_readiness_r9_integration.py tests/test_pcb_readiness_r10_integration.py tests/test_vlh_host_gate_and_contract_warn_integration.py` | exit 0; contains "passed" | — |
| V4 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_rpcph_e2e_acceptance_integration.py skills/dev-implementation/resources/scripts/test_run_external_review.py skills/dev-implementation/resources/scripts/test_audit_epic.py tests/test_vint_audit_and_flag_integration.py` | exit 0; contains "passed" | — |
| V5 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_reports_and_briefs_integration.py tests/test_dtrp_runner_critic_and_reports_integration.py tests/test_pcb_runner_integration.py tests/test_lifecycle_runner.py tests/test_fam_runner_arbiter.py tests/test_urc_lifecycle_runner_review_config.py tests/test_pcb_e2e_acceptance.py tests/test_fam_skill_contracts.py` | exit 0; contains "passed" | — |
| V6 | TIER-B | `python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-implementation/SKILL.md && ruff check skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/audit_epic.py skills/dev-implementation/resources/scripts/design_risks.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/dtrp_support.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_ocl_readiness_and_audit_integration.py && ruff format --check skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/audit_epic.py skills/dev-implementation/resources/scripts/design_risks.py tests/dtrp_support.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_ocl_readiness_and_audit_integration.py && mypy skills/dev-implementation/resources/scripts/check_epic_readiness.py skills/dev-implementation/resources/scripts/audit_epic.py skills/dev-implementation/resources/scripts/design_risks.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/dtrp_support.py skills/dev-implementation/resources/scripts/test_check_epic_readiness.py tests/test_ocl_readiness_and_audit_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V7 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/ocl-task-04.xml tests/test_ocl_readiness_and_audit_integration.py` | exit 0; results build/test-results/ocl-task-04.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`skills/dev-implementation/resources/scripts/design_risks.py:33`, `:554-556`)**: add `OBSERVATION_LOG_TOOLS_PATH = KIT_ROOT / "scripts" / "observation_log_tools.py"` and `observation_log_module() -> ModuleType`, which returns `_load_module(OBSERVATION_LOG_TOOLS_PATH, "_ocl_observation_log_tools")`, the form of `project_charter_module`.
- **Source (`skills/dev-implementation/resources/scripts/check_epic_readiness.py:1230-1300`)**: `check_metadata` calls the new `_check_observations_addressed(ctx, normalized_hld_status, has_handoff) -> list[Finding]` after its status checks and extends `findings` with the result. Every finding has the check `R7`, and `render_report` prints it as `R7 <severity> <message>` (`L1674`). The function, in this order:
  1. Returns an empty list when `design_risks.parse_change_kind(ctx.hld_text) is None and has_handoff`, the legacy rule of `design_risks.evaluate` (`skills/dev-implementation/resources/scripts/design_risks.py:612-614`).
  2. Parses with `design_risks.observation_log_module().parse_observations_addressed(ctx.hld_text)`.
  3. Not declared: one `WARN` with the message ``observations addressed: the HLD has no `## Observations Addressed` section``, and return.
  4. Errors: one `FAIL` for each, with the message `observations addressed: <error>`, and return.
  5. No ids (`None.`): return.
  6. `pinned_log_dir()` of the module is `None`: one `NOTE` with the message `observations addressed: observation log not found; ids not checked`, and return.
  7. For each id, `resolved` then `partial`, in ascending order, by `observation_state`: `missing` gives a `FAIL` with `observations addressed: #<id:04d> is not in the observation log`; `archived` gives a `WARN` with `observations addressed: #<id:04d> is already archived`, unless `normalized_hld_status.lower()` starts with `done`.
- **Source (`skills/dev-implementation/resources/scripts/audit_epic.py:932-956`, `:1017-1029`)**:
  - New `observations_addressed_summary(hld_text: str) -> tuple[str, dict[str, Any]]`, using the same parser. Results: not declared gives `("OBSERVATIONS_ADDRESSED: section missing", {"state": "missing", "resolved": [], "partial": []})`; errors give `("OBSERVATIONS_ADDRESSED: malformed", {"state": "malformed", "resolved": [], "partial": []})`; `None.` gives `("OBSERVATIONS_ADDRESSED: none declared", {"state": "none", "resolved": [], "partial": []})`; otherwise `OBSERVATIONS_ADDRESSED: resolved=<ids> partial=<ids>` with the ids joined by commas in ascending order and the word `none` for an empty list, and `{"state": "declared", "resolved": [<ids>], "partial": [<ids>]}`.
  - `main` reads the HLD at `HEAD` with `resolve_epic_doc_at(root, "HEAD", epic_path, Path(epic_path).name)`, as `build_audit` does (`L290`), and prints the line after the loop over `sections` and directly before `print(f"Result: ...")`. A missing HLD text is treated as `section missing`.
  - `write_audit_receipt` gains the keyword `observations_addressed: Mapping[str, Any]` and stores it under the key `observations_addressed`. `failed` and `reasons` are not changed by this line.
- **Source (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:7956-8046`)**: new method `_observations_addressed_line(self) -> str`. It calls `self._read_quality_receipt("epic_audit.json")`. When the state is `current` and the value of `observations_addressed` is a mapping whose `state` is one of the four states and whose `resolved` and `partial` are lists of integers, it returns the same line that the audit printed for that value. In every other case it returns `OBSERVATIONS_ADDRESSED: unknown (no current audit receipt)`. `render_final_executive_report` puts the line, followed by one empty line, after the entries `*_critic_gate5_block(...)` and `""` and directly before `"## Review Lifecycle Summary"`. The lines from the title to the end of the review block keep their positions: four suites assert them by position (`tests/test_vint_reports_and_briefs_integration.py:140-144`, `tests/test_dtrp_runner_critic_and_reports_integration.py:98-99`, `tests/test_pcb_runner_integration.py:173-179`, `tests/test_pcb_e2e_acceptance.py:144-148`).
- **Source (`skills/dev-implementation/SKILL.md:255`, `:309`)**: line 255 lists `OBSERVATIONS_ADDRESSED:` among the lines quoted verbatim for Phase 4.1; line 309 names the line among the audit disclosures of the executive summary (with Evidence, Protected paths, Commits outside tasks and Gate 5 items); the order "`HUMAN_READ_REQUIRED:` line, then the review report, then the sentences for non-review codes" is unchanged. The file stays at or under `4470` words (`wc -w`); no size-cap test is changed.
- **Source (`tests/dtrp_support.py:71-112`, `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py:138-195`)**: each of the two builders adds the two paragraphs `## Observations Addressed` and `None.` to the HLD text it writes, and the contents entry `- [Observations Addressed](#observations-addressed)`. No assertion changes. The five pinned counts are at `tests/test_vlh_host_gate_and_contract_warn_integration.py:284`, `tests/test_rpcph_e2e_acceptance_integration.py:369`, `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py:524`, `:841` and `skills/dev-implementation/resources/scripts/test_run_external_review.py:773`. When another suite fails on one extra `R7 WARN`, its builder needs the same section; that file is outside Allowed files, so stop and report (`LCD-2`).
- **New contract (tests)**: Each test function carries its scenario id in its name (`test_ocl_hp_0N_...`) and in its docstring (`[OCL-HP-0N]`). Every test builds its git repository and its observation log under `tmp_path` and either passes `--log-dir` or sets `D3NEXUS_OBS_DIR` to a folder under `tmp_path`; no test reads `skill-observations/` of the kit checkout. Every subprocess environment removes `D3NEXUS_OBS_LOG`, which the resolver reads before `D3NEXUS_OBS_DIR` (`scripts/observation_log_tools.py:120-122`). Commands run as subprocesses of `sys.executable`. The audit fixtures follow the completed-epic builder of `skills/dev-implementation/resources/scripts/test_audit_epic.py`; the report test builds its runner as `tests/test_vint_reports_and_briefs_integration.py` does.

## Definition of Done

- [x] Readiness prints the pinned `R7` lines for a missing section, a malformed row, an unknown id, an archived id and an unresolved log, and nothing for a valid table, for `None.` and for a legacy HLD (V2) — V2 exit 0, 24 passed
- [x] The audit prints one of the four `OBSERVATIONS_ADDRESSED:` forms directly before `Result:` and stores the key `observations_addressed` in `epic_audit.json` (V2, V4) — V2 exit 0, 24 passed; V4 exit 0
- [x] The final executive report shows the line of a current receipt and the `unknown` form without one (V2, V5) — V2 exit 0, 24 passed; V5 exit 0
- [x] The readiness, audit and runner suites that existed before this task pass without a change to their assertions (V3, V4, V5) — V3, V4, V5 exit 0; per file 74 + 144 + 179 passed, no assertion edited
- [x] `skills/dev-implementation/SKILL.md` names the line, passes the document check and stays within its word cap (V5, V6) — V6 exit 0, 0 findings; 4285 words of 4470; V5 exit 0
- [x] `ruff check` and `mypy` pass on all Allowed Python files, and `ruff format --check` on all of them except `lifecycle_runner.py`, which is not format-clean before this task (V6) — V6 exit 0
- [x] The five assigned scenarios pass with a fresh JUnit report at `build/test-results/ocl-task-04.xml` (V7) — V7 exit 0, 24 passed

## Dependencies & Blockers

- Blocked by: [Task 02](../../epic/observation_closure_loop/task_02_observations_addressed_table_and_obs_close_epic.md)

## References & Rollback

- Reference HLD: [observation_closure_loop.md](../../epic/observation_closure_loop/observation_closure_loop.md)
- Reference BDD: [bdd_scenarios.md](../../epic/observation_closure_loop/bdd_scenarios.md)
- Rollback: revert this task's commit on the epic branch; no data migration is needed.

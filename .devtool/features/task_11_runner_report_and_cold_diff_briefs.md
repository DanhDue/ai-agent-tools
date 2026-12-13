---
id: "task_11_runner_report_and_cold_diff_briefs"
status: "todo"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T14:30:00+07:00"
completedAt: null
labels: ["quality_gate", "architecture", "reporting"]
order: "a11"
review_tier: "full"
---

# Task 11: Drive the Gate 4 Steps and the Final Report From Receipts, Disclose Top 3 Truncation and Add Cold-Diff Brief Sentences

Epic: [verification_integrity](../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

The runner's final report states `Gate 4 Status: PASS (Candidate certified)` from a string constant, both Top 3 renderers drop findings without saying so, and nothing tells an interactive reviewer to ignore the implementer's account of the work. This task makes the report read the receipts, puts the human-read flag on its first line, wires the proof into the Gate 4 verifier steps and adds the cold-diff sentences to two briefs.

## Files

Allowed files:
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `skills/dev-implementation/resources/scripts/run_external_review.py`
- `scripts/resume_context.py`
- `tests/test_vint_reports_and_briefs.py` (new)
- `tests/test_lifecycle_runner.py`
- `tests/test_gfhs_fast_path_and_runner.py`

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/bdd_scenarios.md`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `tests/vint_support.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- A report line that cannot be false carries no information. Reading the receipt makes the line a statement about this candidate.
- A missing or stale audit receipt yields `yes`, so the flag fails towards a human reading more, not less.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (7464 lines): `_build_gate4_verifier_prompt` (L4269-L4390), `run_gate4` call to `vpr.mark_gate4_complete_on_receipt` (L4470-L4490), `render_final_executive_report` (L6343-L6420).
  - `skills/dev-implementation/resources/scripts/run_external_review.py` (6120 lines): `top_risk_findings_section` (L5455-L5520).
  - `scripts/resume_context.py` (4586 lines): the `task-reviewer` and `gate4-verifier` entries of the brief contract table (L3104-L3156).
  - `tests/test_vint_reports_and_briefs.py` (new).
  - `tests/test_lifecycle_runner.py` (L765-L800, L1275-L1285) and `tests/test_gfhs_fast_path_and_runner.py` (L400-L440): fixtures that reach certification inside `run_gate4`.
- **Downstream Callers**: `tests/test_lifecycle_runner.py`, `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_cqra_external_review_proposed.py`, `tests/test_tto_external_review.py`, `skills/dev-implementation/resources/scripts/test_run_external_review.py`.
- **Cross-Platform Bridges**: the Gate 4 verifier prompt and the role briefs consumed by dispatched agents.
- **Target Coverage Threshold**: the flag line in its three states, the two receipt-driven status lines and the truncation line in both renderers have a test.

### BDD SCENARIOS

Covers: VINT-HP-09, VINT-AR-05

```gherkin
Scenario: [VINT-HP-09] [Tier C - Integration] The final executive report reads its statuses instead of asserting them
Given a runner state with five recorded review findings, a Gate 4 receipt with status "PASS" and "gate4_complete" true, and a "build/quality/epic_audit.json" for HEAD with "human_read" true and "reasons" ["protected-paths-changed"]
When "render_final_executive_report" renders the report
Then the first non-empty line after the title is "HUMAN_READ_REQUIRED: yes reasons=protected-paths-changed"
And the report contains "showing 3 of 5" and does not contain "PASS (Candidate certified)"
And when "build/quality/epic_audit.json" is deleted, that line is "HUMAN_READ_REQUIRED: yes reasons=audit-receipt-missing"
And when "build/quality/gate4_receipt.json" is deleted, the Gate 4 status line contains "UNKNOWN"

Scenario: [VINT-AR-05] [Tier C - Integration] Reviewer and verifier briefs forbid implementer narrative
When "resume_context.py --emit-prompt brief --brief-role task-reviewer" and "--brief-role gate4-verifier" are emitted for epic "demo"
Then both outputs contain "Ignore any narrative of what was implemented; read the diff."
And the gate4-verifier output names "d3nexus prove-tests" before "audit_epic.py" and requires quoting the "NEGATIVE_PROOF:" and "EPIC_AUDIT:" lines verbatim
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_reports_and_briefs.py::test_vint_hp_09_final_report_reads_statuses_from_receipts` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_reports_and_briefs.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py tests/test_gfhs_fast_path_and_runner.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_fpg_checkpoint_and_briefs.py tests/test_cqra_external_review_proposed.py tests/test_tto_external_review.py skills/dev-implementation/resources/scripts/test_run_external_review.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/run_external_review.py scripts/resume_context.py tests/test_vint_reports_and_briefs.py tests/test_lifecycle_runner.py tests/test_gfhs_fast_path_and_runner.py && ruff format --check skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/resume_context.py tests/test_vint_reports_and_briefs.py tests/test_lifecycle_runner.py tests/test_gfhs_fast_path_and_runner.py && mypy skills/dev-lifecycle/resources/scripts/lifecycle_runner.py skills/dev-implementation/resources/scripts/run_external_review.py scripts/resume_context.py tests/test_vint_reports_and_briefs.py tests/test_lifecycle_runner.py tests/test_gfhs_fast_path_and_runner.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/vint-task-11.xml tests/test_vint_reports_and_briefs.py` | exit 0; results build/test-results/vint-task-11.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: `render_final_executive_report` builds a list of lines that starts with the title `# Executive Review Report: Epic '<slug>'` and contains the constant `- **Gate 4 Status**: PASS (Candidate certified)` (L6368); it takes `self._collect_report_findings()[:3]`. `top_risk_findings_section(latest, limit=3, ...)` ranks and slices `[:limit]` under the heading `## Top <limit> Highest-Risk Findings (Executive Report)`. At HEAD `ruff check` reports four auto-fixable findings in `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` and one in `skills/dev-implementation/resources/scripts/run_external_review.py`, and `skills/dev-implementation/resources/scripts/run_external_review.py` does not pass `ruff format --check`. Apply `ruff check --fix` to those two files as the first change of this task; do not reformat `skills/dev-implementation/resources/scripts/run_external_review.py`.
- **New contract — final report**: directly after the title and one blank line, the report has the flag line, then one blank line. The flag line is built from `<root>/build/quality/epic_audit.json`: `HUMAN_READ_REQUIRED: <yes|no> reasons=<codes|none>` when the file parses and its `head_sha` equals `git rev-parse HEAD`; otherwise `HUMAN_READ_REQUIRED: yes reasons=audit-receipt-missing`. The Gate 4 line becomes `- **Gate 4 Status**: <status> (gate4_complete=<true|false>)` from `build/quality/gate4_receipt.json`, or `- **Gate 4 Status**: UNKNOWN (no receipt)`. A new line follows it: `- **Negative Proof**: <status> (proven=<n>, not_proven=<n>, unprovable=<n>, blocked=<n>, exempt=<n>)` from `build/quality/negative_proof.json`, or `- **Negative Proof**: UNKNOWN (no receipt)`. The string `PASS (Candidate certified)` no longer appears in the file.
- **New contract — truncation**: when more findings exist than are shown, both renderers add the line `showing <shown> of <total> findings` in lower case directly under the heading. The heading lines themselves do not change.
- **New contract — Gate 4**: in `_build_gate4_verifier_prompt`, insert a step before the `audit_epic.py` step that runs `d3nexus prove-tests --epic-dir <epic_dir> --base <base_ref>`, change the audit step to pass `--require-proof`, and require the verifier to quote the `NEGATIVE_PROOF:`, `HUMAN_READ_REQUIRED:` and `EPIC_AUDIT:` lines verbatim in its result. In `run_gate4`, pass `require_negative_proof=True` to `vpr.mark_gate4_complete_on_receipt`.
- **New contract — briefs**: the `task-reviewer` and `gate4-verifier` brief texts each contain the sentence `Ignore any narrative of what was implemented; read the diff.` and the sentence `Treat deviations_from_task as a claim to verify, not as a fact.` The `gate4-verifier` text names `d3nexus prove-tests` before `audit_epic.py` and requires quoting the `NEGATIVE_PROOF:` and `EPIC_AUDIT:` lines verbatim.
- **Existing tests**: run the REGRESSION row after the change. For an existing test that fails only because its fixture reaches `run_gate4` certification without a proof receipt, add one with `vint_support.write_proof_receipt(<repo>)`. For an existing assertion that pins the removed constant `PASS (Candidate certified)`, stop and report instead of editing it.
- Test conventions for this epic: import existing modules at module top and reference symbols added by this task inside test bodies, so the RED row fails as a test failure and not as a collection error. Name each scenario test `test_vint_<dim>_<nn>_<slug>` and start its docstring with the bracketed scenario ID, for example `[VINT-EC-05] [Tier A - Unit]`. Build every repository inside `tmp_path` with the helpers in `tests/vint_support.py`; use `@pytest.mark.parametrize` instead of copied test bodies.

## Definition of Done

- [ ] The final report opens with the flag line from the audit receipt and falls back to `yes reasons=audit-receipt-missing` (V2)
- [ ] Gate 4 and proof statuses in the report come from the receipts, and the constant string is gone (V2)
- [ ] Both Top 3 renderers print `showing 3 of <N>` when findings were dropped (V2)
- [ ] The Gate 4 verifier prompt runs the proof before the audit and `run_gate4` requires the proof (V2)
- [ ] Both briefs contain the two cold-diff sentences (V2)
- [ ] Existing runner, brief and external-review suites pass (V3)
- [ ] Lint and type checks pass on all listed files and the format check passes on the files that pass it at HEAD (V4)
- [ ] The assigned scenarios pass with a fresh JUnit report (V5)

## Dependencies & Blockers

- Blocked by [Task 09](../epic/verification_integrity/task_09_gate4_binding_and_integrity_mode.md) and [Task 10](../epic/verification_integrity/task_10_audit_existing_tests_proof_and_flag.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `skills/dev-implementation/resources/scripts/run_external_review.py`, `scripts/resume_context.py` and the two existing test files, and delete `tests/test_vint_reports_and_briefs.py`.

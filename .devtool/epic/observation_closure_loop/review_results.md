# Cross-Model Review: observation_closure_loop

## Round 1

- **Date**: 2026-12-23T14:07:49Z
- **SHA**: 27aed7a0b918d67f16eab117f477aa9ec460a06c
- **Base**: main
- **CLI**: agy
- **Profile**: lixitet01
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: PASS
- **Family**: google
- **Skipped**: 13 agy pool profiles (13 disabled)
- **Position**: concerns
- **Strongest-Objection**: Commit 27aed7a0 deduplicated scenario tags in tests/test_ocl_readiness_and_audit_integration.py by untagging the second-half helper tests for OCL-ST-04 and OCL-FR-04 without folding their executive-report and audit-malformed assertions into the tagged test functions.
- **Raw log**: `build/reviews/observation_closure_loop_code_round1_27aed7a.raw.log`
- **Post-Sweep-SHA**: ecdd89a3f43f976e10b3112a721232ae54529ba6

### Red-Team Top-3 Risks

1. In tests/test_ocl_readiness_and_audit_integration.py, the JUnit cases bound to OCL-ST-04 and OCL-FR-04 exercise only the check_epic_readiness.py half of each compound Gherkin scenario while relying on adjacent untagged tests in the same file for render_final_executive_report and audit_epic.py.
2. landed_epic_warnings in scripts/observation_log_tools.py reads working-tree HLD files rather than a base ref, so running d3nexus obs-check in an epic worktree after archive-done or in a primary checkout dirtied by sync_epic before PR merge warns to run obs-close-epic before obs-close-epic will accept it.
3. _landing_base in scripts/observation_log_tools.py guards epic branches by string prefix (epic/), so an explicit --base HEAD or --base refs/heads/epic/<slug> from a post-archive-done epic worktree would bypass that guard, and _section_lines slices 3 fence characters so an inner 3-backtick line closes a 4-backtick outer fence early.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | tests/test_ocl_readiness_and_audit_integration.py:255-272 | test_ocl_st_04_an_archived_id_warns_until_the_hld_is_done omits the second half of OCL-ST-04 (calling render_final_executive_report on a current receipt and asserting OBSERVATIONS_ADDRESSED: resolved=2600 partial=none), which sits in the untagged helper test at lines 275-292 after commit 27aed7a0. Proposed: Also exercise render_final_executive_report on a sub-directory report repo inside test_ocl_st_04_an_archived_id_warns_until_the_hld_is_done so the OCL-ST-04 JUnit entry proves its entire Gherkin scenario. | fixed in ecdd89a3 |
| 2 | Minor | tests/test_ocl_readiness_and_audit_integration.py:425-438 | test_ocl_fr_04_readiness_fails_on_each_malformed_row_and_unknown_id omits the audit_epic.py half of OCL-FR-04 (asserting OBSERVATIONS_ADDRESSED: malformed on the 2600 \| fixed \| variant), which sits in the untagged test at lines 441-453 after commit 27aed7a0. Proposed: Inside test_ocl_fr_04_readiness_fails_on_each_malformed_row_and_unknown_id, when variant == "unknown-outcome", run audit on completed_epic and assert printed_line equals OBSERVATIONS_ADDRESSED: malformed. | fixed in ecdd89a3 |
| 3 | Minor | skills/task-observer/references/observation-log.md:300-303 | The Editing an existing observation paragraph still says to edit (status, resolved, resolution) in place without mentioning parked_until or d3nexus obs-close, unlike its twin paragraph in skills/task-observer/references/how-to-log.md:176-180. Proposed: Align lines 300-303 with how-to-log.md by naming parked_until and stating that a resolved status is given with d3nexus obs-close (Archival, below). | fixed in ecdd89a3 |

Raw output:

```text
Position: concerns
Strongest-Objection: Commit 27aed7a0 deduplicated scenario tags in tests/test_ocl_readiness_and_audit_integration.py by untagging the second-half helper tests for OCL-ST-04 and OCL-FR-04 without folding their executive-report and audit-malformed assertions into the tagged test functions.
Verdict: PASS
```

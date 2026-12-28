# Principal Review: obs_batch2_docs_hygiene

## Round 1

- **Date**: 2026-12-28T04:43:47Z
- **SHA**: 9cb6fd30d08bd639239f3d8bdb3f57f1866543c3
- **Base**: 73ae8386
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Sandbox**: sandbox-exec; open: login keychain
- **Secrets**: none copied
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: Two existing tests that `scripts/verify.sh` runs (`scripts/test_lifecycle_signals.py` LF-ST-03 and `tests/test_tto_docs_and_slimming.py:240`) break during Waves 2–3, and no task owns the fix in that window, so a worker will stop and report or Gate 4 will fail.
- **Raw log**: `build/reviews/obs_batch2_docs_hygiene_principal_round1_9cb6fd3.raw.log`

### Red-Team Top-3 Risks

1. task_02 deletes the `sync_task_status.py`/`grep` packaging block that `scripts/test_lifecycle_signals.py:108-110` runs, and that test is in no task's Allowed files or Verification.
2. `dev-implementation/SKILL.md` has 11 words free against ~55–70 words of planned additions, and LCD-2's fallback (move prose into `references/`) is outside task_04's Allowed files.
3. The new OB2 suite in `tests/integration/` is not registered in `scripts/verify.sh`, so it never guards later releases.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/obs_batch2_docs_hygiene/task_02_lifecycle_packaging_and_review_skills.md:Decisions Already Made (`skills/dev-lifecycle/SKILL.md` #2535) | Replacing the whole `sync_task_status.py` + `grep` block breaks `scripts/test_lifecycle_signals.py:108-110` (LF-ST-03), which runs the exact `   grep -n -E '^- ` line and requires the `` `"Packaged (queued behind <epic>)"` `` literal from `dev-lifecycle/SKILL.md`. That test is not in Allowed files or any Verification row. Proposed: Delete only the `python3 "$SCRIPTS"/sync_task_status.py epic <epic_dir> Packaged` line and keep the `grep -n -E '^- \*\*Status\*\*: Packaged' \` / `.devtool/epic/<epic_dir>/<epic_dir>.md` lines and the queued literal verbatim, rewording step 3 as "verify the Status `package_epic.py` wrote". Add a V row running `python3 -m unittest scripts/test_lifecycle_signals.py scripts/test_lifecycle_document_contract.py`, and add both to task_05 V2 and the HLD Gate 4 list. | fixed in f9c735f7 |
| 2 | Important | .devtool/epic/obs_batch2_docs_hygiene/task_03_worktree_finishing_and_context_skills.md:Files / Decisions Already Made (#2617) | Changing the anchor at `finishing-a-development-branch/SKILL.md:239` in Wave 2 immediately fails `tests/test_tto_docs_and_slimming.py:240`, which task_05 only amends in Wave 4. The task_04 worker runs that test as a downstream caller and will stop and report. Proposed: Move `tests/test_tto_docs_and_slimming.py` (amend, line 240 only) into task_03's Allowed files and Decisions, so it changes in the same commit as the anchor, and add `python3 -m pytest -q tests/test_tto_docs_and_slimming.py` as task_03 V4. Drop the amendment from task_05 and keep task_05's EC-01 assertion. | fixed in f9c735f7 |
| 3 | Important | .devtool/epic/obs_batch2_docs_hygiene/task_02_lifecycle_packaging_and_review_skills.md:Decisions Already Made (`skills/doc_quality_check/SKILL.md` #2519) | The new diff-only Check 3 second pass contradicts `skills/doc_quality_check/SKILL.md:137-138` ("A verdict assembled from a partial re-run is not a verdict: after fixing findings, run all four again"), and the task never says to reconcile them, so the gate would ship self-contradictory rules. Proposed: State that the `:137-138` sentence is rewritten to "🟢 requires all four clean; after Blocker fixes run all four again; after minor non-blocking corrections only, a Check 3 diff-only second pass is allowed and the verdict reads `PASSED at <state>; N corrections applied after, not re-audited`". Add a V2 token that asserts the old absolute sentence is gone. | fixed in f9c735f7 |
| 4 | Important | .devtool/epic/obs_batch2_docs_hygiene/obs_batch2_docs_hygiene.md:Least-Confident Decisions (LCD-2) | With 11 words free (4459/4470) against ~55–70 words of planned additions, the `If wrong` fallback ("offload prose to `references/`") cannot run: task_04's Allowed files contain no `skills/dev-implementation/references/*` file. Proposed: Add `skills/dev-implementation/references/entry-point-and-resume.md` (or a named existing reference) to task_04's Allowed files as the offload target. Alternatively, drop the #2556/#2588/#2631 pointers in `dev-implementation/SKILL.md`: L146's existing `worker-execution-rules.md` pointer already covers `sweep-observations`, and `finishing-a-development-branch` owns #2588. Give an explicit word budget per addition. | fixed in f9c735f7 |
| 5 | Important | .devtool/epic/obs_batch2_docs_hygiene/obs_batch2_docs_hygiene.md:Integration Test Plan / task_05:Files | The new suite goes into a `tests/integration/` directory that doesn't exist, and is not registered in `scripts/verify.sh`. verify.sh runs only its explicit list (for example sec 11 at `scripts/verify.sh:524-568`), so the BDD suite never runs again after task_05. Repo convention is `tests/test_<epic>_integration.py` plus registration (see `tests/test_dtf_end_to_end_integration.py:605-625`). Proposed: Rename to `tests/test_ob2_docs_hygiene_integration.py`, set `Integration test roots: tests/`, add `scripts/verify.sh` (amend: one new `("NN", "pytest", "tests/test_ob2_docs_hygiene_integration.py", 5, True)` registry line) to task_05's Allowed files, and update every V row and junit path. | fixed in f9c735f7 |
| 6 | Minor | .devtool/epic/obs_batch2_docs_hygiene/2026-12-28-obs-batch2-docs-hygiene-design.md:Size Caps / HLD:LCD-1 | The #2617 anchor change adds 21 bytes, not 15, so only ~28 bytes remain before the pointer. Proposed: Correct the figure to +21 and state that moving prose into `design-grounding-checklists.md` is required, not optional. | fixed in f9c735f7 |
| 7 | Minor | .devtool/epic/obs_batch2_docs_hygiene/task_05_pinned_anchor_test_and_verification.md:Decisions Already Made (New contract) | OB2-HP-01's "each Group A skill contains its mandated rule text" names no tokens, so the test writer would invent its own. Proposed: List, per observation, the exact token the test asserts, reusing the task_02/03/04 V-row tokens, and replace the always-true `"if"`/`"diff"` tokens in task_02 V2 with rule-specific phrases such as `"base moved during run"` and `"diff-only"`. | fixed in f9c735f7 |
| 8 | Minor | .devtool/epic/obs_batch2_docs_hygiene/task_01_ui_and_test_lessons_reference.md:Impact Analysis | The cited line ranges for `worker-execution-rules.md` are about 2 lines off (`## Pre-Existing Tests` is at L17, `## Test Assertion Health` at L25). Proposed: Update to L17-L24, L25-L34, L66-L75 and L88-L97. | fixed in f9c735f7 |

Raw output:

```text
Position: concerns
Strongest-Objection: Two existing tests that `scripts/verify.sh` runs (`scripts/test_lifecycle_signals.py` LF-ST-03 and `tests/test_tto_docs_and_slimming.py:240`) break during Waves 2–3, and no task owns the fix in that window, so a worker will stop and report or Gate 4 will fail.
Verdict: CHANGES REQUIRED
```

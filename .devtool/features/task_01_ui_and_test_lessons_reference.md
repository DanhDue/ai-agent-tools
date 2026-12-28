---
id: "task_01_ui_and_test_lessons_reference"
status: "todo"
priority: "high"
assignee: null
epic: "obs_batch2_docs_hygiene"
dueDate: null
created: "2026-12-28T11:36:00+07:00"
modified: "2026-12-28T11:36:00+07:00"
completedAt: null
labels: ["docs", "skills", "references"]
order: "a01"
review_tier: "full"
depends_on: []
---

# Task 01: Consolidated UI/Test Lessons Reference and Worker Execution Rules

## Epic Reference

- **Epic**: [obs_batch2_docs_hygiene](../epic/obs_batch2_docs_hygiene/obs_batch2_docs_hygiene.md)
- **Source Spec**: [2026-12-28-obs-batch2-docs-hygiene-design.md](../epic/obs_batch2_docs_hygiene/2026-12-28-obs-batch2-docs-hygiene-design.md)
- **BDD Suite**: [bdd_scenarios.md](../epic/obs_batch2_docs_hygiene/bdd_scenarios.md)

## Requirement Analysis

Create the single on-demand reference `skills/dev-implementation/references/ui-and-test-lessons.md` containing all 10 Group B UI and testing lessons (`2448`, `2556`, `2562`, `2572`, `2597`, `2600`, `2602`, `2605`, `2608`, `2627`) with a linked Table of Contents and clean per-lesson anchors. Update `skills/dev-implementation/references/worker-execution-rules.md` with the five workflow-rule additions assigned to it (`2476`, `2532`, `2536` Phase 4 note, `2544` doc-only recovery path, `2631` doc-only sweep check). This task grounds `LCD-3` so downstream pointer tasks resolve cleanly.

## Files

Allowed files:
- `skills/dev-implementation/references/ui-and-test-lessons.md` (new)
- `skills/dev-implementation/references/worker-execution-rules.md`

Read-only context:
- `skill-observations/observation-log/2448-plans-that-split-inline-dom-need-a-wrap-probe.md`
- `skill-observations/observation-log/2556-green-device-build-without-optional-native-library.md`
- `skill-observations/observation-log/2562-documented-manual-step-breaks-the-tests-that-pin-the-old-value.md`
- `skill-observations/observation-log/2572-hung-test-cleanup-escapes-the-test-timeout.md`
- `skill-observations/observation-log/2597-plan-restyled-an-existing-dialog-nobody-asked-to-change.md`
- `skill-observations/observation-log/2600-frame-timing-acceptance-on-a-fast-phone-with-short-lines.md`
- `skill-observations/observation-log/2602-modal-sheet-tests-never-see-the-navigation-bar.md`
- `skill-observations/observation-log/2605-fake-server-accepts-what-the-real-one-refuses.md`
- `skill-observations/observation-log/2608-design-shows-usage-of-an-action-the-client-has-switched-off.md`
- `skill-observations/observation-log/2627-a-new-guard-on-a-stored-value-needs-a-check-of-its-readers.md`

## Design Rationale & Applicable Skills

- **Applicable Skills**: `task-observer` (`references/skill-authoring.md`), `doc_quality_check`, `verification-before-completion`.
- Consolidating all 10 Group B lessons into one reference file satisfies progressive disclosure and avoids duplicating bulk prose into capped `SKILL.md` bodies.
- Putting detailed `2476`, `2532`, `2536` (Phase 4 `.agents/contract_sync.json`), `2544`, and `2631` prose into `worker-execution-rules.md` keeps `dev-lifecycle/SKILL.md` and `dev-implementation/SKILL.md` safely under their word caps.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/references/ui-and-test-lessons.md` (new): ToC + 10 lesson sections (`#inline-dom-split-line-wrap-probe`, `#optional-native-library-in-device-builds`, `#manual-steps-mutating-tracked-files`, `#flutter-widget-cleanup-hangs`, `#restyling-existing-dialogs-and-real-font-widths`, `#frame-time-acceptance-on-slowest-device`, `#modal-sheets-and-system-navigation-bars`, `#fake-server-wire-value-rejection`, `#client-disabled-actions-in-mockups`, `#stored-value-write-guards-and-readers`).
  - `skills/dev-implementation/references/worker-execution-rules.md`: `## Pre-Existing Tests: Stop and Report` (L19-L26), `## Test Assertion Health, Anti-Bloat & Tiered Execution` (L27-L38), `## Process Safety, Clean-Tree Hygiene & Pool Recovery` (L66-L75), `## Mid-Stage-3 Amendment Resume` (L88-L98).
- **Downstream Callers**: Tasks 02, 03, and 04 link to `ui-and-test-lessons.md` using exact relative paths (`LCD-3`).
- **Cross-Platform Bridges**: None.

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | TIER-B | `python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc skills/dev-implementation/references/ui-and-test-lessons.md` | exit 0; contains "0 findings" | — |
| V2 | TIER-B | `python3 -c 'from pathlib import Path; t = Path("skills/dev-implementation/references/ui-and-test-lessons.md").read_text(); missing = [i for i in ("2448","2556","2562","2572","2597","2600","2602","2605","2608","2627") if i not in t]; assert not missing, f"missing={missing}"; print("UI_LESSONS_OK")'` | exit 0; contains "UI_LESSONS_OK" | — |
| V3 | TIER-B | `python3 -c 'from pathlib import Path; t = Path("skills/dev-implementation/references/worker-execution-rules.md").read_text(); req = ("sha256:", ".agents/contract_sync.json", "A Task Blocked by a Regression Outside Its Allowed Files", "product code, test double, or both?", "commits outside tasks", "quiet"); missing = [x for x in req if x not in t]; assert not missing, f"missing={missing}"; print("WER_OK")'` | exit 0; contains "WER_OK" | — |

RED: n/a — pure documentation reference task with no runtime production code change; V1–V3 verify document structure and required content.

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done, Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`2448`–`2627` observations)**: Write each lesson in `ui-and-test-lessons.md` with its exact observation ID, concrete failure mechanism, actionable rule, and principle (generalized, zero host profile names, zero account addresses, zero `*.vi.md` references). Keep exact headings so downstream anchors match:
  1. `## Inline DOM Split Line-Wrap Probe` (`2448`)
  2. `## Optional Native Library in Device Builds` (`2556`)
  3. `## Manual Steps Mutating Tracked Files` (`2562`)
  4. `## Flutter Widget Cleanup Hangs` (`2572`)
  5. `## Restyling Existing Dialogs and Real-Font Widths` (`2597`)
  6. `## Frame-Time Acceptance on Slowest Device` (`2600`)
  7. `## Modal Sheets and System Navigation Bars` (`2602`)
  8. `## Fake Server Wire-Value Rejection` (`2605`)
  9. `## Client-Disabled Actions in Mockups` (`2608`)
  10. `## Stored-Value Write Guards and Readers` (`2627`)
- **Source (`worker-execution-rules.md`)**:
  - `2476`: Add a gated host-concurrency rule (check output must gate execution via separate read-first step or `if` guard, never `;`-chained beside the run; include a short quiet-wait recipe and note recording base SHA before/after a gate).
  - `2532`: Add a single canonical rule forbidding hardcoded `sha256:` contract snapshot literals in tests (derive from `.agents/contract_sync.json`).
  - `2536` (Phase 4 note): State that the final task executing `sync_contracts.py ack` includes `.agents/contract_sync.json` in its `Allowed files`.
  - `2544` (doc part only): Add `## A Task Blocked by a Regression Outside Its Allowed Files` directly after `Mid-Stage-3 Amendment Resume`: keep slot work (no reset), dispatch Role 2.1 `fix-planner` with standing questions `"product code, test double, or both?"` and `"why did the earlier task's rows not catch it?"` (a passing revert names a trigger, not a cause), land Role 2.3 `Fix` commit on the epic branch, `git merge --ff-only` in the slot, re-record `RED`, verify, and review; note that raw control characters in `plan_markdown` can break strict JSON parsing. Do NOT touch `run_task_checks.py`, `resume_context.py`, or runner code (deferred to Batch 3).
  - `2631` (doc part only): Under `sweep-observations`, instruct listing and checking commits outside tasks (`git log` subjects) before recording `DEFER`/`DISMISS`/`FIX_NOW` so already-fixed items are not reported as open.
- **Privacy**: Omit host profile names, keychain passwords, and account addresses from every example.

## Definition of Done

- [ ] `skills/dev-implementation/references/ui-and-test-lessons.md` exists, passes `check_document.py --require-toc`, and covers all 10 Group B observations with stable heading anchors (V1, V2)
- [ ] `skills/dev-implementation/references/worker-execution-rules.md` documents `#2476`, `#2532`, `#2536` (Phase 4), `#2544` (doc recovery path), and `#2631` (sweep check) (V3)
- [ ] Task changes remain strictly within `Allowed files` with no `*.vi.md` or profile-name exposure (V1, V2, V3)
- [ ] Human review of Batch 2 doc hygiene completes (Gate 5)

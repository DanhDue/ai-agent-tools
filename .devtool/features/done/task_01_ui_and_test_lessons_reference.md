---
id: "task_01_ui_and_test_lessons_reference"
status: "done"
priority: "high"
assignee: null
epic: "obs_batch2_docs_hygiene"
dueDate: null
created: "2026-12-28T11:36:00+07:00"
modified: "2026-12-28T05:04:10Z"
completedAt: "2026-12-28T05:04:10Z"
labels: ["docs", "skills", "references"]
order: "a01"
review_tier: "full"
depends_on: []
---

# Task 01: Consolidated UI/Test Lessons Reference and Worker Execution Rules

## Epic Reference

- **Epic**: [obs_batch2_docs_hygiene](../../epic/obs_batch2_docs_hygiene/obs_batch2_docs_hygiene.md)
- **Source Spec**: [2026-12-28-obs-batch2-docs-hygiene-design.md](../../epic/obs_batch2_docs_hygiene/2026-12-28-obs-batch2-docs-hygiene-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/obs_batch2_docs_hygiene/bdd_scenarios.md)

## Requirement Analysis

Create the single on-demand reference `skills/dev-implementation/references/ui-and-test-lessons.md` containing all 10 Group B UI and testing lessons (`2448`, `2556`, `2562`, `2572`, `2597`, `2600`, `2602`, `2605`, `2608`, `2627`) with a linked Table of Contents and clean per-lesson anchors. Update `skills/dev-implementation/references/worker-execution-rules.md` with the five workflow-rule additions assigned to it (`2476`, `2532`, `2536` Phase 4 note, `2544` doc-only recovery path, `2631` doc-only sweep check). This task grounds `LCD-3` so downstream pointer tasks resolve cleanly.

## Files

Allowed files:
- `skills/dev-implementation/references/ui-and-test-lessons.md` (new)
- `skills/dev-implementation/references/worker-execution-rules.md`

Read-only context:
- `skills/dev-implementation/references/worker-execution-rules.md`

## Design Rationale & Applicable Skills

- **Applicable Skills**: `task-observer` (`references/skill-authoring.md`), `doc_quality_check`, `verification-before-completion`.
- Consolidating all 10 Group B lessons into one reference file satisfies progressive disclosure and avoids duplicating bulk prose into capped `SKILL.md` bodies.
- Putting detailed `2476`, `2532`, `2536` (Phase 4 `.agents/contract_sync.json`), `2544`, and `2631` prose into `worker-execution-rules.md` keeps `dev-lifecycle/SKILL.md` and `dev-implementation/SKILL.md` safely under their word caps.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/references/ui-and-test-lessons.md` (new): ToC + 10 lesson sections (`#inline-dom-split-line-wrap-probe`, `#optional-native-library-in-device-builds`, `#manual-steps-mutating-tracked-files`, `#flutter-widget-cleanup-hangs`, `#restyling-existing-dialogs-and-real-font-widths`, `#frame-time-acceptance-on-slowest-device`, `#modal-sheets-and-system-navigation-bars`, `#fake-server-wire-value-rejection`, `#client-disabled-actions-in-mockups`, `#stored-value-write-guards-and-readers`).
  - `skills/dev-implementation/references/worker-execution-rules.md`: `## Pre-Existing Tests: Stop and Report` (L17-L24), `## Test Assertion Health, Anti-Bloat & Tiered Execution` (L25-L34), `## Process Safety, Clean-Tree Hygiene & Pool Recovery` (L66-L75), `## Mid-Stage-3 Amendment Resume` (L88-L97).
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

- **Source (`2448`–`2627` observations, distilled inline because `skill-observations/` is git-ignored in isolated worktrees)**: Write each lesson in `ui-and-test-lessons.md` with its exact observation ID, concrete failure mechanism, actionable rule, and principle (generalized, zero host profile names, zero account addresses, zero `*.vi.md` references). Keep exact headings so downstream anchors match:
  1. `## Inline DOM Split Line-Wrap Probe` (`2448`): Splitting/unwrapping inline-block text into sibling spans lets browsers break between edges (161 orphaned punctuation marks across 100..700 px widths). Rule: sweep container widths in a real browser when planning inline structure changes and include a negative control (rule off produces >= 1 orphan). Principle: unit tests with mock DOMs cannot see line breaks.
  2. `## Optional Native Library in Device Builds` (`2556`): Conditional native libraries absent from git/worktrees or cached by manifest evaluation produce green signed builds missing the library at runtime. Rule: list conditional untracked native artefacts at bootstrap, name them in manual device preconditions, and inspect embedded libraries of the built app (not just build exit code). Principle: when an input is optional to the build but required by the product, check the output.
  3. `## Manual Steps Mutating Tracked Files` (`2562`): A post-merge manual step changing tracked config broke tests pinning the inert default. Rule: specify post-step state in design, let tests accept both states or exclude stepped files, try the step in a throwaway copy, and search tests for the replaced default during review. Principle: a pre-step gate proves nothing about post-step state.
  4. `## Flutter Widget Cleanup Hangs` (`2572`): `addTearDown(bloc.close)` awaited after the `testWidgets` fake-async zone stops hangs past `--timeout`. Rule: close inside the body or `unawaited(bloc.close())` in `addTearDown`; for hangs, trace body end and each cleanup step, write logs to a file, and bound runs with shell `timeout`. Principle: find where a hang is before asking why; cleanup is part of the test.
  5. `## Restyling Existing Dialogs and Real-Font Widths` (`2597`): Applying new-screen tokens to an existing dialog restyled untouched steps and let dialog width shift per step. Rule: state explicitly that existing UI stays as on base except named new parts; render each state beside base with real fonts, and assert constant width with a real font (placeholder fonts fill max width). Principle: a rule for new work is not permission to alter existing screens.
  6. `## Frame-Time Acceptance on Slowest Device` (`2600`): 60 fps measured on a flagship phone with 2–3 word lines hid 5–6 fps quadratic glow cost on older hardware with 12–14 word lines. Rule: name the slowest supported device, use longest real content, report frame time by animation quarter, and mark `not measured on the slowest device` when only fast hardware is available. Principle: performance acceptance holds only for the device and content size measured.
  7. `## Modal Sheets and System Navigation Bars` (`2602`): Form sheets padded with `viewInsets.bottom` only hid their primary button behind the 3-button Android nav bar or floating overlay while widget tests (zero padding) stayed green. Rule: audit `showModalBottomSheet` using `viewInsets` without `SafeArea`/`useSafeArea`/`viewPadding`; test with `bottom` view padding 48 (keyboard open/closed) checking button rect vs free area, and mount any floating overlay. Principle: a test view without system bars proves existence, not reachability.
  8. `## Fake Server Wire-Value Rejection` (`2605`): Fake servers accepting every value hid a client sending an invalid version rejected by the real batch route (while accepted by the direct route). Rule: validate allowed sets (versions, kinds, enums) in fake servers and return documented refusals; test every route accepting the same payload; ask during contract ack which values the real server refuses and which fakes match. Principle: a fake that only says yes tests the client against itself.
  9. `## Client-Disabled Actions in Mockups` (`2608`): Designs exposed server usage quota for an action gated behind an unset client build flag. Rule: before proposing to surface a server limit, usage, or status, verify the corresponding client action is reachable in the shipped configuration (feature flags and build settings included). Principle: server data existing does not make it meaningful on the client.
  10. `## Stored-Value Write Guards and Readers` (`2627`): Suppressing overwrite of a stored value while a condition holds leaked the old value to a session-restoring reader. Rule: before a subsequent review round when a write rule changes, tabulate every writer, every reader, and each reader's behavior after a refused write, after a resumed write, and after a kill at each step. Principle: a value that stays longer than before changes behavior for readers, not just writers.
- **Source (`worker-execution-rules.md`)**:
  - `2476`: Add a gated host-concurrency rule (check output must gate execution via separate read-first step or `if` guard, never `;`-chained beside the run; include a short quiet-wait recipe and note recording base SHA before/after a gate).
  - `2532`: Add a single canonical rule forbidding hardcoded `sha256:` contract snapshot literals in tests (derive from `.agents/contract_sync.json`).
  - `2536` (Phase 4 note): State that the final task executing `sync_contracts.py ack` includes `.agents/contract_sync.json` in its `Allowed files`.
  - `2544` (doc part only): Add `## A Task Blocked by a Regression Outside Its Allowed Files` directly after `Mid-Stage-3 Amendment Resume`: keep slot work (no reset), dispatch Role 2.1 `fix-planner` with standing questions `"product code, test double, or both?"` and `"why did the earlier task's rows not catch it?"` (a passing revert names a trigger, not a cause), land Role 2.3 `Fix` commit on the epic branch, `git merge --ff-only` in the slot, re-record `RED`, verify, and review; note that raw control characters in `plan_markdown` can break strict JSON parsing. Do NOT touch `run_task_checks.py`, `resume_context.py`, or runner code (deferred to Batch 3).
  - `2631` (doc part only): Under `sweep-observations`, instruct listing and checking commits outside tasks (`git log` subjects) before recording `DEFER`/`DISMISS`/`FIX_NOW` so already-fixed items are not reported as open.
- **Privacy**: Omit host profile names, keychain passwords, and account addresses from every example.

## Definition of Done

- [x] `skills/dev-implementation/references/ui-and-test-lessons.md` exists, passes `check_document.py --require-toc`, and covers all 10 Group B observations with stable heading anchors (V1, V2) — exit 0, 0 findings; UI_LESSONS_OK
- [x] `skills/dev-implementation/references/worker-execution-rules.md` documents `#2476`, `#2532`, `#2536` (Phase 4), `#2544` (doc recovery path), and `#2631` (sweep check) (V3) — exit 0, WER_OK
- [x] Task changes remain strictly within `Allowed files` with no `*.vi.md` or profile-name exposure (V1, V2, V3) — exit 0, SCOPE PASS 2 changed path(s) in scope
- [ ] Human review of Batch 2 doc hygiene completes (Gate 5)

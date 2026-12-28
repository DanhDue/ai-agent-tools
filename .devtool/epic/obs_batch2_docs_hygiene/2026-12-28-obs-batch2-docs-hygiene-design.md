# Batch 2 Observations: Documentation and Skill Hygiene Design Spec

- **Epic**: `obs_batch2_docs_hygiene`
- **Date**: 2026-12-28
- **Base commit**: `73ae8386` (local `main`, ahead of `348b3475` by Batch 1 backlog card commit)
- **PIC**: role-2.1-architect (omitted host profile identifier per session privacy rules)
- **Status**: Approved — Gate 1 passed 2026-12-28

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Goals and Scope](#goals-and-scope)
- [Architecture and File Plan](#architecture-and-file-plan)
- [Detailed Changes — Group A (15 Workflow Rules)](#detailed-changes--group-a-15-workflow-rules)
- [Detailed Changes — Group B (10 UI and Test Lessons)](#detailed-changes--group-b-10-ui-and-test-lessons)
- [Size Caps and Pinned Test Compatibility](#size-caps-and-pinned-test-compatibility)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)
- [Observations Addressed](#observations-addressed)
- [Verification Strategy](#verification-strategy)

## Premises Checked Against the Repository

Every observation in Batch 2 was read verbatim (including `Status note` and Batch 1 merged sections) and checked against `main` at `73ae8386`:

1. **`2617` stale anchor**: Confirmed in `skills/dev-designer/SKILL.md:75`, `skills/finishing-a-development-branch/SKILL.md:239`, `skills/doc-brainstorming/SKILL.md:207`, and pinned in `tests/test_tto_docs_and_slimming.py:240`. `skills/dev-brainstorming/SKILL.md:221` already uses `#2-commit-message-format-universal-standard`. `scripts/verify.sh:190-214` checks relative file existence without `#anchor` (`sec_3`) and same-file `#anchor` (`sec_4`), not cross-file `path.md#anchor`.
2. **`2535` packaging lag**: Confirmed. `skills/dev-implementation/resources/scripts/package_epic.py:487-542` already writes dated `Packaged (<date>)` (preserving `queued behind ...`), verifies readiness `R7`, and rolls back on failure. `skills/dev-lifecycle/SKILL.md:96` still instructs a manual `sync_task_status.py epic <epic_dir> Packaged` step, and `skills/principal-review/SKILL.md:95` does not describe the automatic status rewrite or `R7` rollback.
3. **`2532` watermark-pinning tests**: Confirmed. `skills/sync-shared-contracts/resources/scripts/sync_contracts.py:2275,3235` implements `WARNING: WATERMARK_PINNING_TESTS_DETECTED` and `--fail-on-pinned-tests`. Neither `skills/sync-shared-contracts/SKILL.md`, `skills/dev-implementation/references/worker-execution-rules.md`, nor `skills/dev-lifecycle/SKILL.md` documents the rule or flag.
4. **`2536` three missing passages**: Confirmed. `skills/dev-implementation/SKILL.md:121` updates Status to `"In Progress"` without saying to commit it before `manage_worker_pool.py init`; `skills/dev-implementation/SKILL.md` Phase 4 does not mention adding `.agents/contract_sync.json` to the final task's `Allowed files`; `skills/save-context/SKILL.md:101-118` does not warn that `--gate` run from a linked worktree writes `.devtool/GATE_LEDGER.md` inside that worktree.
5. **`2606` repo-relative kit script paths**: Confirmed. `bin/d3nexus` exports `resume-context` (`scripts/resume_context.py`) and `dev-config` (`scripts/dev_config.py`), and `scripts/resume_context.py:4997` supports `--no-sync-title`. Yet `skills/dev-brainstorming/SKILL.md`, `skills/dev-designer/SKILL.md`, and `skills/dev-implementation/SKILL.md` still show bare `python3 scripts/resume_context.py` / `python3 scripts/dev_config.py`, which fail in consumer repositories.
6. **`2519` doc_quality_check re-run rule**: Confirmed in `skills/doc_quality_check/SKILL.md:137-138` (`"all four clean"`, `"A verdict assembled from a partial re-run is not a verdict"`).
7. **`2477` and `2583` native worktree lifecycle**: Confirmed in `skills/using-git-worktrees/SKILL.md:53-61,175` (no upstream divergence check before native tool, no exit pairing) and `skills/finishing-a-development-branch/SKILL.md:230-310` (always instructs `cd "$MAIN_ROOT"` and `git -C "$MAIN_ROOT"`).
8. **`2588` base-merge proof staleness**: Confirmed in `skills/finishing-a-development-branch/SKILL.md:203-218` (tier table omits `d3nexus prove-tests`, `audit_epic.py --require-proof`, traceability, and `--mark-gate4-complete` sequence when a base merge alters the code tree).
9. **`2565` (+ merged `2567`) uncarded follow-ups and session-close temp hygiene**: Confirmed absent from `skills/finishing-a-development-branch/SKILL.md` and `skills/save-context/SKILL.md`.
10. **`2591` bundled status question**: Confirmed absent from `skills/finishing-a-development-branch/SKILL.md` and `skills/check-tasks/SKILL.md`.
11. **`2476` host concurrency check**: Confirmed absent from `skills/quality_check/SKILL.md` and `skills/verification-before-completion/SKILL.md`.
12. **`2521` Satellite manifest validation on new `BLOCKED` rules**: Confirmed `non_hermetic_test_closure` exists in `skills/quality_check/resources/scripts/_provider_manifest_common.py:382`, with no release-validation rule in `skills/quality_check/` or `skills/flutter-quality-check/`.
13. **`2544` task blocked by regression outside `Allowed files`**: Confirmed absent from `skills/dev-implementation/references/worker-execution-rules.md:88` (only `Mid-Stage-3 Amendment Resume` exists). Script changes (`red --hold-back`, `resume_context.py` brief text, `strict=False` runner JSON parse) are code work, deferred to Batch 3.
14. **`2631` review notes vs commits outside tasks**: Confirmed `skills/dev-implementation/references/worker-execution-rules.md:74` documents `sweep-observations` without requiring comparison against commits outside tasks. Printing those commits inside `manage_worker_pool.py` is code work, deferred to Batch 3.
15. **Size caps**: At `73ae8386`, `skills/dev-lifecycle/SKILL.md` is `2495` words (cap `2500`), `skills/dev-implementation/SKILL.md` is `4460` words (cap `4470` in `tests/test_erif_e2e_acceptance_integration.py`), `skills/dev-designer/SKILL.md` is capped at `22528` bytes, and `rules/CRITICAL_RULES.md` is `971` words (cap `1000` words / `8192` bytes). No size limit in any test will be raised.

## Goals and Scope

**Goal:** Resolve the documentation and skill-hygiene gaps from Batch 2 (15 workflow items in Group A and 10 UI/test lessons in Group B) without editing production scripts (except the single pinned-link test assertion in `tests/test_tto_docs_and_slimming.py:240` explicitly assigned to `2617`) and without raising any word-cap or byte-cap test limit.

**Code items routed to Batch 3:** Any part of a Batch 2 observation that requires script/code edits (`2544` script changes, `2617` cross-file anchor checker in `scripts/verify.sh`, and `2631` commit listing inside `manage_worker_pool.py`) is recorded as `partial` in this epic and handed to Batch 3.

## Architecture and File Plan

```mermaid
flowchart TD
    A["Group A: 15 workflow observations"] --> B["Targeted edits in existing skill SKILL.md and references/"]
    A --> C["Fix 3 stale anchors + 1 test assertion (#2617)"]
    A --> D["Code-only parts routed to Batch 3 (#2544, #2617, #2631)"]
    E["Group B: 10 UI and test lessons"] --> F["One new reference: skills/dev-implementation/references/ui-and-test-lessons.md"]
    F --> G["One-line load-triggered pointers in each relevant skill"]
```

Design principles (chosen to respect word caps and progressive disclosure from `skills/task-observer/references/skill-authoring.md`):

- Put multi-sentence guidance and checklists into on-demand `references/` files instead of expanding capped `SKILL.md` bodies.
- Create one cohesive reference file `skills/dev-implementation/references/ui-and-test-lessons.md` (with a linked ToC and per-lesson sections keyed by load trigger) for all 10 Group B lessons.
- Add exactly one concise line with an explicit load trigger in each relevant skill pointing to that reference file via a valid relative link (verified by `scripts/verify.sh` `sec_3`).
- Remove the obsolete manual `sync_task_status.py` step from `skills/dev-lifecycle/SKILL.md` (`2535`) and replace verbose `python3 scripts/resume_context.py` / `dev_config.py` commands with `d3nexus resume-context` / `d3nexus dev-config` (`2606`) to stay comfortably under every word/byte cap.

### Files Planned to Touch (Preview for Stage 2 Decomposition)

- New reference: `skills/dev-implementation/references/ui-and-test-lessons.md`
- Existing references:
  - `skills/dev-implementation/references/worker-execution-rules.md` (`2476`, `2532`, `2544`, `2631`)
  - `skills/quality_check/references/provider-registry-contract.md` (`2521`)
  - `skills/dev-brainstorming/references/grounding-and-self-review.md` (`2608` pointer)
- Existing `SKILL.md` files (kept within all word/byte caps):
  - `skills/quality_check/SKILL.md` (`2476`, `2521`)
  - `skills/flutter-quality-check/SKILL.md` (`2521`)
  - `skills/verification-before-completion/SKILL.md` (`2476`, `2597` pointer)
  - `skills/using-git-worktrees/SKILL.md` (`2477`, `2583`, `2556` pointer)
  - `skills/doc_quality_check/SKILL.md` (`2519`)
  - `skills/sync-shared-contracts/SKILL.md` (`2532`, `2605` pointer)
  - `skills/dev-lifecycle/SKILL.md` (`2532` pointer, `2535`)
  - `skills/principal-review/SKILL.md` (`2535`, `2562` pointer, `2627` pointer)
  - `skills/dev-implementation/SKILL.md` (`2536`, `2588` pointer, `2606`, `2556` pointer, `2631` pointer)
  - `skills/save-context/SKILL.md` (`2536`, `2567` merged into `2565`)
  - `skills/finishing-a-development-branch/SKILL.md` (`2565`, `2583`, `2588`, `2591`, `2617`)
  - `skills/check-tasks/SKILL.md` (`2591`)
  - `skills/dev-brainstorming/SKILL.md` (`2606`, `2608` pointer)
  - `skills/dev-designer/SKILL.md` (`2606`, `2617`, `2448`/`2556`/`2562`/`2600`/`2627` single-line pointer)
  - `skills/doc-brainstorming/SKILL.md` (`2617`)
  - `skills/writing-plans/SKILL.md` (`2448`/`2597` pointer)
  - `skills/test-driven-development/SKILL.md` (`2572`/`2605` pointer)
  - `skills/systematic-debugging/SKILL.md` (`2572` pointer)
  - `skills/flutter-ui-audit/SKILL.md` (`2600`/`2602` pointer)
- Existing test (explicitly approved `(amend)` for `2617`):
  - `tests/test_tto_docs_and_slimming.py` (line 240 anchor assertion only)

## Detailed Changes — Group A (15 Workflow Rules)

1. **`2476` — Gated heavy-run concurrency check**: In `skills/quality_check/SKILL.md`, `skills/verification-before-completion/SKILL.md`, and `skills/dev-implementation/references/worker-execution-rules.md`, state that checking for concurrent heavy processes (`cargo`, `rustc`, Playwright, etc.) must gate execution (separate read-first step or `if` guard that exits before launch), include a short quiet-wait shell recipe, and instruct recording the base SHA at gate start and comparing at end so base drift reports as "base moved during run".
2. **`2477` — Check upstream divergence before native worktree creation**: In `skills/using-git-worktrees/SKILL.md` Step 1a, run `git rev-list --count origin/<base>..<base>` first; if unpushed local commits are needed, create via `git worktree add` from the local ref and enter via the native tool's existing-path mode (noting `worktree.baseRef` as the configuration alternative).
3. **`2519` — Diff-scoped Check 3 second pass and honest verdict**: In `skills/doc_quality_check/SKILL.md`, allow a Check 3 diff-only second pass after minor non-blocking corrections (reading changed passages, cited sources, and confirming prior findings closed), add the verdict wording `"PASSED at <state>; N corrections applied after, not re-audited"` when skipping a full re-audit, and require verifying Check 3 findings against source before applying (like `receiving-code-review`).
4. **`2521` — Validate known Satellite manifests before releasing new `BLOCKED` rules**: In `skills/quality_check/SKILL.md`, `skills/quality_check/references/provider-registry-contract.md`, and `skills/flutter-quality-check/SKILL.md`, add a rule: before releasing a new `BLOCKED` manifest rule, run the validator against known Satellite manifests (or open migration cards in affected Satellites), and explain how a Satellite resolves a rule that conflicts with its own document-reading tests/closure guards.
5. **`2532` — Ban hardcoded `sha256:` contract snapshot literals in tests**: State the rule once in `skills/dev-implementation/references/worker-execution-rules.md` (derive from `.agents/contract_sync.json`, never hardcode `sha256:`), add a concise pointer from `skills/dev-lifecycle/SKILL.md` Stage 3 (no word bloat), and document `WARNING: WATERMARK_PINNING_TESTS_DETECTED` and `--fail-on-pinned-tests` in `skills/sync-shared-contracts/SKILL.md`.
6. **`2535` — Align packaging docs with `package_epic.py` auto-status rewrite**: Update `skills/principal-review/SKILL.md` step 4 and `skills/dev-lifecycle/SKILL.md` End-of-Review Packaging to document dated `Packaged (<date>)` rewrite (preserving `queued behind ...`), automatic `R7` verification, and rollback on failure; remove the obsolete manual `sync_task_status.py epic <epic_dir> Packaged` step from `dev-lifecycle/SKILL.md`.
7. **`2536` — Three missing documentation sentences**:
   - `skills/dev-implementation/SKILL.md` Phase 1: commit the `"In Progress"` Status update before `manage_worker_pool.py init`.
   - `skills/dev-implementation/SKILL.md` Phase 4 (or linked note if needed for word cap): remind that the final task executing `ack` includes `.agents/contract_sync.json` in `Allowed files`.
   - `skills/save-context/SKILL.md` section 6: note that `--gate` run from a linked worktree writes `.devtool/GATE_LEDGER.md` inside that worktree (so rows left in the primary checkout collide at merge).
8. **`2544` — Recovery path for task blocked by regression outside `Allowed files` (doc part; code -> Batch 3)**: Add a short section `"A Task Blocked by a Regression Outside Its Allowed Files"` next to `Mid-Stage-3 Amendment Resume` in `skills/dev-implementation/references/worker-execution-rules.md`: keep slot work, dispatch Role 2.1 `fix-planner` with standing questions (`"product code, test double, or both?"` and `"why did the earlier task's rows not catch it?"`, noting a passing revert identifies a trigger not a cause), land Role 2.3 `Fix` commit on the epic branch, `git merge --ff-only` in the slot, re-record `RED`, verify, and review; note raw control-character JSON parsing caveat. Defer `run_task_checks.py red --hold-back` / Condition 5 changes, `resume_context.py` brief text, and `strict=False` parsing to Batch 3.
9. **`2565` (+ merged `2567`) — Post-merge follow-up cards and session-close temp hygiene**: In `skills/finishing-a-development-branch/SKILL.md`, after merge, scan the epic folder for follow-up files, count items no card names, offer to create cards (one per visible-effect item, one grouping the rest), and report the uncarded count if declined. In `skills/save-context/SKILL.md`, add the 4-item session-close checklist from `#2567` (move reusable temp scripts without home paths onto cards, save agent handoff prompts onto cards, run contract check and assign cards/reasons, write one pickup index before deleting temp files).
10. **`2583` — Worktree-isolated session cleanup**: In `skills/using-git-worktrees/SKILL.md` Step 1a and `skills/finishing-a-development-branch/SKILL.md` Option 1 / Step 4 / Step 6, add the native-worktree-isolated branch: do not `cd` out or run `git -C "$MAIN_ROOT"`; leave via the native exit tool, and bundle removal consent into the Option 1 merge question.
11. **`2588` — Stale Gate 4 proof after a base merge**: In `skills/finishing-a-development-branch/SKILL.md` `verify-tier` table (and brief pointer in `dev-implementation`), state that any code-tree change since Gate 4 (including via base merge) invalidates `negative_proof.json` and requires `d3nexus prove-tests`, `audit_epic.py --require-proof`, traceability, epic quality run, and `--mark-gate4-complete` in that order inside one verifier brief.
12. **`2591` — Separate "is this work done?" question**: In `skills/finishing-a-development-branch/SKILL.md` and `skills/check-tasks/SKILL.md`, require asking whether work is finished as its own standalone question after listing what remains open, never bundled with a commit or ledger prompt.
13. **`2606` — Portable kit CLI paths**: Replace repo-relative `python3 scripts/resume_context.py` and `python3 scripts/dev_config.py` examples in `skills/dev-brainstorming/SKILL.md`, `skills/dev-designer/SKILL.md`, and `skills/dev-implementation/SKILL.md` with `d3nexus resume-context` and `d3nexus dev-config`, noting `--no-sync-title` when the consumer repo keeps an uncommitted `.vscode/settings.json`. (Double-check tests that assert exact strings in `SKILL.md` files before editing — if a test pins the literal string, keep the portable form and note it in Stage 2!)
14. **`2617` — Fix 3 stale commit-format anchors (anchor checker script -> Batch 3)**: Update `../../rules/CRITICAL_RULES.md#commit-message-format` to `#2-commit-message-format-universal-standard` in `skills/dev-designer/SKILL.md:75`, `skills/finishing-a-development-branch/SKILL.md:239`, and `skills/doc-brainstorming/SKILL.md:207`, and amend `tests/test_tto_docs_and_slimming.py:240` to assert the real heading anchor. Defer adding cross-file `file.md#anchor` validation in `scripts/verify.sh` to Batch 3.
15. **`2631` — Check commits outside tasks before disposing review notes (doc part; script -> Batch 3)**: In `skills/dev-implementation/references/worker-execution-rules.md` (`sweep-observations` bullet), instruct the operator to list and inspect commits outside tasks (`git log` subjects) before recording `DEFER`/`DISMISS`/`FIX_NOW` so already-fixed findings are not misreported as open. Defer printing those commits inside `manage_worker_pool.py sweep-observations --list` to Batch 3.

## Detailed Changes — Group B (10 UI and Test Lessons)

Create `skills/dev-implementation/references/ui-and-test-lessons.md` containing a linked ToC and 10 concise, self-contained sections (each stating the failure pattern, concrete rule, and principle):

| Lesson | Obs | Load trigger skills (each gets 1-line pointer) |
|---|---|---|
| Inline DOM split line-wrap probe | `2448` | `writing-plans`, `dev-designer` |
| Optional native library missing from device build | `2556` | `using-git-worktrees`, `dev-implementation`, `dev-designer` |
| Documented manual step mutating tracked files pinned by tests | `2562` | `dev-designer`, `principal-review` |
| Flutter widget test hanging in `addTearDown(bloc.close)` | `2572` | `test-driven-development`, `systematic-debugging` |
| Restyling an existing dialog & real-font step-width checks | `2597` | `writing-plans`, `verification-before-completion` |
| Frame-time acceptance on slowest device with longest real content | `2600` | `dev-designer`, `flutter-ui-audit` |
| Modal bottom sheets behind Android navigation bar / floating overlay | `2602` | `flutter-ui-audit` |
| Fake server rejecting invalid wire values across all routes | `2605` | `test-driven-development`, `sync-shared-contracts` |
| Showing server quota/status for a client-disabled action | `2608` | `dev-brainstorming` |
| Revision suppressing a stored write must audit every reader | `2627` | `principal-review`, `dev-designer` |

Each relevant skill receives exactly **one line** pointing to `../dev-implementation/references/ui-and-test-lessons.md` (with anchor or section name and explicit load trigger). No bulk prose is duplicated into `SKILL.md` bodies.

## Size Caps and Pinned Test Compatibility

- `skills/dev-lifecycle/SKILL.md`: currently `2495` words; cap is `2500`. Removing the manual `sync_task_status.py` code block (`2535`) frees more words than the concise `2532` pointer consumes.
- `skills/dev-implementation/SKILL.md`: currently `4460` words; tightest cap is `4470` (`tests/test_erif_e2e_acceptance_integration.py`). Converting `python3 scripts/resume_context.py` / `dev_config.py` to `d3nexus resume-context` / `d3nexus dev-config` (`2606`) saves words and offsets the compact Phase 1 / Phase 4 / pointer additions.
- **`task_01`..`task_05` note:** Round 1 Principal Review confirmed `tests/test_ob2_docs_hygiene_integration.py` belongs under `tests/` (registered in `scripts/verify.sh` section 72) and moving `tests/test_tto_docs_and_slimming.py` (amend, line 240) into `task_03` prevents a mid-wave break.
- `skills/dev-designer/SKILL.md`: currently `22512` bytes; cap `22528` bytes (`16` bytes free). `#2617` adds `+21` bytes (not `+15`), and replacing 3x `python3 scripts/resume_context.py` saves `33` bytes (`28` bytes remaining before the ~95-byte pointer), so relocating non-pinned wording verbatim into `skills/dev-designer/references/design-grounding-checklists.md` is **required**, not optional.
- `skills/full-auto-on/SKILL.md`, `skills/full-auto-off/SKILL.md`, `rules/CRITICAL_RULES.md`: untouched.
- No word-cap or byte-cap test assertion will be raised.

## Shared Contract Warnings

No `shared-contracts/` directory or symlink exists in the `ai-agent-tools` repository, and no `.agents/contract_map.json` governs these skill documents. Contract drift status: not applicable (clean).

## Non-Goals

- **No production script edits** (all code-level follow-ups are routed to Batch 3 and tracked as `partial` in this epic):
  - `2544` code items: `run_task_checks.py red --hold-back` (or Condition 5 ancestor exemption), `resume_context.py` `fix-planner` brief update, and `strict=False` JSON parsing in the runner.
  - `2617` code item: cross-file `path.md#anchor` link verification inside `scripts/verify.sh`.
  - `2631` code item: printing commits outside tasks inside `manage_worker_pool.py sweep-observations --list`.
- **No editing of historical plan files** (`docs/superpowers/plans/2026-10-09-finishing-branch-rebase.en.md` stays untouched; `*.vi.md` is strictly excluded).
- **No raising of size/word/byte cap assertions** in any test file.
- **No changes to `.vscode/settings.json`**, observations `2522` or `2528`, or Cargo measurement tasks on D3Nexus.
- **No optional automation scripts** beyond prose rules for `2476` (base-SHA check inside `verify_polyglot_registry.py`), `2521` (automated cross-repo Satellite validator run), or `2602`/`2605` (static lint checks).

*(All Non-Goals above were drafted from the Batch 2 doc-only brief and repository inspection for Role 1.0 confirmation at Gate 1.)*

## Shipped Announcement

Documentation and skill hygiene updates from Batch 2 are complete across the lifecycle, review, contract, worktree, verification, and UI audit skills. Ten recurring UI and testing lessons now live in one on-demand reference file linked from each relevant skill, three stale commit-format links and their pinned test assertion are fixed, and code-level follow-ups are routed cleanly to Batch 3 without increasing any skill size limit.

## Observations Addressed

| Observation | Outcome | Still open |
| --- | --- | --- |
| 2476 | resolved | |
| 2477 | resolved | |
| 2519 | resolved | |
| 2521 | resolved | |
| 2532 | resolved | |
| 2535 | resolved | |
| 2536 | resolved | |
| 2544 | partial | Code items moved to Batch 3: `run_task_checks.py red --hold-back` or Condition 5 rule, `resume_context.py` `fix-planner` brief questions, and `strict=False` JSON parsing in runner. |
| 2565 | resolved | |
| 2583 | resolved | |
| 2588 | resolved | |
| 2591 | resolved | |
| 2606 | resolved | |
| 2617 | partial | Code item moved to Batch 3: cross-file `path.md#anchor` check in `scripts/verify.sh`. |
| 2631 | partial | Code item moved to Batch 3: printing commits outside tasks in `manage_worker_pool.py sweep-observations --list`. |
| 2448 | resolved | |
| 2556 | resolved | |
| 2562 | resolved | |
| 2572 | resolved | |
| 2597 | resolved | |
| 2600 | resolved | |
| 2602 | resolved | |
| 2605 | resolved | |
| 2608 | resolved | |
| 2627 | resolved | |

## Verification Strategy

1. Stage 2 breaks this epic into parallel-friendly doc tasks (with `(amend)` on `tests/test_tto_docs_and_slimming.py`) and runs `check_epic_readiness.py` plus `/principal-review`.
2. Stage 3 executes inside an isolated worktree branched from local `main` (`73ae8386`), verifying word/byte caps, relative links, ToC anchors, `tests/test_tto_docs_and_slimming.py` (and all skill-contract tests covering touched files), `d3nexus prove-tests`, `audit_epic.py`, and `scripts/verify.sh` (`VERIFY_SH_WORKERS=5` if host is busy).
3. Run cross-family `/cross-model-review` before Gate 4 and Gate 5 merge approval.
4. After Role 1.0 approves merging into local `main`, run `./bin/d3nexus obs-close-epic <epic_dir> --base main` (leaving `partial` items `2544`, `2617`, `2631` open for Batch 3).

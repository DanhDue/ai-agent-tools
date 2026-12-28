---
id: "task_04_design_impl_skills_and_group_b_pointers"
status: "done"
priority: "high"
assignee: null
epic: "obs_batch2_docs_hygiene"
dueDate: null
created: "2026-12-28T11:36:00+07:00"
modified: "2026-12-28T06:04:44Z"
completedAt: "2026-12-28T06:04:44Z"
labels: ["docs", "skills", "caps", "pointers"]
order: "a04"
review_tier: "full"
depends_on: ["task_01_ui_and_test_lessons_reference"]
---

# Task 04: Brainstorming, Designer, Implementation, and Group B Pointer Skills

## Epic Reference

- **Epic**: [obs_batch2_docs_hygiene](../../epic/obs_batch2_docs_hygiene/obs_batch2_docs_hygiene.md)
- **Source Spec**: [2026-12-28-obs-batch2-docs-hygiene-design.md](../../epic/obs_batch2_docs_hygiene/2026-12-28-obs-batch2-docs-hygiene-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/obs_batch2_docs_hygiene/bdd_scenarios.md)

## Requirement Analysis

Replace bare repo-relative `python3 scripts/resume_context.py` and `python3 scripts/dev_config.py` commands with portable `d3nexus resume-context` and `d3nexus dev-config` (`#2606`, noting `--no-sync-title` for uncommitted `.vscode/settings.json`), fix `#2617` anchors in `dev-designer/SKILL.md` and `doc-brainstorming/SKILL.md`, add `#2536` Phase 1 commit-`In Progress` note and compact `#2536` Phase 4 / `#2556` / `#2588` / `#2631` pointers in `dev-implementation/SKILL.md`, and add exact relative-depth one-line pointers to `ui-and-test-lessons.md` across all remaining Group B skills. Satisfies `LCD-1` (`dev-designer <= 22528` bytes) and `LCD-2` (`dev-implementation <= 4470` words) without modifying any test cap.

## Files

Allowed files:
- `skills/dev-brainstorming/SKILL.md`
- `skills/dev-brainstorming/references/grounding-and-self-review.md`
- `skills/dev-designer/SKILL.md`
- `skills/dev-designer/references/design-grounding-checklists.md`
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/entry-point-and-resume.md`
- `skills/doc-brainstorming/SKILL.md`
- `skills/writing-plans/SKILL.md`
- `skills/test-driven-development/SKILL.md`
- `skills/systematic-debugging/SKILL.md`
- `skills/flutter-ui-audit/SKILL.md`

Read-only context:
- `skills/dev-implementation/references/ui-and-test-lessons.md` (new)
- `skills/dev-implementation/references/worker-execution-rules.md`
- `rules/CRITICAL_RULES.md`
- `bin/d3nexus`

## Design Rationale & Applicable Skills

- **Applicable Skills**: `task-observer` (`references/skill-authoring.md`), `doc_quality_check`, `verification-before-completion`.
- `skills/dev-designer/SKILL.md` is at `22512` / `22528` bytes (`LCD-1`); `skills/dev-implementation/SKILL.md` is at `4459` / `4470` words (`LCD-2`). Replacing `python3 scripts/resume_context.py` -> `d3nexus resume-context` saves 33 bytes in `dev-designer` (against `+21` bytes for `#2617` + ~95 bytes for the pointer -> relocation to `design-grounding-checklists.md` is **required**), and saves **0 words** in `dev-implementation` (2 tokens -> 2 tokens). `skills/dev-implementation/references/entry-point-and-resume.md` is included in `Allowed files` as the explicit offload target so `dev-implementation/SKILL.md` stays `<= 4470` words (preserving `dev_config.py resolve` and never touching `skills/dev-designer/references/design-risk-sections.md`, pinned by `tests/test_dtrp_docs_contract_integration.py:256`).

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-brainstorming/SKILL.md`: L28, L197, L247, L256 (`#2606`).
  - `skills/dev-brainstorming/references/grounding-and-self-review.md`: grounding probes section (`#2608` pointer using `../../dev-implementation/references/ui-and-test-lessons.md`).
  - `skills/dev-designer/SKILL.md`: L75 (`#2617`), L78-L80 (`#2606`), single-line pointer (`#2448`/`#2556`/`#2562`/`#2600`/`#2627` using `../dev-implementation/references/ui-and-test-lessons.md`), stay `<= 22528` bytes (`LCD-1`).
  - `skills/dev-designer/references/design-grounding-checklists.md`: receives any verbatim wording relocated from `dev-designer/SKILL.md` to maintain byte headroom (`LCD-1`).
  - `skills/dev-implementation/SKILL.md`: L48, L50, L92-L93, L121 (`#2536` commit `In Progress` before `init`), L139 (`#2606`, keeping `dev_config.py resolve` prose token!), L145-L146 (`#2631`), L293, L305 (`#2606`), single-line pointer (`references/ui-and-test-lessons.md`), Phase 4 `#2536` pointer to `worker-execution-rules.md`, stay `<= 4470` words (`LCD-2`).
  - `skills/dev-implementation/references/entry-point-and-resume.md`: receives non-pinned verbose prose relocated verbatim from `dev-implementation/SKILL.md` to satisfy `LCD-2` (`<= 4470` words) — no `ui-and-test-lessons.md` pointer goes in this file.
  - `skills/doc-brainstorming/SKILL.md`: L207 (`#2617`).
  - `skills/writing-plans/SKILL.md`: Self-Review (`L210-L234`, `#2448`, `#2597` 1-line pointer).
  - `skills/test-driven-development/SKILL.md`: Verification Checklist (`L318-L334`, `#2572`, `#2605` 1-line pointer).
  - `skills/systematic-debugging/SKILL.md`: Supporting Techniques (`L283-L290`, `#2572` 1-line pointer).
  - `skills/flutter-ui-audit/SKILL.md`: Core Flutter UI Rules (`L83-L289`, `#2600`, `#2602` 1-line pointer).
- **Downstream Callers**: `tests/test_tto_docs_and_slimming.py`, `tests/test_erif_e2e_acceptance_integration.py`, `tests/test_fpg_governance_text.py`, `tests/test_workflow_anti_rationalization.py`, `tests/test_dtrp_design_risk_consumers_integration.py`, `tests/test_ohk2_skill_docs.py`, `tests/test_mrtr_docs_and_stage1_pointer_integration.py`, `tests/test_gfhs_end_to_end_acceptance.py`.
- **Cross-Platform Bridges**: None.

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | TIER-B | `python3 -c 'from pathlib import Path; d = Path("skills/dev-designer/SKILL.md").read_bytes(); i = Path("skills/dev-implementation/SKILL.md").read_text(); assert len(d) <= 22528, len(d); assert len(i.split()) <= 4470, len(i.split()); assert "dev_config.py resolve" in i; print(f"CAPS_OK designer_bytes={len(d)} impl_words={len(i.split())}")'` | exit 0; contains "CAPS_OK" | — |
| V2 | TIER-B | `python3 -c 'from pathlib import Path; [(_ for _ in ()).throw(AssertionError((p, bad))) for p in ("skills/dev-brainstorming/SKILL.md","skills/dev-designer/SKILL.md","skills/dev-implementation/SKILL.md") for bad in ("python3 scripts/resume_context.py","python3 scripts/dev_config.py") if bad in Path(p).read_text()]; assert "#2-commit-message-format-universal-standard" in Path("skills/dev-designer/SKILL.md").read_text() and "#commit-message-format)" not in Path("skills/dev-designer/SKILL.md").read_text(); assert "#2-commit-message-format-universal-standard" in Path("skills/doc-brainstorming/SKILL.md").read_text() and "#commit-message-format)" not in Path("skills/doc-brainstorming/SKILL.md").read_text(); assert "commit before init" in Path("skills/dev-implementation/SKILL.md").read_text(); print("CLI_ANCHOR_OK")'` | exit 0; contains "CLI_ANCHOR_OK" | — |
| V3 | TIER-B | `python3 -c 'from pathlib import Path; expected = [("skills/dev-implementation/SKILL.md","references/ui-and-test-lessons.md"),("skills/dev-brainstorming/references/grounding-and-self-review.md","../../dev-implementation/references/ui-and-test-lessons.md"),("skills/dev-designer/SKILL.md","../dev-implementation/references/ui-and-test-lessons.md"),("skills/writing-plans/SKILL.md","../dev-implementation/references/ui-and-test-lessons.md"),("skills/test-driven-development/SKILL.md","../dev-implementation/references/ui-and-test-lessons.md"),("skills/systematic-debugging/SKILL.md","../dev-implementation/references/ui-and-test-lessons.md"),("skills/flutter-ui-audit/SKILL.md","../dev-implementation/references/ui-and-test-lessons.md")]; [(_ for _ in ()).throw(AssertionError((p, tok))) for p, tok in expected if f"]({tok}" not in Path(p).read_text() or not (Path(p).parent / tok).is_file()]; print("PTRS_OK")'` | exit 0; contains "PTRS_OK" | — |
| V4 | REGRESSION | `python3 -m unittest scripts/test_lifecycle_document_contract.py && python3 -m pytest -q --tb=short tests/test_fpg_english_only_text.py tests/test_pcb_docs_contract_integration.py tests/test_gpr_docs_contract_integration.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_gmt_texts_integration.py tests/test_erif_e2e_acceptance_integration.py tests/test_tto_docs_and_slimming.py tests/test_fpg_governance_text.py tests/test_workflow_anti_rationalization.py tests/test_dtrp_design_risk_consumers_integration.py tests/test_ohk2_skill_docs.py tests/test_mrtr_docs_and_stage1_pointer_integration.py tests/test_gfhs_end_to_end_acceptance.py` | exit 0; contains "passed" | — |

RED: n/a — pure documentation edit across skill files with no runtime code change; V1–V3 verify byte/word caps, portable CLI commands, `#2617` anchors, and exact relative pointer depths.

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done, Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **`#2606` (portable CLI paths)**: Replace every `python3 scripts/resume_context.py` with `d3nexus resume-context` and every `python3 scripts/dev_config.py` with `d3nexus dev-config` in `skills/dev-brainstorming/SKILL.md`, `skills/dev-designer/SKILL.md`, and `skills/dev-implementation/SKILL.md`. Document `--no-sync-title` once where consumer repos keep an uncommitted `.vscode/settings.json`. Keep `dev_config.py resolve` prose inside `skills/dev-implementation/SKILL.md` so `tests/test_tto_docs_and_slimming.py:105` passes. Do NOT touch `skills/dev-designer/references/design-risk-sections.md`.
- **`#2617` (stale anchors)**: Update `../../rules/CRITICAL_RULES.md#commit-message-format` -> `../../rules/CRITICAL_RULES.md#2-commit-message-format-universal-standard` in `skills/dev-designer/SKILL.md:75` and `skills/doc-brainstorming/SKILL.md:207`.
- **Exact relative paths for Group B pointers**:
  - `skills/dev-implementation/SKILL.md` -> `references/ui-and-test-lessons.md`
  - `skills/dev-brainstorming/references/grounding-and-self-review.md` -> `../../dev-implementation/references/ui-and-test-lessons.md`
  - `skills/dev-designer/SKILL.md`, `skills/writing-plans/SKILL.md`, `skills/test-driven-development/SKILL.md`, `skills/systematic-debugging/SKILL.md`, `skills/flutter-ui-audit/SKILL.md` -> `../dev-implementation/references/ui-and-test-lessons.md`
- **`LCD-1` (`dev-designer/SKILL.md <= 22528` bytes)**: `#2617` adds `+21` bytes (`-33` bytes from `#2606` leaves `~28` bytes before the ~95-byte pointer), so relocating non-pinned explanatory prose verbatim to `skills/dev-designer/references/design-grounding-checklists.md` is **required**, not optional. Keep `Visual Companion`, `getComputedStyle`, `getBoundingClientRect`, `Subcutaneous`, `references/task-template-examples.md`, `Stage 4`, `bdd_scenarios.md`, `target_files`, `200`, `review_tier`, and all `design-risk-sections.md` links intact.
- **`LCD-2` (`dev-implementation/SKILL.md <= 4470` words; explicit word budget)**: Starting headroom is `11` words (`4459/4470`). Budget additions tightly: `#2536` Phase 1 (`+5` words: `"and commit before init"`), `#2536` Phase 4 pointer (`+7` words), `#2556` pointer (`+8` words: `references/ui-and-test-lessons.md` — drop duplicate `#2588`/`#2631` prose because `finishing-a-development-branch` owns `#2588` and L146 already points to `worker-execution-rules.md` for `sweep-observations` / `#2631`). Offload `>= 25` words of non-pinned narrative verbatim into `skills/dev-implementation/references/entry-point-and-resume.md` (with a 1-line link; keep `test_fpg_english_only_text.py` and the other `V4` readers green) so final length stays `<= 4455` words. Never remove `MANDATORY: read ...` pointers or any keyword asserted by `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_erif_e2e_acceptance_integration.py`, `tests/test_fpg_governance_text.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_mrtr_docs_and_stage1_pointer_integration.py`.

## Definition of Done

- [x] `dev-designer/SKILL.md <= 22528` bytes and `dev-implementation/SKILL.md <= 4470` words with all pinned keywords preserved (`LCD-1`, `LCD-2`) (V1) — exit 0, CAPS_OK designer_bytes=22391 impl_words=4453; V4 exit 0
- [x] Zero bare `python3 scripts/resume_context.py` or `python3 scripts/dev_config.py` commands remain in the three skills, and `#2617` anchors are updated in `dev-designer` and `doc-brainstorming` (V2) — exit 0, CLI_ANCHOR_OK
- [x] All seven files carry exact relative-depth one-line pointers to `ui-and-test-lessons.md` resolving on disk (V3) — exit 0, PTRS_OK
- [ ] Human review of Batch 2 doc hygiene completes (Gate 5)

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/obs_batch2_docs_hygiene/task_01_ui_and_test_lessons_reference.md)

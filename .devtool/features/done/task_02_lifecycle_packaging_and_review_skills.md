---
id: "task_02_lifecycle_packaging_and_review_skills"
status: "done"
priority: "high"
assignee: null
epic: "obs_batch2_docs_hygiene"
dueDate: null
created: "2026-12-28T11:36:00+07:00"
modified: "2026-12-28T05:36:41Z"
completedAt: "2026-12-28T05:36:41Z"
labels: ["docs", "skills", "lifecycle", "review"]
order: "a02"
review_tier: "full"
depends_on: ["task_01_ui_and_test_lessons_reference"]
---

# Task 02: Lifecycle, Packaging, Review, and Quality-Check Skills

## Epic Reference

- **Epic**: [obs_batch2_docs_hygiene](../../epic/obs_batch2_docs_hygiene/obs_batch2_docs_hygiene.md)
- **Source Spec**: [2026-12-28-obs-batch2-docs-hygiene-design.md](../../epic/obs_batch2_docs_hygiene/2026-12-28-obs-batch2-docs-hygiene-design.md)
- **BDD Suite**: [bdd_scenarios.md](../../epic/obs_batch2_docs_hygiene/bdd_scenarios.md)

## Requirement Analysis

Apply Group A documentation updates to `dev-lifecycle`, `principal-review`, `doc_quality_check`, `quality_check` (plus `provider-registry-contract.md`), `flutter-quality-check`, and `verification-before-completion`, and add single-line load-triggered pointers to `../dev-implementation/references/ui-and-test-lessons.md` where mapped (`principal-review`, `verification-before-completion`). Keep `skills/dev-lifecycle/SKILL.md <= 2500` words without touching any test cap.

## Files

Allowed files:
- `skills/dev-lifecycle/SKILL.md`
- `skills/principal-review/SKILL.md`
- `skills/doc_quality_check/SKILL.md`
- `skills/quality_check/SKILL.md`
- `skills/quality_check/references/provider-registry-contract.md`
- `skills/flutter-quality-check/SKILL.md`
- `skills/verification-before-completion/SKILL.md`

Read-only context:
- `skills/dev-implementation/references/ui-and-test-lessons.md` (new)
- `skills/dev-implementation/resources/scripts/package_epic.py`
- `skills/quality_check/resources/scripts/_provider_manifest_common.py`

## Design Rationale & Applicable Skills

- **Applicable Skills**: `task-observer` (`references/skill-authoring.md`), `doc_quality_check`, `verification-before-completion`.
- Removing the obsolete manual `sync_task_status.py epic <epic_dir> Packaged` step in `dev-lifecycle/SKILL.md` (`#2535`) both aligns prose with `package_epic.py` and frees headroom under the `2500`-word cap so the `#2532` pointer fits comfortably.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-lifecycle/SKILL.md`: End-of-Review Packaging (L90-L103), Stage 3 (L104-L120).
  - `skills/principal-review/SKILL.md`: Step 4 post-review packaging (L92-L99), Guidelines & Reference Documents (L100-L106).
  - `skills/doc_quality_check/SKILL.md`: Check 3 (L107-L121), Verdict (L123-L140).
  - `skills/quality_check/SKILL.md`: Step-by-Step Orchestration Workflow (L94-L115), Reference Contracts (L163-L165).
  - `skills/quality_check/references/provider-registry-contract.md`: manifest validation rules section.
  - `skills/flutter-quality-check/SKILL.md`: Workflow / References section.
  - `skills/verification-before-completion/SKILL.md`: verification rules / anti-patterns section.
- **Downstream Callers**: Skill-contract tests (`tests/test_tto_docs_and_slimming.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_urc_end_to_end_acceptance.py`, `tests/test_fam_skill_contracts.py`, `tests/test_erif_e2e_acceptance_integration.py`).
- **Cross-Platform Bridges**: None.

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | TIER-B | `python3 -c 'from pathlib import Path; w = len(Path("skills/dev-lifecycle/SKILL.md").read_text().split()); assert w <= 2500, w; t = Path("skills/dev-lifecycle/SKILL.md").read_text(); assert "sync_task_status.py epic <epic_dir> Packaged" not in t; assert "R7" in t; print(f"LC_OK words={w}")'` | exit 0; contains "LC_OK" | — |
| V2 | TIER-B | `python3 -c 'from pathlib import Path; checks = {"skills/principal-review/SKILL.md": ("R7", "../dev-implementation/references/ui-and-test-lessons.md"), "skills/doc_quality_check/SKILL.md": ("PASSED at", "diff-only"), "skills/quality_check/SKILL.md": ("Satellite", "base moved during run"), "skills/flutter-quality-check/SKILL.md": ("Satellite", "non_hermetic_test_closure"), "skills/verification-before-completion/SKILL.md": ("../dev-implementation/references/ui-and-test-lessons.md", "quiet")}; [(_ for _ in ()).throw(AssertionError((p, s))) for p, ss in checks.items() for s in ss if s not in Path(p).read_text()]; assert "A verdict assembled from a partial re-run is not a verdict" not in Path("skills/doc_quality_check/SKILL.md").read_text(); print("T02_OK")'` | exit 0; contains "T02_OK" | — |
| V3 | TIER-B | `python3 -c 'import re; from pathlib import Path; [(_ for _ in ()).throw(AssertionError((p, l))) for p in ("skills/principal-review/SKILL.md","skills/verification-before-completion/SKILL.md") for l in re.findall(r"\]\((\.\./dev-implementation/references/ui-and-test-lessons\.md[^)]*)\)", Path(p).read_text()) if not (Path(p).parent / l.split("#")[0]).is_file()]; print("T02_LINKS_OK")'` | exit 0; contains "T02_LINKS_OK" | — |
| V4 | REGRESSION | `python3 -m unittest scripts/test_lifecycle_signals.py scripts/test_lifecycle_document_contract.py && python3 -m pytest -q --tb=short tests/test_tto_docs_and_slimming.py tests/test_gfhs_end_to_end_acceptance.py tests/test_urc_end_to_end_acceptance.py tests/test_fam_skill_contracts.py tests/test_erif_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |

RED: n/a — pure documentation edit across skill files with no runtime code change; V1–V3 verify word cap, content rules, and relative link resolution.

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done, Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **`skills/dev-lifecycle/SKILL.md`**:
  - `#2535`: Delete **only** the `python3 "$SCRIPTS"/sync_task_status.py epic <epic_dir> Packaged` line; reword step 3 as verifying the dated `Packaged (<date>)` Status that `package_epic.py` wrote (preserving `queued behind ...`, `R7` check, and rollback on failure). Keep the exact `   grep -n -E '^- \*\*Status\*\*: Packaged' \` and `     .devtool/epic/<epic_dir>/<epic_dir>.md` lines and the literal `` `"Packaged (queued behind <epic>)"` `` verbatim so `scripts/test_lifecycle_signals.py:108-110` (`LF-ST-03`) keeps passing.
  - `#2532`: Add a concise pointer inside Stage 3 to `worker-execution-rules.md` regarding no hardcoded `sha256:` contract snapshot literals.
  - Preserve every existing token required by `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_urc_end_to_end_acceptance.py`, `tests/test_mrtr_docs_and_stage1_pointer_integration.py` (`"max 2 rounds"`, `"review-report"`), and keep total words `<= 2500`.
- **`skills/principal-review/SKILL.md`**:
  - `#2535`: Step 4 describes `package_epic.py` writing dated `Packaged (<date>)`, checking `R7`, and rolling back on failure. Preserve `"Phase A"`, `"Phase B"`, `"Shared-State"`, `"review_worktree"`, `"--new-revision"`, `"build/reviews/"`, `"resets="`.
  - `#2562` & `#2627`: Add one single line pointing to `../dev-implementation/references/ui-and-test-lessons.md` (load when reviewing a manual step mutating tracked files or a revision suppressing a stored write).
- **`skills/doc_quality_check/SKILL.md`**:
  - `#2519`: Allow a Check 3 diff-only second pass after minor non-blocking fixes (reading changed passages, cited sources, confirming prior findings closed), add verdict string `"PASSED at <state>; N corrections applied after, not re-audited"`, and require verifying Check 3 findings against source before applying. Reconcile lines `137-138` by replacing `"A verdict assembled from a partial re-run is not a verdict: after fixing findings, run all four again."` with `"After Blocker fixes run all four again; after minor non-blocking corrections only, a Check 3 diff-only second pass is allowed and the verdict reads \`PASSED at <state>; N corrections applied after, not re-audited\`."`
- **`skills/quality_check/SKILL.md`, `skills/quality_check/references/provider-registry-contract.md`, `skills/flutter-quality-check/SKILL.md`**:
  - `#2476` (`quality_check/SKILL.md`): Concurrent heavy-process check must gate execution (separate read-first step or `if` guard), include a short quiet-wait recipe, and note recording base SHA at gate start and end.
  - `#2521` (all three files): Before releasing a new `BLOCKED` manifest rule (such as `non_hermetic_test_closure`), run the validator against known Satellite manifests or open migration cards in affected Satellites, and explain how a Satellite resolves a rule contradicting its own document-reading tests/closure guards.
- **`skills/verification-before-completion/SKILL.md`**:
  - `#2476`: Check for concurrent heavy runs must gate execution (`if` guard / separate read-first call + quiet wait), never `;`-chained beside the command.
  - `#2597`: Add one single line pointing to `../dev-implementation/references/ui-and-test-lessons.md#restyling-existing-dialogs-and-real-font-widths` (load before claiming verification on an existing screen/dialog change).

## Definition of Done

- [x] `dev-lifecycle/SKILL.md` stays `<= 2500` words, removes the obsolete manual packaging command while keeping `LF-ST-03` grep/queued lines verbatim, and points to `#2532` (V1, V4) — V1 exit 0 `LC_OK words=2495`; V4 exit 0, `test_lifecycle_signals` incl. `LF-ST-03` passed
- [x] `principal-review`, `doc_quality_check` (lines `137-138` reconciled), `quality_check`, `provider-registry-contract.md`, `flutter-quality-check`, and `verification-before-completion` carry all required `#2476`, `#2519`, `#2521`, `#2535` updates and exact relative pointers (V2, V3) — V2 exit 0 `T02_OK`; V3 exit 0 `T02_LINKS_OK`
- [x] All changes stay within `Allowed files` with no test cap modified (V1, V2, V3, V4) — SCOPE PASS 7 changed paths; `git diff --stat` shows only the 7 allowed files; `verify.sh --static-only` exit 0
- [ ] Human review of Batch 2 doc hygiene completes (Gate 5)

## Dependencies & Blockers

- Blocked by: [Task 01](../../epic/obs_batch2_docs_hygiene/task_01_ui_and_test_lessons_reference.md)

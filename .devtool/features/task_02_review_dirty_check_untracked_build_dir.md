---
id: "task_02_review_dirty_check_untracked_build_dir"
status: "backlog"
priority: "medium"
assignee: null
epic: "verification_integrity_followups"
dueDate: null
created: "2026-12-13T21:28:26+07:00"
modified: "2026-12-13T21:28:26+07:00"
completedAt: null
labels: ["review", "tooling"]
order: "a02"
---

# Follow-up 02: Review Dirty Check Cannot Skip a Wholly Untracked Build Directory

Source epic: [verification_integrity](../epic/verification_integrity/verification_integrity.md) (Done, merged as `40873464`).
Deferred to Role 1.0 by the Role 2.1 fix plan of cross-model review round 1
([fix_plan_round1.md](../epic/verification_integrity/fix_plan_round1.md), item B).

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`dev-brainstorming` and `dev-designer` (or `writing-plans`) before anyone implements it.

## Problem

`run_external_review.py` refuses to start a review on a dirty tree. Spec Erratum SE-24 made its dirty check ignore
`build/quality/`, because the audit and the proof now write receipts there. The check reads
`git status --porcelain`, and when a repository has no tracked file under `build/` and does not git-ignore it, git
reports the whole directory as one line, `?? build/`. That line does not start with `build/quality/`, so the review
still refuses to start. The same limit applies to the older `build/reviews/` skip.

It fails closed: no verdict is wrong, the review simply does not run until someone ignores `build/` by hand.

## Evidence

- `skills/dev-implementation/resources/scripts/run_external_review.py`, `status_lines()` at L906-913 (line
  numbers as of `466947e7`).
- HLD Spec Erratum SE-24 (line 698): "no other path is added" to the skip list. Widening the skip, or switching the
  status call to `--untracked-files=all`, contradicts that sentence, which is why it was not fixed inside the epic.
- Noted by the Task 11 and Task 16 reviewers. The Task 16 investigation showed the kit's own fixture avoided it
  only because that fixture tracks one file under `build/`.

## Workaround Today

Add `build/` to the project's `.gitignore`. No kit document tells projects to do this.

## Decision Needed From Role 1.0

Pick one: run the status call with `--untracked-files=all` so receipts are listed by file; or treat a wholly
untracked `build/` as clean when it holds only receipt paths; or keep the code and make "git-ignore `build/`" a
documented install step that `setup_quality_check` verifies. The fix needs a regression test with a repository
that has no tracked file under `build/`.

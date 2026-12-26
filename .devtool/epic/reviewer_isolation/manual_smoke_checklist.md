# Manual Smoke Walkthrough Checklist: Reviewer Isolation

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | each file runs in a process of its own, the first with pytest and the second with Python | both exit 0, and no log of the guard exists |
| 2 | CLI / Workspace Root | "in_use" asks about the worktree while each process runs, and once more after each has ended | the four answers are "in use by <pid> (<program>)" with the process number and the program name of the process, none contains "hunter2" or a "/", and each answer after the end is None |
| 3 | CLI / Workspace Root | "stop_server" runs for its port | it returns True, the server has ended, and the other process still runs |
| 4 | `worktree-gc --apply --quiet-hours 0` | a review copy is created and removed with "review_worktree", and "worktree-gc --apply --quiet-hours 0" runs | "notes.txt" still holds its text, the worktree is still registered, and the report lists it as "DIRTY_PROTECTED" with the reason "uncommitted_changes" |
| 5 | CLI / Workspace Root | "land" runs | it exits 0, each foreign row stands exactly once in its ledger, the uncommitted change of the main checkout consists of the two rows that the branch lacks, the merge commit contains neither of them, and the set-aside folder is empty |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

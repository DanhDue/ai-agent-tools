# Manual Smoke Walkthrough Checklist: External Review Isolation And Failover

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `git add` | "proof_workspace.review_worktree(repo, 'demo/epic', sha='<sha>', seed_caches=True)" enters, a rogue untracked file ":memory:/scratch.txt", a staged index edit ("git add"), and a rogue commit advancing HEAD inside "ws.path" are created, "proof_workspace.reset_detached_worktree(ws.path, '<sha>', ws.cache_mounts)" runs, and the context manager exits | inside the context "ws.path.name" equals "demo-epic-review-<pid>" under "<repo>/.worktrees/", "ws.head_sha" equals "<sha>", and "reset_detached_worktree" restores HEAD to "<sha>" and clean "git status --porcelain -uall" while keeping the seeded ".venv" symlink intact |
| 2 | CLI / Workspace Root | a new valid "\| 2026-12-17T11:30:00Z \| demo_epic \| 2 \| <sha> \| user \| Approved \|" row is appended to ".devtool/GATE_LEDGER.md" (both unstaged and partially staged with a second valid row appended in the working tree) | "_bookkeeping_paths.is_append_only_gate_ledger_change(repo)" returns True in both states |
| 3 | CLI / Workspace Root | "agy_quota.fetch_claude_quota()" and "agy_quota.fetch_codex_quota()" receive "urllib.error.HTTPError" with HTTP status 401 or 403 from the upstream usage endpoint | both functions return "status" equal to "NEED_LOGIN" and "isLive" equal to False instead of "ACTIVE" |
| 4 | `run_external_review.py run` | "run_external_review.py run --kind principal --epic-dir demo_epic --base HEAD^ --cli codex" executes against the primary source checkout | the primary review exits with code 0, collects prechecks and prompts strictly from "<sha>", records Round 1 bound to "<sha>" in "<source>/.devtool/epic/demo_epic/principal_review.md", writes live chunks during execution under "<source>/build/reviews/", rejects the concurrent same-target "run" with exit code 2 while serializing "record-decision" without clobbering "principal_review.md", and removes ".worktrees/demo_epic-review-<pid>" on completion |
| 5 | `run_external_review.py run --kind principal --epic-dir demo_epic --base main --cli claude` | "run_external_review.py run --kind principal --epic-dir demo_epic --base main --cli claude" runs with a fake "claude" binary capturing its stdin prompt | the command exits with code 0, stderr contains "auto-derived pre-epic base" with C0's short SHA, and the captured prompt contains a non-empty epic diff against C0 rather than an empty diff |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

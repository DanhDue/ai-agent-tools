# Manual Smoke Walkthrough Checklist: Obs Batch3 Code Fixes

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | run_task_checks.py records a verification row whose command prints a path containing that profile folder name | the saved evidence JSON masks the profile folder name to <profile> inside output_tail while output_sha256 equals the SHA-256 of the raw command output bytes |
| 2 | CLI / Workspace Root | run_external_review.py builds the Round 2 prompt and collects pre-check Needs for tasks containing MEASURE or unexecuted RED-only rows | the Round 2 prompt retains the Round 1 findings table and decisions, prints a warning, includes the git diff command, and records Scope: full (diff over the limit) |
| 3 | CLI / Workspace Root | agy_dispatch builds the launch environment for a headless Claude worker and writes dispatch log headers and chunks containing a synthetic host profile name | CLAUDE_CODE_DISABLE_AUTO_MEMORY is forced to "1" regardless of D3NEXUS_PAGER_GUARD and build_dispatch_argv preserves existing headless_flags untouched |
| 4 | CLI / Workspace Root | the WebSocket message arrives at server.cjs | the server appends a JSON line containing choice="alpha" to the session events file |
| 5 | CLI / Workspace Root | evaluate_done_gate checks Condition 5 with unchanged RED rows | Condition 5 passes when no intervening commit touched Allowed files and rejects a modify-then-revert sequence on an Allowed file |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

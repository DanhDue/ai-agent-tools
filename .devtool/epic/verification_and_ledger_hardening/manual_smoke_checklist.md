# Manual Smoke Walkthrough Checklist: Verification And Ledger Hardening

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | "proof_revert.compute_revert_set" runs for the repository and base ref "main" | "plan.revert_paths" equals ("src/app.py",) |
| 2 | CLI / Workspace Root | "run_external_review.status_lines" and "run_external_review.blocking_changes" run for the repository | "status_lines" returns [] |
| 3 | CLI / Workspace Root | both documents are read and checked with "check_document.py" | "check_document.py" exits with code 0 |
| 4 | CLI / Workspace Root | "resume_context.check_gate_approval", "back_pressure.awaiting_epics", and "check_tasks.parse_gate_ledger_entries" evaluate the repository | "check_gate_approval(root, 'alpha', 4)" returns None and "check_gate_approval(root, 'beta', 4)" returns the entry at "2026-12-14T10:00:00Z" |
| 5 | CLI / Workspace Root | "_host_heavy_semaphore.resolve_host_load_gate" runs on the marker alone, on {**marker, "D3NEXUS_HOST_MEMORY_GATE": "4"}, and on {**marker, "D3NEXUS_HOST_LOAD_MAX": "1.25"} | for the marker alone it returns None |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

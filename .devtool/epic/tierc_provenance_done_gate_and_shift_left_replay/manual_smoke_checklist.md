# Manual Smoke Walkthrough Checklist: Tierc Provenance Done Gate And Shift Left Replay

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `check_task_contract.py --design` | "check_task_contract.py --design" executes on the temporary repository | the validator exits 0 with 0 problems after running "result_reports.is_valid_integration_provenance" on every derived classname, and the post-run ".devtool/state/" snapshot matches the pre-run snapshot byte-for-byte |
| 2 | CLI / Workspace Root | "run_task_checks.py" ("red", "measure", "verify", "status") and "audit_epic.py" execute on (a) and (b) | "evaluate_done_gate" returns 0 problems for both: (a) passes Condition 5 across the ".devtool/"-only ancestor commit, and (b) passes Condition 4 with "patch_id is None", Condition 8 binding "raw.json" to measure and "summary.md" to verify, and "audit_epic.py" cleanly |
| 3 | `package_epic.py --check-only` | "package_epic.py --check-only", "package_epic.py --revise --reason 'SE-01'", and "sync_task_status.py render" execute | "--check-only" exits 0 without modifying "handoff.md", "--revise" preserves "Stage 3: Executing Wave 1" in the heartbeat, and the rendered mirror keeps "`routers[action](call)`" verbatim |
| 4 | `uv --directory apps/worker` | "resolve_task_quality_plan.py" resolves the task's Allowed files | out-of-wrapper paths are rewritten as "../../scripts/quality/tool.py" via "posixpath.relpath", and the resolved plan emits task-scoped "security", source-audit, "contract_map", and "pr_impact" entries |
| 5 | `replay_task_text.py --run-rows` | "replay_task_text.py --run-rows" and "check_epic_readiness.py --replay" execute | the "Run:" command executes after RED and before GREEN, both commands exit 0, and ".devtool/epic/demo/replay_proof.json" records the current HEAD "base_commit" and task list |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

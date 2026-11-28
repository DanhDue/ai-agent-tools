# Manual Smoke Walkthrough Checklist: Gate4 Fast Path And Host Semaphore

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | all 4 heavy workers launch simultaneously alongside a non-heavy static check ("lint") | the recorded maximum concurrent heavy-worker count never exceeds 2 and all 4 heavy workers complete with exit code 0 |
| 2 | `estimate_heartbeat.py --epic-dir <slug> --wave 1 --json` | check-quality.schema.json, validate_quality_contract.py, all 6 "*-quality.schema.json" schemas, all 6 "validate_*_quality.py" validators, is_heavy_capability("architecture", repo_python_manifest), and "estimate_heartbeat.py --epic-dir <slug> --wave 1 --json" execute | registry and all 6 stack validators return status "PASS" with 0 findings, is_heavy_capability("architecture", repo_python_manifest) returns True so concurrent "architecture" runs acquire host slots, and estimate_heartbeat.py with default parallel_slots=2 reports estimated_sec equal to 5 + max(25 + 4*5, 25 + 4*5) = 50 seconds instead of the linear sum 95 seconds |
| 3 | CLI / Workspace Root | resume_context.py::sync_window_title() runs against the "-slot-1" worktree and a fake review CLI mutates only "window.title" to "Updated By Hook" during run_external_review.py | the "-slot-1/.vscode/settings.json" file remains byte-for-byte unchanged |
| 4 | `verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute` | lifecycle_runner.py::step_cross_model_review() commits only ".devtool/epic/<slug>/review_results.md" at SHA_2 with triage action "AUTO_PASS_CLEAN" | --rebind-if-code-unchanged rejects any receipt where gate4_complete is False (e.g. provider PASS followed by integration/BDD failure), and once gate4_complete is True, step_cross_model_review() verifies review_results.md and audit_epic.py, re-binds gate4_receipt.json repository_sha to SHA_2 (preserving verified_code_sha=SHA_1), invokes run_gate4() 0 additional times, and transitions state to "awaiting_finish" |
| 5 | `scripts/verify.sh` | check_document.py, test_lifecycle_document_contract.py, word/byte cap assertions, verify.sh §8 reachability, and confidentiality scans execute | "_host_heavy_semaphore.py" is reachable from tracked documentation, contradictory "After every fix a fresh gate4-verifier reruns Gate 4 in full" prose is absent from cross-model-review/SKILL.md, dev-lifecycle/SKILL.md stays <= 2500 words, and all 4 GFHS test suites are registered under Section 28 of scripts/verify.sh |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

# Manual Smoke Walkthrough Checklist: Merged Red Team Review Consolidation

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `dev_config.py status --json` | "persona_config.resolve_review_config", "dev_config.py status --json", and "dev_config.py review" run | "limits.max_principal_review_passes" equals 2 and "limits.max_cross_model_review_passes" equals 2 with source "kit" |
| 2 | `run_external_review.py run --kind principal --epic-dir demo --base main --auto-quota` | "run_external_review.py run --kind principal --epic-dir demo --base main --auto-quota" and "run_external_review.py run --kind code --epic-dir demo --base main --auto-quota --no-receipt-check" run | the Stage 2 principal round selects "codex" (first provider outside design family "anthropic") without invoking "claude" and records "- **Family**: openai" and "- **Skipped**:" naming "claude" as same-family deferred in "principal_review.md" |
| 3 | `run_external_review.py run --kind principal --epic-dir demo --base main --cli codex` | "run_external_review.py run --kind principal --epic-dir demo --base main --cli codex" and "run_external_review.py run --kind code --epic-dir demo --base main --cli codex --no-receipt-check" execute | both rendered prompts place "## Phase A — Red-Team / Adversarial Critique" ahead of "## Phase B — Contract, Dynamic Probing & Traceability Audit" |
| 4 | `resume_context.py --gate 2 --epic demo --by full-auto --approved '[FULL-AUTO] Gate 2 ready'` | "resume_context.py --gate 2 --epic demo --by full-auto --approved '[FULL-AUTO] Gate 2 ready'" runs, a minor-only "review_results.md" round sweeps via "LifecycleRunner._apply_code_fixes" and "LifecycleRunner._record_review_decisions", and "LifecycleRunner._complete_post_review_gate4" executes with a current Gate 4 receipt | "resume_context.py --gate 2" exits with code 0 and records Gate 2 in ".devtool/GATE_LEDGER.md" |
| 5 | `audit_epic.py --epic-dir demo --base main` | "audit_epic.py --epic-dir demo --base main" runs | it exits with code 0, prints section "### Red-Team Review" containing "position=concerns" and "strongest objection: Shared cache eviction is coarse-grained." |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

# Manual Smoke Walkthrough Checklist: Lean Factory Workflow Hardening

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | "needs_task_review" evaluates a "standard" task modifying ["scripts/a.py", "scripts/b.py", "README.md", "CHANGELOG.md"] with labels ["cli", "acceptance"] "needs_task_review" evaluates a "standard" task modifying ["scripts/a.py"] with label "security" or modifying ["scripts/a.py", "scripts/b.py", "skills/dev-config/SKILL.md"] under that charter | "count_non_test_production_modules" returns ["scripts/a.py", "scripts/b.py"] and "needs_task_review" returns False "needs_task_review" returns True in both cases |
| 2 | `run_external_review.py run` | the runner constructs and invokes the "run_external_review.py run" subprocess commands | both captured argv lists pass "--idle-timeout" followed by "1800.0" (and preserve custom values above 1800.0 such as "2400.0") |
| 3 | `project_charter.py init --repo <repo>` | "project_charter.py init --repo <repo>" runs on each repository | each repository receives ".agents/config/charter.json" with "tier" equal to "client-production", "parse_charter" succeeds, and every emitted glob in "load_bearing_paths" matches at least one tracked file in that repository |
| 4 | `scripts/doctor.py --repo <repo> --base main` | "scripts/doctor.py --repo <repo> --base main" and "scripts/doctor.py --repo <repo> --base main --json" run | both invocations finish in under 2.0 seconds with exit code 0 |
| 5 | `scripts/tune_lifecycle.py --repo <repo> --epics 4 --drift-threshold 3` | "scripts/tune_lifecycle.py --repo <repo> --epics 4 --drift-threshold 3" runs | the command exits with code 0, leaves "git status --porcelain -uall" completely empty, lists "scripts/hot_engine.py" with epic touch count 3 under Comprehension Drift, reports "avg_code_rounds" <= 2.0 and "unbacked_oppose_rate" equal to 0.0, and ends with "TUNE: status=attention epics_analyzed=4 drift_hotspots=1" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

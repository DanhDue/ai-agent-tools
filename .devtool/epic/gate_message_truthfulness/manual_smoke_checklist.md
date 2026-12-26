# Manual Smoke Walkthrough Checklist: Gate Message Truthfulness

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `check_epic_readiness.py demo` | "check_epic_readiness.py demo" runs | it exits 1, the line "R1 FAIL check_task_contract.py --design:" continues with "3 problems; first: " and the first problem line that the design check prints, the warning stands only on a line "R1 WARN", and the command behind "all: " exits 1 in the repository root and prints "Result: 3 problems — FAIL" |
| 2 | CLI / Workspace Root | the gate runs with "--profile epic --execute --compact" | the line "GATE_BLOCKED: rust-core:coverage" is followed by "  skipped_after_failure: clippy", and the output contains "E0432" nowhere |
| 3 | CLI / Workspace Root | "evaluate_provider_quota" judges it | the answer is False with "quota: 5H=100.0%, 7D=0.0%, status=EXHAUSTED, 7D resets=2026-12-27 06:00 (1d 6h)" |
| 4 | `dev_config.py review --epic demo` | "dev_config.py review --epic demo" runs with and without "--json" | the text holds the line "Cross-family review eligible:" with the design family "anthropic" and without "claude", the line "Excluded families: anthropic (HLD Design model claude-opus-5-6)", and a line for code reviews that also names "google" with "programmer binding" and leaves out "agy", and the JSON holds the same families and sources |
| 5 | `run_external_review.py check --epic-dir demo` | "rounds_in" splits the text and "run_external_review.py check --epic-dir demo" runs | the second round holds no line of the section, and the command exits 0 |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

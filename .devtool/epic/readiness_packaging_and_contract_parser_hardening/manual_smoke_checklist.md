# Manual Smoke Walkthrough Checklist: Readiness Packaging And Contract Parser Hardening

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `uv run ruff check` | "task_contract.program_of()" and "check_task_contract.py --design" execute on the temporary repository | "program_of('test -z \"$(git status --porcelain)\"', root)" returns None while "program_of('python3 scripts/tool.py', root)" returns "scripts/tool.py", "check_task_contract.py --design" exits 0 with 0 problems, and the post-run ".devtool/state/" snapshot matches the pre-run snapshot byte-for-byte |
| 2 | `package_epic.py <epic_dir>` | "package_epic.py <epic_dir>" runs followed by "check_epic_readiness.py <epic_dir>" and "resume_context.py --emit-prompt implement --epic <slug>" | the HLD Status is updated to "Packaged (<YYYY-MM-DD>) — queued behind alpha_epic", "check_epic_readiness.py" exits 0 with "R7 PASS", "handoff.md" contains "sync_task_status.py promote", and "--emit-prompt implement" output contains "sync_task_status.py promote" |
| 3 | `cargo test -p api --test api_flow` | "check_task_contract.py --design --hld <hld> --tasks <task>" executes | the validator exits 0 with "Result: 0 problems — PASS" and reports 0 missing downstream caller errors |
| 4 | `check_epic_readiness.py demo --baseline` | "check_epic_readiness.py demo --baseline" executes | R6 parses "tests/integration/" without backticks and reports "R6 PASS", and R8 executes the baseline row (not skipped as dirty tree) with "CARGO_BUILD_JOBS" populated from the worker environment and reports "R8 PASS" |
| 5 | `scripts/verify.sh` | Section "57" entries in "scripts/verify.sh" are inspected and the full readiness -> package_epic -> post-packaging readiness -> dispatch --print-env workflow runs | Section "57" lists all five "tests/test_rpcph_*_integration.py" files on disk, readiness and packaging both exit 0 with R7 PASS, and "dispatch --print-env" exits 0 returning valid JSON containing "CARGO_BUILD_JOBS" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

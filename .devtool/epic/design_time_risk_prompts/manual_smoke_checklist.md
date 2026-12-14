# Manual Smoke Walkthrough Checklist: Design Time Risk Prompts

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | `check_document.py --require-toc --require-spec-sections spec.md` | "check_document.py --require-toc --require-spec-sections spec.md" runs | it exits with code 0 and prints no line containing "missing section" |
| 2 | `check_epic_readiness.py demo` | "check_epic_readiness.py demo" runs | it exits with code 0 and stdout contains the line "R9 PASS" |
| 3 | `check_epic_readiness.py demo` | "check_epic_readiness.py demo" runs | it exits with code 0 and stdout contains the line "R9 WARN unpinned: src/fmt.py" |
| 4 | Web Preview UI | the template "skills/principal-review/references/principal-review-prompt.md" is rendered with that value | the rendered prompt contains the line "DESIGN_RISKS: kind=feature design_model=claude-opus-5-5 lcd=3 oracle=n/a unpinned=n/a" |
| 5 | `dev_config.py models --json` | "dev_config.py models --json", "dev_config.py review" and "dev_config.py status --json" run | the "models" entry "claude-opus" has "family" equal to "anthropic", "codex-gpt" has "openai" and "argon" has "google" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

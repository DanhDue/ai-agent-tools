# Cross-Model Review: readiness_packaging_and_contract_parser_hardening

## Round 1

- **Date**: 2026-12-21T16:51:10Z
- **SHA**: bef32b13accb111475582d07f3ea13f24ce2d9a3
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Skipped**: agy: deferred (shares excluded family 'google')
- **Position**: concerns
- **Strongest-Objection**: The new validators can approve missing dependency and test coverage while rejecting valid contracts.
- **Raw log**: `build/reviews/readiness_packaging_and_contract_parser_hardening_code_round1_bef32b1.raw.log`

### Red-Team Top-3 Risks

1. Script arguments disappear from grounding and dependency checks.
2. Coverage checks credit tests that commands do not execute.
3. Valid CLI commands and requirement mappings fail readiness.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-implementation/resources/scripts/check_task_contract.py:929 | Inline-code filtering continues after the script filename: `python3 scripts/runner.py -c configs/later.yaml` loses the configuration path. Probing confirmed this also suppresses the corresponding wave-order failure. Proposed: interpret `-c`/`-e` only within the interpreter-option prefix; preserve script arguments and add regression coverage. | fixed in 201a3810 |
| 2 | Important | skills/dev-implementation/resources/scripts/check_task_contract.py:1831 | Cargo matching unconditionally adds conventional test paths alongside explicit targets. With `autotests = false` and `[[test]] name = "flow", path = "it/flow.rs"`, it incorrectly credits `tests/flow.rs` as executed. Proposed: respect automatic-target settings and explicit target mappings; add a negative custom-target test. | fixed in 201a3810 |
| 3 | Important | skills/dev-implementation/resources/scripts/check_task_contract.py:4419 | R6 coverage checking returns immediately when no results token starts with a declared root. Probing roots `tests/integration/`, a TIER-C integration test, and results running only `tests/unit/test_a.py` produced zero problems. Proposed: evaluate every scoped TIER-C target even when results have no overlap, and test this rejection. | fixed in 201a3810 |
| 4 | Important | skills/dev-implementation/resources/scripts/check_task_contract.py:1444 | Option values are mistaken for subcommands. Argparse accepts `dev_config.py --project-root dispatch status --json`, but the validator enters the `dispatch` parser at the directory value and rejects `--json`. Proposed: model option arity and consume values before recognizing subcommands. | fixed in 201a3810 |
| 5 | Important | skills/dev-implementation/resources/scripts/check_epic_readiness.py:784 | Requirement mapping checks only the last scenario/task column. A `Requirement \| Scenario \| Task` row containing `AC-01 \| DEMO-HP-01 \|` incorrectly emits R6 FAIL. Proposed: accept a populated mapping in any scenario/task column and test both column orders. | fixed in 201a3810 |

Raw output:

```text
Position: concerns
Strongest-Objection: The new validators can approve missing dependency and test coverage while rejecting valid contracts.
Verdict: CHANGES REQUIRED
```

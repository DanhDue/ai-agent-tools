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

## Round 2

- **Date**: 2026-12-21T17:03:51Z
- **SHA**: 56002ecdf0254e7f3edd5edb9a59e400538aef15
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Skipped**: agy: deferred (shares excluded family 'google')
- **Scope**: delta from round 1 (bef32b1)
- **Position**: concerns
- **Strongest-Objection**: The revisions still credit unexecuted tests and accept invalid CLI commands while rejecting valid verification commands.
- **Raw log**: `build/reviews/readiness_packaging_and_contract_parser_hardening_code_round2_56002ec.raw.log`

### Red-Team Top-3 Risks

1. Cargo caller coverage remains falsely satisfied.
2. Option-value handling hides unknown CLI flags.
3. Inline-code and results parsing reject valid commands.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-implementation/resources/scripts/check_task_contract.py:1895 | [INCOMPLETE_FIX] With autotests=false and flow mapped to it/flow.rs, cargo test --test flow still credits tests/flow.rs because omitting -p activates the unconditional fallback. Named wildcard selectors also credit overridden conventional targets when autotests=true. Proposed: apply manifest exclusions to unnamed-package and wildcard matching; add negative coverage for both. | fixed in f4223e55 |
| 2 | Important | skills/dev-implementation/resources/scripts/check_task_contract.py:1483 | [NEW_REGRESSION] Blindly consuming option values hides unknown flags: dev_config.py --project-root --invented status --json produces no validator problem, whereas the previous revision detected --invented and argparse rejects the command. This violates Task 01’s unknown-flag contract. Proposed: distinguish option tokens from consumable values using argparse semantics. | fixed in f4223e55 |
| 3 | Important | skills/dev-implementation/resources/scripts/check_task_contract.py:932 | [NEW_REGRESSION] Interpreter-option values prematurely end inline-code filtering. Valid commands such as python3 -W ignore -c "print('a/b/c')" now extract the payload as a filesystem path, causing grounding failures; the previous revision excluded it. The same occurs with -X dev and bash -o pipefail. Proposed: consume interpreter-option operands before determining the script boundary. | fixed in f4223e55 |
| 4 | Important | skills/dev-implementation/resources/scripts/check_task_contract.py:4485 | [NEW_REGRESSION] R6 mistakes output-option values for test operands. With a scoped TIER-C file, python3 -m pytest --junitxml build/out.xml triggers an uncovered-file failure, while the equivalent --junitxml=build/out.xml retains the accepted no-explicit-target behavior. Proposed: exclude output/configuration option values when deciding whether results name test targets. | fixed in f4223e55 |

Raw output:

```text
Position: concerns
Strongest-Objection: The revisions still credit unexecuted tests and accept invalid CLI commands while rejecting valid verification commands.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-21T19:53:51Z
- **SHA**: 3e71d8a6da5f1a7bd3b7e1994f80e50453c3be3f
- **Base**: main
- **CLI**: agy
- **Profile**: lixitet
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: PASS
- **Family**: google (same-family)
- **Scope**: convergence from round 2 (56002ec)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/readiness_packaging_and_contract_parser_hardening_code_round3_3e71d8a.raw.log`

### Red-Team Top-3 Risks

1. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Position: approve
Strongest-Objection: none
Verdict: PASS
```

# Principal Review: gate_parity_round2

## Round 1

- **Date**: 2026-12-25T02:38:45Z
- **SHA**: 70106680a23e44b590f7c3460af75c4c760d541b
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Position**: oppose
- **Strongest-Objection**: The public rebind command can promote a pre-review receipt to final Gate 4 certification without verifying that any review occurred.
- **Raw log**: `build/reviews/gate_parity_round2_principal_round1_7010668.raw.log`

### Red-Team Top-3 Risks

1. A metadata-only commit can obtain `gate4_complete: true` without a review or audit.
2. An unrelated passing command containing `--repeat-each=3` can falsely satisfy the Playwright stability rule.
3. Concurrent worktrees can duplicate base-gate runs and overwrite newer stored results.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | `.devtool/epic/gate_parity_round2/gate_parity_round2.md:Least-Confident Decisions / LCD-3 (lines 196-200)` | The assumption that every rebind path checks the review and audit is false: Task 03 explicitly leaves review validation outside the rebind, while the public CLI calls `rebind_gate4_receipt_if_code_unchanged` directly (`skills/quality_check/resources/scripts/verify_polyglot_registry.py:4607-4633`) and final consumers trust `gate4_complete` (`skills/dev-implementation/resources/scripts/sync_task_status.py:1809-1814`; `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py:745-757`). Proposed: keep the generic rebind restricted to receipts already marked `gate4_complete`, and add a separate `--finalize-pre-review --epic-dir` path that validates `run_external_review.py check` and `audit_epic.py --require-proof` itself before promotion; revise GPR-HP-03, GPR-ST-03, and GPR-AR-03 to prove direct promotion is refused. | fixed in 22feb928 |
| 2 | Important | `.devtool/epic/gate_parity_round2/task_04_task_list_checks.md:Decisions Already Made / when it counts as repeated (lines 127-129)` | The contract treats any non-Playwright command without a spec-looking argument as covering every spec, so a passing unrelated row such as `echo --repeat-each=3` satisfies the rule without running Playwright. Proposed: accept only direct `playwright test` commands or explicitly recognized wrappers whose implementation or registry contract proves Playwright invocation and argument forwarding; add rejection scenarios for unrelated commands, wrappers that consume the flag without invoking Playwright, and wrappers without an explicit spec filter. | fixed in 22feb928 |
| 3 | Important | `.devtool/epic/gate_parity_round2/task_01_base_gate.md:Decisions Already Made / key and store and run_gate (lines 124-131)` | The git-common shared store has atomic replacement but no lock or single-flight protocol, so concurrent worktrees can both observe a miss, run the full profile, and overwrite each other, violating the promised once-per-code-state behavior. The selected helper only performs atomic replacement (`skills/quality_check/resources/scripts/verify_polyglot_registry.py:302-324`), while the repository’s existing shared cache uses `fcntl.flock` (`skills/quality_check/resources/scripts/_capability_cache.py:267-276`). Proposed: lock the shared base-gate store across check, re-read, run, and write; define force and landing ordering under that lock; add concurrent linked-worktree tests for run/run, run/force, and run/land. | fixed in 22feb928 |

Raw output:

```text
Position: oppose
Strongest-Objection: The public rebind command can promote a pre-review receipt to final Gate 4 certification without verifying that any review occurred.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-25T03:10:12Z
- **SHA**: 365762ad278b9cca0c6145013b290e5743f0ecdc
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Scope**: delta from round 1 (7010668)
- **Position**: concerns
- **Strongest-Objection**: The Playwright parser still accepts arbitrary scripts that merely receive “playwright test” as inert arguments.
- **Raw log**: `build/reviews/gate_parity_round2_principal_round2_365762a.raw.log`

### Red-Team Top-3 Risks

1. A non-Playwright command can satisfy the three-repeat gate without executing Playwright.
2. none
3. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/gate_parity_round2/task_04_task_list_checks.md:Decisions Already Made, lines 133-134 | The Round 1 fix remains incomplete: `_playwright_filters` permits any interpreter or script file and then searches its arguments for adjacent `playwright test` tokens. A read-only probe using the named parsing helpers showed that both `python3 scripts/smoke.py --label playwright test tests/e2e/a.spec.ts --repeat-each=3` and `python3 -c 'print(1)' playwright test tests/e2e/a.spec.ts --repeat-each=3` satisfy this contract without running Playwright, contrary to HLD goal 5 and GPR-FR-13. Proposed: accept direct Playwright/package-runner commands, and accept script wrappers only through an explicit forwarding boundary grounded in the wrapper contract, such as `run_playwright_harness.py --test-cmd <playwright command>`; remove generic interpreter/script acceptance and add both false-positive commands to GPR-FR-13. | fixed in e61727ff |

Raw output:

```text
Position: concerns
Strongest-Objection: The Playwright parser still accepts arbitrary scripts that merely receive “playwright test” as inert arguments.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-25T03:18:18Z
- **SHA**: df46f77bd81909015e9b851f8ee05fa8cbbf2250
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Scope**: convergence from round 2 (365762a)
- **Position**: concerns
- **Strongest-Objection**: The package-runner parser can still mistake an npm option value for the Playwright executable.
- **Raw log**: `build/reviews/gate_parity_round2_principal_round3_df46f77.raw.log`

### Red-Team Top-3 Risks

1. An unrelated `npm test` row can satisfy the Playwright repeat gate.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/gate_parity_round2/task_04_task_list_checks.md:Decisions Already Made / _playwright_args, lines 135-140 | The Round 2 fix remains incomplete: the package-runner branch skips every option but consumes following values only for a small allowlist, so `npm --userconfig playwright test tests/e2e/a.spec.ts --repeat-each=3` is recognized as Playwright even though `playwright` is the value of npm’s `--userconfig` option and npm runs its `test` script. Proposed: use runner-specific option arity and reject unknown pre-command options rather than skipping them; add this command to GPR-FR-13 as a rejected row. | fixed in 9a55dcd6 |

Raw output:

```text
Position: concerns
Strongest-Objection: The package-runner parser can still mistake an npm option value for the Playwright executable.
Verdict: CHANGES REQUIRED
```

## Round 4

- **Date**: 2026-12-25T04:38:04Z
- **SHA**: 5ffc0f30bd40de8443c4775747a322b8d329f7d1
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: gpt-5.6-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: openai
- **Kind**: principal
- **Scope**: convergence from round 3 (df46f77)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/gate_parity_round2_principal_round4_5ffc0f3.raw.log`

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

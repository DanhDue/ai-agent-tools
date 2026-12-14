# Cross-Model Review: design_time_risk_prompts

## Round 1

- **Date**: 2026-12-14T03:30:51Z
- **SHA**: b3b39c865d87fd39b002f25ab3f0e8466e453cd4
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Raw log**: `build/reviews/design_time_risk_prompts_code_round1_b3b39c8.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-implementation/resources/scripts/critic_review.py:147 | A fenced `## Kanban Tasks Breakdown` example causes real architecture prose following the fence to be excluded from the design fingerprint. A probe changed that prose without changing the fingerprint, allowing stale design-pass reuse. Proposed: exclude only the actual Markdown section and add a regression test. | fixed in 9864c61c |
| 2 | Important | skills/dev-implementation/resources/scripts/design_risks.py:73 | Metadata parsing reads fenced examples. Prepending a fenced `Change kind: feature` to a refactor HLD without an oracle changed the probe from FAIL to PASS with `oracle=n/a`. Proposed: ignore fenced and commented content when parsing metadata and risk sections; test example-versus-declaration cases. | fixed in 9864c61c |
| 3 | Important | skills/dev-implementation/resources/scripts/run_external_review.py:4770 | `--cli agy --profile poolB` replaces an explicitly allocated `agy:poolA` candidate with `poolB`. The probe confirmed selection of an account outside `critic_priority`. Proposed: filter explicit candidates by profile instead of replacing their pinned profile; reject unallocated accounts and test both targets. | fixed in 1f67094b |
| 4 | Important | skills/dev-implementation/references/critic-review-prompt.md:9 | The critic prompt omits the spec’s explicit prohibitions on running tests, linters, builds or gates and reporting style objections. Read-only instructions do not prohibit those checks. It also weakens the specified durable-objection threshold for `oppose`, which triggers a Full Auto halt. Proposed: restore these instructions and assert them in both rendered prompts. | fixed in e505d6a0 |
| 5 | Minor | skills/principal-review/references/principal-review-prompt.md:39 | The LCD paragraph checks false assumptions but omits the required checks for missing Verification coverage and missing Stop conditions or rollback. Proposed: add both checks and strengthen the consumer test beyond checking paragraph presence. | fixed in e505d6a0 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-14T04:32:39Z
- **SHA**: a5740e4aac520286e689ba0883111ec1f14dc712
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Scope**: delta from round 1 (b3b39c8)
- **Raw log**: `build/reviews/design_time_risk_prompts_code_round2_a5740e4.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Verdict: PASS
```

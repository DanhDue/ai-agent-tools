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

## Round 3

- **Date**: 2026-12-14T05:37:13Z
- **SHA**: 972f43e9de732a0cf8b401ae480d07040b292940
- **Base**: main
- **CLI**: agy
- **Profile**: khangatuaon248
- **Model**: gemini-4-neon-xhigh
- **Thinking**: xhigh
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Raw log**: `build/reviews/design_time_risk_prompts_code_round3_972f43e.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/resume_context.py:1994-2000 | `_design_pass_refusal` searches `root` and `primary_root` before `worktree_root`, so when `.devtool/epic/<slug>/` already exists in the primary checkout (e.g., from a committed Stage 1 spec on `main`), `--gate 2 --by full-auto` from a linked worktree evaluates the primary checkout instead of the worktree, rejecting valid worktree design-critic records and allowing a stale primary-checkout outcome to bypass an unresolved `oppose` in the worktree. Proposed: Order `roots = [*([worktree_root] if worktree_root else []), root, primary_root]` and fall back to `(worktree_root or root, epic_slug)` in `_design_pass_refusal`, and add a linked-worktree regression test in `tests/test_dtrp_full_auto_design_pass_integration.py` covering both a valid worktree record and an unresolved worktree `oppose`. | fixed in e7385479 |
| 2 | Important | skills/dev-implementation/resources/scripts/run_external_review.py:4874-4901 | `_critic_walk` passes `args` directly into `_run_with_candidate_exhaustion` (which mutates `args.thinking_level`, `args.cli`, and `args.model`) and feeds `args.thinking_level` back into `probe` for the next candidate, so a failover from one critic provider to the next overrides the second provider's configured effort/thinking level with the first provider's resolved level. Proposed: Capture `requested_thinking = args.thinking_level` before the candidate loop, build a per-candidate `argparse.Namespace(**vars(args))` (with `thinking_level=requested_thinking`) for `_run_with_candidate_exhaustion` and `probe`, and add a failover effort test in `tests/test_dtrp_critic_run_integration.py`. | fixed in ca149dc1 |
| 3 | Important | skills/dev-implementation/resources/scripts/design_risks.py:73-100 | `prose_flags` uses `cbt.FENCE` (`^\s*(`{3,}\|~{3,})\s*(\S*)`), so an inline triple-backtick code span at the start of a line or a 4-space indented fence marker opens an unclosed fence that swallows the rest of the HLD, breaking `parse_lcds` (false R9 failures) and `critic_review.design_fingerprint` (failing to strip `## Kanban Tasks Breakdown`). Proposed: Match CommonMark fences (`re.compile(r"^ {0,3}(`{3,}\|~{3,})(.*)$")`) in `prose_flags`, refuse to open a backtick fence when `` "`" in marker.group(2) `` (matching `check_document.spec_sections`), and add unit tests in `tests/test_dtrp_design_risks_unit.py` and `tests/test_dtrp_critic_record_integration.py`. | fixed in 7928023c |
| 4 | Minor | skills/dev-implementation/resources/scripts/critic_review.py:440-449 | `_design_pass_line` prints `— overruled by Role 1.0` whenever `overrule["words"]` is non-blank without checking `record["position"] == "oppose"` and `overrule.get("design_sha") == record["design_sha"]`, inconsistent with `resume_context._overrule_covers` and `run_external_review._overrule_words`. Proposed: Check `record["position"] == "oppose"` and `overrule.get("design_sha") == record["design_sha"]` in `_design_pass_line` before appending the overrule suffix. | fixed in a67feedf |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 4

- **Date**: 2026-12-14T06:17:44Z
- **SHA**: f57a1e9f8fa46bc8c793a93a436397521c43ffd6
- **Base**: main
- **CLI**: agy
- **Profile**: khangatuaon248
- **Model**: gemini-4-neon-xhigh
- **Thinking**: xhigh
- **Status**: completed
- **Verdict**: PASS
- **Scope**: convergence from round 3 (972f43e)
- **Raw log**: `build/reviews/design_time_risk_prompts_code_round4_f57a1e9.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Verdict: PASS
```

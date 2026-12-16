# Cross-Model Review: merged_red_team_review_consolidation

## Round 1

- **Date**: 2026-12-16T07:51:19Z
- **SHA**: d39299dbe17c9eb832b7362869b110210acc3702
- **Base**: main
- **CLI**: agy
- **Profile**: trananh
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Skipped**: agy/brother: SKIPPED (quota: claude5h=0.0%, status=ACTIVE); agy/duedd: SKIPPED (status:INELIGIBLE); agy/hau: SKIPPED (status:INELIGIBLE); agy/tess: SKIPPED (status:INELIGIBLE); agy/d3molt: SKIPPED (status:INELIGIBLE); agy/khe: SKIPPED (disabled); agy/mommy: SKIPPED (disabled); agy/thau03880: SKIPPED (disabled)
- **Position**: concerns
- **Strongest-Objection**: The governance reference that CRITICAL_RULES §6 points to for Auto-Triage still prescribes a 3-round funnel that auto-passes leftover Important findings, which directly contradicts the new 2-round MAX_ROUNDS_BLOCKERS_REMAINING contract that agents are meant to follow.
- **Raw log**: `build/reviews/merged_red_team_review_consolidation_code_round1_d39299d.raw.log`

### Red-Team Top-3 Risks

1. Agents following the outdated governance-checklists.md can expect a Round 3 and treat leftover Important findings as auto-passable, even though triage now halts.
2. A strict Position parse turns common answers like "Position: concerns — reason" into exit 2, which throws away a paid review round and stops the run.
3. The runner's `--provider-priority` override and the audit's `review.provider_priority` can work out different excluded families, which affects the same-family-review flag.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-lifecycle/references/governance-checklists.md:§1.1–§1.2 | Still documents `max_rounds = 3`, AUTO_FIX_ELIGIBLE for Rounds 1–2, five halt criteria, and AUTO_PASS_FINAL_SWEEP at Round 3 with Important findings; this contradicts CRITICAL_RULES §6 (default 2, MAX_ROUNDS_BLOCKERS_REMAINING, REVIEW_OPPOSE_CRITICAL), which links here. Proposed: Rewrite §1.1/§1.2 for the 2-round funnel (Round 1 full, Round 2 delta plus Rule 4 symmetry), list all seven halt criteria, replace the AUTO_PASS_FINAL_SWEEP text with the MAX_ROUNDS_BLOCKERS_REMAINING halt and the armed +1 Arbiter pass, and add a docs-contract assertion for this file. | fixed in b6ba620 |
| 2 | Minor | skills/dev-implementation/resources/scripts/run_external_review.py:parse_merged_verdict | An explicit Position followed by a dash or semicolon explanation ("concerns — …") is classified unparseable_verdict (exit 2, no candidate rotation). Proposed: Also strip a trailing ` — …`, ` - …` or `; …` clause before validating the token. | fixed in b6ba620 |
| 3 | Minor | skills/dev-implementation/resources/scripts/run_external_review.py:parse_merged_verdict | When approve is upgraded to concerns because of blocking findings, an explicit "Strongest-Objection: none" is kept. Proposed: After the upgrade, fall back to the highest-severity finding's location and problem. | fixed in b6ba620 |
| 4 | Minor | skills/dev-implementation/resources/scripts/run_external_review.py:L9-L21 | The module usage docstring still lists `run --kind critic`, `critic-eligibility` and `critic-decision` as active commands. Proposed: Mark them as retired under ADR 0002 and add `review-report`. | fixed in b6ba620 |
| 5 | Minor | scripts/resume_context.py:_design_pass_refusal | Unused after the Gate 2 stamp simplification. Proposed: Remove it, or document it as kept for historical reports. | fixed in b6ba620 |
| 6 | Minor | skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:_critic_unanswered_tree | Leftover attribute after `_run_critic_step` was retired. Proposed: Remove it. | fixed in b6ba620 |
| 7 | Minor | docs/lifecycles.en.md:L148-L158 | Still describes the 3-round funnel and AUTO_PASS_FINAL_SWEEP. Proposed: Update it to the 2-round Merged Red-Team funnel. | fixed in b6ba620 |
| 8 | Minor | skills/check-tasks/resources/scripts/check_tasks.py:L3701,L3885 | The display falls back to max_rounds 3. Proposed: Use 2 to match the new kit default. | fixed in b6ba620 |

Raw output:

```text
  - `Position: concerns — see below`
Position: concerns
Strongest-Objection: The governance reference that CRITICAL_RULES §6 points to for Auto-Triage still prescribes a 3-round funnel that auto-passes leftover Important findings, which directly contradicts the new 2-round MAX_ROUNDS_BLOCKERS_REMAINING contract that agents are meant to follow.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-16T08:17:18Z
- **SHA**: e90d3de3999cbd18b5b8b6993e37d2c2a99ebac1
- **Base**: main
- **CLI**: agy
- **Profile**: trananh
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic
- **Skipped**: agy/brother: SKIPPED (quota: claude5h=0.0%, status=ACTIVE); agy/duedd: SKIPPED (status:INELIGIBLE); agy/hau: SKIPPED (status:INELIGIBLE); agy/tess: SKIPPED (status:INELIGIBLE); agy/d3molt: SKIPPED (status:INELIGIBLE); agy/khe: SKIPPED (disabled); agy/mommy: SKIPPED (disabled); agy/thau03880: SKIPPED (disabled)
- **Scope**: delta from round 1 (d39299d)
- **Position**: concerns
- **Strongest-Objection**: The Round 1 Position-clause fix strips separator clauses before parentheticals, so Position lines with a parenthetical containing ";", "—", "–" or " - " are now rejected as unparseable_verdict, though d39299d accepted them.
- **Raw log**: `build/reviews/merged_red_team_review_consolidation_code_round2_e90d3de.raw.log`
- **Post-Sweep-SHA**: fba5843db1ad91614b013b5aa9e43d81de1738ff

### Red-Team Top-3 Risks

1. Reviewer replies like "Position: concerns (non-blocking; see below)" now fail parsing (exit 2, no rotation), wasting a review round and quota.
2. No test covers parentheticals that contain separators, so this ordering regression is not caught by EC-03.
3. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | skills/dev-implementation/resources/scripts/run_external_review.py:_normalize_position_token | [NEW_REGRESSION] _TRAILING_POSITION_CLAUSE_RE runs before _TRAILING_PAREN_RE and cuts parentheticals that contain ";", "—", "–" or " - " ("concerns (minor - nits)", "concerns (non-blocking; see below)", "concerns (see A–B)"), so they normalize to None and become unparseable_verdict, though d39299d accepted them. Proposed: apply _TRAILING_PAREN_RE before the clause regex in each loop pass (or skip clause separators inside parentheses), and add these three inputs to the EC-03 clause-tolerance cases. | fixed in fba5843 |

Raw output:

```text
Position: concerns
Strongest-Objection: The Round 1 Position-clause fix strips separator clauses before parentheticals, so Position lines with a parenthetical containing ";", "—", "–" or " - " are now rejected as unparseable_verdict, though d39299d accepted them.
Verdict: PASS
```

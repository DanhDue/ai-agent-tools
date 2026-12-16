# Principal Review: merged_red_team_review_consolidation

## Round 1

- **Date**: 2026-12-16T04:06:12Z
- **SHA**: 1abb13d2ade4b58b9ed68798bfff844444d03f1d
- **Base**: main
- **CLI**: agy
- **Profile**: hoangcongtam690
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/merged_red_team_review_consolidation_principal_round1_1abb13d.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | task_04_two_phase_prompts_and_round2_symmetry.md:Decisions Already Made › parse_merged_verdict (LCD-1) | the any-line `(.+?)` Position matcher rejects echoed template lines (`approve \| concerns \| oppose`), trailing punctuation, parentheticals and `no objection`; this becomes `unparseable_verdict`, which aborts the run with exit 2 (run_external_review.py:3226-3236), unlike VERDICT's anchored last-match parsing (L801, L2611-2616), and no Verification row checks it. Proposed: anchor the value to `(approve\|concerns\|oppose\|no-objection)` with optional trailing punctuation, skip lines whose value contains `\|`, use the last matching line, reject only when that last explicit line is invalid, and add echoed-template and `Concerns.` cases to MRTR-EC-03 and V2. | fixed in afbc92e |
| 2 | Important | merged_red_team_review_consolidation.md:Module Contracts §2 evaluate_review_record (and task_02 Decisions step 2) | Stage 3 AUTO_PASS_FINAL_MINOR_SWEEP commits code fixes after the final round SHA (lifecycle_runner.py:6431-6460), and critic_tree_fingerprint hashes every path outside .devtool (critic_review.py:132-142), so every sweep-converged epic gets a false `stale` result and `review-missing`. Proposed: record a post-sweep SHA in the latest round's metadata when review decisions are committed, compare HEAD's fingerprint against it when present, assign the writer side to task_05, and add a MRTR-EC-05 branch asserting that a minor-sweep convergence emits no review-missing. | fixed in afbc92e |
| 3 | Important | merged_red_team_review_consolidation.md:Spec Errata | Spec §3 item 3 requires rejecting live epic replies that omit `Position:`, but the HLD (LCD-1) and task_04 default them to approve/concerns, and no SE entry records the change. Proposed: add an SE-06 entry that states and justifies the defaulting (fixture compatibility, `--doc` runs), or limit defaulting to `--doc` and historical replay and reject on live epic runs. | fixed in afbc92e |
| 4 | Important | task_06_rules_skills_sync_and_stage1_pointer.md:Decisions Already Made › Budget & invariant guards (LCD-3) | the full-auto-on replacement line is 12 → 12 words under `.split()` (test_fam_skill_contracts.py:136), not 12 → 11, so there is no headroom at 449/450; and nothing adds `MAX_ROUNDS_BLOCKERS_REMAINING`/`REVIEW_OPPOSE_CRITICAL` to CRITICAL_RULES.md:52, full-auto-on/SKILL.md:28 or HALT_CRITERIA (lifecycle_runner.py:43-48), even though task_05 routes `MAX_ROUNDS_BLOCKERS_REMAINING` through the arbiter (Impact says only "add … or keep within"). Proposed: name the exact added tokens and the exact compensating trims (≥26 bytes in CRITICAL_RULES.md, ≥1 word in full-auto-on/SKILL.md), add HALT_CRITERIA to task_05 Decisions, and assert both lists in MRTR-EC-06. | fixed in afbc92e |
| 5 | Minor | merged_red_team_review_consolidation.md:Module Contracts §5 full_auto_mode.py | HARD_HALT_SAFETY_FLOOR_CODES lives in lifecycle_runner.py:50, not full_auto_mode.py. Proposed: move that bullet under lifecycle_runner.py to match task_05. | fixed in afbc92e |
| 6 | Minor | task_03_cross_family_routing_and_load_bearing_guard.md:Decisions Already Made › is_load_bearing_epic | merge_base is bound only when the base resolves but is then used unconditionally to load base_charter. Proposed: initialise `merge_base = None` and skip the diff and base-charter checks when it is None. | fixed in afbc92e |
| 7 | Minor | merged_red_team_review_consolidation.md:Least-Confident Decisions › LCD-2 | the claim of "identical" classification to R10 does not hold: R10 uses the working-tree charter and skips done tasks (check_epic_readiness.py:942, :960). Proposed: describe is_load_bearing_epic as a conservative superset (HEAD/merge-base charters, all tasks). | fixed in afbc92e |
| 8 | Minor | task_01_review_limits_and_critic_priority_deprecation.md:Files | lowering the kit default to 2 in Wave 1 leaves 3-round pins red until task_04/task_05 (test_run_external_review.py:1259-1261, test_urc_lifecycle_runner_review_config.py:100-101, test_tto_external_review.py, test_fam_runner_arbiter.py). Proposed: move the default-pin amendments into task_01's Allowed files, or record the expected interim red in Rollout Strategy. | fixed in afbc92e |
| 9 | Minor | task_02_single_record_audit_flags_and_legacy_fallback.md:Decisions Already Made › same-family check | `same-family-review` compares only against design families, while Stage 3 routing also excludes the programmer family. Proposed: for kind code/epic, include the programmer family when routing excluded it. | fixed in afbc92e |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-16T04:20:22Z
- **SHA**: 9b09dcd0447bd537bc26f48c7caf1c8005d5b5ce
- **Base**: main
- **CLI**: agy
- **Profile**: trananh
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Scope**: delta from round 1 (1abb13d)
- **Raw log**: `build/reviews/merged_red_team_review_consolidation_principal_round2_9b09dcd.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | merged_red_team_review_consolidation.md:Module Contracts §2 evaluate_review_record (and task_02_single_record_audit_flags_and_legacy_fallback.md:Decisions Already Made › Check family) | `persona_config.resolve_review_config(root)[0].provider_priority` subscripts a frozen dataclass `ResolvedReviewConfig` (scripts/persona_config.py:201-205, L1476); this raises TypeError, which `_review_reason_codes` (OSError/RuntimeError only) does not catch, and trips task_02's "symbol does not match the repository" stop condition. Proposed: use `persona_config.resolve_review_config(root).provider_priority`, and name the helper that maps each provider to its model family (for example, the same resolution `run_external_review._excluded_author_families` uses), so the reader stays symmetric with Stage 3 routing. | fixed in 32f3666 |
| 2 | Important | task_05_full_auto_anti_false_oppose_and_gate2_stamp.md:Verification (and task_04_two_phase_prompts_and_round2_symmetry.md:Verification) | the new Post-Sweep-SHA writers in `_record_review_decisions` and `record_decision_cmd` have no BDD scenario or Verification row; MRTR-EC-05(d) only exercises the reader with a hand-written `Post-Sweep-SHA`, so a missing writer would leave the Round 1 #2 false `review-missing` in place undetected. Proposed: add a task_05 GREEN test that runs an AUTO_PASS_FINAL_MINOR_SWEEP through `_apply_code_fixes` and `_record_review_decisions` and asserts `- **Post-Sweep-SHA**: <fix HEAD>` plus `evaluate_review_record(...)` returning `(current)` with no `review-missing`, and a task_04 unit row for the `record_decision_cmd` upsert. | fixed in 32f3666 |
| 3 | Minor | task_04_two_phase_prompts_and_round2_symmetry.md:Decisions Already Made › parse_merged_verdict | stripping the trailing parenthetical before the trailing punctuation rejects `Position: approve (minor caveats).` as invalid (confirmed by probe), which aborts the run with exit 2. Proposed: strip trailing punctuation, then the parenthetical, then punctuation again (or repeat until nothing changes), and add that case to MRTR-EC-03 output (3). | fixed in 32f3666 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-16T04:26:26Z
- **SHA**: 24e05a135ac6e1970288b44b6b8e7c2407b0f1f5
- **Base**: main
- **CLI**: agy
- **Profile**: trananh
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Kind**: principal
- **Scope**: convergence from round 2 (9b09dcd)
- **Raw log**: `build/reviews/merged_red_team_review_consolidation_principal_round3_24e05a1.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Verdict: PASS
```

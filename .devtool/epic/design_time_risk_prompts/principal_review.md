# Principal Review: design_time_risk_prompts

## Round 1

- **Date**: 2026-12-13T17:12:15Z
- **SHA**: 0d3ec35ea5669b04b66f101ee9b3aadaf634e8a4
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/design_time_risk_prompts_principal_round1_0d3ec35.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | .devtool/epic/design_time_risk_prompts/task_06_critic_core.md:107–113, Decisions Already Made | Committing the critic record immediately invalidates it. The reused fingerprint includes both critic JSON files and HLD content (`skills/quality_check/resources/scripts/verify_polyglot_registry.py:864`, `:1002`); read-only probes confirmed all three change its digest. Proposed: define a separate critic fingerprint with explicit metadata exclusions, use it consistently for recording/evaluation/reuse, and test real record commits and HLD-only commits while preserving Gate 4’s grading fingerprint. | fixed in 0e4643eb |
| 2 | Important | .devtool/epic/design_time_risk_prompts/task_07_full_auto_design_pass.md:112, Decisions Already Made | Gate 2 accepts any historical successful record, any nonempty overrule, or any historical missing-pass entry. None must cover the design checkpoint being approved. A revised design can therefore reuse an obsolete outcome. Proposed: bind acceptance to an explicit checkpoint fingerprint, require matching overrules and missing-pass entries, and test revision/re-arm paths. Preserve the documented allowance for subsequent task-link rewrites. | fixed in 0e4643eb |
| 3 | Important | .devtool/epic/design_time_risk_prompts/task_05_design_risk_consumers.md:101, Decisions Already Made | The checkpoint invokes the critic after writing documents without first committing them. Existing authoring instructions commit only after task generation (`skills/dev-designer/SKILL.md:45`, `:75`), while review admission rejects active-epic document changes (`skills/dev-implementation/resources/scripts/run_external_review.py:969`). Proposed: explicitly commit the scoped spec/HLD/BDD checkpoint before invoking the design critic, and supply the required base argument. | fixed in 0e4643eb |
| 4 | Important | .devtool/epic/design_time_risk_prompts/task_10_critic_design_pass_and_overrule.md:69–75, BDD Scenarios | ST-06 reruns the design pass after `critic-decision` changes the record without committing it. That active-epic JSON change is not bookkeeping (`scripts/_bookkeeping_paths.py:39`), so the retained dirty-tree refusal returns 2 instead of the required 0. Proposed: add an explicit scoped record commit before re-arming and rerunning, and document that prerequisite. | fixed in 0e4643eb |
| 5 | Important | .devtool/epic/design_time_risk_prompts/task_10_critic_design_pass_and_overrule.md:113, Decisions Already Made | `select_provider_by_quota` does not identify the provider the actual review walker would select. It checks one profile without passing the resolved model (`run_external_review.py:600`); the walker evaluates pooled profiles with model entitlement and bucket selection (`:3441`). A depleted host profile can hide an eligible agy pool account, allowing the design critic to consume the review’s first provider. Proposed: share a read-only eligibility calculation with the actual walker and test differing host/pool quotas and configured models. | fixed in 0e4643eb |
| 6 | Important | .devtool/epic/design_time_risk_prompts/task_11_runner_critic_step_and_gate5_reports.md:106, Decisions Already Made | Continuing after every critic error includes detected source modification. Existing detection returns 2 for that condition (`run_external_review.py:3152`), and Gate 4 subsequently rejects the dirty tree (`lifecycle_runner.py:4444`). This converts a reviewer integrity violation into verification retries. Proposed: halt on dirty/mutated candidate errors; continue normally only for advisory outcomes and provider exhaustion. Add an exit-2 mutation scenario. | fixed in 0e4643eb |
| 7 | Important | .devtool/epic/design_time_risk_prompts/task_11_runner_critic_step_and_gate5_reports.md:106, Decisions Already Made | Running the critic only on entry to `_complete_post_review_gate4` misses production fixes inside Gate 4’s retry loop. That loop applies fixes and retries verification directly (`lifecycle_runner.py:4422`, `:4577`). It can reach Gate 5 with a stale critic record despite available providers. Proposed: re-evaluate and refresh the critic after each production-changing fix before the next verification attempt, with a retry-path integration scenario. | fixed in 0e4643eb |
| 8 | Important | .devtool/epic/design_time_risk_prompts/task_06_critic_core.md:108–114, Decisions Already Made | Reply and record validation omit the types required by report rendering. For example, `assumptions_introduced: 17` passes every specified record check but raises `TypeError` when rendered as the required assumption list; the read-only contract probe reproduced this. Malformed JSON handling is also unspecified. Proposed: validate the complete reply schema, nested assumption objects, enums and record bindings; convert malformed output into candidate exhaustion and invalid stored records into `critic-missing`. | fixed in 0e4643eb |
| 9 | Important | .devtool/epic/design_time_risk_prompts/task_06_critic_core.md:111–112, Decisions Already Made | Spec lookup accepts only `*-design.md`, and fingerprinting requires `bdd_scenarios.md`, excluding supported legacy English artefacts. Existing resolvers support both naming forms (`skills/dev-implementation/resources/scripts/_epic_docs.py:15`, `:25`). Proposed: reuse those resolvers for specs and BDD documents and add legacy-only code/design-pass fixtures. | fixed in 0e4643eb |
| 10 | Important | .devtool/epic/design_time_risk_prompts/task_06_critic_core.md:112, Decisions Already Made | The unconditional forbidden-substring contract conflicts with including the actual code diff. Task 09’s required `collect_facts` edit produces a five-line-context diff containing `audit_epic.py` (`run_external_review.py:1583`); an in-memory diff probe confirmed it. Proposed: prohibit supplying gate outputs and review artefacts as context, while permitting identifiers inside reviewed source diffs. Update AR-01 with a realistic kit-source diff fixture. | fixed in 0e4643eb |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-13T17:30:35Z
- **SHA**: 07295b83f36110e404ab6e49f31021ce0c6be885
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Scope**: delta from round 1 (0d3ec35)
- **Raw log**: `build/reviews/design_time_risk_prompts_principal_round2_07295b8.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/design_time_risk_prompts/task_06_critic_core.md:113, Decisions Already Made | [NEW_REGRESSION] `build_record` copies `candidate.profile`, but the new validator requires a nonempty string while the HLD permits `None` (`design_time_risk_prompts.md:167`). The contract probe rejects that valid candidate’s record, breaking reuse and design-gate acceptance. The existing walker supplies `"default"` for Codex (`skills/dev-implementation/resources/scripts/run_external_review.py:3339`). Proposed: define profile normalization in the record builder, preserve the actual leased agy profile, and test builder-to-validator round trips for unpinned candidates. | fixed in 3679b64d |
| 2 | Important | .devtool/epic/design_time_risk_prompts/task_10_critic_design_pass_and_overrule.md:121, Decisions Already Made | [INCOMPLETE_FIX] `first_review_provider` still does not predict the walker’s selection. Its quota/model checks accept a disabled pool profile; actual acquisition rejects `max_concurrent == 0` before checking quota (`scripts/agy_profile_pool.py:1489–1492`). A read-only probe reproduced this discrepancy. With the fixture priority, the predictor excludes agy and sends the design pass to Codex, which the Principal Review also selects after skipping agy. Proposed: mirror the pool’s disabled, capacity, exhaustion and resident-process admission checks without mutation, honor profile restrictions, and add a disabled-only pool regression scenario. | fixed in 3679b64d |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-13T18:04:25Z
- **SHA**: 01046449498d69e6f15a811bdf778e70ee81a8b3
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Kind**: principal
- **Scope**: convergence from round 2 (07295b8)
- **Raw log**: `build/reviews/design_time_risk_prompts_principal_round3_0104644.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Verdict: PASS
```

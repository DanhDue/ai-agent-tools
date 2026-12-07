# Principal Review: full_auto_mode_skills

## Round 1

- **Date**: 2026-12-07T18:13:05Z
- **SHA**: 6ab2e593e8bae5517529c2f717da39c6a938420f
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/full_auto_mode_skills_principal_round1_6ab2e59.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/full_auto_mode_skills/task_02_full_auto_skill_pair_and_family_docs.md:26 (Files) | The allowed changes omit the governance exceptions required by Full Auto. `rules/CRITICAL_RULES.md:38` requires Gate 2 confirmation, `:52` mandates Circuit Breaker halts, and `skills/principal-review/SKILL.md:78` requires escalation for findings this design delegates. Proposed: add narrowly armed exceptions to those policies and relevant lifecycle references, include them in task ownership, and preserve existing disarmed behavior and word caps. | fixed in 99376db3 |
| 2 | Important | .devtool/epic/full_auto_mode_skills/task_03_lifecycle_gate_and_stacked_prereq_hooks.md:111 (Decisions Already Made) | Receipt validation requires `verdict == "PASS"`, but the producer writes `status: "PASS"` (`skills/quality_check/resources/scripts/verify_polyglot_registry.py:2711`). The read-only probe confirms the proposed guard rejects a genuine producer-shaped receipt. Proposed: consistently use `status` across Spec, HLD, BDD and tasks, and construct acceptance fixtures from the actual receipt schema. | fixed in 99376db3 |
| 3 | Important | .devtool/epic/full_auto_mode_skills/task_03_lifecycle_gate_and_stacked_prereq_hooks.md:107 (Decisions Already Made) | Certification runs only when legacy `is_done` is false. Existing prerequisite checking accepts all tasks being done without a receipt (`skills/dev-implementation/resources/scripts/sync_task_status.py:1548`); a stacked child inherits those completed parent tasks and can bypass the new receipt checks. Proposed: require certification for every unlanded stacked prerequisite whenever the flag is supplied, independently of task completion, and test inherited done tasks with missing, stale and PR-only receipts. | fixed in 99376db3 |
| 4 | Important | .devtool/epic/full_auto_mode_skills/task_04_runner_role21_arbiter_and_pivot_caps.md:110 (Decisions Already Made) | TTL enforcement is nested under `is_full_auto_armed`, whose HLD contract returns false after expiry. The boundary probe confirms expiration therefore skips the required Hard-Halt. Proposed: check expiration before branching on effective armed status; halt on the returned expiry payload, and add a runner-level expired-state test. | fixed in 99376db3 |
| 5 | Important | .devtool/epic/full_auto_mode_skills/task_01_full_auto_state_and_decision_ledger.md:119 (Decisions Already Made) | `record_epic_checkpoint` does not exist; the callable is `update_epic_checkpoint(primary_root, epic_slug, checkpoint, ...)` (`scripts/_state_envelope.py:1092`). The probe confirms the missing symbol, so implementing the prescribed call breaks TTL recovery. Proposed: specify the existing API and checkpoint mapping explicitly, correcting the source claim at task line 111. | fixed in 99376db3 |
| 6 | Important | .devtool/epic/full_auto_mode_skills/full_auto_mode_skills.md:105 (Module Contracts and Interfaces) | The runner must compute pivot keys, but the fallback resolves symbols by reading source files. That executes source inspection inside Role 2.2, contrary to its boundary (`rules/CRITICAL_RULES.md:65`). Proposed: perform source-dependent resolution in Role 2.1, require its returned normalized key, and limit runner validation to structural checks without source reads. | fixed in 99376db3 |
| 7 | Important | .devtool/epic/full_auto_mode_skills/2026-12-08-full-auto-mode-skills-design.md:276 (Component 4 | Stacked Multi-Epic Queue and Unified Gate 5 Report) — A child can have multiple incomparable prerequisites, but the branching contract selects only one prerequisite branch. Certifying both parents does not place both implementations in the child tree. Prerequisite resolution already returns multiple directories (`skills/dev-implementation/resources/scripts/task_contract.py:1448`). Proposed: define a deterministic combined base containing every required prerequisite tip, verify their ancestry before child execution, and add a two-parent acceptance scenario. | fixed in 99376db3 |
| 8 | Important | .devtool/epic/full_auto_mode_skills/task_04_runner_role21_arbiter_and_pivot_caps.md:116 (Decisions Already Made) | The new disarm helper is specified for arbitration failures, but existing infrastructure exits retain their separate halt path. Provider exhaustion calls `_halt_with_decision` (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:4843`), which records a stop without disarming Full Auto (`:1030`). Proposed: route infrastructure and mechanical safety stops through shared armed cleanup, preserving checkpoint reasons and partial-queue reporting; add exhaustion and quota-stop scenarios. | fixed in 99376db3 |
| 9 | Important | .devtool/epic/full_auto_mode_skills/task_05_end_to_end_acceptance_and_verify_registry.md:93 (Decisions Already Made) | The acceptance test itself completes parents, creates child worktrees and starts child execution. It can pass without automatic queue progression; the current runner independently presents Finish upon each epic’s `AWAITING_FINISH` state (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1550`). Proposed: assign an explicit queue coordinator and test one entry invocation advancing both epics without test-driven transitions, emitting only the final unified Gate 5 report. | fixed in 99376db3 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-07T18:25:17Z
- **SHA**: 564686a0ea2f0332241c509c8640ec6637d83978
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Scope**: delta from round 1 (6ab2e59)
- **Raw log**: `build/reviews/full_auto_mode_skills_principal_round2_564686a.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | [INCOMPLETE_FIX] `.devtool/epic/full_auto_mode_skills/task_04_runner_role21_arbiter_and_pivot_caps.md:110` | Decisions Already Made: hooking `_halt_with_decision` does not cover startup model failures. `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1477–1481` returns directly when the programmer model probe fails. A read-only probe confirmed exit `1`, stage still `initialized`, and zero halt-hook calls. The prescribed cleanup therefore leaves this infrastructure stop without disarming Full Auto or recording a pending decision, contrary to HLD “Module Contracts and Interfaces” item 4. Proposed: explicitly route startup model-probe failures through the shared halt/disarm path and extend `FAM-ST-03` to verify disarming, checkpointing, pending decision, and partial recovery. | fixed in 5bbd419b |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-07T18:38:20Z
- **SHA**: 33547a63dc2d769f0ae19ed701a9d69e84b2c572
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: claude-opus-5.5
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Kind**: principal
- **Scope**: convergence from round 2 (564686a)
- **Raw log**: `build/reviews/full_auto_mode_skills_principal_round3_33547a6.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Verdict: PASS
```

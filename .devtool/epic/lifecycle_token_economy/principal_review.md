# Principal Review: lifecycle_token_economy

## Round 1

- **Date**: 2026-12-01T17:39:56Z
- **SHA**: d90d05531f4827ed513821cd0fd35ee0bce31c68
- **Base**: be65de4d
- **CLI**: agy
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/lifecycle_token_economy_principal_round1_d90d055.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | .devtool/epic/lifecycle_token_economy/task_03_skill_mass_reduction.md:## Decisions Already Made | The five blocks mandated to stay verbatim in skills/task-observer/SKILL.md (L1-L92, L165-L173, L515-L531) already total 7,779 UTF-8 bytes before stub lines, exceeding the 6,144-byte cap of LTE-HP-05 by at least 1,635 bytes, while moving all five candidate sections of skills/subagent-driven-development/SKILL.md leaves 20,027 of 20,480 bytes (453 bytes headroom) and removes every Role 2.x occurrence (L174-L181, L290, L357-L393) asserted by read-only tests/test_fpg_governance_text.py (L173, L184). Proposed: Allow moving Quick Reference (2,003 B), Referencing Observations (428 B), Taxonomy (586 B), and the workspace-anchor prose (L43-L61) of skills/task-observer/SKILL.md into references/ with compact index stubs, allow moving Common Rationalizations (1,492 B) in skills/subagent-driven-development/SKILL.md, and require the stub lines in skills/subagent-driven-development/SKILL.md to name Role 2.1 and Role 2.3 so read-only test_fpg_governance_text.py passes under 20,480 bytes. | fixed in 59e757a5 |
| 2 | Critical | .devtool/epic/lifecycle_token_economy/task_05_runner_detach_wait_status.md:## Decisions Already Made | Detached child tests (LTE-HP-09, LTE-HP-12, LTE-ST-06, LTE-FR-08) inject only LifecycleRunner.dispatcher on a temporary repository, but step_principal_review (skills/dev-lifecycle/resources/scripts/lifecycle_runner.py L2526-L2533, L2557-L2559, L2572-L2574), evaluate_circuit_breakers (L2464-L2471), and _run_package_epic_revise (L2418-L2425) hardcode self.root/skills/... (absent in tmp_path, causing step_principal_review to halt at L2648-L2651 with CIRCUIT_BREAKER_HALT) and both review steps shell out to run_external_review.py via subprocess.run (L4158-L4160) instead of calling self.dispatcher; additionally, writing <epic>.runner.json in --detach after Popen without synchronization races with --detached-child's finally block on fast exits, dropping exit_code and causing --wait to report status=died, and os.kill(pid, 0) needs guards for PermissionError (alive) and pid <= 0. Proposed: Resolve kit scripts via _resolve_kit_script across step_principal_review, evaluate_circuit_breakers, and _run_package_epic_revise, extend the PYTEST_CURRENT_TEST hook (or add an injectable review_runner on LifecycleRunner) so detached fixture runs script external review run/triage/check without real CLIs, serialize <epic>.runner.json parent initialization and child finally updates under fcntl.flock with exit_code initialized before try, and treat PermissionError on os.kill(pid, 0) as alive while rejecting pid <= 0. | fixed in 59e757a5 |
| 3 | Critical | .devtool/epic/lifecycle_token_economy/task_06_incident_decision_step.md:## Decisions Already Made | DIAGNOSE_FIX scope validation (L65, L234-L237) cites _resolve_epic_base_ref (skills/dev-lifecycle/resources/scripts/lifecycle_runner.py L2698-L2720), which returns the epic branch itself (epic/<slug> or HEAD) rather than self.config.base_branch (L654), making git diff --name-only <base ref>...<remembered HEAD> empty and falsely halting valid fixes (LTE-HP-11, LTE-FR-08) with INCIDENT_SCOPE_VIOLATION; git diff --name-only <remembered HEAD>..HEAD also cannot distinguish new files under tests/ from edits to existing pinned tests (forbidden in 2026-12-01-lifecycle-token-economy-design.md L117-L118), _dispatch_persona (L1094, L1247) returns a 4-tuple (exit_code, stdout, stderr, disp_ok) rather than (rc, out, err) (L190), run() (L1390) and run_gate4 (L3130-L3294) leave state.last_error unset on Pre-Review Gate failure, and os.cpu_count() (L228) returns int \| None under mypy. Proposed: Diff epic-changed files against self.config.base_branch...<remembered HEAD>, use git diff --name-status <remembered HEAD>..HEAD so paths under HLD integration test roots outside epic-changed files must have status A, unpack all 4 values of _dispatch_persona, write run_gate4's failure message to self.state.last_error when pre_review_gate fails without halting, and use injectable cpu_count defaulting to os.cpu_count() or 1. | fixed in 59e757a5 |
| 4 | Critical | .devtool/epic/lifecycle_token_economy/bdd_scenarios.md:## Dimension 5 Fault Resilience and Fail-Closed Guards | Scenario LTE-FR-08 (L329-L333) scripts a stub dispatcher that fails the Pre-Review Gate once with a formatting error and expects the incident resolver to return DIAGNOSE_FIX and record Incidents: 1, whereas run_gate4(profile="pr") (skills/dev-lifecycle/resources/scripts/lifecycle_runner.py L3136-L3294) loops up to max_attempts=4 internally, catches a first gate4-verifier failure (L3286-L3290) via internal _apply_code_fixes(mode="fast-track"), and returns (True, "Pre-Review Gate PASS") (L3205) without returning False to run() or invoking resolve_incident. Proposed: Either update Task 06 so run_gate4(profile="pr") runs a single verification pass (routing Pre-Review Gate failures directly to resolve_incident) or update LTE-FR-08 in bdd_scenarios.md and task_08_end_to_end_acceptance.md so the scripted Pre-Review Gate failure causes run_gate4(profile="pr") to return False once to run(). | fixed in 59e757a5 |
| 5 | Important | .devtool/epic/lifecycle_token_economy/task_08_end_to_end_acceptance.md:## Decisions Already Made | Repeats the LTE-FR-08 single-failure Pre-Review Gate assumption (L84-L89, L133-L135) while prohibiting edits to skills/dev-lifecycle/resources/scripts/lifecycle_runner.py outside render_final_executive_report (L49-L50, L136), and states in Source (Task 06) (L115-L116) that named stops record a pending decision even though evaluate_circuit_breakers halts in step_principal_review (L2580-L2585) and step_cross_model_review (L4195-L4200) set active_stage=halted without calling _halt_with_decision. Proposed: Align LTE-FR-08 and Task 08's scenario contract with Task 05/06's Pre-Review Gate and review-stubbing mechanics, and either route CIRCUIT_BREAKER_HALT in lifecycle_runner.py through _halt_with_decision in Task 06 or scope the pending-decision claim in Task 08 L115-L116 to halts that call _halt_with_decision. | fixed in 59e757a5 |
| 6 | Important | .devtool/epic/lifecycle_token_economy/task_01_token_report_and_dispatch_ledger.md:## Decisions Already Made | Automatic session attribution (L207-L210; also lifecycle_token_economy.md L152) keeps a session only when its first timestamp lies within [first, last] of .devtool/GATE_LEDGER.md, which drops the interactive orchestrator session (71% of gate4_throughput tokens; .devtool/GATE_LEDGER.md L100-L106) because an interactive lifecycle session always starts before recording Gate 1/2, breaking Spec Acceptance Criterion 2 (2026-12-01-lifecycle-token-economy-design.md L335-L336) and Task 08 DoD (L152); moreover, .devtool/GATE_LEDGER.md stores +00:00 microsecond timestamps and mixed hyphen/underscore slugs (L5-L8) while transcripts use Z timestamps where string comparison fails ('Z' > '+'), and --epic[ =]<slug> (L203) misses quoted --epic "<slug>". Proposed: Update lifecycle_token_economy.md (Module Contracts) and task_01_token_report_and_dispatch_ledger.md so automatic window filtering checks UTC datetime interval overlap (session first_timestamp <= until and last_timestamp >= since after datetime.fromisoformat parsing), normalizes - and _ when matching epic slugs in GATE_LEDGER.md, and matches --epic[ =]['"]?<slug>(?![A-Za-z0-9_-]). | fixed in 59e757a5 |
| 7 | Important | .devtool/epic/lifecycle_token_economy/task_02_lean_tool_output.md:## Decisions Already Made | Making compact output the default in scripts/resume_context.py breaks test_cmm_fr_01_legacy_migration (scripts/test_resume_context.py L330-L349) in V3 because build_compact_context (L2273-L2315) never calls migrate_legacy_storage (L259-L278) and Task 02 (L52-L53, L121-L123) only retargets tests asserting full-output titles; in addition, --state (scripts/resume_context.py L3465-L3477, write_epic_state L1022-L1107) currently prints 0 lines on stdout (contradicting L118-L119's claim that each mode already prints a confirmation line last), and if args.role: print_role_banner(args.role) (L3327-L3328) prints 5 stdout lines ahead of --state/--checkpoint (used in tests/test_fpg_checkpoint_and_briefs.py L676, L770 and emit_handoff_prompt L2611). Proposed: Call migrate_legacy_storage on target .devtool directories in build_compact_context (or pass --full in test_cmm_fr_01_legacy_migration), specify the exact 1-line confirmation printed by --state (e.g. Recorded state for epic '<active_epic>'), and route print_role_banner to stderr when any of the five state-writing flags is active. | fixed in 59e757a5 |
| 8 | Important | .devtool/epic/lifecycle_token_economy/task_04_lean_headless_sessions.md:## Decisions Already Made | New contract — dispatch site (L176-L179) directs _dispatch_direct_non_pool (scripts/agy_dispatch.py L413-L425) to call _pc.resolve_headless_flags(binding.cli, project_root, real_home), but _dispatch_direct_non_pool does not accept a real_home parameter and run_on_pool (L689-L701, L711-L722) dispatches before resolving real_home (L703), risking an unbound NameError or reading the live host ~/.d3nexus/personas.json during isolated real_home tests. Proposed: Specify adding real_home: Path \| str \| None = None to _dispatch_direct_non_pool in scripts/agy_dispatch.py and forwarding real_home=real_home from both run_on_pool call sites (L690, L711). | fixed in 59e757a5 |
| 9 | Important | .devtool/epic/lifecycle_token_economy/task_07_docs_rules_and_manual_mode.md:## Decisions Already Made | Removing "Stage 3 runs here as Role 2.2 (`orchestrator`)." from rules/CRITICAL_RULES.md section 5 (L39) without retaining "Role 2.2" and "orchestrator" inside section 5 fails read-only tests/test_fpg_governance_text.py (L159-L161, in V3 but outside Allowed files), and moving displaced text from section 8 (L59-L70) without preserving the substrings pinned by read-only tests/test_fpg_governance_text.py (L140-L158), tests/test_trc_reviewer_briefs_and_governance.py (L332-L352), and tests/test_urc_end_to_end_acceptance.py (L179-L199) will break Gate 4 suites outside Allowed files. Proposed: Require section 5 of rules/CRITICAL_RULES.md to still name Role 2.2 and orchestrator (e.g. lifecycle_runner.py runs as Role 2.2 (orchestrator)), require section 8 edits to retain all tokens pinned by read-only governance suites, and add tests/test_trc_reviewer_briefs_and_governance.py and tests/test_urc_end_to_end_acceptance.py to Task 07 Read-only context and V3 REGRESSION. | fixed in 59e757a5 |
| 10 | Minor | .devtool/epic/lifecycle_token_economy/task_05_runner_detach_wait_status.md:## Dependencies & Blockers | Line 198 states "Scheduled in Wave 2 beside Task 04 (disjoint files)" whereas lifecycle_token_economy.md (## Kanban Tasks Breakdown, L254-L259) schedules Task 05 in Wave 2 beside Task 03 and Task 04 in Wave 3; V4 (L125) also omits bash scripts/verify.sh --static-only --quiet unlike Tasks 01-04 and 06-08, and task_01_token_report_and_dispatch_ledger.md (L61, L173) cites bin/d3nexus SUBCOMMANDS at L17-L31 instead of L11-L30. Proposed: Update Task 05 L198 to say "beside Task 03", append && bash scripts/verify.sh --static-only --quiet to Task 05 V4, and update Task 01's bin/d3nexus SUBCOMMANDS line anchor to L11-L30. | fixed in 59e757a5 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-01T17:50:58Z
- **SHA**: 88aca84333bc55de29942e1e847ea072ba7a0da0
- **Base**: be65de4d
- **CLI**: codex
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Scope**: delta from round 1 (d90d055)
- **Raw log**: `build/reviews/lifecycle_token_economy_principal_round2_88aca84.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | .devtool/epic/lifecycle_token_economy/task_05_runner_detach_wait_status.md:192, ## Decisions Already Made | [NEW_REGRESSION] Rejecting every nonzero principal-review exit skips triage for legitimate blocking findings. `skills/dev-implementation/resources/scripts/run_external_review.py:2639` returns 1 for completed reviews containing Critical/Important findings; the read-only probe confirmed both cases. This bypasses the existing remediation path at `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2621` and misroutes ordinary review findings into incident resolution. Proposed: Allow completed exit-1 reviews through triage; fail execution errors or runs without a completed review. Synchronize HLD Module Contracts line 165 and add an exit-1 remediation regression alongside LTE-FR-09’s exit-2 failure case. | fixed in 433018e7 (FIX_LOOP halt reviewed by Role 1.0 on 2026-12-02; fix approved) |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-01T17:54:25Z
- **SHA**: cb1b70ca04004c8b43d6f6c05313ba4f4417b02a
- **Base**: be65de4d
- **CLI**: codex
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Kind**: principal
- **Scope**: convergence from round 2 (88aca84)
- **Raw log**: `build/reviews/lifecycle_token_economy_principal_round3_cb1b70c.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Verdict: PASS
```

# Principal Review: lean_factory_workflow_hardening

## Round 1

- **Date**: 2026-12-16T13:23:21Z
- **SHA**: b03dee94caddbf22f5a4a076d7f835240cfe7bdc
- **Base**: main
- **CLI**: agy
- **Profile**: hoangcongtam690
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Skipped**: agy/duedd: SKIPPED (status:INELIGIBLE); agy/hau: SKIPPED (status:INELIGIBLE); agy/tess: SKIPPED (status:INELIGIBLE); agy/d3molt: SKIPPED (status:INELIGIBLE); agy/khe: SKIPPED (disabled); agy/mommy: SKIPPED (disabled); agy/thau03880: SKIPPED (disabled); agy/trananh: FAILED at runtime (auth: AGY_ERROR: {"short_error":"PERMISSION_DENIED (code 403): Verify your account to continue.","status":"PERMISSION_DENIED","error_code":403,"code_kind":"http","retryable":false,"error_id":"c6f5e595-64c2-)
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: Task_01 makes normalize_review_tier raise on "" while the runner's frontmatter parser returns "" for every task without review_tier, so wiring needs_task_review into lifecycle_runner as task_02 prescribes would crash Stage 3 task gating, and no task_02 Verification row would notice.
- **Raw log**: `build/reviews/lean_factory_workflow_hardening_principal_round1_b03dee9.raw.log`

### Red-Team Top-3 Risks

1. Runner crash or regression in _task_requires_architect_review: "" or legacy review_tier raises ValueError, summary=None raises AttributeError, and the pinned test tests/test_fpg_runner_personas.py is outside V3.
2. Obs 2423 is still open for non-pool dispatch, because ModelDispatcher.dispatch builds env via persona_config.build_dispatch_env and never reaches _isolate_launch_env.
3. The quota_snapshot store path is wrong in two tasks, there are two competing readers, and LFWH-ST-02 sits in task_03 without access to resume_context.py, so the test either fails or only checks a heartbeat it wrote itself.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | task_01_unified_task_review_policy_and_contract_validation.md:Decisions Already Made | normalize_review_tier raises ValueError on "" (contradicting HLD §Module Contracts 1, which returns "standard" for empty), and lifecycle_runner._parse_task_frontmatter returns "" for omitted tiers (lifecycle_runner.py:455) and passes legacy values like "#not-comment" (pinned at tests/test_fpg_runner_personas.py:2013-2016), so runtime delegation raises. Proposed: keep strict validation only in check_task_contract.py; make needs_task_review lenient (None/""/unknown → "standard", never raise), and align the HLD and task_01 text plus an LFWH-EC-01 case for "" and an unknown value. | fixed in 7582a6ef |
| 2 | Important | task_02_runner_worktree_isolation_and_local_release_sync.md:Decisions Already Made / Impact Analysis | `_should_run_task_reviewer` does not exist (real gate is `_task_requires_architect_review` at lifecycle_runner.py:2565; L4084 is `_wave_personas`), `summary.get("deviations_from_task")` raises AttributeError when summary is None (as at test_fpg_runner_personas.py:2038), and no Verification row checks the delegation that LCD-1's If-wrong relies on. Proposed: rename to `_task_requires_architect_review`, pass `deviations_from_task=_extract_deviations_from_summary(summary)`, add tests/test_fpg_runner_personas.py to V3, and add a RED/GREEN case asserting [scripts/a.py, scripts/b.py, README.md, CHANGELOG.md] with labels [cli] → no task-reviewer via the runner. | fixed in 7582a6ef |
| 3 | Important | task_02_runner_worktree_isolation_and_local_release_sync.md:Decisions Already Made (agy_dispatch / lifecycle_runner) | inject_worktree_kit_env is applied only in agy_dispatch._isolate_launch_env and the two review subprocesses, but ModelDispatcher.dispatch's non-pool path (lifecycle_runner.py:1027-1032, persona_config.build_dispatch_env, cwd=self.worktree_dir) launches workers and gate4-verifiers without it, leaving Obs 2423 open. Proposed: also apply inject_worktree_kit_env(launch_env, Path(self.worktree_dir)) in ModelDispatcher.dispatch, make it the last step of _isolate_launch_env (after the venv/bin prepend at _worktree_storage.py:3275), and extend LFWH-AR-02 to assert the runner direct-dispatch env. | fixed in 7582a6ef |
| 4 | Important | task_03_quota_resets_charter_init_and_check_tasks_badge.md:Decisions Already Made (LFWH-ST-02 note) & task_02:resume_context contract | the cache is agy_quota.SESSION_STORE_DB = REAL_HOME/.devtool/state/.session_store.db (agy_quota.py:663), not ~/.d3nexus/quota_sessions.db or agy_quota.get_db_path(); two duplicate readers are specified; and LFWH-ST-02 runs resume_context.py --gate/--checkpoint, which task_03 cannot edit and does not depend on. Proposed: one reader dev_config.extract_cached_quota_snapshot(real_home) in task_03 opening <real_home>/.devtool/state/.session_store.db read-only (sqlite3 "file:…?mode=ro", timeout=0.05, never via init_session_store_db); make task_02 Blocked by task_03 and call it from record_checkpoint_event/record_gate_approval; move LFWH-ST-02 to task_02's Covers; add that DB to the HLD Forbidden Live Stores. | fixed in 7582a6ef |
| 5 | Important | task_05_post_merge_tune_advisor.md:Decisions Already Made (ADR 0002 Telemetry) | unbacked oppose counts "[Critical]" tags, but review_results.md records severity as a findings-table column (merged_red_team_review_consolidation/review_results.md:29,:73) and repeats Position per round (L16 and L41), so real oppose rounds always look unbacked and produce false TIGHTEN. Proposed: parse severity via `^\\|\s*\d+\s*\\|\s*(Critical\|Important\|Minor)\s*\\|`, count only the first `- **Position**:` per `## Round N`, and build HP-05/ST-04 fixtures from that real format. | fixed in 7582a6ef |
| 6 | Important | lean_factory_workflow_hardening.md:Module Contracts 3 (check_tasks.py) & task_03:check_tasks contract | `back_pressure.evaluate_back_pressure` does not exist; the API is `back_pressure.evaluate(primary_root, epic) -> Evaluation(status, awaiting, limit, tier, released, error)` (back_pressure.py:53-60,304), and task_04 only hedges ("evaluate (or main / internal helper)"). Proposed: name `back_pressure.evaluate(root, "")` in the HLD, task_03 and task_04, map `Evaluation.error` to charter_tier "invalid" / doctor fail, and render `len(awaiting)/limit`. | fixed in 7582a6ef |
| 7 | Minor | task_02_runner_worktree_isolation_and_local_release_sync.md:release.sh contract | `git add -- paths` followed by plain `git commit` still commits anything already staged (e.g. a staged .vscode/settings.json), and under --local-only step 4 still runs `claude plugin marketplace update` from the unpushed remote (release.sh:75-77), which the EC-02 test would also invoke if claude is on PATH. Proposed: use `git commit --only -- "${RELEASE_PATHS[@]}"` (or refuse on non-release staged entries), skip remote CLI refresh under --local-only with a printed manual step, and run EC-02 with a PATH that excludes claude/codex/kiro-cli. | fixed in 7582a6ef |
| 8 | Minor | task_04_pre_flight_doctor_command.md:Check 2/3/4 | the placeholder regex flags legitimate commands (`grep -rn TODO src` matched in a probe), `heavy_capabilities` is not scanned, the Done-ghost regex duplicates back_pressure.has_landed/_find_hld (back_pressure.py:124-147), and .vscode/settings.json is not in _bookkeeping_paths.ALWAYS_EXEMPT (L15-18). Proposed: restrict placeholders to whole-value or angle-bracket tokens, scan heavy_capabilities, reuse has_landed, and use is_title_only_settings_change(root) for settings. | fixed in 7582a6ef |
| 9 | Minor | task_01/task_04/task_05:Verification V1 | "exit 1; contains ModuleNotFoundError" holds only if the test imports the new module inside the test function; a top-level import makes pytest exit 4 (probed). Proposed: state function-local import in each RED test, or expect a non-zero exit. | fixed in 7582a6ef |
| 10 | Minor | task_06_cli_wiring_docs_sync_and_section51_acceptance.md:Verification V4 | the commands use "$D3NEXUS_KIT/…" with Needs "—", so the row breaks when the variable is unset or runs the stale global plugin (Obs 2423). Proposed: use repo-relative `skills/doc_quality_check/resources/scripts/check_document.py` and `skills/dev-implementation/resources/scripts/check_bdd_traceability.py`. | fixed in 7582a6ef |
| 11 | Minor | lean_factory_workflow_hardening.md:Spec Errata | the HLD moves _task_review_policy.py from skills/dev-implementation/resources/scripts (Spec §2.1) to scripts/ and drops Spec §2.2's Kiro sync and stage4-integrator brief without an errata entry. Proposed: add SE-04 recording these deviations. | fixed in 7582a6ef |
| 12 | Minor | task_02_runner_worktree_isolation_and_local_release_sync.md:lifecycle_runner contract | `_wave_personas` (lifecycle_runner.py:4084) keeps the old label rule, and `review_tier: "skip"` silently overrides a `security` label with no guard. Proposed: route `_wave_personas` through needs_task_review semantics, and have check_task_contract.py warn when "skip" appears with any HIGH_RISK_LABELS label. | fixed in 7582a6ef |
| 13 | Minor | task_05_post_merge_tune_advisor.md:Epic range discovery | the `git log --merges` fallback counts "Merge slot N" commits as epics, and `git show --name-only <merge>` lists no files. Proposed: filter merges by subject `Merge epic/`, and diff merges with `git diff --name-only <m>^1 <m>`. | fixed in 7582a6ef |

Raw output:

```text
Position: concerns
Strongest-Objection: Task_01 makes normalize_review_tier raise on "" while the runner's frontmatter parser returns "" for every task without review_tier, so wiring needs_task_review into lifecycle_runner as task_02 prescribes would crash Stage 3 task gating, and no task_02 Verification row would notice.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-16T13:40:19Z
- **SHA**: 58820a5beccdf73152989648c3b7698da4d39747
- **Base**: main
- **CLI**: agy
- **Profile**: trananh
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic
- **Skipped**: agy/duedd: SKIPPED (status:INELIGIBLE); agy/hau: SKIPPED (status:INELIGIBLE); agy/tess: SKIPPED (status:INELIGIBLE); agy/d3molt: SKIPPED (status:INELIGIBLE); agy/khe: SKIPPED (disabled); agy/mommy: SKIPPED (disabled); agy/thau03880: SKIPPED (disabled)
- **Kind**: principal
- **Scope**: delta from round 1 (b03dee9)
- **Position**: concerns
- **Strongest-Objection**: The new single quota reader falls back to persona_config.get_real_home(), which ignores REAL_HOME when HOME sits inside an antigravity_homes profile, so the documented "isolated REAL_HOME" fixture can silently read the host's live session store.
- **Raw log**: `build/reviews/lean_factory_workflow_hardening_principal_round2_58820a5.raw.log`

### Red-Team Top-3 Risks

1. A test like LFWH-ST-02 that overrides only REAL_HOME resolves to the live host database (forbidden by Verification Environment), because record_gate_approval passes no real_home.
2. Task_04 (Wave 2) depends on extract_cached_quota_snapshot, but task_03's V2 suite no longer runs any scenario that exercises it, so a contract slip there shows up first downstream.
3. agy_dispatch._isolate_launch_env has an early return when _worktree_storage is unavailable (L110-111), so adding inject_worktree_kit_env only at the final return leaves that path without PATH/D3NEXUS_KIT injection.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | task_03_quota_resets_charter_init_and_check_tasks_badge.md:Decisions Already Made (extract_cached_quota_snapshot) | the default real_home resolution via persona_config.get_real_home() (persona_config.py:233-243) prefers the HOME-derived host root over REAL_HOME, unlike agy_quota._derive_real_home and resume_context._real_home (L3813), and record_gate_approval (resume_context.py:1702) has no real_home argument. Proposed: resolve REAL_HOME from the environment first (mirroring agy_quota), have resume_context pass _real_home() explicitly, and require the LFWH-ST-02 fixture to override both HOME and REAL_HOME. | fixed in 0faa0c94 |
| 2 | Minor | task_03_quota_resets_charter_init_and_check_tasks_badge.md:Definition of Done | "exports extract_cached_quota_snapshot (V2)" has no covering scenario now that LFWH-ST-02 has moved to task_02. Proposed: add a V2 test in test_lfwh_charter_init_and_quota_integration.py covering the populated read-only DB, a missing DB returning None without creating files, and a corrupt DB returning None. | fixed in 0faa0c94 |
| 3 | Minor | task_02_runner_worktree_isolation_and_local_release_sync.md:Decisions Already Made (agy_dispatch) | "call inject_worktree_kit_env as the last step of _isolate_launch_env" does not cover the ws-is-None early return at agy_dispatch.py:110-111. Proposed: state that injection wraps both return paths of _isolate_launch_env. | fixed in 0faa0c94 |

Raw output:

```text
Position: concerns
Strongest-Objection: The new single quota reader falls back to persona_config.get_real_home(), which ignores REAL_HOME when HOME sits inside an antigravity_homes profile, so the documented "isolated REAL_HOME" fixture can silently read the host's live session store.
Verdict: PASS
```

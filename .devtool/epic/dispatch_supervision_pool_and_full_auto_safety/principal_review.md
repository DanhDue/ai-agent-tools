# Principal Review: dispatch_supervision_pool_and_full_auto_safety

## Round 1

- **Date**: 2026-12-18T03:47:34Z
- **SHA**: 7c7c8fe9706d83746b586de4da632937ef308c5b
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: Root-only process snapshots cannot guarantee cleanup of detached descendants after reparenting.
- **Raw log**: `build/reviews/dispatch_supervision_pool_and_full_auto_safety_principal_round1_7c7c8fe.raw.log`

### Red-Team Top-3 Risks

1. Detached workers can escape teardown or survive process-table failures.
2. Conflicting pivot-key rules permit cap bypasses and reject legitimate decisions.
3. Finalization can destroy observation recovery state before audit persistence.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | dispatch_supervision_pool_and_full_auto_safety.md:180, “Least-Confident Decisions / LCD-1” | Re-snapshotting from the original root cannot discover descendants reparented to PID 1, including children detached inside a SIGTERM handler. The read-only PPID probe reproduced this loss of reachability; detached verification launches exist at `skills/dev-implementation/resources/scripts/run_task_checks.py:594`. Proposed: retain captured process identities independently of root ancestry, expand discovery from surviving captured processes, and define containment or an explicit Stop condition for late detached forks. Add a SIGTERM-handler fork regression. | fixed in ce6844f8 |
| 2 | Important | task_01_persona_argv_process_tree_and_dead_review_gc.md:132, “Decisions Already Made” | Calling existing `is_protected_pid()` for snapshot members violates the single-fork contract: its default lookup launches another `ps` per PID (`scripts/_process_safety.py:73`, `:91`). The probe counted ten extra forks for ten checks. The specified two-second subprocess timeout also contradicts the spec’s 1.15-second teardown bound. Proposed: obtain command identity in the unified snapshot, supply a table-backed protection lookup, and enforce a shared time budget with slow-command probes. | fixed in ce6844f8 |
| 3 | Important | task_01_persona_argv_process_tree_and_dead_review_gc.md:100, “BDD SCENARIOS / DSPF-FR-01” | Process-table failure returns an empty snapshot, while the prescribed reaper signals only snapshot targets. This removes the existing group termination fallback at `scripts/agy_dispatch.py:416`, contradicting the spec’s promised `os.killpg` degradation. Proposed: distinguish discovery failure from an empty tree, retain protected group termination, and report incomplete descendant cleanup before releasing ownership. Test missing, failing, and timed-out `ps`. | fixed in ce6844f8 |
| 4 | Important | 2026-12-18-dispatch-supervision-pool-and-full-auto-safety-design.md:127, “Component Design / Dead-PID Review Worktree Auto-Prune” | The automatic sweep can force-remove a branch worktree or recursively delete an unregistered directory based solely on its basename and a dead PID. Actual review worktrees are created detached (`skills/dev-implementation/resources/scripts/proof_workspace.py:164`), and registration/branch information is available to GC (`scripts/worktree_gc.py:276`). Proposed: require consistent review ownership and detached-registration checks across both sweep paths; preserve unknown directories instead of falling back to unconditional `rmtree`. Add branch-worktree and unregistered-directory preservation tests. | fixed in ce6844f8 |
| 5 | Important | task_02_full_auto_decision_schema_and_pivot_cap.md:123, “Decisions Already Made / Anti-bypass pivot_key normalization” | Lines 125–126 permit structural overrides and category-dependent stage keys, contradicting the spec’s deterministic stage-only key. Changing the category therefore mints another allowance. The runner independently computes `<unknown-path>::<category>` for an empty location (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:5679`), producing another namespace. Proposed: define one canonicalization function used by validation, counting, and the runner; prohibit structural overrides and category suffixes on epic-stage keys. Test alternating interactive and runner calls. | fixed in ce6844f8 |
| 6 | Important | task_02_full_auto_decision_schema_and_pivot_cap.md:120, “Decisions Already Made” | The explicit-key regex rejects legitimate canonical keys such as `scripts/triage_pass2.py::triage_pass2`; the terminal probe confirmed this. Such keys are produced by `scripts/full_auto_mode.py:747`. Proposed: accept explicit keys equal to the derived canonical key before checking synthetic suffixes. Extend DSPF-EC-02 to supply matching explicit keys for authentic `_pass1`, `_pass2`, and `_r1` symbols. | fixed in ce6844f8 |
| 7 | Important | task_02_full_auto_decision_schema_and_pivot_cap.md:101, “Verification / V3” | Task 02 enables counting before Task 05 migrates the runner. The runner already calls `record_pivot_attempt()` at `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:5702`, then calls `log_decision()` without the opt-out at `:5713`. Its first FIX_LOOP will consequently hit the newly enabled cap, breaking the required acceptance regression before Task 05 is reachable. Proposed: migrate this caller atomically in Task 02, update ownership accordingly, and require the first runner pivot to pass at that intermediate commit. | fixed in ce6844f8 |
| 8 | Important | task_03_pooled_entitlement_supervision_watchdog_and_telemetry.md:139, “Decisions Already Made / Queue & Concurrency Telemetry” | One execution timestamp cannot describe multiple attempts separated by reacquisition. Dispatch currently records one aggregate interval (`scripts/agy_dispatch.py:1043`, `:1083`) around a retry loop (`:1242`). Choosing the first spawn includes retry waiting; choosing the last drops earlier execution. Proposed: record per-attempt execution intervals and aggregate dispatch counts separately. Add a retry fixture containing an acquisition gap and overlapping workers. | fixed in ce6844f8 |
| 9 | Important | task_04_worker_pool_slug_guard_and_observation_sweep.md:123, “Decisions Already Made / Pass 1 observations Retention” | Unlinking the sidecar before finalization creates a crash-loss window. `merge_slot()` clears heartbeat counters (`skills/dev-implementation/resources/scripts/manage_worker_pool.py:1833`) before finalization appends the audit entry (`:2304`). A crash between these operations leaves neither durable copy for `--resume-merge`. Proposed: retain an excluded finalization journal until the audit record is durably committed; recover and deduplicate from it. Inject failures before merge, after merge, and before audit commit. | fixed in ce6844f8 |
| 10 | Important | task_04_worker_pool_slug_guard_and_observation_sweep.md:114, “Decisions Already Made / Checkout Validation” | The proposed guard trusts discovery that can return no slug for a branch-only checkout. `_discover_epic_slug_from_checkout()` reads metadata and checks a limited ref fallback; it does not inspect the checked-out branch (`skills/dev-implementation/resources/scripts/manage_worker_pool.py:2568`). The probe returned `None` for an existing `epic/demo-epic` branch. The task also names a `repo_root` parameter where the actual function receives `parser` (`:2604`). Proposed: preserve the real signature, resolve the root internally, inspect the current branch, and reject missing or conflicting authority. Add branch-only and metadata/branch disagreement cases. | fixed in ce6844f8 |
| 11 | Important | task_05_brief_contracts_runner_parity_docs_and_section54.md:25, “Requirement Analysis / lifecycle_runner.py parity” | Empty-pool runner launches bypass the dispatcher that will own the new host lock and supervision. `ModelDispatcher.dispatch()` delegates only when the pool is nonempty, then directly spawns otherwise (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:1229`, `:1241`); the stub probe confirmed this route. Proposed: route empty-pool agy launches through the shared dispatcher and explicitly cover liveness/watchdog parity for direct branches. Test concurrent runner/CLI launches against one host profile. | fixed in ce6844f8 |
| 12 | Important | task_05_brief_contracts_runner_parity_docs_and_section54.md:134, “Decisions Already Made / Failed-slot preservation” | The required reset guard belongs to `manage_worker_pool.py`, outside this task’s Allowed files, and Task 04 does not own that change. Existing sync resets and cleans before consulting preservation state (`skills/dev-implementation/resources/scripts/manage_worker_pool.py:1045`), while counter carry-forward drops the proposed marker (`:562`, confirmed by probe). Proposed: assign status/marker persistence and the pre-reset guard explicitly to Task 04; let Task 05 emit the agreed state. Verify preservation through direct CLI sync and runner resume. | fixed in ce6844f8 |

Raw output:

```text
Position: concerns
Strongest-Objection: Root-only process snapshots cannot guarantee cleanup of detached descendants after reparenting.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-18T04:11:38Z
- **SHA**: c5bcb2ac9b316877f9935049eed94c24fc5545a3
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Scope**: delta from round 1 (7c7c8fe)
- **Position**: concerns
- **Strongest-Objection**: The reservation protocol permits a second FIX_LOOP while pivot_counts remains 1.
- **Raw log**: `build/reviews/dispatch_supervision_pool_and_full_auto_safety_principal_round2_c5bcb2a.raw.log`

### Red-Team Top-3 Risks

1. Runner and interactive callers can bypass the shared pivot cap.
2. A failed re-snapshot can abandon captured lock-holding descendants.
3. Dispatches that never spawn can inflate execution concurrency.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/dispatch_supervision_pool_and_full_auto_safety/task_02_full_auto_decision_schema_and_pivot_cap.md:129 | [NEW_REGRESSION] Decisions Already Made: reservation consumption requires enforce_pivot_cap=True, but Task 05:135 mandates False for runner logging. The runner therefore leaves a pending reservation that a subsequent interactive call redeems. The in-memory protocol probe accepted two decisions with pivot_counts==1, violating DSPF-AR-02. Proposed: consume reservations on every corresponding FIX_LOOP append, including enforcement-disabled calls; bind reservations to their originating decision and test runner→interactive and concurrent redemption. | fixed in 8c4d852b |
| 2 | Important | .devtool/epic/dispatch_supervision_pool_and_full_auto_safety/task_02_full_auto_decision_schema_and_pivot_cap.md:131 | [INCOMPLETE_FIX] Decisions Already Made: legacy reservation redemption bypasses the canonical count check. After an interactive stage pivot, the unchanged Wave 1 runner computes another category-based key at skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:5679 and reserves it at :5702. This branch accepts that reservation despite the canonical stage count already being 1; changing categories repeats the bypass. Proposed: reject legacy redemption when the canonical pivot is already consumed, and extend DSPF-AR-02 with interactive→legacy-runner calls using different categories before Task 05. | fixed in 8c4d852b |
| 3 | Important | .devtool/epic/dispatch_supervision_pool_and_full_auto_safety/task_01_persona_argv_process_tree_and_dead_review_gc.md:139 | [INCOMPLETE_FIX] Decisions Already Made: a failed grace-loop snapshot returns empty targets (:133), breaks polling, and leaves SIGKILL escalation operating on empty cur sets. The fallback covers only initial discovery failure. Previously captured SIGTERM-ignoring descendants—including detached verification processes created at skills/dev-implementation/resources/scripts/run_task_checks.py:594—can retain locks. Proposed: preserve the last successful protected target set across discovery failures, perform bounded fallback cleanup, return discovery_ok=False, and add a successful-initial-snapshot→failed-re-snapshot regression to DSPF-FR-01. | fixed in 8c4d852b |
| 4 | Important | .devtool/epic/dispatch_supervision_pool_and_full_auto_safety/task_03_pooled_entitlement_supervision_watchdog_and_telemetry.md:139 | [NEW_REGRESSION] Decisions Already Made / Queue & Per-Attempt Concurrency Telemetry: testing whether exec_intervals is non-empty treats new zero-spawn records as legacy execution. A queued slot_busy result with exec_intervals=[] acquires a fictitious ts_start→ts_end execution interval; scripts/agy_dispatch.py:1083 records returned dispatch results regardless of spawning. This violates DSPF-AR-03’s queue exclusion. Proposed: use legacy fallback only when the field is absent; an explicitly empty array contributes zero execution intervals while still counting the dispatch and queue wait. Add zero-attempt lock-timeout and preflight-failure cases. | fixed in 8c4d852b |

Raw output:

```text
Position: concerns
Strongest-Objection: The reservation protocol permits a second FIX_LOOP while pivot_counts remains 1.
Verdict: CHANGES REQUIRED
```

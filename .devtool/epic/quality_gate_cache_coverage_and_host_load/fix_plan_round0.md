# Fix Plan Round 0 — Pre-Review Gate: GFHS-ST-04 holder release race

Status: **PLANNED** (Role 2.1 `fix-planner`). Halt criteria: none. Epic `quality_gate_cache_coverage_and_host_load`, HEAD `8fc27184`, merge base `a4e5324b`.

## Context

The Pre-Review Gate failed at `tests/test_gfhs_fast_path_and_runner.py:937`: `test_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat` raised on `assert observed_before_release is True`. The Role 2.3 fixer returned `BLOCKED`. Its diff touches the ST-04 function, which lies outside the line ranges in the reason of Task 04's `(amend)` bullet (L218-L233 and L1164-L1168).

## Root cause (checked against source)

The race is in the test, and it is the same at the merge base and at HEAD. The holder releases slot 1 a fixed 0.60s after `quality_active.json` first appears. The first `waiting_for_host_slot=True` write needs one full `heartbeat_interval` (0.15s) of blocked polling plus about 10 git spawns, roughly 0.27s on an idle host. On a loaded host this path takes longer than 0.60s, so the test first sees the waiting heartbeat after `holder_released` already exists.

- The ST-04 body is byte-identical: merge-base L817-L931 equals HEAD L823-L937. The +6 offset comes from Task 04's `_run_vpr_cli` amendment.
- The branch does not change the `acquire_heavy_capability_slot` loop. Its first tick comes only after `hb_interval` (`_host_heavy_semaphore.py:549-551`). `_QualityRunCoordinator` is also untouched.
- The new base-ref resolution (`verify_polyglot_registry.py:3256-3271`) runs before `coordinator.mark_running()` (`:2489`), so it finishes before the holder's clock starts.
- The branch changes inside the holder's window:
  - the `use_cache` branch;
  - `_resolve_outer_host_load_gate` (`:1916`), which only parses environment variables.
- These run outside it:
  - the load gate, which runs only once the slot is held (`_host_heavy_semaphore.py:571-588`);
  - `classify_host_pressure_sigkill`, which runs only after a non-zero exit;
  - `preflight_low_swap_disk`, which has no product caller.
- At the merge base, the gfhs suite is already serial in `TIMING_SENSITIVE_SUITES`. The gate's `test` capability runs `verify.sh --suites-only --full --quiet`, so the load came from outside the run.
- The fixer's numbers fit this cause: equal medians inside the window, 10/10 git spawns on both sides, and its delay seam flips both revisions at 30–40ms per spawn. I did not re-run them, because this session was read-only.

## Ruling

1. **In scope.**
   - QGCCH-EC-05's Then clause (`bdd_scenarios.md:86`) requires `tests/test_gfhs_fast_path_and_runner.py` to pass.
   - Goal 5 / Obs 2416 targets wall-clock harness races in this same file.
   - Task 04 already owns an `(amend)` on this exact path, and its V3 REGRESSION row runs the file.
   - The fix changes no production code, contract, BDD scenario or protected path.
   - Leaving the test alone keeps an intermittent false FAIL in every Pre-Review Gate and Gate 4 run. Serialisation cannot help further.
2. **This plan is the authorisation of record. Do not edit Task 04.**
   - The existing `(amend)` bullet already authorises the path: `audit_epic.py:316-332` matches on the exact path and never parses the reason.
   - Editing either Task 04 copy inside a fixer diff halts with `CRITICAL_CONFLICT` under the post-fix scope check (`orchestration-roles.md` §4 item 4). The Orchestrator may not edit `Allowed files`.
3. **Scenario meaning is kept.**
   - Every assertion stays. Line 936 bounds the waiting heartbeat at 5.0s.
   - Line 937 now holds by construction: a waiting tick is emitted only from the blocked acquire loop, and release waits for the test to observe it.
   - The 0.60s Given becomes a minimum hold, which is fixture tolerance.
   - The dropped implicit bound (first tick within about 0.60s of the first write) is not in the Then clause.
   - Semaphore-level cadence is still covered by `tests/test_gfhs_semaphore_and_estimator.py:785-803`.
   - If the heartbeat never appears, L936 fails after 5s and both processes are reaped. The 10.0s trigger cap keeps an orphaned holder from spinning forever.

### Extended `(amend)` reason (recorded here only)

- `tests/test_gfhs_fast_path_and_runner.py` (amend) — QGCCH-EC-05 default `D3NEXUS_HOST_LOAD_MAX="0"` and `D3NEXUS_HOST_MEMORY_GATE="0"` in `_run_vpr_cli` at L218-L233 and replace brittle `elapsed < 2.0` wall-clock check with structural re-entrancy assertions + `elapsed < 30.0` at L1164-L1168; QGCCH-EC-05 / Obs 2416 (fix_plan_round0.md) gate the GFHS-ST-04 slot holder's release on the test observing the waiting heartbeat (0.60s hold kept as a floor, trigger wait capped at 10.0s) in `_run_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat` at L833-L944 with no assertion changed

If this text is ever written into the task files:
- Write it as line 33 of both `.devtool/epic/quality_gate_cache_coverage_and_host_load/task_04_polyglot_runner_base_ref_plan_nocache_and_attribution.md` and `.devtool/features/done/task_04_polyglot_runner_base_ref_plan_nocache_and_attribution.md`.
- Make both copies identical, in one commit. `check_task_tamper` (`run_task_checks.py:248-279`) enforces this.
- Make that commit in a Role 2.1 epic-update session before Gate 4, outside any fixer's `pre_sha..HEAD` range.

### What editing a done task's `Allowed files` would invalidate

- **Recorded evidence:** not invalidated.
  - Evidence binds `head`, `tree` and `patch_id`, plus each row's `command` and `expect` (`task_contract.py:1391-1407`, `:1476-1484`).
  - `tree` excludes `.devtool/` (`task_contract.py:1163-1180`).
  - The done gate runs only on the transition to done (`sync_task_status.py:1277`, `run_task_checks.py:1005`).
- **Negative proof:** made stale by both edits.
  - The receipt is keyed on `code_tree_sha`, `merge_base_sha` and `rows_digest` (`audit_epic.py:354-362`).
  - Task files are not excluded metadata (`verify_polyglot_registry.py:888-893`), so a task edit changes `code_tree_sha`.
  - The test edit changes `code_tree_sha` too, so the receipt bound to `8fc27184` goes stale either way. Gate 4 re-runs `prove-tests` regardless.
  - `rows_digest` covers RED rows only (`prove_epic_tests.py:126-129`).
- **Audit:** never fails on this edit.
  - It shows under `Grader amendments` (`audit_epic.py:234-245`).
  - That section does not feed `failed` (`audit_epic.py:449-458`).

The task edit itself invalidates nothing. The real blocker is §4.4, and leaving Task 04 untouched (this plan) avoids it.

## Changes (Role 2.3 `review-fixer`, `apply-plan`)

Edit only `tests/test_gfhs_fast_path_and_runner.py`, and only inside `_run_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat`:
1. After `holder_released = tmp_path / "holder_released"`, add `release_trigger = tmp_path / "holder_release_trigger"`.
2. In the holder script, after `"hold_sec = float(sys.argv[5])\n"`, add `"release_trigger = pathlib.Path(sys.argv[6])\n"`.
3. In the holder script, after `"time.sleep(hold_sec)\n"`, add:
   ```text
   "trigger_deadline = time.monotonic() + 10.0\n"
   "while not release_trigger.exists() and time.monotonic() < trigger_deadline:\n"
   "    time.sleep(0.01)\n"
   ```
4. In the holder argv, append `str(release_trigger),` after `"0.60",`.
5. Right after `assert observed_before_release is True`, add `release_trigger.write_text("go", encoding="utf-8")`.

Change nothing else: no assertion, no timeout, not the `0.60` hold, not `--heartbeat-interval 0.15`, and no other function. No `.devtool/**` edits.

## Verification (Tier 1; start after the running gate releases the worktree)

1. `python3 -m pytest -q --tb=short tests/test_gfhs_fast_path_and_runner.py -k st_04` passes 5 times in a row.
2. With the delay seam (`PYTHONPATH=/private/tmp/claude-501/-Users-danhdueexoictif-AllProjects-ai-agent-tools--worktrees-quality-gate-cache-coverage-and-host-load/174f647b-181f-4700-a8a7-cfca6313311b/scratchpad/seam` plus `ST04_GIT_DELAY_MS=40`, then `=100`), the same command passes. HEAD failed at 40.
3. **Negative control** (throwaway copy only):
   - Disable `on_wait_tick` and run the test.
   - It should fail at the `_wait_for_condition` assertion after about 5s.
   - `pgrep -f hold_slot1.py` should then return nothing.
4. Task 04's V3 REGRESSION row, verbatim: `python3 -m pytest -q --tb=short --maxfail=3 tests/test_gfhs_fast_path_and_runner.py tests/test_ghc_runner_integration.py tests/test_polyglot_gate4.py tests/test_g4t_capability_cache.py tests/test_vlh_host_gate_and_contract_warn_integration.py` exits 0.
5. `ruff check tests/test_gfhs_fast_path_and_runner.py && ruff format --check tests/test_gfhs_fast_path_and_runner.py && mypy tests/test_gfhs_fast_path_and_runner.py --ignore-missing-imports --follow-imports=silent` exits 0.
6. **Scope:**
   - `git diff --name-only <pre_sha>..HEAD` lists exactly `tests/test_gfhs_fast_path_and_runner.py`.
   - Every hunk falls inside the ST-04 function.
   - `git status --porcelain -uall` is empty.
7. The Orchestrator then dispatches a fresh `gate4-verifier` for the Pre-Review Gate (`--profile pr`). The negative proof re-runs at Gate 4.

## Commit (no trailer lines)

```text
[QUALITY_GATE_CACHE_COVERAGE_AND_HOST_LOAD] Fix GFHS-ST-04 slot holder release race

- Gate holder release on the test observing the waiting heartbeat (fix_plan_round0.md)
- Keep the 0.60s hold as a floor and cap the trigger wait at 10.0s
```

## Gate 5 disclosure

- `existing-tests-amended` now includes the ST-04 change.
- The audit's `Existing tests` line will show Task 04's design-time reason. The Gate 5 report must point to `fix_plan_round0.md` for the ST-04 extension.
- **Kit gap (follow-up, not this epic):** no Stage 3 agent can add a new `(amend)` bullet without `CRITICAL_CONFLICT`.
  - The fix-planner is read-only.
  - The Orchestrator is barred from `Allowed files`.
  - §4.4 halts a fixer that edits task files.
  - This conflicts with `worker-execution-rules.md:21`.

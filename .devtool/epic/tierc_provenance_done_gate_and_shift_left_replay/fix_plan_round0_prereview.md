# Pre-Review Gate Round 0 Root-Cause & Fix Plan (`e2f32b2f` vs `ecd956e7`)

## Executive Classification (29 Failing Suites / 11 Root Causes)

| Track | Cluster | Suites | Root Cause | Policy Boundary | Requires Role 1.0? |
|---|---|---:|---|---|---|
| **Track 1 — Pure TPDR Production/Doc Fixes** | **A** | 19 | `skills/dev-implementation/SKILL.md` is `4617` words (`> 4500` global cap; `> 4490` in `tests/test_phase3_watchdog_se12_and_c7.py:1208`) after Task 05 doc additions | In-scope doc edit only; zero test or protected-path edits | No (safe once Track 3 is decided) |
| **Track 1** | **B1** | 1 | `replay_task_text.py::replay_task()` (`L1272-1277`) changed Python return code from `(0, ['SKIP: ...'])` to `(3, ['SKIPPED: ...'])`, breaking `test_check_epic_readiness.py:1310`; `TPDR-ST-05` only asserts CLI exit `3` + `SKIPPED:` | In-scope production edit only (`replay_task_text.py`) | No |
| **Track 1** | **B2** | 1 | `task_contract.py::_is_devtool_only_ancestor()` (`L1463-1522`) accepts a commit touching the in-progress task's own `evidence/<task_id>.json` (and empty commits), breaking `test_sync_task_status.py:985` | In-scope production edit only (`task_contract.py`) | No |
| **Track 1** | **B3** | 1 | `check_epic_readiness.py` passes `replay_worktree=None` unconditionally to `replay_epic_in_worktree` at `L1395-1400` and `L1734`, breaking 3-arg mock in `test_inter_epic_dependencies.py` | In-scope production edit only (`check_epic_readiness.py`) | No |
| **Track 1** | **B5** | 1 | `resolve_task_quality_plan.py::_format_shift_left_extra_lines()` (`L1922-1934`) emits 1 line per `(stack, capability)` (`8` extra lines on 2-stack repo -> `16 > 10`), breaking `test_slqr_end_to_end_acceptance.py:651` | In-scope production edit only (`resolve_task_quality_plan.py`) | No |
| **Track 1** | **B6** | 1 | `replay_task_text.py::replay_task()` (`L1294`) dropped the `test_directives` guard on `# 1b` RED execution, causing prod-only `task_2.md` in `test_execution_infra_acceptance.py:134` (`EVI-AR-01`) to execute RED (`python3 tool.py red2` -> exit `0`) | In-scope production edit only (`replay_task_text.py`) | No |
| **Track 2 — Latent Pre-Existing Production Bugs** | **B7** | 1 | `run_external_review.py::_is_review_metadata_path()` (`L2435-2448`) omits `.devtool/state/` (`review_runtime.json`), so under parallel `verify.sh` load (`> 5s`) `_report_freshness_baseline_ts` picks the principal-review commit and rejects `build/demo.xml` as stale in `test_mrtr_prompts_and_symmetry_integration.py:387` | Out-of-scope production file (`run_external_review.py`); zero test edits | Disclosure / opt-in authorization (`out-of-scope-fix`) |
| **Track 2** | **D1** | 1 | `scripts/_process_safety.py::terminate_process_tree()` (`L466-485`) busy-waits `0.1s` on unreaped zombie `root_pid` (`os.kill(pid, 0) == 0`), starving `_without_unreaped_dead()` of `< 0.05s` budget under parallel CPU load in `test_dspf_dispatch_supervision_and_telemetry_integration.py:2127` | Out-of-scope production file (`scripts/_process_safety.py`); zero test edits | Disclosure / opt-in authorization (`out-of-scope-fix`) |
| **Track 3 — Hard Escalation Blockers** | **B4** | 1 | **Existing Test Lock (`VINT-AR-04`) vs Approved `TPDR-ST-01` (`#2149`)**: locked `tests/test_stack_lifecycle_registry.py:1365-1378` explicitly asserts `GREEN` row is skipped (`len(warns) == 1`), whereas approved TPDR Spec/HLD/Task 01/`test_tpdr_provenance_and_c2_integration.py:674-678` explicitly require C2 warnings across `RED`/`GREEN`/`REGRESSION`/`TIER-C` (`len(warns) == 2`) | **CRITICAL_CONFLICT + EXISTING_TEST_LOCK_CONFLICT** | **YES (mandatory)** |
| **Track 3** | **C1** | 1 | **Pre-Epic Regression (`3e8cadcc`/`237b82f4` on base `ecd956e7`)**: pre-epic commits added `--settings '{...}'` to `scripts/persona_config.py::build_dispatch_argv` (`cli='agy', mode='read-only'`) and pinned it in `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py:69-70` without updating locked `tests/test_fpg_persona_config.py:424` | **PRE_EPIC_OUT_OF_SCOPE_REGRESSION + EXISTING_TEST_LOCK_CONFLICT** | **YES (mandatory)** |
| **Track 3** | **C2** | 1 | **Pre-Epic Regression (`3e8cadcc`/`237b82f4`) + Protected Path**: pre-epic commits added `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py` without registering it in **protected** `scripts/verify.sh`, failing `tests/test_g4t_verify_flags.py:135` (`{'tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py': 0}`) | **PRE_EPIC_OUT_OF_SCOPE_REGRESSION + PROTECTED_PATH_MODIFICATION** | **YES (mandatory)** |

**Summary:** 24 suites = pure TPDR production/doc fixes; 2 suites = latent pre-existing load-sensitive production fixes (outside TPDR `Allowed files`); **3 suites = irreconcilable policy conflicts requiring Role 1.0 authorization before any fix run.**

---

## Same-Family Enumeration

1. **Cluster A — Skill Cap & Token Contracts (`skills/dev-implementation/SKILL.md`)**
   - All 19 failing suites stem from the single word count (`4617` words) of `skills/dev-implementation/SKILL.md`.
   - Strictest ceiling across the entire test suite is `<= 4490` words in `tests/test_phase3_watchdog_se12_and_c7.py:1208` (all other 18 suites assert `<= 4500`). Target after trim: **`<= 4475` words** (trim `>= 142` words).
   - Sibling governed docs checked: `skills/dev-designer/SKILL.md` (`<= 22528` B), `skills/dev-lifecycle/SKILL.md` (`<= 2495` words), `rules/CRITICAL_RULES.md` (`<= 8192` B / `1000` words) — none failed.
   - Mandatory tokens that MUST survive trimming in `skills/dev-implementation/SKILL.md`: `sweep-observations`, `duplicate`, `package_epic.py`, `--check-only`, `--revise`, `replay_proof.json`, `--replay-worktree`, `SKIPPED:`, `exit 3`, `<= 20`, `.devtool/`-only amendment, `deviations_from_task`, `d3nexus lifecycle-runner`, `review-report`, `critic-report`, `--review-not-due`, `--critic-not-due`, `no post-convergence critic pass`, `MAX_ROUNDS_BLOCKERS_REMAINING`, `Pre-Review Gate`, `--profile pr`, `dev_config.py resolve`, `dev_config.py dispatch`, `dev_config.py dispatch-wave`, `gemini-4-hydrogen-xhigh`, `Bounded Context Injection`, `Decisions Already Made`, `strict spec fidelity`, `No Reconstructed Logic`, `Immutable Real Artifacts`, `Gate 4 in full`, `run_external_review.py triage`, `orchestration-roles.md`, `d3nexus worktree-gc`, `_worktree_storage.py exec`, `build_isolated_python_env`, `UV_NO_SYNC=1`, `TierBContractAdapter`, `TierCTaxonomy`, `PoolWorkspaceStrategy`, `TriageSurfaceRegistry`, `--rebind-if-code-unchanged`, `REBIND_INELIGIBLE`, `check_code_impact.py`, `record_failure_baseline.py`, `compare_failure_sets.py`.
   - Safe trim targets (`~150-170` words total, keeping every required token above): tighten verbose prose in Phase 2 step 5 (`Mid-Stage-3 Amendment Resume`, moving procedural detail to `references/worker-execution-rules.md`), Phase 0 (`Open-Observation Replay` + `Two Placeholders` intro sentence), Phase 1 (`Automated Gate 3 Bootstrap` prose repetition), and Phase 4 (`Fixes after the last task` phrasing).

2. **Cluster B1 — `replay_task_text.py` Skip Return Contract (Python API vs CLI)**
   - All direct Python callers of `replay_task_text.replay_task(..., run_rows=True)`:
     - `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py:1307-1311`: expects `code == 0` and `any(m.startswith('SKIP:') for m in msgs)`.
     - `skills/dev-implementation/resources/scripts/test_replay_and_measure.py:118`: has `test_directives` -> does not skip.
     - `tests/test_tpdr_replay_engine_integration.py:573` (`TPDR-AR-05`): has `run_directives` -> fails scope guard (`code != 0`).
     - `skills/dev-implementation/resources/scripts/replay_task_text.py:1616` (`replay_epic_in_worktree`): pre-checks `_task_skip_reason` at `L1599`, plus handles `replay_task` return at `L1619-1627`.
   - All CLI callers of `replay_task_text.py <task.md> --run-rows`:
     - `tests/test_tpdr_replay_engine_integration.py:522-538` (`TPDR-ST-05`): asserts `replay_task_text.EXIT_SKIPPED == 3`, CLI `returncode == 3`, `'SKIPPED:' in stdout`, and `task_path.name in stdout`.
   - Sibling skip path: `SKIP_ENV:` (missing toolchain / unset `Needs:` in `replay_task()` `L1298, L1315, L1344, L1368`) MUST keep returning `(EXIT_SKIPPED, ['SKIP_ENV: ...'])` so `replay_epic_in_worktree` records `skipped_env_tasks` (`TPDR-EC-05`, `TPDR-FR-05`).

3. **Cluster B2 — `_is_devtool_only_ancestor` Callers & Empty/Own-Evidence Commits (`task_contract.py`)**
   - Only caller in the codebase: `task_contract.py::evaluate_done_gate()` (`L1651-1657`).
   - Sibling checks in `audit_epic.py` do not call `_is_devtool_only_ancestor`.
   - Edge cases in the same family:
     1. Committing the in-progress task's own evidence file (`.devtool/epic/<epic>/evidence/<task_id>.json`) between `red` and `verify` (`test_sync_task_status.py:971-988`) — must be rejected (not a contract amendment).
     2. Empty commits (`git commit --allow-empty`, where `git show --name-only` emits `paths == []`) — must also be rejected (`if not paths: return False`), because `any(not p.startswith('.devtool/') for p in [])` vacuously evaluates to `False`.
   - Preserves `TPDR-HP-02`, `TPDR-EC-02` (`<= 20` linear commits, `21` fails, merge commit fails, non-`.devtool/` commit fails), `TPDR-AR-02`, and `TPDR-ST-06` (which commits `amendment_note.md`, `task_02_beta.md`, `handoff.md`, `.devtool/features/task_02_beta.md` — never `evidence/task_01_alpha.json`).

4. **Cluster B3 — `replay_epic_in_worktree` Call Sites in `check_epic_readiness.py`**
   - Enumerated ALL call sites of `replay_epic_in_worktree` in `check_epic_readiness.py`:
     1. `check_baseline()` at `L1395-1400` (`replay_worktree=ctx.replay_worktree`).
     2. `replay_with_prerequisites()` at `L1734` (`replay_worktree=wt_arg`).
   - Both call sites must omit the `replay_worktree` kwarg whenever its value is `None` so pre-existing 3-arg mocks/callers (`mock_replay(root, epic, timeout=600)` in `test_inter_epic_dependencies.py`) remain backwards-compatible while `--replay-worktree <path>` (`TPDR-EC-05`, `TPDR-FR-05`) still forwards `replay_worktree=path`.

5. **Cluster B4 — `TierCTaxonomy.check_tier_c_rows` Call Sites (Existing Test Lock Conflict)**
   - Production caller: `skills/dev-implementation/resources/scripts/check_task_contract.py`.
   - Test callers:
     - `tests/test_stack_lifecycle_registry.py:1365-1378` (PRE-EXISTING LOCKED TEST): asserts `GREEN` row is skipped (`len(warns) == 1`) with comment `# TierCTaxonomy active_stacks precedence, non-TIER-C row skip, empty root skip`.
     - `tests/test_tpdr_provenance_and_c2_integration.py:669-678` (`TPDR-ST-01`): asserts `GREEN`, `REGRESSION`, and `TIER-C` rows ALL emit C2 warnings (`len(warns_a) == 3`, explicitly asserting `:V2:` `GREEN` warning).
     - `tests/test_tpdr_e2e_acceptance_integration.py:884` (`TPDR-ST-06`): asserts `C2` row with `DOCKER_LIVE` produces `([], [])`.
   - The design spec's Pinned Existing-Test Audit missed `tests/test_stack_lifecycle_registry.py:1365-1378`. No production-only implementation can satisfy both `len(warns) == 1` and `len(warns) == 3` on identical `GREEN` + `TIER-C` rows with empty `needs`.

6. **Cluster B5 — `format_compact_plan` Call Sites & Line-Count Contract (`resolve_task_quality_plan.py`)**
   - All callers:
     - `resolve_task_quality_plan.py::main()` (default compact CLI output).
     - `tests/test_slqr_end_to_end_acceptance.py:651` (both unit & `_Integration`): asserts `5 <= len(lines) <= 10` on a 2-stack (`python`, `web`) scaffolded repo (currently `8` base lines + `8` audit/security lines = `16`).
     - `tests/test_slqr_quality_plan_resolver.py`: asserts compact plan tokens (`QUALITY PLAN`, `TESTS [...]`, `FLOORS:`, `CACHE-BUST:`, `TIER-B [...]`, `VERIFY:`).
     - `tests/test_tpdr_resolver_and_prereview_integration.py:428-478` (`TPDR-HP-04`) and `L605-611` (`TPDR-ST-04`): asserts `CONTRACT-MAP:`, `PR-IMPACT:`, `anti_stub`, `license`, `security`, `public_api`, `ack/waiver`, `apps/web-app/src/wasm/**`, and `--json` `audit_security_rows`.
   - Consolidating `plan.audit_security_rows` into **1** `TIER-B [audits/security]: ...` line reduces the 2-stack scaffolded repo output from `16` lines to **`9` lines** (`<= 10`, with 1 line headroom) while keeping `--json` `audit_security_rows` untouched and preserving every TPDR token.

7. **Cluster B6 — `replay_task(..., run_rows=True)` `# 1b` RED Execution Guard (`replay_task_text.py`)**
   - All callers with `run_rows=True`:
     - `tests/test_execution_infra_acceptance.py` (`EVI-AR-01`): `task_1.md` & `task_2.md` have ONLY `prod_directives` (`test_directives == []`, `run_directives == []`); `task_2.md:V1` runs `python3 tool.py red2` which exits `0`.
     - `skills/dev-implementation/resources/scripts/test_replay_and_measure.py` (`EVI-HP-04`) & `tests/test_ohk_revise_and_replay.py` (`OHK-ST-02`): have non-empty `test_directives`.
     - `tests/test_tpdr_replay_engine_integration.py` (`TPDR-HP-05`, `EC-05`, `AR-05`, `FR-05`) & `tests/test_tpdr_e2e_acceptance_integration.py` (`TPDR-HP-06`, `EC-06`, `ST-06`, `AR-06`): all tasks that execute RED have non-empty `run_directives` (`TPDR-ST-05` has empty `changes_block` and skips before `# 1b`).
   - Gating `# 1b` on `if (test_directives or run_directives) and red_na is None and red_rows:` restores `EVI-AR-01` while executing RED on 100% of `test_directives` and `run_directives` tasks.

8. **Cluster B7 — `_is_review_metadata_path` vs `_bookkeeping_paths.py::ALWAYS_EXEMPT` (`run_external_review.py`)**
   - `scripts/_bookkeeping_paths.py::ALWAYS_EXEMPT` classifies `.devtool/state/**` (including `.devtool/state/review_runtime.json`, written by `update_sticky_review_config` during `run_external_review.py run --kind principal`) as bookkeeping.
   - `run_external_review.py::_is_review_metadata_path()` (`L2435-2448`) checks only `.devtool/GATE_LEDGER.md`, `.devtool/PROJECT_LEDGER.md`, and `.devtool/epic/<dir>/<review_file>` — missing `.devtool/state/...`.
   - Under parallel `verify.sh` load, `pr_proc` runs `> 5s`, so `_report_freshness_baseline_ts` fails to skip the principal-review commit and `check_bdd_traceability` rejects `build/demo.xml` (`mtime < baseline - 5.0s`).

9. **Cluster C1 & C2 — Pre-Epic Commits `3e8cadcc` / `237b82f4` (`persona_config.py` + `verify.sh`)**
   - `scripts/persona_config.py::build_dispatch_argv` (`cli == 'agy'`, `mode == 'read-only'`) emits `--settings <AGY_READ_ONLY_PLAN_SETTINGS_JSON>`.
   - Conflicting assertions:
     - `tests/test_fpg_persona_config.py:424` (locked): asserts exact string without `--settings`.
     - `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py:69-70` (added in `3e8cadcc`/`237b82f4`): asserts `--settings` + JSON payload IS present.
   - `scripts/verify.sh` registration check (`tests/test_g4t_verify_flags.py:135`): `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py` has count `0` in `SUITES`.
   - Protected-section traps in `scripts/verify.sh` if C2 is registered: MUST NOT append to Section 53 (`test_erif_ar_04`), Section 54 (`test_dspf_ar_05`), or Section 60 (`test_tpdr_hp_06` checks exact TPDR suite list) — must go in Section 33 (`fpg` / persona config) or a new Section 61.

10. **Cluster D1 — Process-Tree Reap Timing Under Parallel Load (`scripts/_process_safety.py`)**
    - `terminate_process_tree()` (`L466-485`) + `_without_unreaped_dead()` (`L328-344`) + caller `scripts/agy_dispatch.py::_terminate_process_group()`.
    - `root_pid` (`50802`) is a direct child whose `proc.poll()` runs *after* `terminate_process_tree()` returns, so `SIGKILL` turns it into a zombie (`Z`) for which `os.kill(50802, 0)` returns `0`. Step 4's `reap_end = min(deadline, time.monotonic() + 0.1)` burns `0.1s` polling the zombie; under parallel `verify.sh` load, `< 0.05s` remains for `_without_unreaped_dead()`, causing it to skip `ps` and emit `process_tree_discovery_incomplete: fallback=False surviving=[50802]`.
    - Must preserve `DSPF-EC-01` total elapsed ceiling (`<= grace + 0.5 + 0.15` in `tests/test_dspf_argv_tree_and_worktree_gc_integration.py:338`).

---

## Before/After Trace

### Cluster A (`skills/dev-implementation/SKILL.md` — 19 suites)
- **Before**: `4617` words (`> 4500` and `> 4490` in `tests/test_phase3_watchdog_se12_and_c7.py:1208`).
- **After**: Trim `>= 145` words of non-normative repetition (target `<= 4470` words), moving extended mid-Stage-3 amendment steps into `skills/dev-implementation/references/worker-execution-rules.md` while retaining every required contract token in `SKILL.md`.
- **TPDR BDD preservation**: `TPDR-FR-05` / `test_tpdr_replay_engine_integration.py:1456-1474` and all 19 cap/token suites pass.

### Cluster B1 (`skills/dev-implementation/resources/scripts/replay_task_text.py`)
- **Before**:
  - `replay_task()` `L1272-1277`: `return EXIT_SKIPPED, [f"SKIPPED: {task_path.name}: {skip_reason}"]`
  - `main()` `L1697-1710`: prints `msgs` and returns `code` directly.
- **After**:
  - `replay_task()` `L1272-1277`: `return 0, [f"SKIP: {task_path.name}: {skip_reason}"]` (preserving Python API for `test_check_epic_readiness.py:1310`; `SKIP_ENV:` paths keep returning `EXIT_SKIPPED`).
  - `replay_epic_in_worktree()` `L1619`: treat `code == 0 and msgs and all(m.startswith('SKIP:') for m in msgs)` as `skipped_tasks` (never `replayed_tasks`).
  - `main()` `L1705`: when `args.run_rows and code == 0 and msgs and all(m.startswith('SKIP:') for m in msgs)`, map `code = EXIT_SKIPPED` (`3`) and rewrite `'SKIP:'` prefix to `'SKIPPED:'` before printing to `sys.stdout`.
- **TPDR BDD preservation**: `TPDR-ST-05` (`EXIT_SKIPPED == 3`, CLI exit `3` + `SKIPPED:`, `check_epic_readiness --replay` exit `0` + `R8 SKIP`), `TPDR-EC-05`, `TPDR-FR-05`, and `test_check_epic_readiness.py:1310` all pass.

### Cluster B2 (`skills/dev-implementation/resources/scripts/task_contract.py`)
- **Before**:
  - `_is_devtool_only_ancestor(root, red_head, verify_head, max_commits=20)` (`L1463-1522`): only rejects `any(not p.startswith('.devtool/') for p in paths)`. Accepts commits modifying `.devtool/epic/<epic>/evidence/<task_id>.json` and empty commits (`paths == []`).
  - `evaluate_done_gate()` `L1656`: calls `_is_devtool_only_ancestor(layout.root, red_head, verify_head)`.
- **After**:
  - Add `own_evidence_rel: str | None = None` to `_is_devtool_only_ancestor`. Inside the commit loop (`L1521`): reject if `not paths or any(not p.startswith('.devtool/') for p in paths) or (own_evidence_rel is not None and own_evidence_rel in paths)`.
  - In `evaluate_done_gate()` (`L1656`): pass `own_evidence_rel=layout.evidence.relative_to(layout.root).as_posix()`.
- **TPDR BDD preservation**: `TPDR-HP-02`, `TPDR-EC-02` (`<= 20` ancestor walk), `TPDR-AR-02`, `TPDR-ST-06`, and `test_sync_task_status.py:985` all pass.

### Cluster B3 (`skills/dev-implementation/resources/scripts/check_epic_readiness.py`)
- **Before**:
  - `L1395-1400`: `replay_epic_in_worktree(ctx.root, ctx.epic_dir, timeout=ctx.row_timeout, replay_worktree=ctx.replay_worktree)`
  - `L1734`: `replay_fn(root, d, timeout=row_timeout, replay_worktree=wt_arg)`
- **After**:
  - At both `L1395-1400` and `L1734`, construct `kwargs = {'timeout': ...}` and set `kwargs['replay_worktree'] = wt_arg` ONLY when `wt_arg is not None` before calling `replay_epic_in_worktree` / `replay_fn`.
- **TPDR BDD preservation**: `TPDR-EC-05`, `TPDR-FR-05` (`--replay-worktree`), and `test_inter_epic_dependencies.py` (unit + integration) all pass.

### Cluster B4 (`tests/test_stack_lifecycle_registry.py:1365-1378` — ESCALATED)
- **Before**: Locked test passes `[_FakeRow('V2', 'GREEN', 'npx playwright test'), _FakeRow('V5', 'TIER-C', 'npx playwright test')]` with empty `needs` and asserts `len(warns) == 1`. Production `TierCTaxonomy.check_tier_c_rows` returns `len(warns) == 2` per approved `TPDR-ST-01` (`#2149`).
- **After (requires Role 1.0 choice)**:
  - *Option 1 (Recommended — `(amend)` locked test)*: Keep `#2149` intact; amend `tests/test_stack_lifecycle_registry.py:1365-1378` to either assert `len(warns) == 2` (both `GREEN` and `TIER-C` flagged) OR change the skipped-phase probe row from `'GREEN'` to `'MEASURE'` / `'TIER-B'` so non-C2 phase skipping is still tested without colliding with `#2149`.
  - *Option 2 (Spec Errata)*: Narrow `#2149` / `TPDR-ST-01` back to `TIER-C`-only rows and update `test_tpdr_provenance_and_c2_integration.py` (weakens `#2149`; not recommended).

### Cluster B5 (`skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py`)
- **Before** (`L1922-1934`): Loops over `plan.audit_security_rows`, appending 1 line per row (`8` lines on 2-stack repo -> `16` total lines `> 10`).
- **After**: When `plan.audit_security_rows` is non-empty, emit **1** compact line: `TIER-B [audits/security]: <joined stack/capability=cmd (files[; no branch history])>` (total `9` lines on 2-stack repo, `<= 10`). Keep `--json` `audit_security_rows`, `CONTRACT-MAP:`, and `PR-IMPACT:` lines unchanged.
- **TPDR BDD preservation**: `TPDR-HP-04`, `TPDR-ST-04`, `test_slqr_end_to_end_acceptance.py:651`, and `test_slqr_quality_plan_resolver.py` all pass.

### Cluster B6 (`skills/dev-implementation/resources/scripts/replay_task_text.py`)
- **Before** (`L1294`): `if red_na is None and red_rows:` (runs RED even on prod-only directive tasks with zero `test_directives` and zero `run_directives`).
- **After** (`L1294`): `if (test_directives or run_directives) and red_na is None and red_rows:`.
- **TPDR BDD preservation**: `EVI-AR-01` (`test_execution_infra_acceptance.py:134`), `EVI-HP-04`, `OHK-ST-02`, and all 30 TPDR BDD scenarios pass.

### Cluster B7 (`skills/dev-implementation/resources/scripts/run_external_review.py` — Track 2 Out-of-Scope)
- **Before** (`L2435-2448`): `_is_review_metadata_path(rel)` returns `False` for `.devtool/state/review_runtime.json`.
- **After**: Return `True` when `norm.startswith('.devtool/state/')` (aligning with `scripts/_bookkeeping_paths.py::ALWAYS_EXEMPT`).
- **Effect**: `_report_freshness_baseline_ts` skips principal-review commits containing `.devtool/state/*`, eliminating the `> 5s` parallel-load staleness flake in `test_mrtr_prompts_and_symmetry_integration.py:387`.

### Cluster C1 & C2 (`tests/test_fpg_persona_config.py:424` & `scripts/verify.sh` — ESCALATED Pre-Epic)
- **Before**: Pre-epic commits `3e8cadcc`/`237b82f4` on base `ecd956e7` left `tests/test_fpg_persona_config.py:424` asserting old argv without `--settings` and omitted `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py` from protected `scripts/verify.sh`.
- **After (requires Role 1.0 choice)**:
  - Either land a hotfix on base branch (`develop`) updating `tests/test_fpg_persona_config.py:424` to expect `AGY_READ_ONLY_PLAN_SETTINGS_JSON` (or reverting `--settings` + removing `test_obs2491_2492`) and registering `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py` in `scripts/verify.sh` (Section 33 or new Section 61 — never Section 53/54/60), then rebase TPDR onto updated base;
  - OR explicitly authorize fixing C1 + C2 on this epic branch.

### Cluster D1 (`scripts/_process_safety.py` — Track 2 Out-of-Scope)
- **Before** (`L466-485`): Step 3 sets `grace_end = min(deadline - 0.05, ...)`; Step 4 sets `reap_end = min(deadline, time.monotonic() + 0.1)`, burning the last `0.1s` polling zombie `root_pid`, leaving `< 0.05s` for `_without_unreaped_dead()`.
- **After**: Reserve `0.20s` for the final zombie filter (cap `grace_end` at `deadline - 0.25` when `grace > 0.0`, cap `reap_end` at `min(deadline - 0.20, time.monotonic() + 0.1)` so Step 4 stops polling zombies before exhausting the `ps` budget, and if `root_pid` is the only surviving PID with `remaining < 0.05`, run one short bounded `0.15s` `ps` check — total still within `DSPF-EC-01` `grace + 0.5 + 0.15` bound).

---

## Convergence Options

### Option A (Recommended) — Clean Split: Base Hotfix for C1/C2 + TPDR Fix Commit for Track 1, Track 2 & B4 `(amend)`
1. **Role 1.0 lands a small base-branch hotfix** (on `develop`) for pre-epic commits `3e8cadcc`/`237b82f4`: reconcile `tests/test_fpg_persona_config.py:424` with `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py` and register `tests/test_obs2491_2492_reviewer_plan_mode_and_fallback.py` in `scripts/verify.sh` (Section 33 or Section 61). Rebase `epic/tierc-provenance-done-gate-and-shift-left-replay` onto the fixed base.
2. **Role 1.0 authorizes `(amend)` on `tests/test_stack_lifecycle_registry.py:1365-1378` (Cluster B4)** to preserve `#2149` / `TPDR-ST-01` (test non-C2 skip via `MEASURE`/`TIER-B` or assert `len(warns) == 2`).
3. **Role 1.0 authorizes Track 1** (Clusters A, B1, B2, B3, B5, B6) **+ Track 2** (Clusters B7 `run_external_review.py`, D1 `scripts/_process_safety.py` as disclosed out-of-scope load-hardening fixes).
4. **Outcome**: Zero protected-path edits (`scripts/verify.sh`) inside the TPDR diff, zero pre-epic churn inside the TPDR diff, all 30 TPDR BDD contracts preserved, all 29 failing suites resolved, Pre-Review Gate `--profile pr` turns `PASS`.

### Option B — Authorize All Fixes Directly on the TPDR Epic Branch
1. Role 1.0 explicitly authorizes: Track 1 (Clusters A, B1, B2, B3, B5, B6), Track 2 (Clusters B7, D1), Cluster B4 `(amend)` (`tests/test_stack_lifecycle_registry.py:1365-1378`), Cluster C1 `(amend)` (`tests/test_fpg_persona_config.py:424`), and Cluster C2 protected-path edit (`scripts/verify.sh` Section 33/61).
2. **Tradeoff**: Fastest single-branch convergence (no rebase), but leaves pre-epic `3e8cadcc`/`237b82f4` fixes and a `scripts/verify.sh` protected-path edit attributed to TPDR's audit trail (`HUMAN_READ_REQUIRED: protected-paths-changed,out-of-scope-fix`).

### Option C — Narrow `#2149` / `TPDR-ST-01` via Spec Errata Instead of Amending `test_stack_lifecycle_registry.py`
1. Combine Option A or B for C1/C2/Track 1/Track 2, but instead of amending `tests/test_stack_lifecycle_registry.py:1365-1378`, issue Spec Errata narrowing `TierCTaxonomy.check_tier_c_rows` back to `TIER-C`-only rows and update `TPDR-ST-01` + `tests/test_tpdr_provenance_and_c2_integration.py`.
2. **Tradeoff**: Keeps `tests/test_stack_lifecycle_registry.py` byte-identical, but regresses the `#2149` requirement (`GREEN`/`REGRESSION` C2 `Needs:` gating) that motivated `TPDR-ST-01`.

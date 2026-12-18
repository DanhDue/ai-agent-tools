---
id: "task_05_brief_contracts_runner_parity_docs_and_section54"
status: "done"
priority: "high"
assignee: null
epic: "dispatch_supervision_pool_and_full_auto_safety"
dueDate: null
created: "2026-12-18T10:30:00+07:00"
modified: "2026-12-18T07:41:28Z"
completedAt: "2026-12-18T07:41:28Z"
labels: ["architecture", "contract", "feature"]
order: "a05"
review_tier: "full"
---

# Task 05: Align Emitted Role Briefs, Lifecycle Runner Task/Log/Slot Parity, Skill Documentation, and Section 54 Verification

Epic: [dispatch_supervision_pool_and_full_auto_safety](../../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)

## Requirement Analysis

Converge role-brief emission, `lifecycle_runner.py` execution parity, skill/reference documentation, and Section `"54"` verification wiring (`Obs 0025, 2039, 2091, 2112, 2123, 2124, 2349, 2360, 2361, 2428, 2442`):

1. **Context-aware emitted role briefs (`scripts/resume_context.py`, `Obs 0025, 2112, 2124, 2349, 2360`)**: Add optional `--task <task_id>` to `--emit-prompt brief`; emit static read-only file-inspection briefs with zero shell commands when `role_key in ("task-reviewer", "fix-planner")` and `binding.cli == "agy"`; permit Hub `shared-contracts/` edits iff `<root>/shared-contracts` is a physical non-symlink directory and listed in `Allowed files` (keeping Satellite symlink checkouts strictly read-only); mandate `## Same-Family Enumeration`, `## Before/After Trace`, and `## Convergence Options` in `fix-planner`; add `NO PATTERN-KILL RULE` (`timeout <s> <cmd>` or `$!`, never `pkill`/`killall`) and `.vscode/settings.json` pre-gate clean-tree hygiene to write-mode briefs; and update `L3992` `post-Round-3` -> `post-Round-2`.
2. **`lifecycle_runner.py` shared-dispatcher parity (`Obs 0025, 2039, 2091, 2123, 2360, 2361, 2428`)**: Delegate `build_agy_command()` `--effort` handling to `persona_config.agy_effort_args()` (preserving `--effort` on non-suffixed `gemini-3.8-flash` and amending `tests/test_lifecycle_runner.py:1177-1189,1229-1242`); pass `--task` to `_render_role_contract_brief()` and enforce full task-contract prompt rules (`run_task_checks.py red -> verify`, DoD `- [x]` checkbox ticking, JSON summary) in `_build_task_prompt()`; route **all** `cli == "agy"` launches in `ModelDispatcher.dispatch()` (both non-empty and empty pool!) through `_dispatch_via_pool` -> `agy_dispatch.run_on_pool()` so empty-pool runner calls share `agy-direct-<host>.lock`, `setopt NO_MONITOR`, bounded `liveness_probe`, `--min-free-disk`, and `self_kill_suspected`, while writing `ctx["log_path"]` and delegating `_terminate_pgid_safely()` to `_process_safety.terminate_process_tree()` across direct non-`agy` (`claude`/`codex`/`kiro`) branches; preserve Pass 1 `observations` across runner Fix Pass 1 into `review_audit_notes.jsonl`; emit `status="failed"` (`reset_worktree=False`) on task failure (pairing with `task_04`'s `manage_worker_pool.py` pre-reset guard) while preserving specific `self.state.last_error` details; adopt `fam.canonicalize_decision_pivot_key()` at `L5679` and pass `enforce_pivot_cap=False` (guarded by `inspect.signature`) at `L5713`; and update `L5504` `post-Round-3` -> `post-Round-2`.
3. **Skill/reference documentation sync & `scripts/verify.sh` Section `"54"`**: Concisely document `--min-free-disk`, `--wait`, `sweep-observations`, `--resume-merge`, `NO PATTERN-KILL`, Hub `shared-contracts/`, and 3-section `fix-planner` rules across `skills/dev-config/SKILL.md`, `skills/dev-implementation/SKILL.md` (**strictly `<= 4500` words**, currently `4438` words — keep `<= 4475` words and zero unguarded `.vi.md` tokens!), `skills/dev-implementation/references/worker-execution-rules.md`, `skills/dev-lifecycle/references/orchestration-roles.md`, `skills/cross-model-review/references/review-triage.md`, and `skills/dev-implementation/references/external-review-prompt.md`, and register all five `tests/test_dspf_*_integration.py` suites under Section `"54"` of `scripts/verify.sh`.

## Files

Allowed files:
- `scripts/resume_context.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `skills/dev-config/SKILL.md`
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/worker-execution-rules.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `skills/cross-model-review/references/review-triage.md`
- `skills/dev-implementation/references/external-review-prompt.md`
- `scripts/verify.sh`
- `tests/test_lifecycle_runner.py` (amend) — Obs 2039 updates build_agy_command and agy dispatch argv expectations on effort-suffixed models at L1177-1189 and L1229-1242 while preserving L318 gemini-3.8-flash
- `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` (new)

Read-only context:
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md`
- `.devtool/epic/dispatch_supervision_pool_and_full_auto_safety/bdd_scenarios.md`
- `scripts/persona_config.py`
- `scripts/_process_safety.py`
- `scripts/full_auto_mode.py`
- `scripts/test_resume_context.py`
- `tests/test_trc_reviewer_briefs_and_governance.py`
- `tests/test_fpg_governance_text.py`
- `tests/test_fpg_english_only_text.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:doc_quality_check`.
- Inspecting `inspect.signature(fam.log_decision)` before passing `enforce_pivot_cap=False` in `lifecycle_runner.py:5713` keeps unit tests that monkeypatch `fam.log_decision` with a positional-only stub compatible while guaranteeing single-increment idempotence against real `full_auto_mode.log_decision`.
- Placing detailed `--resume-merge`, `sweep-observations`, and `NO PATTERN-KILL` guidance in `worker-execution-rules.md` while adding concise pointers in `skills/dev-implementation/SKILL.md` keeps `dev-implementation/SKILL.md` well under its `4500`-word governance cap.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/resume_context.py` (`5186` lines): `_BRIEF_ROLE_CONTRACTS` and `emit_role_brief_prompt` (`L3645-L4055`), CLI `--task` flag (`L4900-L5050`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`8530` lines): `build_agy_command` (`L571-L581`), `ModelDispatcher._terminate_pgid_safely` & `dispatch` (`L1202-L1345`), `_render_role_contract_brief` & `_build_task_prompt` (`L2613-L2695`), `_execute_single_task` Pass 1 observation carry-forward (`L3233-L3298`), `last_error` & dirty failed slot handling (`L4505-L4885`), `_draft_fix_plan` 3-section prompt, `post-Round-2` (`L5504`), and `fam.log_decision(..., enforce_pivot_cap=False)` (`L5700-L5718`).
  - `skills/dev-config/SKILL.md` (`123` lines, `2407` words), `skills/dev-implementation/SKILL.md` (`341` lines, `4438` words — MUST stay `<= 4500` words), `skills/dev-implementation/references/worker-execution-rules.md` (`93` lines), `skills/dev-lifecycle/references/orchestration-roles.md` (`113` lines), `skills/cross-model-review/references/review-triage.md` (`54` lines), and `skills/dev-implementation/references/external-review-prompt.md` (`101` lines).
  - `scripts/verify.sh` (`863` lines): `SUITES` list (`L761-L768`).
- **Downstream Callers**: `tests/test_lifecycle_runner.py`, `scripts/test_resume_context.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_trc_runner_and_acceptance.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_assistant_orchestrator_handoff.py`, `tests/test_token_throttling_acceptance.py`, `tests/test_fpg_governance_text.py`, `tests/test_fpg_english_only_text.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 95% branch coverage on `emit_role_brief_prompt`, `build_agy_command`, `ModelDispatcher.dispatch` `log_path` writing, `_execute_single_task` Pass 1 observation carry-forward, and failed-slot `last_error` preservation.

### BDD SCENARIOS

Covers: DSPF-HP-05, DSPF-EC-05, DSPF-ST-05, DSPF-AR-05, DSPF-FR-05

```gherkin
Scenario: [DSPF-HP-05] [Tier C - Integration] resume_context --emit-prompt brief adapts agy plan-mode reviews, Hub vs Satellite shared-contracts permissions, 3-section fix-planner rules, and write-mode worker hygiene
Given a Hub temporary repository containing a physical "shared-contracts/" directory and a task listing "shared-contracts/api_contract.md" in "Allowed files", alongside a Satellite temporary repository where "shared-contracts" is a symlink
When "resume_context.py --emit-prompt brief" runs with "--task task_01_hub" across "task-implementer", "task-reviewer" (bound to "cli == 'agy'"), and "fix-planner" (bound to "cli == 'agy'") on both repositories
Then the "agy" "task-reviewer" and "fix-planner" briefs instruct static read-only file inspection ("evidence/task_01_hub.json", "bdd_scenarios.md", DoD checkboxes) with zero shell commands, the Hub "task-implementer" brief permits editing "shared-contracts/api_contract.md" within "Allowed files" while the Satellite brief forbids all "shared-contracts/" edits, the "fix-planner" brief mandates "## Same-Family Enumeration", "## Before/After Trace", and "## Convergence Options", and write-mode briefs include the "NO PATTERN-KILL" and ".vscode/settings.json" clean-tree rules

Scenario: [DSPF-EC-05] [Tier C - Integration] lifecycle_runner omits --effort on suffixed agy models while keeping gemini-3.8-flash --effort, enforces full task-contract prompt parity, carries Pass 1 observations, and deduplicates Full Auto pivot increments
Given a "LifecycleRunner" instance in a temporary repository with "programmer" bound to "gemini-4-hydrogen-xhigh"
When "build_agy_command('gemini-4-hydrogen-xhigh', 'xhigh')" vs "build_agy_command('gemini-3.8-flash', 'high')" run, "_build_task_prompt()" renders a task prompt, "_execute_single_task()" runs Pass 1 ("observations=['nit-1']", "blockers=['b-1']") -> Fix -> Pass 2 ("observations=[]"), and "_draft_fix_plan()" logs an armed "FIX_LOOP" ruling
Then "build_agy_command" omits "--effort" on "gemini-4-hydrogen-xhigh" and retains "['--effort', 'high']" on "gemini-3.8-flash", the task prompt mandates "run_task_checks.py red" -> "verify" + DoD "[x]" + JSON summary, "nit-1" is written to "review_audit_notes.jsonl", and "full_auto_mode.json" records "pivot_counts[pkey] == 1" (never 2) with "post-Round-2" strings

Scenario: [DSPF-ST-05] [Tier C - Integration] ModelDispatcher.dispatch routes empty-pool agy calls through agy_dispatch host serialization, persists ctx log_path across all CLIs, and reaps detached-session trees
Given a "ModelDispatcher" in "lifecycle_runner.py" with an empty "agy" profile pool on host profile "trananh", a concurrent CLI "agy_dispatch.run_on_pool()" call targeting "trananh", a non-agy "claude" stub, and "ctx['log_path']" pointing to "tmp_path / 'subagent.log'"
When "ModelDispatcher.dispatch()" executes for empty-pool "agy" concurrently with the CLI dispatch, executes for "claude", and times out on a non-agy dispatch spawning a "start_new_session=True" grandchild
Then the empty-pool runner "agy" launch and CLI "agy" launch serialize cleanly via "agy-direct-trananh.lock" ("peak_concurrency == 1"), "subagent.log" is populated with stdout/stderr and exit metadata on both empty-pool "agy" and "claude", and timeout teardown reaps the detached-session grandchild with zero surviving processes

Scenario: [DSPF-AR-05] [Tier C - Integration] scripts/verify.sh Section 54 registers all 5 DSPF suites and updated SKILL.md and reference docs stay within word limits and pass check_document.py
Given the repository's "scripts/verify.sh" and all updated skill/reference markdown files ("skills/full-auto-on/SKILL.md", "skills/full-auto-on/arbiter-and-queue-protocol.md", "skills/dev-config/SKILL.md", "skills/dev-implementation/SKILL.md", "skills/dev-implementation/references/worker-execution-rules.md", "skills/dev-lifecycle/references/orchestration-roles.md", "skills/cross-model-review/references/review-triage.md", "skills/dev-implementation/references/external-review-prompt.md")
When Section "54" entries in "scripts/verify.sh", word counts, and "check_document.py" / "bash scripts/verify.sh --static-only --quiet" execute
Then Section "54" registers all five "tests/test_dspf_*_integration.py" suites with "tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py" marked smoke-eligible ("True"), "skills/dev-implementation/SKILL.md" is "<= 4500" words, "check_document.py" reports 0 findings, and "verify.sh --static-only --quiet" exits 0

Scenario: [DSPF-FR-05] [Tier C - Integration] lifecycle_runner emits failed slot status and preserves specific last_error diagnostics across direct CLI sync and runner resume
Given a "LifecycleRunner" pool run where slot 1 fails verification after modifying "src/uncommitted.py" with specific error "Verification row V2 failed (exit 1)"
When task failure handling executes in "lifecycle_runner.py" (emitting "status='failed'" with "reset_worktree=False") and both a direct "manage_worker_pool.py sync" without "--force-reset" and a runner resume inspect slot 1
Then "runner.state.last_error" retains both "Verification row V2 failed (exit 1)" and the preserved slot path instead of overwriting with bare "Task execution failed: <task>"
And "src/uncommitted.py" inside slot 1 remains intact on disk across both CLI sync and runner resume rather than being wiped by an automatic hard reset
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py::test_dspf_hp_05_emitted_briefs_agy_plan_mode_hub_contracts_and_hygiene` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `env VERIFY_SH_ACTIVE=1 python3 -m pytest -q --tb=short --maxfail=3 tests/test_lifecycle_runner.py scripts/test_resume_context.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_trc_runner_and_acceptance.py tests/test_fpg_checkpoint_and_briefs.py tests/test_assistant_orchestrator_handoff.py tests/test_token_throttling_acceptance.py tests/test_fpg_governance_text.py tests/test_fpg_english_only_text.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_lifecycle_runner.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py && ruff format --check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py tests/test_lifecycle_runner.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/web-quality-check/resources/scripts/run_safe_node_test.py skills/web-quality-check/resources/scripts/check_test_memory_hygiene.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/_process_safety.py scripts/safe_command_runner.py scripts/macos_oom_guard.py hooks/pre_tool_command_guard.py scripts/resume_context.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py tests/test_lifecycle_runner.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py --ignore-missing-imports --follow-imports=silent && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-config/SKILL.md skills/dev-implementation/SKILL.md skills/dev-implementation/references/worker-execution-rules.md skills/dev-lifecycle/references/orchestration-roles.md skills/cross-model-review/references/review-triage.md skills/dev-implementation/references/external-review-prompt.md && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/dispatch_supervision_pool_and_full_auto_safety/bdd_scenarios.md --tasks .devtool/epic/dispatch_supervision_pool_and_full_auto_safety/task_*.md && env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dispatch-supervision-pool-and-full-auto-safety.xml tests/test_dspf_argv_tree_and_worktree_gc_integration.py tests/test_dspf_full_auto_safety_integration.py tests/test_dspf_dispatch_supervision_and_telemetry_integration.py tests/test_dspf_pool_slug_and_observations_integration.py tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py` | exit 0; results build/test-results/dispatch-supervision-pool-and-full-auto-safety.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Emitted Role Briefs (`scripts/resume_context.py`, `L3645-L4055`, `L4900-L5050`)**:
  - Add optional `--task <task_id>` CLI argument threaded into `emit_role_brief_prompt()`.
  - When `role_key in ("task-reviewer", "fix-planner")` and resolved `binding.cli == "agy"`, replace shell-execution instructions (`run_task_checks.py status`, `check_bdd_traceability.py`) with explicit static read-only file-inspection instructions (`evidence/<task_id>.json`, `bdd_scenarios.md`, task `## Definition of Done` `- [x]` checkboxes, and changed source/test files) noting that `agy --sandbox --mode plan` forbids shell commands.
  - For `shared-contracts/` governance (`L3737` and `skills/dev-lifecycle/references/orchestration-roles.md:22`): check `sc_path = root / "shared-contracts"`; if `sc_path.is_symlink()` (Satellite Mode), forbid all `shared-contracts/` edits; if `sc_path.is_dir() and not sc_path.is_symlink()` (Hub Mode), permit editing paths under `shared-contracts/` **only** when explicitly listed in the active task's `Allowed files` (otherwise read-only).
  - Expand `fix-planner` contract (`L3669-L3675`, `lifecycle_runner._draft_fix_plan`, `review-triage.md`, `external-review-prompt.md`) to mandate `## Same-Family Enumeration`, `## Before/After Trace`, and `## Convergence Options`.
  - Add `NO PATTERN-KILL RULE` (`timeout <s> <cmd>` or exact `$!` PID only; never `pkill`, `killall`, or `ps | grep | kill`) and `.vscode/settings.json` pre-gate clean-tree restore hygiene (`git checkout -- .vscode/settings.json` if modified during run) to write-mode briefs and `worker-execution-rules.md`; update `L3992` `post-Round-3` -> `post-Round-2`.
- **`lifecycle_runner.py` Parity (`L571-L581`, `L1202-L1345`, `L2613-L2695`, `L3233-L3298`, `L4505-L4885`, `L5504`, `L5678-L5718`)**:
  - In `build_agy_command(model, effort, mode="auto")`, compute `eff_args = persona_config.agy_effort_args(model, normalize_agy_effort(effort))` and return `["agy", "--model", model, *eff_args, "--mode", mode]`.
  - Pass `--task <task_id>` to `_render_role_contract_brief()` (falling back to non-empty inline task-contract instructions if subprocess rendering fails) and include explicit `run_task_checks.py red` -> `verify`, DoD `- [x]` ticking, and JSON summary output rules in `_build_task_prompt()`.
  - In `ModelDispatcher.dispatch()` (`L1229-L1345`), route **all** `cli == "agy"` launches (both non-empty pool and empty pool, unless a unit test monkeypatches an explicit custom runner hook) through `_dispatch_via_pool` -> `agy_dispatch.run_on_pool()` so empty-pool runner launches inherit `O_CLOEXEC` `agy-direct-<host>.lock`, `setopt NO_MONITOR`, bounded `liveness_probe`, `--min-free-disk`, and `self_kill_suspected` (and ensure `ctx["log_path"]` is written whenever set across both `_dispatch_via_pool` and direct non-`agy` `claude`/`codex`/`kiro` branches); delegate `_terminate_pgid_safely()` to `_process_safety.terminate_process_tree(proc.pid)`.
  - Carry `pass1_observations` across `review_attempt == 1 -> 2` in `_execute_single_task()` so Pass 1 observations are merged into `review_audit_notes.jsonl` even when Pass 2 has `observations == []`.
  - Preserve prior specific `self.state.last_error` details (`prior = (self.state.last_error or "").strip()`, formatting `f"Task execution failed: {task_slug} — {prior}; slot preserved: {slot_path}"` when `prior` is non-empty) instead of overwriting with generic `"Task execution failed: <task_slug>"`, and emit `status="failed"` (`reset_worktree=False`) via `manage_worker_pool.sync_slot` on task failure so `task_04`'s pre-reset guard preserves dirty failed slots across both runner resume and direct CLI `sync`.
  - Preserve `task_02`'s Wave-1 `fam.canonicalize_decision_pivot_key(...)` (`L5679`), `enforce_pivot_cap=False` (`L5713`), and `post-Round-2` (`L5504`) edits in `lifecycle_runner.py` when landing Wave-3 task/dispatch/slot parity, and verify end-to-end runner parity in `DSPF-EC-05`.
- **Docs & `scripts/verify.sh` Section `"54"` (`L767`)**:
  - Keep `skills/dev-implementation/SKILL.md` strictly `<= 4475` words (`< 4500`-word cap) and write zero unguarded `.vi.md` strings in `skills/**/*.md`.
  - Under `# 54. Dispatch Supervision, Pool Entitlement, and Full Auto Safety suites` in `scripts/verify.sh`:
    - `("54", "pytest", "tests/test_dspf_argv_tree_and_worktree_gc_integration.py", 20, False),`
    - `("54", "pytest", "tests/test_dspf_full_auto_safety_integration.py", 20, False),`
    - `("54", "pytest", "tests/test_dspf_dispatch_supervision_and_telemetry_integration.py", 25, False),`
    - `("54", "pytest", "tests/test_dspf_pool_slug_and_observations_integration.py", 25, False),`
    - `("54", "pytest", "tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py", 20, True),`

## Definition of Done

- [x] `resume_context.py --emit-prompt brief` supports `--task`, plan-mode no-shell `agy` reviewer briefs, Hub vs Satellite `shared-contracts/` rules, 3-section `fix-planner` contracts, and `NO PATTERN-KILL`/`.vscode/settings.json` hygiene (V2, V3) — exit 0, V2 5 passed / V3 163 passed
- [x] `lifecycle_runner.py` uses `agy_effort_args`, enforces task-contract prompt parity, writes `ctx["log_path"]` across all CLI paths, reaps detached-session trees, carries Pass 1 observations, preserves detailed `last_error` and dirty failed slots, deduplicates `enforce_pivot_cap=False`, and uses `post-Round-2` strings (V2, V3) — exit 0, V2 5 passed / V3 163 passed
- [x] Updated `SKILL.md` and reference docs (`dev-implementation/SKILL.md` `<= 4500` words) pass `check_document.py` and governance/English-only suites, and `scripts/verify.sh` Section `"54"` registers all 5 `tests/test_dspf_*_integration.py` suites (V2, V3, V4) — exit 0, dev-implementation/SKILL.md 4448 words, check_document.py 0 findings, Section 54 registered
- [x] `ruff check`, `ruff format --check`, `mypy`, `check_document.py`, `check_bdd_traceability.py plan`, and `verify.sh --static-only` pass across all Allowed files and manifest targets (V4) — exit 0, 25/25 plan scenarios covered, verify.sh PASS
- [x] All 25 epic BDD scenarios pass with a fresh JUnit XML report at `build/test-results/dispatch-supervision-pool-and-full-auto-safety.xml` (V5) — exit 0, 31 passed, fresh JUnit XML verified

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/dispatch_supervision_pool_and_full_auto_safety/task_01_persona_argv_process_tree_and_dead_review_gc.md), [Task 02](../../epic/dispatch_supervision_pool_and_full_auto_safety/task_02_full_auto_decision_schema_and_pivot_cap.md), [Task 03](../../epic/dispatch_supervision_pool_and_full_auto_safety/task_03_pooled_entitlement_supervision_watchdog_and_telemetry.md), and [Task 04](../../epic/dispatch_supervision_pool_and_full_auto_safety/task_04_worker_pool_slug_guard_and_observation_sweep.md).

## References & Rollback

- Reference HLD: [dispatch_supervision_pool_and_full_auto_safety.md](../../epic/dispatch_supervision_pool_and_full_auto_safety/dispatch_supervision_pool_and_full_auto_safety.md)
- Rollback: Revert `scripts/resume_context.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `tests/test_lifecycle_runner.py`, `scripts/verify.sh`, and the 6 doc files; delete `tests/test_dspf_runner_briefs_and_e2e_acceptance_integration.py`.

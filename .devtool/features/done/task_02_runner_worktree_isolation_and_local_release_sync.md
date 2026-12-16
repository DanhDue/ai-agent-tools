---
id: "task_02_runner_worktree_isolation_and_local_release_sync"
status: "done"
priority: "high"
assignee: null
epic: "lean_factory_workflow_hardening"
dueDate: null
created: "2026-12-16T17:50:00+07:00"
modified: "2026-12-16T14:54:27Z"
completedAt: "2026-12-16T14:54:27Z"
labels: ["architecture", "concurrency", "contract"]
order: "a02"
review_tier: "full"
---

# Task 02: Harden Runner Review Watchdog, Worktree PATH Isolation, Linked-Worktree Completion, and Local Release Sync

Epic: [lean_factory_workflow_hardening](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)

## Requirement Analysis

Four Stage 3 and Stage 4 execution hazards currently slow down or interrupt autonomous runs: `lifecycle_runner.py` forwards `--idle-timeout 600.0` to `run_external_review.py run` (killing buffered `1800 s` review sessions at 10 minutes) and lacks automatic `sys.path` setup (`Obs 2422`); workers dispatched inside `.worktrees/<epic>` of `ai-agent-tools` pick up an older globally installed `d3nexus` on `PATH` instead of `<worktree>/bin/d3nexus` (`Obs 2423`, `LCD-2`); `resume_context.py --complete --workspace-root <linked_wt>` writes `PROJECT_LEDGER.md` to the parent checkout instead of the linked worktree (`Obs 2424`); and `scripts/release.sh` runs `git add -A` and `git push` unconditionally (`LCD-2`). This task fixes all four mechanisms and wires `_task_review_policy` into `lifecycle_runner.py` and `resume_context.py`.

## Files

Allowed files:
- `scripts/agy_dispatch.py`
- `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`
- `scripts/_state_envelope.py`
- `scripts/resume_context.py`
- `scripts/release.sh`
- `tests/test_lfwh_runner_worktree_and_release_integration.py` (new)

Read-only context:
- `.devtool/epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md`
- `.devtool/epic/lean_factory_workflow_hardening/bdd_scenarios.md`
- `scripts/_task_review_policy.py`
- `scripts/dev_config.py`
- `scripts/project_charter.py`
- `tests/test_fpg_agy_dispatch.py`
- `tests/test_fpg_runner_personas.py`
- `tests/test_lifecycle_runner.py`
- `tests/test_rsdh_state_envelope.py`
- `scripts/test_resume_context.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development` and `d3nexus:python-quality-check`.
- Injecting `<cwd>/bin` ahead of `PATH` and setting `D3NEXUS_KIT=<cwd>` inside `agy_dispatch._isolate_launch_env` (`LCD-2`) only when both `<cwd>/bin/d3nexus` and `<cwd>/scripts/resume_context.py` exist guarantees self-hosted `ai-agent-tools` worktrees always run their own `bin/d3nexus` without altering `PATH` in consumer repositories.
- Clamping external review `--idle-timeout` to `max(idle_timeout_seconds, 1800.0)` inside `lifecycle_runner.py` preserves the fast `600 s` stall watchdog for ordinary worker commands while preventing false kills during buffered Round 1 reviews.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/agy_dispatch.py` (`1285` lines): `inject_worktree_kit_env` and `_isolate_launch_env` (`L105-L125`, `L755-L765`, `L855-L865`).
  - `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`8086` lines): `KIT_ROOT` and `sys.path` bootstrap (`L38-L48`), `_HIGH_RISK_LABELS` / `_task_review_policy` import (`L62-L66`), `ModelDispatcher.dispatch` non-pool `launch_env` (`L1026-L1035`), `_task_requires_architect_review` (`L2565-L2585`), `_wave_personas` (`L4080-L4088`), `step_principal_review` `--idle-timeout` forwarding (`L3658-L3668`), and `step_cross_model_review` `--idle-timeout` forwarding (`L6434-L6444`).
  - `scripts/_state_envelope.py` (`1633` lines): `update_epic_heartbeat` (`L846-L930`) and `_normalize_checkpoint_block` / `update_epic_checkpoint` (`L1063-L1140`) optional `quota_snapshot` persistence.
  - `scripts/resume_context.py` (`4797` lines): `record_gate_approval` (`L1702-L1815`), `task-implementer` and `gate4-verifier` brief strings (`L3300-L3355`), `record_checkpoint_event` (`L3967-L4035`), and `--complete` `wt_for_complete` resolution (`L4465-L4512`).
  - `scripts/release.sh` (`156` lines): argument parsing (`L13-L37`), explicit manifest staging with `git commit --only` and `--local-only` commit/tag/sync (`L58-L148`).
- **Downstream Callers**: `tests/test_fpg_agy_dispatch.py`, `tests/test_fpg_runner_personas.py`, `tests/test_lifecycle_runner.py`, `tests/test_rsdh_state_envelope.py`, `scripts/test_resume_context.py`, `tests/test_trc_reviewer_briefs_and_governance.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: >= 90% branch coverage across `inject_worktree_kit_env`, `_task_requires_architect_review` / `_wave_personas` delegation, review idle-timeout clamping, `wt_for_complete`, heartbeat `quota_snapshot`, and `release.sh --local-only`.

### BDD SCENARIOS

Covers: LFWH-HP-02, LFWH-EC-02, LFWH-ST-01, LFWH-ST-02, LFWH-AR-02

```gherkin
Scenario: [LFWH-HP-02] [Tier C - Integration] LifecycleRunner clamps external review idle-timeout to at least 1800s and bootstraps sys.path
Given a LifecycleRunner configured with "idle_timeout_seconds" equal to 600.0 executing "step_principal_review" and "step_cross_model_review" against a stubbed "run_external_review.py"
When the runner constructs and invokes the "run_external_review.py run" subprocess commands
Then both captured argv lists pass "--idle-timeout" followed by "1800.0" (and preserve custom values above 1800.0 such as "2400.0")
And importing "lifecycle_runner.py" in a fresh Python interpreter without "PYTHONPATH" includes "skills/dev-implementation/resources/scripts" on "sys.path"

Scenario: [LFWH-EC-02] [Tier C - Integration] release.sh --local-only stages only release artefacts, preserves dirty .vscode/settings.json and quota_dashboard.html, skips git push, and syncs local plugin clones
Given a hermetic temporary kit repository on branch "main" with a dated "## 1.46.0 — 2026-12-16" section in "CHANGELOG.md", a passing stub "scripts/verify.sh", modified uncommitted ".vscode/settings.json" and "skills/check-quota/resources/dashboard/quota_dashboard.html", a bare remote "origin" instrumented to fail if "git push" runs, and a local plugin clone under "REAL_HOME/antigravity_homes/trananh/.gemini/config/plugins/d3nexus"
When "bash scripts/release.sh 1.46.0 --local-only" executes
Then the command exits with code 0, bumps all four plugin manifests to "1.46.0", creates local commit "[RELEASE] Release 1.46.0" and tags "v1.46.0" and "d3nexus--v1.46.0" without pushing to "origin"
And ".vscode/settings.json" and "skills/check-quota/resources/dashboard/quota_dashboard.html" remain uncommitted in the working tree with their exact pre-release edits intact, while the local plugin clone's "plugin.json" updates to "1.46.0"

Scenario: [LFWH-ST-01] [Tier C - Integration] resume_context.py --complete with --workspace-root writes PROJECT_LEDGER.md and superpowers status inside the linked worktree while keeping parent checkout clean
Given a primary git repository on "main" with a linked epic/feature worktree at ".worktrees/demo_feature" containing "docs/superpowers/plans/2026-12-16-demo-feature.md"
When "python3 scripts/resume_context.py --workspace-root <worktree_path> --complete demo_feature 'Shipped demo feature'" runs from outside the worktree
Then "<worktree_path>/.devtool/PROJECT_LEDGER.md" contains the appended "demo_feature" milestone and "<worktree_path>/docs/superpowers/plans/2026-12-16-demo-feature.md" is stamped completed
And "git -C <primary_repo> status --porcelain" reports zero modified or untracked tracked-ledger files on "main"

Scenario: [LFWH-ST-02] [Tier C - Integration] Gate and checkpoint state transitions record non-blocking cached quota snapshots into epic heartbeats
Given an isolated "REAL_HOME" containing a populated "REAL_HOME/.devtool/state/.session_store.db" SQLite "session_store" record and an active epic repository
When "resume_context.py --gate 2 --epic demo_epic --approved 'Tasks locked'" and "resume_context.py --checkpoint wave_merged --epic demo_epic" run
Then ".devtool/state/demo_epic.heartbeat.json" records a "quota_snapshot" dictionary with cached fraction and reset fields read via "dev_config.extract_cached_quota_snapshot" without spawning any network or CLI subprocess

Scenario: [LFWH-AR-02] [Tier C - Integration] Worktree kit isolation prepends <cwd>/bin to PATH across both agy_dispatch and ModelDispatcher non-pool execution only for kit worktrees
Given a simulated kit worktree containing "<wt>/bin/d3nexus" and "<wt>/scripts/resume_context.py" and a simulated consumer repository containing "<consumer>/bin/d3nexus" without "scripts/resume_context.py"
When "agy_dispatch._isolate_launch_env" and "lifecycle_runner.ModelDispatcher.dispatch" build child environments for "<wt>" versus "<consumer>"
Then for "<wt>" both child environments have "<wt>/bin" as the first "PATH" entry and "D3NEXUS_KIT" equal to "<wt>", whereas for "<consumer>" neither "<consumer>/bin" nor "D3NEXUS_KIT" is injected
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_runner_worktree_and_release_integration.py::test_lfwh_hp_02_runner_clamps_external_review_idle_timeout_and_bootstraps_sys_path` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lfwh_runner_worktree_and_release_integration.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_agy_dispatch.py tests/test_fpg_runner_personas.py tests/test_lifecycle_runner.py tests/test_rsdh_state_envelope.py scripts/test_resume_context.py tests/test_trc_reviewer_briefs_and_governance.py` | exit 0; contains "passed" | — |
| V4 | TIER-B | `ruff check scripts/agy_dispatch.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/_state_envelope.py scripts/resume_context.py tests/test_lfwh_runner_worktree_and_release_integration.py && ruff format --check tests/test_lfwh_runner_worktree_and_release_integration.py && mypy scripts/agy_dispatch.py skills/dev-lifecycle/resources/scripts/lifecycle_runner.py scripts/_state_envelope.py scripts/resume_context.py tests/test_lfwh_runner_worktree_and_release_integration.py --ignore-missing-imports --follow-imports=silent` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lfwh-task-02.xml tests/test_lfwh_runner_worktree_and_release_integration.py` | exit 0; results build/test-results/lfwh-task-02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/agy_dispatch.py`, `L108-L125`, and `lifecycle_runner.py`, `L1026-L1035`)**: `_isolate_launch_env(cwd_path, env)` builds the child environment for both `dispatch_once` (`L759`) and `dispatch_pooled` (`L860`) and has two return paths (`L111` when `ws is None` and `L115` when `ws` is loaded), while `ModelDispatcher.dispatch` (`lifecycle_runner.py:1027-1032`) builds `launch_env = pc.build_dispatch_env(cmd, os.environ)` on non-pool execution. Add `inject_worktree_kit_env(env: Mapping[str, str], cwd: Path) -> dict[str, str]` (`LCD-2`): when `(cwd / "bin" / "d3nexus").is_file()` and `(cwd / "scripts" / "resume_context.py").is_file()`, prepend `str((cwd / "bin").resolve())` to `PATH` (removing duplicate occurrences of that path) and set `D3NEXUS_KIT = str(cwd.resolve())`; otherwise return `dict(env)` unchanged. Wrap **both** return paths of `agy_dispatch._isolate_launch_env` (`L111` and `L115`, after `_worktree_storage` venv/bin `PATH` adjustments) with `inject_worktree_kit_env(..., cwd_path)` AND apply `launch_env = inject_worktree_kit_env(launch_env, Path(self.worktree_dir))` in `ModelDispatcher.dispatch` when `self.worktree_dir` is set.
- **New contract — `lifecycle_runner.py` (`Obs 2422`, `Obs 2423`, `Obs 2392`)**:
  - Immediately after `KIT_ROOT = Path(__file__).resolve().parents[4]` (`L38`), prepend `str(KIT_ROOT / "scripts")` and `str(KIT_ROOT / "skills" / "dev-implementation" / "resources" / "scripts")` to `sys.path` if not already present.
  - Import `HIGH_RISK_LABELS`, `needs_task_review` from `_task_review_policy` (`_HIGH_RISK_LABELS = HIGH_RISK_LABELS`) and `inject_worktree_kit_env` from `agy_dispatch`. In `_task_requires_architect_review` (`L2565-L2584`, where `summary` may be `None` as in `tests/test_fpg_runner_personas.py:2038`), load `charter` best-effort via `project_charter.load_charter(exec_root)` (catching `CharterError` -> `None`) and delegate to `needs_task_review(review_tier=review_tier, labels=labels, changed_paths=changed, deviations_from_task=_extract_deviations_from_summary(summary), charter=charter, is_test=lambda p: not _is_non_test_module(p))`. In `_wave_personas` (`L4080-L4088`), delegate the per-task check to `needs_task_review(review_tier=review_tier, labels=labels, changed_paths=())`. Include a test in `test_lfwh_runner_worktree_and_release_integration.py` proving `_task_requires_architect_review` returns `False` on `["scripts/a.py", "scripts/b.py", "README.md", "CHANGELOG.md"]` with `labels=["cli"]` and `summary=None`.
  - Add `REVIEW_MIN_IDLE_TIMEOUT_SECONDS: float = 1800.0` and helper `_effective_review_idle_timeout(idle_timeout: float | None) -> float | None` returning `None` if `idle_timeout is None or idle_timeout <= 0`, else `max(float(idle_timeout), REVIEW_MIN_IDLE_TIMEOUT_SECONDS)`. Use `_effective_review_idle_timeout(self.config.idle_timeout_seconds)` at `L3661-L3662` (`step_principal_review`) and `L6437-L6438` (`step_cross_model_review`), passing `env=inject_worktree_kit_env(os.environ, self.root)` to `subprocess.run`.
- **New contract — `_state_envelope.py` & `resume_context.py` (`Obs 2424`, `Obs 2418`, `Obs 2423`)**:
  - Update `L3308` brief JSON contract from `"review_tier": "standard|full"` to `"review_tier": "standard|full|skip"` and `L3341` `gate4-verifier` brief to reference `./bin/d3nexus prove-tests` (falling back to `d3nexus prove-tests` on `PATH`).
  - At `L4473-L4478`, when `args.repo is None`, compute `cand_wt = Path(args.workspace_root).resolve() if args.workspace_root is not None else current_worktree` and set `wt_for_complete = cand_wt if (cand_wt is not None and _is_linked_non_slot_worktree(cand_wt, resolve_primary_repo_root(cand_wt))) else None`.
  - Add optional `quota_snapshot: Mapping[str, Any] | None = None` to `_state_envelope.update_epic_heartbeat` (`state["quota_snapshot"] = copy.deepcopy(dict(quota_snapshot))` when non-empty) and preserve optional `"quota_snapshot"` in `_state_envelope._normalize_checkpoint_block` and `update_epic_checkpoint` (also mirroring `state["quota_snapshot"]` at top level of `<epic>.heartbeat.json`). In `resume_context.py`, pass `Path(_real_home())` (or `Path(_real_home(real_home))` in `record_checkpoint_event`) explicitly to `dev_config.extract_cached_quota_snapshot(...)` (catching `Exception` -> `None`, zero subprocess/network calls) in both `record_gate_approval` (passing `quota_snapshot=snap` to `update_epic_heartbeat` and `"quota_snapshot": snap` in the gate JSONL entry) and `record_checkpoint_event` (including `"quota_snapshot": snap` in `checkpoint_payload`). In `LFWH-ST-02`, override **both** `HOME` and `REAL_HOME` to `tmp_path` subdirectories so no host live store can ever be consulted.
- **New contract — `scripts/release.sh --local-only` (`LCD-2`)**:
  - Parse flags so `scripts/release.sh`, `scripts/release.sh 1.46.0`, `scripts/release.sh --local-only`, and `scripts/release.sh 1.46.0 --local-only` all work (`LOCAL_ONLY=0` default, `1` when `--local-only` is given; unknown flags exit `2`). Include a `bash -n scripts/release.sh` check inside `test_lfwh_runner_worktree_and_release_integration.py`.
  - Build explicit `RELEASE_PATHS=(plugin.json .claude-plugin/plugin.json .claude-plugin/marketplace.json .codex-plugin/plugin.json CHANGELOG.md)` (appending `RELEASE_NOTES.md` if `git status --porcelain -- RELEASE_NOTES.md` is non-empty), run `git add -- "${RELEASE_PATHS[@]}"` (never `git add -A`), and commit via `git commit -q ... --only -- "${RELEASE_PATHS[@]}"` so pre-staged non-release files are never swept into the release commit.
  - When `LOCAL_ONLY=1`: skip `git push` (printing `"  skipped git push (--local-only)"`), skip remote-dependent CLI marketplace steps (`claude plugin marketplace update`, `codex plugin add`, `kiro-cli`, printing manual refresh hints), and in Step 4 (`Refresh this machine`) pass `"$PWD"` into the Python sync snippet so each local git clone runs `git -C <real> fetch -q <repo_dir> main && git -C <real> reset -q --hard FETCH_HEAD` instead of fetching `origin`. Run `LFWH-EC-02` with a sanitized `PATH` excluding `claude`, `codex`, and `kiro-cli`.

## Definition of Done

- [x] `lifecycle_runner.py` bootstraps `sys.path`, delegates `_task_requires_architect_review` and `_wave_personas` to `_task_review_policy.needs_task_review`, and clamps external review `--idle-timeout` to `>= 1800.0` (V2) — exit 0, 6 passed
- [x] `agy_dispatch._isolate_launch_env` and `ModelDispatcher.dispatch` prepend `<cwd>/bin` to `PATH` and set `D3NEXUS_KIT=<cwd>` only for kit worktrees (V2) — exit 0, 6 passed
- [x] `resume_context.py --complete --workspace-root <linked_wt>` updates `PROJECT_LEDGER.md` and `docs/superpowers/*` inside the linked worktree without dirtying the parent checkout, and `--gate`/`--checkpoint` persist cached `quota_snapshot` via `dev_config.extract_cached_quota_snapshot` (V2) — exit 0, 6 passed
- [x] `scripts/release.sh --local-only` bumps manifests with `git commit --only`, preserves unrelated dirty/staged files, skips `git push` and remote marketplace CLIs, and refreshes local plugin clones from the local git checkout (V2) — exit 0, 6 passed
- [x] Downstream `agy_dispatch`, `runner_personas`, `lifecycle_runner`, `state_envelope`, `resume_context`, and reviewer-brief regression suites pass cleanly (V3) — exit 0, 155 passed
- [x] Shell syntax, lint, format, and type checks pass across all Allowed files (V4) — exit 0, bash -n + ruff + format + mypy clean
- [x] Assigned BDD scenarios pass with a fresh JUnit XML report at `build/test-results/lfwh-task-02.xml` (V5) — exit 0, 6 passed, 5/5 BDD covered, JUnit XML written

## Dependencies & Blockers

- Blocked by [Task 01](task_01_unified_task_review_policy_and_contract_validation.md) and [Task 03](task_03_quota_resets_charter_init_and_check_tasks_badge.md).

## References & Rollback

- Reference HLD: [lean_factory_workflow_hardening.md](../../epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)
- Rollback: Revert `scripts/agy_dispatch.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `scripts/_state_envelope.py`, `scripts/resume_context.py`, and `scripts/release.sh`; delete `tests/test_lfwh_runner_worktree_and_release_integration.py`.

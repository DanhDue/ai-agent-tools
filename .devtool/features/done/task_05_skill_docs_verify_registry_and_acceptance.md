---
id: "task_05_skill_docs_verify_registry_and_acceptance"
status: "done"
priority: "medium"
assignee: null
epic: "apfs_worktree_storage_optimization"
dueDate: null
created: "2026-11-29T14:00:00+07:00"
modified: "2026-11-29T13:00:45Z"
completedAt: "2026-11-29T13:00:45Z"
labels: ["architecture", "documentation", "integration", "worktree"]
order: "a05"
review_tier: "full"
---

# Task 05: Bridge-Safe Scanners, Skill Guidance, `verify.sh` §29, and End-to-End Acceptance

Epic: [apfs_worktree_storage_optimization](../../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)

## Requirement Analysis

Make the `.worktrees/*` scans in `scripts/resume_context.py` and `skills/check-tasks/resources/scripts/check_tasks.py` check `is_symlink()` before anything else, so a bridge such as `nexus/.worktrees/D3Nexus -> ../../D3Nexus` is never treated as a worktree or entered; add `low_disk_space` to the `resume_context.py --checkpoint` choices; bring the four skills that describe worktree bootstrap, pool mounts, and Python isolation in line with the new behaviour, naming `_worktree_storage.py exec` as the manual launcher; register the five AWSO suites as `verify.sh` Section 29; and prove the whole chain end to end with module-origin assertions. This is the epic's final Tier C task and runs the Level 2 integration command from the HLD (spec §9; observation `#2044`; Principal Review round 1 finding 9, round 2 finding 7; `[SE-06]`, `[SE-10]`, `[SE-16]`, `[SE-21]`, `[SE-27]`).

## Files

Allowed files:
- `scripts/resume_context.py`
- `skills/check-tasks/resources/scripts/check_tasks.py`
- `skills/dev-implementation/SKILL.md`
- `skills/using-git-worktrees/SKILL.md`
- `skills/subagent-driven-development/SKILL.md`
- `skills/python-quality-check/SKILL.md`
- `scripts/verify.sh`
- `tests/test_awso_end_to_end_acceptance.py` (new)

Read-only context:
- `.devtool/epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md`
- `.devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md`
- `scripts/_worktree_storage.py` (new)
- `scripts/_isolation_site/sitecustomize.py` (new)
- `scripts/worktree_gc.py` (new)
- `tests/test_awso_storage_engine.py` (new)
- `tests/test_awso_pool_mounts_and_bootstrap.py` (new)
- `tests/test_awso_subprocess_env_isolation.py` (new)
- `tests/test_awso_worktree_gc_and_disk_guard.py` (new)
- `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `scripts/test_resume_context.py`
- `tests/test_ohk_docs_and_acceptance.py`
- `tests/test_fpg_checkpoint_and_briefs.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:writing-skills`, and `d3nexus:doc_quality_check`.
- `Path.is_dir()` follows symlinks, so the symlink check must come first in every `.worktrees/*` loop; the guard is one line per loop and changes nothing for real worktrees.
- `resume_context.py` and `check_tasks.py` are not `ruff format`-clean on `main` (250 and 26 diff lines); the TIER-B format rule covers every Allowed file, so this task formats both files in a separate, behaviour-free commit first (`[SE-21]`). `check_tasks.py` also carries 12 pre-existing type-only mypy errors (`L806`, `L2432-L2439`, `L6164-L6177`) that the TIER-B type-check coverage rule would otherwise trip; the same cleanup commit fixes them by renaming and annotating only.
- Skill edits replace sentences rather than add sections: `dev-implementation/SKILL.md` has 210 words of headroom under its 4500-word cap, and three skills must keep the pinned literal `UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"`, now framed as insufficient on its own (it loads no isolation shim) next to the `_worktree_storage.py exec` launcher that commands outside the kit runners should use.
- `scripts/verify.sh` is edited but never executed by this task's rows, so it does not become an implicit protected path; Gate 4 runs it.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `scripts/resume_context.py` (3472 lines): `CHECKPOINT_EVENTS` (`L49-L57`); `scan_active_tasks` (`L1529-L1636`, `.worktrees` loop `L1598-L1602`).
  - `skills/check-tasks/resources/scripts/check_tasks.py` (6497 lines): `_collect_matching_worktrees_with_branches` (`L866-L920`, loop `L896-L901`); `resolve_active_epic` (`L1117-L1309`, loop `L1137-L1140`).
  - `skills/dev-implementation/SKILL.md` (347 lines, 4290 words): `L135` and `L138`.
  - `skills/using-git-worktrees/SKILL.md` (178 lines): `L130`; unlabeled fence at `L147`.
  - `skills/subagent-driven-development/SKILL.md` (538 lines): `## Setup` (`L120-L130`); unlabeled fence at `L475`.
  - `skills/python-quality-check/SKILL.md` (88 lines): rule 6 (`L54`).
  - `scripts/verify.sh` (582 lines): `SUITES` (`L362-L509`), Section 28 rows at `L504-L508`.
  - `tests/test_awso_end_to_end_acceptance.py` (new): Tier C1 tests for `AWSO-HP-10`, `AWSO-AR-05`, and `AWSO-AR-07`.
- **Downstream Callers**: `scripts/test_resume_context.py`, `tests/test_fpg_checkpoint_and_briefs.py`, `tests/test_check_tasks_harvester.py`, `tests/test_check_tasks_cli.py`, `tests/test_check_tasks_fsm.py`, `tests/test_check_tasks_standalone_plans.py`, `tests/test_ohk_docs_and_acceptance.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_plq_end_to_end_acceptance.py`, `tests/test_token_throttling_acceptance.py`, `scripts/test_lifecycle_document_contract.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: the three symlink guards and the new checkpoint choice are each exercised by `AWSO-AR-07`.

### BDD SCENARIOS

Covers: AWSO-HP-10, AWSO-AR-05, AWSO-AR-07

```gherkin
Scenario: [AWSO-HP-10] [Tier C - Integration] End to end, a seeded epic worktree, an import-isolated pool slot, and the gc report work together
Given a git repository with uv.lock, pyproject.toml, committed "src/demo/__init__.py" and "src/legacy_mod.py", a gitignored functional ".venv" created with "python -m venv --without-pip" whose site-packages holds "_editable_impl_demo.pth" pointing at "<repo>/src", and a gitignored "target/debug/app.bin", with fake "uv" (exit 0 for "--check") and "cargo" first on PATH
When bootstrap_worktree.sh bootstraps ".worktrees/demo", "manage_worker_pool.py init demo --pool-size 1" creates slot 1, "src/legacy_mod.py" is deleted in the slot, run_task_checks.run_command runs "python -c 'import demo; print(demo.__file__)'" and "python -c 'import legacy_mod'" inside the slot, and "d3nexus worktree-gc --repo-root <repo> --json" runs, all with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then "<repo>/.worktrees/demo/.venv" is a real directory whose "_editable_impl_demo.pth" holds "<resolved repo>/.worktrees/demo/src", "<repo>/.worktrees/demo-slot-1/.venv" is a symlink resolving to it, and "<repo>/.worktrees/demo-slot-1/target" is a non-symlink directory
And the first command prints "<resolved slot>/src/demo/__init__.py", the second exits 1 with "ModuleNotFoundError" although "<repo>/.worktrees/demo/src/legacy_mod.py" exists, ".worktrees/.metadata_never_index" exists, and worktree-gc lists both "demo" and "demo-slot-1" as "DIRTY_PROTECTED" with reason "live_heartbeat"

Scenario: [AWSO-AR-05] [Tier C - Integration] Skill docs describe the new mount split, automatic isolation, and worktree-gc, and verify.sh registers every AWSO suite
Given the updated skill documents and "scripts/verify.sh"
When check_document.py, word counts, and token assertions run
Then "skills/dev-implementation/SKILL.md", "skills/using-git-worktrees/SKILL.md", and "skills/subagent-driven-development/SKILL.md" each still contain 'UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"' and mention "build_isolated_python_env" and "_worktree_storage.py exec"
And "skills/dev-implementation/SKILL.md" and "skills/using-git-worktrees/SKILL.md" mention "d3nexus worktree-gc", "skills/using-git-worktrees/SKILL.md" mentions "BRIDGE_SYMLINK_PROTECTED", "skills/dev-implementation/SKILL.md" no longer contains "symlinks for `target`" and stays at or below 4500 words
And "scripts/verify.sh" registers all five "tests/test_awso_*.py" suites under section "29"

Scenario: [AWSO-AR-07] [Tier C - Integration] resume_context and check_tasks never treat a .worktrees bridge symlink as a worktree, and low_disk_space is an accepted checkpoint
Given a workspace where repository "nexus" has ".worktrees/D3Nexus" as a symlink to "../../D3Nexus" and a real registered worktree ".worktrees/feature_a" holding ".devtool/features/task_02_y.md" with status "todo", and the sibling repository "D3Nexus" holds ".devtool/features/task_01_x.md" with status "in-progress", ".devtool/epic/hub_epic/" and a modified tracked file under it
When resume_context.py scans active tasks across the workspace, check_tasks collects worktrees for the slugs "feature_a" and "D3Nexus" and resolves the active epic of "nexus", and "resume_context.py --checkpoint low_disk_space --epic demo --next 'free disk'" runs
Then the nexus scan output names "feature_a" and never attributes "task_01_x" to a nexus worktree, no collected worktree path lies under "nexus/.worktrees/D3Nexus", the active epic resolved for "nexus" is not "hub_epic", and the checkpoint command exits 0
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_end_to_end_acceptance.py::test_awso_ar_07_bridge_symlinks_never_scanned_as_worktrees` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_end_to_end_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m unittest scripts/test_resume_context.py && python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_checkpoint_and_briefs.py tests/test_check_tasks_harvester.py tests/test_check_tasks_cli.py tests/test_check_tasks_fsm.py tests/test_check_tasks_standalone_plans.py tests/test_ohk_docs_and_acceptance.py tests/test_tto_docs_and_slimming.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_gfhs_end_to_end_acceptance.py tests/test_plq_end_to_end_acceptance.py tests/test_token_throttling_acceptance.py && python3 scripts/test_lifecycle_document_contract.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/resume_context.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_awso_end_to_end_acceptance.py && ruff format --check scripts/resume_context.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_awso_end_to_end_acceptance.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py scripts/resume_context.py skills/check-tasks/resources/scripts/check_tasks.py tests/test_awso_end_to_end_acceptance.py --ignore-missing-imports --follow-imports=silent && bash -n scripts/verify.sh && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-implementation/SKILL.md skills/using-git-worktrees/SKILL.md skills/subagent-driven-development/SKILL.md skills/python-quality-check/SKILL.md && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md --tasks .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md .devtool/epic/apfs_worktree_storage_optimization/task_02_pool_mount_split_and_bootstrap_seed.md .devtool/epic/apfs_worktree_storage_optimization/task_03_subprocess_python_env_isolation.md .devtool/epic/apfs_worktree_storage_optimization/task_04_worktree_gc_pool_sweep_and_disk_guard.md .devtool/epic/apfs_worktree_storage_optimization/task_05_skill_docs_verify_registry_and_acceptance.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/apfs-worktree-storage-optimization.xml tests/test_awso_storage_engine.py tests/test_awso_pool_mounts_and_bootstrap.py tests/test_awso_subprocess_env_isolation.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_awso_end_to_end_acceptance.py` | exit 0; results build/test-results/apfs-worktree-storage-optimization.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`scripts/resume_context.py` `L49-L57`, `L1598-L1602`)**: `CHECKPOINT_EVENTS` is the argparse `choices` list for `--checkpoint` (`L2965`); `scan_active_tasks` iterates `sorted(worktrees_dir.iterdir())` and continues only when `not wt_dir.is_dir() or not wt_features.is_dir()`, so a symlink to another repository with `.devtool/features/` is scanned and `git status` runs inside it.
- **Source (`check_tasks.py` `L896-L901`, `L1137-L1140`)**: both loops skip only `not d.is_dir() or d.name.startswith(".")`, so a `.worktrees/<Hub>` symlink is collected as a worktree and `git status` runs inside the hub.
- **Source (formatting and typing on `main`, 2026-11-29)**: `ruff format --check` reports a 250-line diff for `scripts/resume_context.py` and a 26-line diff for `check_tasks.py`; `ruff check` passes on both; `mypy` passes on `resume_context.py` and reports 12 pre-existing type-only errors in `check_tasks.py`: `L806` (`discard` narrows the `set.discard` parameter to `str`), `L2432-L2439` (`plan` reused for a `str` and a `dict`), `L6164-L6177` (`entry` reused for a `dict[str, str]` and a `Path`).
- **Source (word caps and pinned tokens)**: `skills/dev-implementation/SKILL.md` must stay `<= 4500` words (`scripts/test_lifecycle_document_contract.py` `L405` and five other suites); `tests/test_ohk_docs_and_acceptance.py` (`L236-L247`) requires `UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"` and `.venv` in `using-git-worktrees`, `subagent-driven-development`, and `dev-implementation` `SKILL.md`; `check_document.py` reports MD040 at `using-git-worktrees/SKILL.md:147` and `subagent-driven-development/SKILL.md:475`.
- **New contract — commit order**: the first commit only runs `ruff format scripts/resume_context.py skills/check-tasks/resources/scripts/check_tasks.py` and fixes the 12 `check_tasks.py` mypy errors without behaviour change — `_NormalizedSlugSet.discard(self, element: object)` (`L788-L808`) (normalising with `str(element)` where needed), and distinct names for the reused `plan` (`L2432-L2439`) and `entry`/loop variables (`L6164-L6177`) — with message `[APFS_WORKTREE_STORAGE_OPTIMIZATION] Format and type-clean resume_context and check_tasks`; behaviour changes follow in later commits.
- **New contract — scanners**: in `scan_active_tasks` the loop body starts with `if wt_dir.is_symlink(): continue`; in `_collect_matching_worktrees_with_branches` and `resolve_active_epic` each loop body starts with `if d.is_symlink(): continue`; nothing else in those functions changes. `CHECKPOINT_EVENTS` gains `"low_disk_space"` as its last element.
- **New contract — skill text**:
  - `skills/dev-implementation/SKILL.md` `L135`: replace the sentence beginning "Whenever a linked worktree reuses a symlinked parent `.venv`" with one stating that `bootstrap_worktree.sh` CoW-seeds each subproject's `.venv` (verified with `uv … sync --check`), `node_modules` and `.dart_tool` when lockfiles match, and `target`/`.gradle`/`secureFiles` through `_worktree_storage.py bootstrap-seed`, halting with exit 3 below the disk floor; that `run_task_checks.py`, `verify_polyglot_registry.py`, and `agy_dispatch.py` inject `build_isolated_python_env()` automatically; and that a command run by hand goes through `python3 "$D3NEXUS_KIT/scripts/_worktree_storage.py" exec --worktree "$WORKTREE_ROOT" -- <cmd>`, because the older `UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"` prefix loads no isolation shim and cannot block parent-only modules.
  - `skills/dev-implementation/SKILL.md` `L138`: replace the parenthetical "(symlinks for `target`/`node_modules`/`.venv`/`.gradle`/`.build`/`Pods`, APFS/copytree `cow_copy` for untracked gitignored `.dart_tool` trees & local secrets — never symlinking `.dart_tool`)" with one naming symlinks for `node_modules`/`.venv` (root and `apps/*`) and `Pods`, and per-slot APFS `cow_copy` for `target`/`.gradle`/`.build`/`.astro`/lint and test caches, plugin `android/` state, `.dart_tool` trees, and local secrets; add one clause that `d3nexus worktree-gc` (dry-run by default) reclaims ghost, merged, and cache space. Net change to the file stays `<= +90` words (210 words of headroom).
  - `skills/using-git-worktrees/SKILL.md` `L130`: keep the literal, add that kit runners inject isolation through `build_isolated_python_env()` and that hand-run commands use `_worktree_storage.py exec --worktree <path> -- <cmd>` because the literal alone loads no isolation shim, and add one sentence on `d3nexus worktree-gc` (`--dry-run` default, `--prune-caches`, `--apply`) noting that `.worktrees/*` symlinks are reported as `BRIDGE_SYMLINK_PROTECTED` and never touched. Add `text` to the opening fence at `L147`.
  - `skills/subagent-driven-development/SKILL.md` `L120-L130`: keep the literal and add that kit runners and `agy_dispatch.py` inject isolation through `build_isolated_python_env()`, and that native subagents running commands outside them use `_worktree_storage.py exec --worktree <path> -- <cmd>`, since the literal alone cannot block parent-only modules. Add `text` to the opening fence at `L475`.
  - `skills/python-quality-check/SKILL.md` `L54`: extend rule 6 with one sentence that, for every capability of a provider whose skill is `d3nexus:python-quality-check` (including `uv --directory <dir>` subprojects and `python3 scripts/...` wrappers), `verify_polyglot_registry.py` applies `build_isolated_python_env()`.
  - The literal "symlinks for `target`" must not remain anywhere in `skills/dev-implementation/SKILL.md`.
- **New contract — `scripts/verify.sh`**: after the Section 28 rows add `# 29. APFS Worktree Storage Optimization suites` and, in order, `("29", "pytest", "tests/test_awso_storage_engine.py", 25, False)`, `("29", "pytest", "tests/test_awso_pool_mounts_and_bootstrap.py", 30, False)`, `("29", "pytest", "tests/test_awso_subprocess_env_isolation.py", 15, False)`, `("29", "pytest", "tests/test_awso_worktree_gc_and_disk_guard.py", 25, False)`, `("29", "pytest", "tests/test_awso_end_to_end_acceptance.py", 25, True)`.
- **New contract — acceptance tests** (each docstring starts with its bracketed scenario ID):
  - `test_awso_hp_10_seeded_worktree_isolated_slot_and_gc_report` builds the HLD fixture in `tmp_path` (git with `GIT_CONFIG_GLOBAL=/dev/null`; committed `uv.lock`, `pyproject.toml`, `src/demo/__init__.py`, `src/legacy_mod.py`; `.gitignore` covering `.venv/`, `target/`, `.worktrees/`, `.devtool/state/`; `.venv` from `python -m venv --without-pip` plus `_editable_impl_demo.pth`; `target/debug/app.bin`), creates `.worktrees/demo` with `git worktree add -b epic/demo`, runs the real `bootstrap_worktree.sh`, `manage_worker_pool.py init demo --pool-size 1`, `run_task_checks.run_command`, and `bin/d3nexus worktree-gc --json` as subprocesses (fake `uv` exiting `0` for `--check`, fake `cargo`, `D3NEXUS_DISK_MIN_GB=0`, `D3NEXUS_DISK_WARN_GB=0`), deletes `src/legacy_mod.py` in the slot before the imports, and asserts every `Then` clause of `AWSO-HP-10`.
  - `test_awso_ar_05_skill_docs_and_verify_section_29` reads the four skills and `scripts/verify.sh` as text, counts words with `len(text.split())`, and parses `SUITES` rows with a regex.
  - `test_awso_ar_07_bridge_symlinks_never_scanned_as_worktrees` builds the nexus-shaped workspace in `tmp_path`, runs `resume_context.py` and the `check_tasks` functions with the workspace as their root (patching only the workspace-root resolution the modules already expose), and runs `resume_context.py --checkpoint low_disk_space --epic demo --next 'free disk'` with an isolated `HOME`.

## Definition of Done

- [x] `resume_context.py` and `check_tasks.py` are formatted in a behaviour-free commit, then skip `.worktrees/*` symlinks first in all three loops; `low_disk_space` is an accepted checkpoint (V2, V3, V4) — exit 0, commit 1e610da + V2 4 passed + V4 ruff/mypy clean
- [x] The four skills describe the new mount split, automatic isolation, and `d3nexus worktree-gc`, keep the pinned literal, and pass `check_document.py` (V2, V3, V4) — exit 0, check_document.py + V2/V3/V4 pass
- [x] `dev-implementation/SKILL.md` stays `<= 4500` words and no longer says "symlinks for `target`" (V2, V3) — exit 0, 4341 words (+52)
- [x] `scripts/verify.sh` registers the five AWSO suites under Section 29 and passes `bash -n` (V2, V4) — exit 0, 5 suites under §29, bash -n clean
- [x] `AWSO-HP-10`, `AWSO-AR-05`, and `AWSO-AR-07` pass, and the Level 2 run of all five AWSO suites writes `build/test-results/apfs-worktree-storage-optimization.xml` (V2, V5) — exit 0, V2 4 passed, V5 96 passed (48 JUnit cases)
- [x] `check_bdd_traceability.py plan` assigns all 41 scenarios to exactly one task (V4) — exit 0, 43/43 covered — PASS
- [x] Scanner, checkpoint, documentation, and acceptance regression suites pass (V3) — exit 0, 27 unittest + 90 pytest (14 subtests) + 22 contract tests passed

## Dependencies & Blockers

- Blocked by [Task 02](../../epic/apfs_worktree_storage_optimization/task_02_pool_mount_split_and_bootstrap_seed.md), [Task 03](../../epic/apfs_worktree_storage_optimization/task_03_subprocess_python_env_isolation.md), [Task 04](../../epic/apfs_worktree_storage_optimization/task_04_worktree_gc_pool_sweep_and_disk_guard.md)

## References & Rollback

- Reference HLD: [apfs_worktree_storage_optimization.md](../../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)
- Rollback: revert the behaviour commits on `resume_context.py` and `check_tasks.py` (the formatting commit can stay), the four skill files, and `scripts/verify.sh`; delete `tests/test_awso_end_to_end_acceptance.py`.

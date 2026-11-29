---
id: "task_05_skill_docs_verify_registry_and_acceptance"
status: "todo"
priority: "medium"
assignee: null
epic: "apfs_worktree_storage_optimization"
dueDate: null
created: "2026-11-29T14:00:00+07:00"
modified: "2026-11-29T07:00:00Z"
completedAt: null
labels: ["architecture", "documentation", "integration", "worktree"]
order: "a05"
review_tier: "full"
---

# Task 05: Skill Guidance, `verify.sh` §29, and End-to-End Acceptance

Epic: [apfs_worktree_storage_optimization](../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)

## Requirement Analysis

Bring the four skills that describe worktree bootstrap, pool mounts, and Python isolation in line with the new behaviour, register the five AWSO suites as `verify.sh` Section 29, and prove the whole chain end to end: a CoW-seeded epic worktree, a pool slot with symlinked `.venv` and CoW `target`, slot-first `PYTHONPATH` in a verification row, Spotlight suppression, and a `worktree-gc` report that protects live worktrees. This is the epic's final Tier C task and runs the Level 2 integration command from the HLD (spec §9; `[SE-10]`).

## Files

Allowed files:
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
- `scripts/worktree_gc.py` (new)
- `tests/test_awso_storage_engine.py` (new)
- `tests/test_awso_pool_mounts_and_bootstrap.py` (new)
- `tests/test_awso_subprocess_env_isolation.py` (new)
- `tests/test_awso_worktree_gc_and_disk_guard.py` (new)
- `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`
- `skills/dev-implementation/resources/scripts/manage_worker_pool.py`
- `skills/dev-implementation/resources/scripts/run_task_checks.py`
- `tests/test_ohk_docs_and_acceptance.py`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:writing-skills`, and `d3nexus:doc_quality_check`.
- Skill edits replace sentences rather than add sections: `dev-implementation/SKILL.md` has 210 words of headroom under its 4500-word cap, and three skills must keep the pinned literal `UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"`, now framed as the manual fallback for commands that bypass the kit runners.
- `scripts/verify.sh` is edited but never executed by this task's rows, so it does not become an implicit protected path; Gate 4 runs it through the `architecture` capability.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/SKILL.md` (347 lines, 4290 words): Phase 1 bootstrap bullet (`L135`) and pool-slot bullet (`L138`).
  - `skills/using-git-worktrees/SKILL.md` (178 lines): "Shared `.venv` Symlink Isolation (Python)" paragraph (`L130`); unlabeled fence at `L147`.
  - `skills/subagent-driven-development/SKILL.md` (538 lines): `## Setup` paragraph (`L120-L130`); unlabeled fence at `L475`.
  - `skills/python-quality-check/SKILL.md` (88 lines): rule 6 "Preserving `uv` Optional Extras" (`L54`).
  - `scripts/verify.sh` (582 lines): `SUITES` (`L362-L509`) gains Section 29 after the Section 28 rows (`L504-L508`).
  - `tests/test_awso_end_to_end_acceptance.py` (new): Tier C1 tests for `AWSO-HP-10` and `AWSO-AR-05`.
- **Downstream Callers**: `tests/test_ohk_docs_and_acceptance.py`, `tests/test_tto_docs_and_slimming.py`, `tests/test_trc_reviewer_briefs_and_governance.py`, `tests/test_gfhs_end_to_end_acceptance.py`, `tests/test_plq_end_to_end_acceptance.py`, `tests/test_token_throttling_acceptance.py`, `scripts/test_lifecycle_document_contract.py` (word caps and pinned tokens).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: n/a for Markdown; the acceptance test drives Tasks 01–04 code end to end.

### BDD SCENARIOS

Covers: AWSO-HP-10, AWSO-AR-05

```gherkin
Scenario: [AWSO-HP-10] [Tier C - Integration] End to end, a seeded epic worktree, an isolated pool slot, and the gc report work together
Given a git repository with uv.lock, pyproject.toml, "src/demo/__init__.py", a gitignored ".venv" whose "bin/python" symlinks to the host interpreter and whose "_editable_impl_demo.pth" holds "<repo>/src", and a gitignored "target/debug/app.bin", with fake "uv" and "cargo" first on PATH
When bootstrap_worktree.sh bootstraps ".worktrees/demo", "manage_worker_pool.py init demo --pool-size 1" creates slot 1, run_task_checks.run_command prints "$PYTHONPATH" inside the slot, and "d3nexus worktree-gc --repo-root <repo> --json" runs, all with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0"
Then "<repo>/.worktrees/demo/.venv" is a real directory whose "_editable_impl_demo.pth" holds "<resolved repo>/.worktrees/demo/src", "<repo>/.worktrees/demo-slot-1/.venv" is a symlink resolving to "<repo>/.worktrees/demo/.venv", and "<repo>/.worktrees/demo-slot-1/target" is a non-symlink directory
And the printed PYTHONPATH starts with "<resolved slot>/src", "<repo>/.worktrees/.metadata_never_index" exists, and worktree-gc lists both "demo" and "demo-slot-1" as "DIRTY_PROTECTED" with reason "live_heartbeat"

Scenario: [AWSO-AR-05] [Tier C - Integration] Skill docs describe the new mount split and automatic isolation, and verify.sh registers every AWSO suite
Given the updated skill documents and "scripts/verify.sh"
When check_document.py, word counts, and token assertions run
Then "skills/dev-implementation/SKILL.md", "skills/using-git-worktrees/SKILL.md", and "skills/subagent-driven-development/SKILL.md" each still contain 'UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"' and mention "build_isolated_python_env"
And "skills/dev-implementation/SKILL.md" and "skills/using-git-worktrees/SKILL.md" mention "d3nexus worktree-gc", "skills/dev-implementation/SKILL.md" no longer contains "symlinks for `target`" and stays at or below 4500 words
And "scripts/verify.sh" registers all five "tests/test_awso_*.py" suites under section "29"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_end_to_end_acceptance.py::test_awso_ar_05_skill_docs_and_verify_section_29` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_awso_end_to_end_acceptance.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_ohk_docs_and_acceptance.py tests/test_tto_docs_and_slimming.py tests/test_trc_reviewer_briefs_and_governance.py tests/test_gfhs_end_to_end_acceptance.py tests/test_plq_end_to_end_acceptance.py tests/test_token_throttling_acceptance.py && python3 scripts/test_lifecycle_document_contract.py` | exit 0 | — |
| V4 | TIER-B | `ruff check skills/web-quality-check tests skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_awso_end_to_end_acceptance.py && ruff format --check tests/test_awso_end_to_end_acceptance.py && mypy skills/web-quality-check/resources/scripts/validate_web_quality.py skills/web-quality-check/resources/scripts/run_playwright_harness.py skills/quality_check/resources/scripts/verify_polyglot_registry.py skills/web-quality-check/resources/scripts/check_vanilla_js.py skills/dev-implementation/resources/scripts/generate_smoke_checklist.py scripts/_state_envelope.py scripts/estimate_heartbeat.py tests/test_awso_end_to_end_acceptance.py --ignore-missing-imports --follow-imports=silent && bash -n scripts/verify.sh && python3 skills/doc_quality_check/resources/scripts/check_document.py skills/dev-implementation/SKILL.md skills/using-git-worktrees/SKILL.md skills/subagent-driven-development/SKILL.md skills/python-quality-check/SKILL.md && python3 skills/dev-implementation/resources/scripts/check_bdd_traceability.py plan --scenarios .devtool/epic/apfs_worktree_storage_optimization/bdd_scenarios.md --tasks .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md .devtool/epic/apfs_worktree_storage_optimization/task_02_pool_mount_split_and_bootstrap_seed.md .devtool/epic/apfs_worktree_storage_optimization/task_03_subprocess_python_env_isolation.md .devtool/epic/apfs_worktree_storage_optimization/task_04_worktree_gc_pool_sweep_and_disk_guard.md .devtool/epic/apfs_worktree_storage_optimization/task_05_skill_docs_verify_registry_and_acceptance.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/apfs-worktree-storage-optimization.xml tests/test_awso_storage_engine.py tests/test_awso_pool_mounts_and_bootstrap.py tests/test_awso_subprocess_env_isolation.py tests/test_awso_worktree_gc_and_disk_guard.py tests/test_awso_end_to_end_acceptance.py` | exit 0; results build/test-results/apfs-worktree-storage-optimization.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (word caps and pinned tokens)**: `skills/dev-implementation/SKILL.md` must stay `<= 4500` words (`scripts/test_lifecycle_document_contract.py` `L405`, `tests/test_tto_docs_and_slimming.py` `L104`, `tests/test_token_throttling_acceptance.py` `L1068`, `tests/test_trc_reviewer_briefs_and_governance.py` `L364`, `tests/test_gfhs_end_to_end_acceptance.py` `L151`, `tests/test_plq_end_to_end_acceptance.py` `L213`); `tests/test_ohk_docs_and_acceptance.py` (`L236-L247`) requires the literal `UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"` and `.venv` in `skills/using-git-worktrees/SKILL.md`, `skills/subagent-driven-development/SKILL.md`, and `skills/dev-implementation/SKILL.md`.
- **Source (`check_document.py` on 2026-11-29)**: `skills/using-git-worktrees/SKILL.md:147` and `skills/subagent-driven-development/SKILL.md:475` fail MD040 (fence without a language tag); add `text` to those two opening fences so this task's doc gate passes. No other change to those fences.
- **New contract — skill text**:
  - `skills/dev-implementation/SKILL.md` `L135`: replace the sentence beginning "Whenever a linked worktree reuses a symlinked parent `.venv`" with one stating that `bootstrap_worktree.sh` CoW-seeds `.venv` (and `target`, `.gradle`, `.dart_tool`, `secureFiles`) through `_worktree_storage.py bootstrap-seed` when the dependency fingerprint matches and halts with exit 3 below the disk floor, that `run_task_checks.py`, `verify_polyglot_registry.py`, and `agy_dispatch.py` inject `build_isolated_python_env()` automatically, and that commands run by hand still use `UV_NO_SYNC=1 PYTHONPATH="$WORKTREE_ROOT/src"`.
  - `skills/dev-implementation/SKILL.md` `L138`: replace the parenthetical "(symlinks for `target`/`node_modules`/`.venv`/`.gradle`/`.build`/`Pods`, APFS/copytree `cow_copy` for untracked gitignored `.dart_tool` trees & local secrets — never symlinking `.dart_tool`)" with one naming symlinks for `node_modules`/`.astro`/`Pods`/`.venv` and per-slot APFS `cow_copy` for `target`/`.gradle`/`.build`/lint and test caches, `.dart_tool` trees, and local secrets, and add one clause that `d3nexus worktree-gc` (dry-run by default) reclaims ghost, merged, and cache space. Net change to the file stays `<= +60` words.
  - `skills/using-git-worktrees/SKILL.md` `L130`: keep the paragraph's literal, add that the kit runners inject it through `build_isolated_python_env()`, and add one sentence on `d3nexus worktree-gc` (`--dry-run` default, `--prune-caches`, `--apply`).
  - `skills/subagent-driven-development/SKILL.md` `L120-L130`: keep the literal and add that kit runners and `agy_dispatch.py` inject it through `build_isolated_python_env()`, so it is needed only for commands run outside them.
  - `skills/python-quality-check/SKILL.md` `L54`: extend rule 6 with one sentence that, for every capability of a provider whose skill is `d3nexus:python-quality-check` (including `python3 scripts/...` wrappers), `verify_polyglot_registry.py` also applies `build_isolated_python_env()` (`UV_NO_SYNC`, `UV_PROJECT_ENVIRONMENT`, `VIRTUAL_ENV`, worktree-first `PYTHONPATH`).
  - The literal "symlinks for `target`" must not remain anywhere in `skills/dev-implementation/SKILL.md`.
- **New contract — `scripts/verify.sh`**: after the Section 28 rows add the comment `# 29. APFS Worktree Storage Optimization suites` and five rows in this order: `("29", "pytest", "tests/test_awso_storage_engine.py", 20, False)`, `("29", "pytest", "tests/test_awso_pool_mounts_and_bootstrap.py", 25, False)`, `("29", "pytest", "tests/test_awso_subprocess_env_isolation.py", 15, False)`, `("29", "pytest", "tests/test_awso_worktree_gc_and_disk_guard.py", 25, False)`, `("29", "pytest", "tests/test_awso_end_to_end_acceptance.py", 25, True)`.
- **New contract — acceptance test**: `test_awso_hp_10_seeded_worktree_isolated_slot_and_gc_report` builds the HLD fixture in `tmp_path` (git with `GIT_CONFIG_GLOBAL=/dev/null`, committed `uv.lock`, `pyproject.toml`, `src/demo/__init__.py`, `.gitignore` covering `.venv/`, `target/`, `.worktrees/`, `.devtool/state/`; untracked `.venv/bin/python` symlinked to `sys.executable`, `.venv/lib/python3.12/site-packages/_editable_impl_demo.pth`, and `target/debug/app.bin`), creates `.worktrees/demo` with `git worktree add -b epic/demo`, runs the real `bootstrap_worktree.sh`, `manage_worker_pool.py init demo --pool-size 1`, `run_task_checks.run_command`, and `bin/d3nexus worktree-gc --json` as subprocesses (fake `uv` and `cargo` on `PATH`, `D3NEXUS_DISK_MIN_GB=0`, `D3NEXUS_DISK_WARN_GB=0`), and asserts every `Then` clause of `AWSO-HP-10`. `test_awso_ar_05_skill_docs_and_verify_section_29` reads the four skills and `scripts/verify.sh` as text, counts words with `len(text.split())`, and parses the `SUITES` rows with a regex. Each test docstring starts with its bracketed scenario ID.

## Definition of Done

- [ ] The four skills describe the new mount split, automatic isolation, and `d3nexus worktree-gc`, keep the pinned literal, and pass `check_document.py` (V2, V3, V4)
- [ ] `dev-implementation/SKILL.md` stays `<= 4500` words and no longer says "symlinks for `target`" (V2, V3)
- [ ] `scripts/verify.sh` registers the five AWSO suites under Section 29 and passes `bash -n` (V2, V4)
- [ ] `AWSO-HP-10` and `AWSO-AR-05` pass, and the Level 2 run of all five AWSO suites writes `build/test-results/apfs-worktree-storage-optimization.xml` (V2, V5)
- [ ] `check_bdd_traceability.py plan` assigns all 31 scenarios to exactly one task (V4)
- [ ] Documentation and acceptance regression suites pass (V3)

## Dependencies & Blockers

- Blocked by [Task 02](../epic/apfs_worktree_storage_optimization/task_02_pool_mount_split_and_bootstrap_seed.md), [Task 03](../epic/apfs_worktree_storage_optimization/task_03_subprocess_python_env_isolation.md), [Task 04](../epic/apfs_worktree_storage_optimization/task_04_worktree_gc_pool_sweep_and_disk_guard.md)

## References & Rollback

- Reference HLD: [apfs_worktree_storage_optimization.md](../epic/apfs_worktree_storage_optimization/apfs_worktree_storage_optimization.md)
- Rollback: revert the four skill files and `scripts/verify.sh`; delete `tests/test_awso_end_to_end_acceptance.py`.

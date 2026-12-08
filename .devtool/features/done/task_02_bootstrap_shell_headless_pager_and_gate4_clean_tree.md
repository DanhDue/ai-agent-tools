---
id: "task_02_bootstrap_shell_headless_pager_and_gate4_clean_tree"
status: "done"
priority: "high"
assignee: null
epic: "dart_worktree_pool_codegen_and_deriveddata_hardening"
dueDate: null
created: "2026-12-08T19:15:00+07:00"
modified: "2026-12-08T13:51:12Z"
completedAt: "2026-12-08T13:51:12Z"
labels: ["bootstrap", "quality_gate", "headless", "flutter"]
order: "b01"
review_tier: "full"
---

# Task 02: Wire Clean-Tree Worktree Bootstrap, Headless PTY Pager Env Guards, and Gate 4 Pre-Execution Title Restoration

Epic: [dart_worktree_pool_codegen_and_deriveddata_hardening](../../epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md)

## Requirement Analysis

Wire `DART_TOOL_SEEDED=1` fast-path pub/melos skipping, `.worktrees/<hub>` shell fallback bridge creation, and `.vscode/settings.json` clean-tree restoration into `bootstrap_worktree.sh` (`#2229`, `#2230`); inject non-interactive pager and Flutter analytics environment defaults into `scripts/agy_dispatch.py` and document `--no-pager` in `worker-execution-rules.md` (`#2333`, `#2334`); and invoke path-scoped `restore_ide_title_noise` before `verify_polyglot_registry.py` provider capability execution and Gate 4 receipt checks (`#2320`).

## Files

Allowed files:
- `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`
- `scripts/agy_dispatch.py`
- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`
- `skills/dev-implementation/references/worker-execution-rules.md`
- `tests/test_dwpc_clean_tree_and_headless_env.py` (new)
- `tests/test_awso_pool_mounts_and_bootstrap.py`

Read-only context:
- `.devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md`
- `.devtool/epic/dart_worktree_pool_codegen_and_deriveddata_hardening/bdd_scenarios.md`
- `scripts/_worktree_storage.py`
- `tests/test_fpg_agy_dispatch.py`
- `tests/test_polyglot_gate4.py`
- `skills/dev-implementation/resources/scripts/test_bootstrap_worktree_validation.sh`

## Design Rationale & Applicable Skills

- Apply `d3nexus:test-driven-development`, `d3nexus:python-quality-check`, and `d3nexus:doc_quality_check`.
- Headless subagent harnesses allocate PTYs (`isatty(stdout) == true`), causing `cargo nextest list/show-config`, `git`, and help subcommands to invoke `less -FRX` and block indefinitely unless `PAGER=cat`, `GIT_PAGER=cat`, `NEXTEST_PAGER=cat`, `MANPAGER=cat`, and `SYSTEMD_PAGER=cat` are pinned at the subprocess launch boundary rather than relying on stateless shell prompt instructions.
- Invoking `restore_ide_title_noise` at the start of `verify_polyglot_execution` (`L2569-L2605`, not only during `--mark-gate4-complete` and `--rebind-if-code-unchanged`) ensures clean-tree provider steps such as `contract_diff` never fail mid-run after IDE window-title synchronization. Skipping both parent `.vscode/settings.json` copying and `resume_context.py --sync-title` during `bootstrap_worktree.sh` whenever `.vscode/settings.json` is git-tracked in `HEAD` (with `restore-ide-title` at exit as defense-in-depth) avoids dirtying tracked IDE settings in the first place.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` (`L128-L190`, `L385-L467`): skip `.vscode/settings.json` copy and `resume_context.py --sync-title` when `.vscode/settings.json` is git-tracked in `HEAD`, parse `DART_TOOL_SEEDED` from `bootstrap-seed`, provide shell fallback `.worktrees/<hub> -> ../../<hub>` creation when `_worktree_storage.py` is absent, skip redundant `melos bootstrap` / `flutter pub get` when `DART_TOOL_SEEDED=1` and `.dart_tool/package_config.json` is present (unless `melos.yaml` declares bootstrap hooks), and run `restore-ide-title` before every clean exit.
  - `scripts/agy_dispatch.py` (`1237` lines: `_isolate_launch_env` at `L86-L95`, direct/wave launch env at `L715-L755`, `_run_single_attempt` at `L807-L880`): apply non-interactive pager defaults (`PAGER`, `GIT_PAGER`, `NEXTEST_PAGER`, `MANPAGER`, `SYSTEMD_PAGER` -> `"cat"`) and `FLUTTER_SUPPRESS_ANALYTICS="true"` when unset/blank across `_isolate_launch_env`, direct/wave launch paths, and `_run_single_attempt` (even if `_worktree_storage` import is unavailable).
  - `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`L1208-L1250`, `L1308-L1385`, `L2569-L2605`): load and call `_worktree_storage.restore_ide_title_noise(root)` before provider execution in `verify_polyglot_execution` (`L2569-L2605`, `execute` path) and before `_check_clean_working_tree(root)` in `mark_gate4_complete_on_receipt` and `rebind_gate4_receipt_if_code_unchanged`.
  - `skills/dev-implementation/references/worker-execution-rules.md` (`L1-L160`): add headless PTY pager rule requiring `--no-pager` (or `PAGER=cat NEXTEST_PAGER=cat`) on `cargo nextest list` and `cargo nextest show-config` invocations.
  - `tests/test_dwpc_clean_tree_and_headless_env.py` (new): integration tests covering `DWPC-HP-03`, `DWPC-EC-03`, `DWPC-ST-01`, and `DWPC-AR-02`.
  - `tests/test_awso_pool_mounts_and_bootstrap.py` (`L473-L575`, `TestAwsoPoolMountsAndBootstrap_Integration::test_awso_hp_12_flutter_fvm_pub_workspace_and_dart_tool_seed`): forward-align seeded matching-`pubspec.lock` assertions with the `DWPC-HP-03` pub/melos skip while preserving `.fvmrc` command routing checks for unseeded or hook-declaring `melos.yaml` cases.
- **Downstream Callers**: `tests/test_fpg_agy_dispatch.py`, `tests/test_polyglot_gate4.py`, `tests/test_awso_pool_mounts_and_bootstrap.py`, `tests/test_lte_headless_flags.py`, `skills/dev-implementation/resources/scripts/test_bootstrap_worktree_validation.sh`.
- **Cross-Platform Bridges**: Bash <-> Python CLI (`_worktree_storage.py bootstrap-seed` and `restore-ide-title`).
- **Target Coverage Threshold**: >= 90% across modified `agy_dispatch.py` and `verify_polyglot_registry.py` paths; 100% pass on `bootstrap_worktree.sh` shell integration assertions.

### BDD SCENARIOS

Covers: DWPC-HP-03, DWPC-EC-03, DWPC-ST-01, DWPC-AR-02

```gherkin
Scenario: [DWPC-HP-03] [Tier C - Integration] bootstrap_worktree.sh skips redundant pub bootstrap on seeded .dart_tool, creates .worktrees/<hub> bridge symlink, and exits with clean git status
Given a satellite Flutter repository at "<workspace>/nexus" with a git-tracked top-level symlink "shared-contracts -> ../D3Nexus/shared-contracts/nexus" where "<workspace>/D3Nexus/shared-contracts/nexus/api_contract.md" exists on disk
And "<workspace>/nexus" has a git-tracked ".vscode/settings.json", a valid "secureFiles/" directory, a warm ".dart_tool/package_config.json", and no existing ".worktrees/D3Nexus" bridge symlink
When "bootstrap_worktree.sh <workspace>/nexus/.worktrees/epic_dart" runs with a spy "fvm" binary on PATH that fails with exit 99 if "pub get" or "melos bootstrap" is invoked
Then "bootstrap_worktree.sh" exits with code 0 without invoking "fvm flutter pub get" or "fvm dart run melos bootstrap"
And "<workspace>/nexus/.worktrees/D3Nexus" is created as a relative symlink targeting "../../D3Nexus" so "<workspace>/nexus/.worktrees/epic_dart/shared-contracts/api_contract.md" resolves as a readable file
And "git -C <workspace>/nexus/.worktrees/epic_dart status --porcelain" outputs an empty string

Scenario: [DWPC-EC-03] [Tier C - Integration] Headless dispatch and toolchain environments pin non-interactive pagers and FLUTTER_SUPPRESS_ANALYTICS while honoring caller overrides
Given a clean base environment without "PAGER", "GIT_PAGER", "NEXTEST_PAGER", "MANPAGER", "SYSTEMD_PAGER", or "FLUTTER_SUPPRESS_ANALYTICS"
When "build_flutter_cache_env", "build_toolchain_env", and "agy_dispatch._isolate_launch_env" build child environments, and a second call supplies explicit 'PAGER="less -R"' and 'FLUTTER_SUPPRESS_ANALYTICS="false"'
Then the default child environments set "PAGER=cat", "GIT_PAGER=cat", "NEXTEST_PAGER=cat", "MANPAGER=cat", "SYSTEMD_PAGER=cat", and "FLUTTER_SUPPRESS_ANALYTICS=true"
And the second call preserves 'PAGER="less -R"' and 'FLUTTER_SUPPRESS_ANALYTICS="false"' without overwriting explicit caller values
And "skills/dev-implementation/references/worker-execution-rules.md" documents "--no-pager" / "PAGER=cat" for headless "cargo nextest list" and "show-config" commands

Scenario: [DWPC-ST-01] [Tier C - Integration] verify_polyglot_registry restores IDE title noise before provider capabilities and Gate 4 receipt certification
Given a repository with a passing quality provider whose capability script fails with exit 2 if "git status --porcelain -- .vscode/settings.json" is non-empty (simulating "contract_diff")
And ".vscode/settings.json" in the repository has an unstaged "window.title" modification alongside an untracked "build/logs/run.log" file
When "verify_providers" executes for profile "epic", followed by "mark_gate4_complete_on_receipt" and "rebind_gate4_receipt_if_code_unchanged" after a metadata-only commit and second "window.title" mutation
Then "verify_providers" restores ".vscode/settings.json" before running the provider capability and returns aggregated status "PASS"
And "mark_gate4_complete_on_receipt" restores ".vscode/settings.json" and returns status "PASS" with "gate4_complete" equal to True, and "rebind_gate4_receipt_if_code_unchanged" restores ".vscode/settings.json" and returns status "PASS" with "rebound" equal to True and "gate4_complete" equal to True

Scenario: [DWPC-AR-02] [Tier C - Integration] agy_dispatch headless launch environment passes non-interactive pager vars through subprocess execution
Given a mock headless agent executable invoked via "agy_dispatch" single-attempt dispatch in a temporary git worktree
When the dispatched executable dumps its live process environment variables to an output artifact
Then the captured environment contains "D3NEXUS_HEADLESS=1", "PAGER=cat", "GIT_PAGER=cat", "NEXTEST_PAGER=cat", "MANPAGER=cat", "SYSTEMD_PAGER=cat", and "FLUTTER_SUPPRESS_ANALYTICS=true"
```

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | RED | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dwpc_clean_tree_and_headless_env.py::test_dwpc_hp_03_bootstrap_worktree_skips_seeded_pub_creates_hub_bridge_and_exits_clean` | exit 1; contains "FAILED" | — |
| V2 | GREEN | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_dwpc_clean_tree_and_headless_env.py` | exit 0; contains "passed" | — |
| V3 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_fpg_agy_dispatch.py tests/test_polyglot_gate4.py tests/test_awso_pool_mounts_and_bootstrap.py tests/test_lte_headless_flags.py && bash skills/dev-implementation/resources/scripts/test_bootstrap_worktree_validation.sh` | exit 0; contains "passed" | — |
| V4 | TIER-B | `bash -n skills/dev-implementation/resources/scripts/bootstrap_worktree.sh && ruff check scripts/agy_dispatch.py skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_awso_pool_mounts_and_bootstrap.py && ruff format --check scripts/agy_dispatch.py skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_awso_pool_mounts_and_bootstrap.py && mypy scripts/agy_dispatch.py skills/quality_check/resources/scripts/verify_polyglot_registry.py tests/test_dwpc_clean_tree_and_headless_env.py tests/test_awso_pool_mounts_and_bootstrap.py --ignore-missing-imports --follow-imports=silent && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/dev-implementation/references/worker-execution-rules.md` | exit 0 | — |
| V5 | TIER-C | `python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/dwpc_task_02.xml tests/test_dwpc_clean_tree_and_headless_env.py` | exit 0; results build/test-results/dwpc_task_02.xml | — |

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source (`bootstrap_worktree.sh` `L130-L187`, `L385-L467`; `scripts/agy_dispatch.py` `L86-L95`, direct launch `L732-L742`, `_run_single_attempt` `L807-L880` with env at `L832-L842`; `verify_polyglot_registry.py` `L1208-L1250`, `L1308-L1385`, `L2569-L2605`; `tests/test_awso_pool_mounts_and_bootstrap.py` `L473-L575`)**:
  - `bootstrap_worktree.sh` resolves `REPO_ROOT` via `git rev-parse --path-format=absolute --git-common-dir` and runs `copy_secure_files.sh` (`L413-L436`) before running `melos bootstrap` or `flutter pub get` (`L447-L463`). In `DWPC-HP-03`, populate the minimal valid `secureFiles/` fixture expected by `copy_secure_files.sh` (or workspace-local `.agents/skills/copy_secure_configurations/resources/scripts/copy_secure_files.sh` stub in the temp repo) so `bootstrap_worktree.sh` exercises its full mobile path end-to-end.
  - `verify_polyglot_registry.py` already loads sibling `scripts/` modules dynamically via `importlib.util` (`_load_bookkeeping_paths`); add a parallel `_maybe_restore_ide_title_noise(repo_root: Path | None) -> bool` helper importing `_worktree_storage.restore_ide_title_noise` safely with `contextlib.suppress(Exception)`.
- **New contract**:
  - In `bootstrap_worktree.sh`:
    - Check `! git -C "$WORKTREE_ABS" ls-files --error-unmatch .vscode/settings.json >/dev/null 2>&1` around both the `$REPO_ROOT/.vscode/settings.json` copy (`L130`) and the `resume_context.py --sync-title` invocation (`L134-L144`) so git-tracked `.vscode/settings.json` files are neither overwritten from a dirty parent checkout nor dirtied during worktree bootstrap.
    - Parse `DART_TOOL_SEEDED="$(printf '%s\n' "$SEED_OUTPUT" | sed -n 's/^DART_TOOL_SEEDED=//p' | tail -n 1)"` from `bootstrap-seed` output (default `"0"`). When `DART_TOOL_SEEDED="1"` and `[ -f "$WORKTREE_PATH/.dart_tool/package_config.json" ]`, check whether `$WORKTREE_PATH/melos.yaml` declares bootstrap lifecycle hooks (`postbootstrap:` or `hooks:` under `bootstrap:`); when no `melos.yaml` bootstrap hooks are declared, print `"Verified CoW-seeded .dart_tool (skipped pub/melos bootstrap)."` and skip lines `447-463` (keeping `melos bootstrap` active when `melos.yaml` defines bootstrap hooks).
    - Add a helper `_restore_ide_title_before_exit()` invoking `python3 "$STORAGE_ENGINE" restore-ide-title --worktree "$WORKTREE_ABS" >/dev/null 2>&1 || true` when `[ -f "$STORAGE_ENGINE" ]` and call it immediately before both exit points (`L386` and `L465`).
  - In `scripts/agy_dispatch.py`: define `_HEADLESS_CLI_ENV_DEFAULTS = (("PAGER", "cat"), ("GIT_PAGER", "cat"), ("NEXTEST_PAGER", "cat"), ("MANPAGER", "cat"), ("SYSTEMD_PAGER", "cat"), ("FLUTTER_SUPPRESS_ANALYTICS", "true"))` and fill any unset/blank key (unless `D3NEXUS_PAGER_GUARD == "0"`) inside `_isolate_launch_env`, direct/wave subprocess env assembly (`L732-L742`), and `_run_single_attempt` (`L832-L842`).
  - In `verify_polyglot_registry.py`: invoke `_maybe_restore_ide_title_noise(repo_root)` at the top of `verify_polyglot_execution` (`L2569-L2605`) when `repo_root is not None and (execute or provider_results is None)`, and invoke `_maybe_restore_ide_title_noise(root)` immediately before `_check_clean_working_tree(root)` in `mark_gate4_complete_on_receipt` (`L1245`) and `rebind_gate4_receipt_if_code_unchanged` (`L1377`).
  - Forward-align `tests/test_awso_pool_mounts_and_bootstrap.py::TestAwsoPoolMountsAndBootstrap_Integration::test_awso_hp_12_flutter_fvm_pub_workspace_and_dart_tool_seed` (`L473-L575`) so seeded matching-`pubspec.lock` worktrees assert the `DWPC-HP-03` pub/melos skip while unseeded or hook-declaring `melos.yaml` cases continue verifying `.fvmrc` `fvm flutter pub get` and `fvm dart run melos bootstrap` command routing.

## Definition of Done

- [x] `bootstrap_worktree.sh` skips redundant `melos bootstrap` / `flutter pub get` when `DART_TOOL_SEEDED=1`, materializes `.worktrees/<hub>` bridges, and restores managed `.vscode/settings.json` title noise on exit (V2, V4, V5) — verified PASS (`run_task_checks.py verify`: V2, V4 `bash -n`, V5 exit 0)
- [x] `scripts/agy_dispatch.py` and `worker-execution-rules.md` enforce non-interactive pager and Flutter analytics environment guards across headless dispatches (V2, V4, V5) — verified PASS (`run_task_checks.py verify`: V2, V4 ruff/mypy/doc-check, V5 exit 0)
- [x] `verify_polyglot_registry.py` restores benign IDE title noise before provider execution and Gate 4 receipt checks (V2, V4, V5) — verified PASS (`run_task_checks.py verify`: V2, V4 ruff/mypy, V5 exit 0)
- [x] All 4 assigned scenarios (`DWPC-HP-03`, `DWPC-EC-03`, `DWPC-ST-01`, `DWPC-AR-02`) and downstream regression suites pass with JUnit XML written to `build/test-results/dwpc_task_02.xml` (V2, V3, V5) — verified PASS (`run_task_checks.py verify`: V2, V3, V5 exit 0; JUnit XML recorded)

## Dependencies & Blockers

- Blocked by [Task 01](../../epic/dart_worktree_pool_codegen_and_deriveddata_hardening/task_01_dart_storage_relink_mtime_and_warm_base.md) (Wave 2 parallel with Task 03).

## References & Rollback

- Reference HLD: [dart_worktree_pool_codegen_and_deriveddata_hardening.md](../../epic/dart_worktree_pool_codegen_and_deriveddata_hardening/dart_worktree_pool_codegen_and_deriveddata_hardening.md)
- Rollback: Revert changes to `bootstrap_worktree.sh`, `scripts/agy_dispatch.py`, `verify_polyglot_registry.py`, `worker-execution-rules.md`, and `tests/test_awso_pool_mounts_and_bootstrap.py`, and delete `tests/test_dwpc_clean_tree_and_headless_env.py`.

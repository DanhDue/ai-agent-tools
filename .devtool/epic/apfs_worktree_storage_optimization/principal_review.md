# Principal Review: apfs_worktree_storage_optimization

## Round 1

- **Date**: 2026-11-29T07:37:15Z
- **SHA**: f97e7f2ecf167398624bc3b2c513526edfa79355
- **Base**: b3672430
- **CLI**: codex
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/apfs_worktree_storage_optimization_principal_round1_f97e7f2.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md:171 (Decisions Already Made | ghosts and IDE noise) — A status line identifies the changed file, not whether its changes are disposable. Editing `editor.tabSize` alone satisfies the restoration predicate and loses user settings. The actual title writer changes specific keys (`scripts/resume_context.py:832`). Proposed: compare settings against HEAD, allow only verified title/color changes, preserve all other differences, and add preservation scenarios. | fixed in f5c20170 (Task 01 restore_ide_title_noise compares HEAD vs working JSON strictly, ignoring only window.title and workbench.colorCustomizations; AWSO-ST-03 adds an editor.tabSize preservation case) |
| 2 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md:153 (Decisions Already Made | cloning) — The probe releases the writer lock before copying; another writer can acquire it during the recursive clone. Ignoring other lock-probe errors also treats unknown state as safe. Proposed: hold compatible writer locks throughout cloning, or require an immutable snapshot; skip on unknown lock state and test a writer starting between probe and copy. | fixed in f5c20170 (Task 01 holds shared flock on every marker for the whole clone, re-globs markers before release, and fails closed on probe errors; AWSO-ST-05) |
| 3 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md:163 (Decisions Already Made | Python environments) — Seeding accepts a symlinked source `.venv`. Archive copying preserves that symlink, after which relinking traverses the shared environment and can modify its files. Proposed: require an independent real destination, reject symlinked venv layouts unless safely resolved into an independent clone, and verify every relink target remains inside that clone. | fixed in f5c20170 (Task 01 requires a real-directory source .venv and never writes symlinked or out-of-venv relink targets; AWSO-EC-03(g), AWSO-EC-10(c)) |
| 4 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md:162 (Decisions Already Made | Python environments) — The fingerprint ignores installation inputs including `project.scripts`, `requires-python`, and build-system configuration; the probe produced identical fingerprints after changing them. An executable interpreter also does not establish that required extras/groups are installed. Proposed: include installation metadata and interpreter compatibility, verify the installed dependency selection, and skip configured sync only when those checks establish equivalence. | fixed in f5c20170 (Task 01 fingerprint covers build-system and non-descriptive project keys; Task 02 replaces a seeded uv sync with uv sync --check and runs the real sync when it fails; SE-07, SE-17, AWSO-ST-02) |
| 5 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md:164 (Decisions Already Made | Python environments) — Rewriting only the first launcher line misses shell-trampoline entrypoints whose first line is `#!/bin/sh` and whose interpreter path appears later. The read-only probe left the parent interpreter reference intact. Proposed: recognize and safely relink supported launcher formats, reject unsupported nonrelocatable environments, and test long-path and space-containing checkout paths. | fixed in f5c20170 (Task 01 relinks the first three lines of #! launchers, covering /bin/sh trampolines, and refuses paths with whitespace or >127-byte shebangs; AWSO-HP-03, AWSO-EC-10) |
| 6 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md:166 (Decisions Already Made | Python environments) — The real-directory branch changes only `UV_NO_SYNC`, retaining inherited parent `UV_PROJECT_ENVIRONMENT`, `VIRTUAL_ENV`, `PYTHONPATH`, and interpreter selection. Dispatch currently copies the inherited environment (`scripts/agy_dispatch.py:402`). Proposed: explicitly select the local venv and worktree source paths for this branch; add nested-dispatch tests starting with conflicting parent variables. | fixed in f5c20170 (Task 01 real-directory state selects the local venv and source root and strips previous injections via D3NEXUS_PYISO_* markers; AWSO-HP-02(c), AWSO-HP-11(c)) |
| 7 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_03_subprocess_python_env_isolation.md:77 (BDD SCENARIOS | AWSO-EC-06) — Preserving `UV_NO_SYNC=0` for shared environments contradicts the required shared-venv immutability. Existing compatibility assertions require that override only for legacy calls without a root (`tests/test_polyglot_gate4.py:591`). Proposed: preserve legacy behavior without `root`, but reject the unsafe override or require an independent environment when sharing a venv; update the corresponding engine and BDD contracts. | fixed in f5c20170 (Task 01 forces UV_NO_SYNC=1 for shared venv states and keeps caller overrides only for a real local venv; legacy no-root calls unchanged; AWSO-HP-02, AWSO-EC-06) |
| 8 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_04_worktree_gc_pool_sweep_and_disk_guard.md:142 (Decisions Already Made | scripts/worktree_gc.py) — Registered-worktree removal and cache pruning trust an earlier classification. A worktree can acquire edits, new commits, or a live worker before `remove --force`, branch deletion, or cache removal executes. Proposed: coordinate destructive operations with pool activity, revalidate registration, liveness, dirtiness, and ancestry immediately before mutation, avoid forced clean-worktree removal, and add interleaving scenarios. | fixed in f5c20170 (Task 04 re-classifies each entry under the pool state lock before mutating, uses git worktree remove without --force, re-checks ancestry before branch -D; SE-20, AWSO-ST-06) |
| 9 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_05_skill_docs_verify_registry_and_acceptance.md:116 (Decisions Already Made | acceptance test) — Printing `PYTHONPATH` does not prove import isolation. The read-only import probe still loaded a parent-only module after placing the slot first; parent editable paths/finders remain available when a package is removed from the slot. Proposed: define a mechanism preventing parent editable fallback, use functional venv fixtures, and assert interpreter identity, module origins, namespace behavior, and failed imports for packages deleted from the slot. | fixed in f5c20170 (Task 01 adds scripts/_isolation_site/sitecustomize.py remapping editable paths via D3NEXUS_EDITABLE_REMAP; Task 05 acceptance asserts module origin and ModuleNotFoundError for a slot-deleted module; SE-19, AWSO-HP-10, AWSO-HP-11) |
| 10 | Important | .devtool/epic/apfs_worktree_storage_optimization/2026-11-29-apfs-worktree-storage-optimization-design.md:36 (2. Goals and Non-Goals | Goals) — Web epic-bootstrap reuse is promised but has no implementation contract: `SEED_CACHE_DIRS` omits `node_modules`, while the existing Web block still installs dependencies independently (`skills/dev-implementation/resources/scripts/bootstrap_worktree.sh:156`). Proposed: add lockfile-aware Web environment reuse and bootstrap handling to Tasks 01–02, with warm, missing-cache, and dependency-mismatch acceptance cases. | fixed in f5c20170 (Task 01 seeds <sub>/node_modules when lockfiles match byte for byte and Task 02 still installs per Web subproject; SE-15, AWSO-EC-09, AWSO-EC-11) |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-11-29T07:59:32Z
- **SHA**: f8dd88b8947199d73cc96eb3389cb662c86df3c9
- **Base**: b3672430
- **CLI**: codex
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/apfs_worktree_storage_optimization_principal_round2_f8dd88b.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md:206 | Decisions Already Made, shim: the main checkout is an ancestor of `.worktrees/<slot>`, so remapping foreign roots also remaps the destination’s own source paths. A read-only probe returned `None` for an existing destination directory, removing it from `sys.path`. Proposed: preserve destination-root paths before foreign matching, match foreign roots longest-first, and test nested worktrees and editable finder mappings. | fixed in 6fac3983 (task_01 shim `remap_path` longest-prefix with destination identity; AWSO-HP-11 nested slot + finder + remap_path; [SE-23]) |
| 2 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md:200 | Decisions Already Made, relinking: AWSO-EC-10(c) accepts a seeded venv whose symlinked `.pth` still points at parent source. The real-directory environment omits the shim, allowing parent-only imports; a read-only `site.addpackage` probe confirmed the path leak. Proposed: materialize and relink a destination-local regular file, or reject seeding when editable pointers remain unresolved; update the scenario accordingly. | fixed in 6fac3983 (task_01 `relink_venv_paths` replaces symlinked targets with relinked regular files; AWSO-EC-10(c) updated; [SE-23]) |
| 3 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_02_pool_mount_split_and_bootstrap_seed.md:165 | Decisions Already Made, bootstrap: dispatched agents receive `UV_PROJECT_ENVIRONMENT`, but bootstrap commands inherit it. The existing manifest launch supplies only `cwd` (`skills/dev-implementation/resources/scripts/bootstrap_worktree.sh:86`), so checking or syncing a new worktree can target the parent venv. Proposed: explicitly select each destination subproject’s local venv and remove inherited isolation variables before every bootstrap command; test bootstrap under a parent-injected environment. | fixed in 6fac3983 (task_02 `_strip_isolation_env` at bootstrap start; AWSO-HP-05 parent-injected env; [SE-24]) |
| 4 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_03_subprocess_python_env_isolation.md:126 | Decisions Already Made, run_task_checks: with multiple Python subprojects and no root project, auto-selection returns the environment unchanged. Consequently, even `uv --directory apps/b run pytest` receives neither shared-venv protection nor source isolation. `run_command` launches the shell command directly (`skills/dev-implementation/resources/scripts/run_task_checks.py:264`). Proposed: propagate explicit project context into verification execution and dispatch, reject unresolved ambiguity, and test two-subproject execution plus inherited injections. | fixed in 6fac3983 (task_01 `uv_projects_in_shell` / `build_command_python_env` / `strip_isolation_env`; task_03 per-row selection and ambiguous fallback; AWSO-EC-12; [SE-25]) |
| 5 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_04_worktree_gc_pool_sweep_and_disk_guard.md:155 | Decisions Already Made, pool integration: GC’s lock does not protect against pool operations that do not acquire it. `init_slots` creates worktrees before publishing their heartbeat (`skills/dev-implementation/resources/scripts/manage_worker_pool.py:794`, `:809`), while cleanup retains forced removal after an earlier status check (`:2020`, `:2042`). Proposed: coordinate creation, heartbeat publication, sweeps, and cleanup through the same lock; revalidate cleanup immediately before removal and omit `--force` unless explicitly discarding work. Add concurrent GC/pool and late-edit scenarios. | fixed in 6fac3983 (task_04 `initializing` slots published under the pool lock, cleanup under lock without --force unless discard_unmerged, gc treats initializing as live; AWSO-ST-07; [SE-26]) |
| 6 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_04_worktree_gc_pool_sweep_and_disk_guard.md:162 | Decisions Already Made, lifecycle runner: disk space can pass the runner check and fail the subsequent `init_slots` check. Only the CLI catches `DiskBudgetError`; the runner calls initialization before its `try` (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:2916`, `:2924`), bypassing the required checkpoint and decision. Proposed: catch that exception around initialization and halt using its captured budget; test an OK-then-BLOCK sequence. | fixed in 6fac3983 (task_04 `DiskBudgetError` catch around `init_slots` via `_halt_low_disk`; AWSO-FR-04(c); [SE-26]) |
| 7 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_05_skill_docs_verify_registry_and_acceptance.md:127 | Decisions Already Made, skill text: the prescribed manual fallback supplies only `UV_NO_SYNC` and `PYTHONPATH`, omitting the shim that AWSO-HP-11 requires to block parent-only modules. It can also overwrite an inherited shim path. Proposed: document an executable launcher using the complete engine-generated environment, retain the pinned literal only with an insufficiency warning, and test manual/native-subagent imports. | fixed in 6fac3983 (task_01 CLI `exec`; task_05 skill text names it with an insufficiency warning on the literal; AWSO-HP-11(d), AWSO-AR-05; [SE-27]) |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-11-29T09:51:31Z
- **SHA**: 053eb8cee77976f0f877827537e3cdf410e70579
- **Base**: b3672430
- **CLI**: codex
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Scope**: convergence from round 2 (f8dd88b)
- **Raw log**: `build/reviews/apfs_worktree_storage_optimization_principal_round3_053eb8c.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md:185 | Decisions Already Made, cloning — [INCOMPLETE_FIX] Round 1 #2 remains unresolved for byte-copy fallback: step 7 releases shared locks before step 8 runs copytree/copy2. The read-only lock probe confirmed a writer can acquire its exclusive lock during that interval, violating HLD SE-20. Proposed: hold locks through fallback copying and recheck markers afterwards; extend AWSO-ST-05 to cover failed-cp fallback. | fixed in 08db90d8 (task_01 clone steps 5-8: fallback copy under the shared locks, marker re-check after either copy; AWSO-ST-05 fallback case; [SE-28]); Role 1.0 accepted without a fourth round |
| 2 | Important | .devtool/epic/apfs_worktree_storage_optimization/task_01_worktree_storage_engine.md:208 | Decisions Already Made, environment isolation — [INCOMPLETE_FIX] Round 2 #4 remains unresolved for valid shell rows without spaces around operators. The probe parsed `uv --directory apps/a run pytest&&uv --directory apps/b run pytest` as only apps/a, selecting its environment for both commands. The runner executes Bash syntax directly (`skills/dev-implementation/resources/scripts/run_task_checks.py:264`), contradicting HLD SE-25 and AWSO-EC-12’s ambiguous-project fallback. Proposed: recognize shell command boundaries and executable positions; extend AWSO-EC-12 with adjacent `&&` and `;` operators and require the stripped ambiguous environment. | fixed in 08db90d8 (task_01 `uv_projects_in_shell` with shell punctuation, literal cd tracking, None for unknown; nearest-pyproject mapping in `build_command_python_env`; AWSO-EC-12 (c)/(d); [SE-28]); Role 1.0 accepted without a fourth round |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

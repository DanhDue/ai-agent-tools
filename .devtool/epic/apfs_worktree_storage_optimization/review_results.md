# Cross-Model Review: apfs_worktree_storage_optimization

## Round 1

- **Date**: 2026-11-29T13:48:02Z
- **SHA**: e67bc065b492b1d3177e8760f891ff626106348a
- **Base**: main
- **CLI**: codex
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Raw log**: `build/reviews/apfs_worktree_storage_optimization_code_round1_e67bc06.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | scripts/_worktree_storage.py:492 | Lock scrubbing follows preserved directory symlinks. A cloned `target/debug` symlink can cause deletion of the original `.cargo-lock` outside the clone. Proposed: reject symlinked ancestors before unlinking; add an escape regression test. | fixed in 8774dd8c (walk marker globs via `os.scandir` with `follow_symlinks=False` and reject symlinked ancestor components in lock acquisition, post-copy re-check, and `scrub_ephemeral_locks`; added escape regression test) |
| 2 | Important | scripts/worktree_gc.py:274 | Unregistered directories bypass heartbeat protection. Probing an initializing directory classified it as `GHOST_UNREGISTERED` and reached removal despite its live heartbeat. Proposed: check liveness before ghost classification and apply equivalent protection to automatic sweeps. | fixed in 8774dd8c (check live heartbeat before unregistered/ghost classification in `classify_entry`, skip live heartbeat slots in `sweep_ghost_worktrees`, and pass `reclaimable_paths` from `init_slots` so self-slot reclamation still works; added GC and pool sweep tests) |
| 3 | Important | scripts/_worktree_storage.py:780 | Absolute `uv --directory` paths silently become `"."`. The probe selected the root environment for `/repo/slot/apps/b`, overriding the requested subproject. Proposed: resolve directory arguments against the worktree and preserve unresolved targets as ambiguous. | fixed in 8774dd8c (added `resolve_uv_command_project` and worktree-relative resolution in `uv_projects_in_shell`, `build_command_python_env`, `exec` CLI, and `verify_polyglot_registry._build_capability_env` while preserving `parse_uv_command` for existing callers; outside/unsafe targets now become ambiguous; added tests) |
| 4 | Important | scripts/_worktree_storage.py:1366 | Discarding shell operators incorrectly propagates background `cd` changes. `cd apps/a & uv run pytest` selects `apps/a`, although Bash runs `uv` from the original directory. Proposed: retain operator semantics and return ambiguous when the working directory cannot be established. | fixed in 8774dd8c (retained `&`, `\|`/`\|&`, `( ... )`, backtick, and redirection operator boundaries in `uv_projects_in_shell` so backgrounded/piped/subshell `cd`/`pushd`/`popd` never change outer cwd and unknown cwd returns `None`; added operator tests) |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-11-29T15:19:09Z
- **SHA**: 2895a961bb9258fbb2724c4acf37a3a0b4cdc8c7
- **Base**: main
- **CLI**: agy
- **Model**: gemini-4-argon-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Raw log**: `build/reviews/apfs_worktree_storage_optimization_code_round2_2895a96.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Verdict: PASS
```

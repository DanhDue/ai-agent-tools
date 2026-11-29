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
| 1 | Important | scripts/_worktree_storage.py:492 | Lock scrubbing follows preserved directory symlinks. A cloned `target/debug` symlink can cause deletion of the original `.cargo-lock` outside the clone. Proposed: reject symlinked ancestors before unlinking; add an escape regression test. |  |
| 2 | Important | scripts/worktree_gc.py:274 | Unregistered directories bypass heartbeat protection. Probing an initializing directory classified it as `GHOST_UNREGISTERED` and reached removal despite its live heartbeat. Proposed: check liveness before ghost classification and apply equivalent protection to automatic sweeps. |  |
| 3 | Important | scripts/_worktree_storage.py:780 | Absolute `uv --directory` paths silently become `"."`. The probe selected the root environment for `/repo/slot/apps/b`, overriding the requested subproject. Proposed: resolve directory arguments against the worktree and preserve unresolved targets as ambiguous. |  |
| 4 | Important | scripts/_worktree_storage.py:1366 | Discarding shell operators incorrectly propagates background `cd` changes. `cd apps/a & uv run pytest` selects `apps/a`, although Bash runs `uv` from the original directory. Proposed: retain operator semantics and return ambiguous when the working directory cannot be established. |  |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

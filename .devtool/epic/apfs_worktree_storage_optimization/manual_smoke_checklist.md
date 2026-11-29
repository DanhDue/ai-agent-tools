# Manual Smoke Walkthrough Checklist: Apfs Worktree Storage Optimization

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | clone_apfs_tree_safe(src, dst) runs with the default max_fallback_bytes | it returns a CloneResult with status "cloned" and method "cp_clone" |
| 2 | CLI / Workspace Root | build_isolated_python_env(worktree_root, base_env={"PATH": "/usr/bin", "PYTHONPATH": "/extra", "UV_NO_SYNC": "0"}) runs for each worktree | (a) returns UV_NO_SYNC "1", UV_PROJECT_ENVIRONMENT and VIRTUAL_ENV equal to the resolved epic-worktree venv, PYTHONPATH entries "<slot>/src", the isolation shim directory, and "/extra" in that order, PATH "<resolved venv>/bin:/usr/bin", and a D3NEXUS_EDITABLE_REMAP naming the epic worktree |
| 3 | `python3 scripts/_worktree_storage.py` | "python3 scripts/_worktree_storage.py bootstrap-seed --repo-root <repo_root> --worktree <wt>" runs with D3NEXUS_DISK_MIN_GB "0" and D3NEXUS_DISK_WARN_GB "0" | it exits 0 and stdout contains the lines "PYTHON_VENV_SEEDED=1" and "PYTHON_SEEDED_PROJECTS=." |
| 4 | `manage_worker_pool.py init <epic> --pool-size 1` | "manage_worker_pool.py init <epic> --pool-size 1" runs and then "manage_worker_pool.py sync <epic> --slot 1 --task task_02 --status working" runs | in "<epic>-slot-1" the paths "target", ".gradle", "android/.gradle", ".build", ".astro", "apps/web/.astro", ".pytest_cache", ".mypy_cache", ".ruff_cache", and "packages/plugin/android/local.properties" are real non-symlink entries whose files are byte-identical to the epic worktree, while "node_modules", "apps/web/node_modules", ".venv", and "apps/worker/.venv" are symlinks resolving into the epic worktree |
| 5 | `bash bootstrap_worktree.sh <worktree>` | "bash bootstrap_worktree.sh <worktree>" runs with D3NEXUS_DISK_MIN_GB "0", D3NEXUS_DISK_WARN_GB "0", and a parent-injected environment carrying UV_PROJECT_ENVIRONMENT, VIRTUAL_ENV, and D3NEXUS_PYISO_VENV "<repo_root>/.venv", UV_NO_SYNC "1", D3NEXUS_EDITABLE_REMAP "<repo_root>=<other>", PYTHONPATH "<repo_root>/src:<shim_dir>:/extra", and D3NEXUS_PYISO_PYTHONPATH "<repo_root>/src:<shim_dir>" | it exits 0, "<worktree>/.venv/bin/python" exists, the fake uv recorded exactly one invocation with argv ["sync", "--all-extras", "--check"], and "<worktree>/custom.marker" reads "ok" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

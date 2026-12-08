# Manual Smoke Walkthrough Checklist: Dart Worktree Pool Codegen And Deriveddata Hardening

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | CLI / Workspace Root | "_worktree_storage.py bootstrap-seed --repo-root <repo_root> --worktree <repo_root>/.worktrees/epic_alpha" executes with "D3NEXUS_WARM_BASE=0" | the command exits with code 0 and stdout contains "MTIME_MIRROR_STATUS=mirrored" and "DART_TOOL_SEEDED=1" |
| 2 | `./scripts/genCodegen.sh` | "maybe_trigger_warm_base" runs with a lagging ".dart_tool/.d3nexus-codegen-warm.json" and fresh "target/.d3nexus-warm.json" | "maybe_trigger_warm_base" returns "spawned" and invokes the spawn callback strictly once with "--stack" "dart" and "--branch" "develop" |
| 3 | `bootstrap_worktree.sh <workspace>/nexus/.worktrees/epic_dart` | "bootstrap_worktree.sh <workspace>/nexus/.worktrees/epic_dart" runs with a spy "fvm" binary on PATH that fails with exit 99 if "pub get" or "melos bootstrap" is invoked | "bootstrap_worktree.sh" exits with code 0 without invoking "fvm flutter pub get" or "fvm dart run melos bootstrap" |
| 4 | `manage_worker_pool.py init` | "manage_worker_pool.py init" creates "slot-1" and "slot-2", and after an untracked scratch file and deleted generated file are introduced in "slot-1", "manage_worker_pool.py sync --slot 1 --status working" resets "slot-1" | "slot-1" and "slot-2" both contain byte-identical copies of "lib/di/injection.config.dart", "packages/core/lib/user.freezed.dart", "packages/core/lib/user.g.dart", and "features/auth/lib/generated/translations.g.dart" |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

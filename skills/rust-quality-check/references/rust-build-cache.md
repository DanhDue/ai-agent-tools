# Rust Build Cache Standard

Use this when a Rust repository is set up for agent worktrees, or when `target/` or sccache fills the disk.

## Checklist

| Level | Setting | Source |
|---|---|---|
| Machine | `SCCACHE_CACHE_SIZE=20G` in `~/.zshenv`, one limit for all projects | [zshenv-rust.template.sh](../../setup_quality_check/resources/templates/zshenv-rust.template.sh) |
| Repository | `[build] incremental = false` in `.cargo/config.toml` | [cargo-config.template.toml](../../setup_quality_check/resources/templates/cargo-config.template.toml) |
| Worktree | A copy-on-write clone of a `warm-base` `target/` for each worktree | `_worktree_storage.py` |

`validate_rust_quality.py` prints a warning on stderr when a Cargo workspace lacks the repository setting. The verdict
does not change.

## Rules

- **One compile mode.** Cargo names artifacts by mode. If the base is built with incremental compilation and the slots
  without it, a slot rebuilds every workspace crate. In D3Nexus this cost 1.9 to 3.0 GiB per slot.
- **Turning it on for one shell** with `CARGO_INCREMENTAL=1` is fine for long manual work on one crate. It writes a
  second set of artifacts in that `target/`. `warm-base` ignores the variable when the repository sets the mode.
- **No shared `CARGO_TARGET_DIR`.** Builds wait for each other's lock, and Cargo can reuse a library of another branch.
- **No worktree path in `SCCACHE_BASEDIRS`.** It raises the hit rate, but sccache then gives one worktree a library that
  holds the `CARGO_MANIFEST_DIR` of another, without an error. The kit sets only the repository root. sccache reads the
  variable when its server starts, so a client cannot correct it later.
- **Changing the sccache limit** takes effect after `sccache --stop-server`. `sccache --show-stats` prints the limit in
  force. A server started from an older shell brings the old limit back.
- **Freed space** is what `df` reports. `du` counts blocks that clones share once per clone.

## After a merge

`integrate_branch.py land` deletes `target/` in the worktree of the landed branch and in its slots that stay, for example
because of untracked files. The report lists each folder under `build cache` as `removed` or `kept` with the reason. A
folder is kept when one of these holds:

- The branch of the worktree is not merged into the base.
- Tracked files are changed, except `.vscode/settings.json`, where the kit writes the window title.
- `target/` is a link, is not ignored by Git, or has no `CACHEDIR.TAG` of Cargo.
- A build or a program that was started from `target/` still runs, or somebody uses the slot.

The main checkout always keeps its `target/`, because new worktrees are seeded from it. A failed deletion is a warning
and does not undo the merge. Worktrees with other branch names are not touched.

They lose `target/` when the next worktree of the repository is set up, before the disk check. The setup prints their
names as `MERGED_TARGETS_REMOVED`. It takes only a worktree under `.worktrees/` that is merged, has no changed or
untracked file, is not in use, and saw no move of HEAD and no build for six hours. `d3nexus worktree-gc` lists the
others.

## Cargo configuration and the working directory

Cargo reads `.cargo/config.toml` from the working directory and its parents, not from `--manifest-path`. A script of
another repository has to change into the Rust repository first, or build with `--release`, where incremental
compilation is off by default.

## Linux and servers

- **Btrfs, or XFS with reflink:** the clone works as on APFS.
- **ext4 and other file systems:** the kit skips a `target/` above 64 MiB. Each worktree compiles the workspace crates
  itself, and sccache serves crates from the registry. Keep `incremental = false`, because sccache rejects incremental
  builds.
- **CI and images:** set `CARGO_INCREMENTAL=0` when the build does not run inside the repository.

## Exceptions

- **FFI and mobile targets** need no other mode. Each target triple has its own folder that `warm-base` does not fill,
  and sccache does not cache `cdylib` crates. Build them into a temporary target folder and delete it.
- **Forks of outside projects** get only the machine setting. Do not commit a Cargo configuration there.
- **Feature flags** are specific to each repository and are not part of this standard.

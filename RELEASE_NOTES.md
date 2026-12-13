# Release Notes: d3nexus v1.44.2

- **Release Date:** December 13, 2026
- **Version:** `1.44.2`
- **Git Tag:** `v1.44.2`, `d3nexus--v1.44.2`

---

## Executive Summary

`v1.44.2` makes `warm-base --stack rust` clean up after Cargo. After each successful warm it removes the build units in the base checkout's `target/debug` that the warm steps did not use. Until now nothing removed them: every Cargo command that picked a different set of packages left a full extra generation behind, and in one project `target/` grew from about 8 GiB to 38 GiB in five days.

The sweep runs by itself with the next warm. It touches only `target/debug` of the base checkout. Pool slots, `target/release` and other profile directories, and the `dart` stack are unchanged. Section 4 describes a dry run for a first warm on a target that has already grown.

---

## 1. What the sweep removes

The warm steps `cargo build`, `cargo test --no-run` and `cargo clippy` now run with `--message-format=json-render-diagnostics`. Cargo lists every unit of a build in that output, including units it did not rebuild, so the sweep knows exactly which unit hashes the warm uses. Compiler diagnostics still appear in the warm log.

- In `target/debug/deps`, `examples` and `build`, every entry that carries another unit hash is removed.
- A `.fingerprint` directory is removed only together with an artifact of the same unit.
- A `target/debug/incremental` directory is removed when the unit that last wrote it was removed.

The age of a file plays no part in deciding whether a unit is in use. Cargo never rewrites a unit that is still up to date, so a file in use can be weeks old.

---

## 2. When the sweep does nothing

A sweep is attempted only after a successful warm of the `rust` stack, that is with `WARM_STATUS=warmed`. With any other `WARM_STATUS` no sweep runs and no `WARM_SWEEP_*` line is printed. Examples are `failed` when `cargo build` or `cargo test --no-run` fails, `skipped_dirty` when the base has tracked changes, and `skipped_branch` when the base is not on the warm branch.

After a successful warm, the sweep removes nothing and reports `skipped` with the reason in any of these cases:

- The optional `clippy` step failed. A base where `cargo clippy -- -D warnings` fails is still warmed and stamped, but not swept.
- A unit Cargo reported cannot be matched to a hash in `target/debug/deps`.
- `target/debug` does not exist, or Cargo wrote its artifacts somewhere else, for example because `CARGO_TARGET_DIR` is set.
- Another Cargo command holds the build lock `target/debug/.cargo-lock`, or the lock file is missing.
- A `cargo`, `rustc`, `rustdoc` or `clippy-driver` process is using that `target/` directory.

While it deletes, the sweep holds Cargo's build lock, so a Cargo command started in the meantime waits for it.

---

## 3. Reading the result and switching the sweep off

After a successful warm of the `rust` stack, `warm-base` prints four more lines after `WARM_STATUS` and `WARM_DETAIL`, for example:

```text
WARM_SWEEP_STATUS=swept
WARM_SWEEP_ENTRIES=52
WARM_SWEEP_BYTES=2289664
WARM_SWEEP_DETAIL=
```

| `WARM_SWEEP_STATUS` | Meaning |
|---|---|
| `swept` | Stale entries were removed. `0` entries means there were none. `WARM_SWEEP_DETAIL` is filled only when some entries could not be removed |
| `dry_run` | Nothing was removed; the counts say what a sweep would remove |
| `skipped` | Nothing was removed; `WARM_SWEEP_DETAIL` gives the reason |
| `disabled` | The sweep was switched off |

`WARM_SWEEP_BYTES` is the size in bytes of the allocated blocks, counted once per file and only when every hard link to the file was removed. Space that a worktree still shares through an APFS clone is included in the count, although the disk gets it back only when that clone is removed.

| Setting | Effect |
|---|---|
| `D3NEXUS_WARM_SWEEP=0` | No sweep. The Cargo steps run exactly as in 1.44.1 |
| `D3NEXUS_WARM_SWEEP=dry-run` | Reports what would be removed and deletes nothing. `dry_run` and any letter case are accepted |

Any other value, and an unset variable, runs the sweep.

A warm that worktree bootstrap starts in the background writes these lines to `~/.cache/d3nexus/rust/warm/<repo>-<hash>.log`. It takes `D3NEXUS_WARM_SWEEP` from the environment of the session that started it, so set the variable there and not only in another shell.

In code, the same result is in `WarmResult.sweep`.

---

## 4. What to expect after updating

- **A target that has already grown.** The first warm after the update removes every generation the warm steps do not use, which can be tens of GiB. To see the size first, run one dry run:

  ```bash
  D3NEXUS_WARM_SWEEP=dry-run python3 <kit>/scripts/_worktree_storage.py warm-base --repo-root <repo> --stack rust
  ```

  `<kit>` is the directory of this kit: a clone of the repository or the installed plugin directory. `<repo>` is the base checkout. It must be on the warm branch (`develop`, unless `--branch` or `D3NEXUS_WARM_BRANCH` names another) and have no tracked changes; otherwise the warm is skipped and no `WARM_SWEEP_*` line appears. The dry run is a normal warm in every other respect: it runs the Cargo steps and rewrites the warm stamp.
- **Narrower commands in the base checkout.** `cargo test -p <crate>` or a build with other `RUSTFLAGS`, run in the base checkout, builds units the warm steps do not use. The next warm removes them, so such a command builds its units again afterwards. Commands run in a worktree or a pool slot are not affected.
- **Not covered.** `target/release`, `target/llvm-cov-target` and `target/<triple>` are not swept, and nothing is swept on a base that is never warmed, for example one that stays off the warm branch or always has tracked changes. Both are tracked as observation `#2393`.

---

## Verifications & Quality Gates Passed

- `@quality_check` (`--profile pr`) on `f8a7fd3c`: **GATE_VERDICT: PASS** (`agent-tools-python:lint`, `agent-tools-python:test`); the test capability ran **199 test suites** in 180.05 s across 14 workers (`PASS — safe to publish`). On the previous commit `3976f287` one run of the same gate failed on `tests/test_gfhs_fast_path_and_runner.py::…::test_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock` (`assert 2.08 < 2.0`, a wall-clock bound), with a load average of 17 measured right after the run; the test does not touch the changed code, and the gate passed on the same commit (199 suites, 181.26 s) once the host was idle.
- `tests/test_rwc_rust_warm_sweep.py`: **26 tests** pass. One of them runs the installed Cargo (1.98.1) on a temporary workspace: a clean warm removes nothing, a later warm removes exactly the entries that `-p` commands added, and Cargo rebuilds no unit afterwards.
- Dry run on a real workspace (`D3NEXUS_WARM_SWEEP=dry-run`, a `target/debug` of 7.6 GiB built the same day by `cargo clean` and `warm-base`; 18,634 `deps` entries, 1,233 fingerprint directories, 320 incremental directories): `WARM_SWEEP_STATUS=dry_run`, `WARM_SWEEP_ENTRIES=0`, `WARM_SWEEP_BYTES=0`, and no unit was rebuilt. A first dry run stopped with `skipped` on a binary whose name contains hyphens; that case is fixed in `3976f287` and covered by tests. The dry run was repeated on `f8a7fd3c` with the spelling `dry_run`, with the same result.
- The sweep has not yet removed anything from a real project's `target/`; all deletions so far were on temporary workspaces.

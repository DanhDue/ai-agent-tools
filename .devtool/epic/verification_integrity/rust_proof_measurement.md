# Verification Integrity: Rust Proof Measurement, Run of Record

- **Date**: 2026-12-13
- **Epic**: `verification_integrity` (Task 13)
- **Measured repository**: D3Nexus (a private Rust workspace)
- **Source**: every value below is read from `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json`, written by the run of record. The one derived item, the split of compiled crates into workspace crates and other crates, is explained under "Compiled crates".
- **Method and history of runs A, B and C**: [the report](../../../docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md)

## The run

| Field | Value |
|---|---|
| `head_sha` | `92df6f568adb8f7e13fab08e41f81e0d97e403a0` |
| `merge_base_sha` | `5a3a88f38934b145b7075bad96c791e6e1b0ae48` |
| `command` | `cargo test -p learning-domain --lib shadowing::scorer` |
| `status` | `PROVEN` |
| `revert_set_size` | 103 |
| `control_exit` | 0 |
| `revert_exit` | 101 |

## Time

| Field | Seconds |
|---|---|
| `control_seconds` | 6.77 |
| `revert_seconds` | 1.72 |

## Compiled crates

A crate is a workspace crate when its name is the `[package] name` of a workspace member, read from the measured repository's `Cargo.toml` files (33 members) without running `cargo`.

- `control_compiling` lists 46 crate names. It is neither empty nor limited to workspace crates: 4 are workspace crates (`d3n-framework`, `d3n-asset`, `d3n-workspace-hack`, `learning-domain`) and 42 are not. The names are in the evidence file.
- `revert_compiling` lists one crate name, `learning-domain`, a workspace crate. It contains no third-party crate.

## Cache

- `cache_seed`: `seeded`.
- `cache_mounts` (9): `.mypy_cache`, `.ruff_cache`, `apps/align-worker/.mypy_cache`, `apps/align-worker/.pytest_cache`, `apps/align-worker/.ruff_cache`, `apps/align-worker/.venv`, `apps/learning-web/.astro`, `apps/learning-web/node_modules`, `target`.

## Disk

GiB is bytes divided by 2^30, to two decimals.

| Field | Bytes | GiB |
|---|---|---|
| `proof_worktree_apparent_bytes` | 11207409664 | 10.44 |
| `free_bytes_before` | 82499514368 | 76.83 |
| `free_bytes_after_runs` | 82072838144 | 76.44 |
| `free_bytes_after_cleanup` | 82484154368 | 76.82 |

`worktree_removed` is `true`. Free bytes before minus free bytes after the runs is 426676224 bytes (0.40 GiB); before minus after cleanup is 15360000 bytes (0.01 GiB).

## What the numbers show

On this repository, for this range and this command, the proof reached `PROVEN`: the control run exited 0 in 6.77 s, 103 paths were put back, the revert run exited 101 in 1.72 s and recompiled one crate, the workspace crate `learning-domain`, and the proof worktree was removed. Against the history in the report, the status, the revert set size and the single recompiled crate equal those of runs B and C; the seconds lie inside the range of those two runs (control 6.09 to 7.29, revert 1.66 to 2.04); the apparent size differs by 65536 bytes from run B and by 716800 bytes from run C; and the control run again lists 46 crates. The control run printed `Compiling` for 42 crates that are not workspace crates although `cache_seed` is `seeded`; the evidence file does not show why, and it does not hold the time of the same command in the repository's own tree, which was not measured. Free bytes fell by 0.40 GiB while the proof worktree existed and ended 0.01 GiB below the starting value; the file does not separate what the proof wrote from what other activity on the same filesystem wrote, and the fall is far smaller than the 10.44 GiB apparent size. These numbers come from one repository, one range, one command and one run of record. They show nothing about other repositories or commands or about the variation between runs, and they do not decide whether `enforce` is acceptable on Rust repositories; that decision is Role 1.0's at Gate 5.

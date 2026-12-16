# Verification Integrity: Cost of the Negative Proof on a Real Rust Workspace

- **Date**: 2026-12-13
- **Epic**: `verification_integrity` ([HLD](../../.devtool/epic/verification_integrity/verification_integrity.md))
- **Reader**: Role 1.0, who decides at Gate 5 whether `enforce` is acceptable on Rust repositories
- **Measured repository**: a private Rust workspace

This report states how the cost of the negative proof is measured and what the earlier runs showed. It was written before the run of record and is not changed afterwards. The numbers of the run of record are in a separate record, named at the end. Neither document sets a threshold; the decision on `enforce` is Role 1.0's.

*Erratum (2026-12-16): Anonymized the measured repository header and corrected the prose descriptions of input-value disclosure and `[]` / timeout-`null` field semantics below; all measured numbers and the run-of-record evidence JSON remain unchanged.*

## What is measured and how

The negative proof checks that a test command passes at `HEAD` (the control run) and fails once the production files of a change range are put back to the merge base (the revert run). Its cost is the time of those two runs plus the disk the proof worktree uses while they run.

The proof is run once, in ad hoc mode, with the command of Verification row V1 of Task 13. Three inputs, set by Role 1.0, select what is measured; the report withholds the repository path (`VINT_RUST_REPO`) while stating the test command (`VINT_RUST_TEST_CMD`) and the merge base resolved from `VINT_RUST_BASE`:

- `VINT_RUST_REPO`: the Rust repository, which must have a warm `target/`.
- `VINT_RUST_BASE`: a commit or ref such that the range from it to `HEAD` contains a production change that the command exercises.
- `VINT_RUST_TEST_CMD`: one test command in the form a RED row would use. Here it has the shape `cargo test -p learning-domain --lib shadowing::scorer`: crate `learning-domain`, test filter `shadowing::scorer`.

The run creates one detached worktree under `.worktrees/` of the measured repository, at its `HEAD`, and removes it before it exits. It changes no branch, index or working file. The proof worktree's caches are seeded from the measured repository's warm `target/`, so the control run is expected to start from that cache and not from a cold build. Whether that held is what the fields `cache_seed`, `control_compiling` and `revert_compiling` record.

## Fields of the evidence file

The run writes one JSON object (`--measure-out`). Its keys are the following; when no revert run happened, scalar fields of the revert run (`revert_exit`, `revert_seconds`) are `null` while `revert_compiling` is an empty list `[]`, and `control_exit` or `revert_exit` is also `null` when its run timed out.

| Key | Meaning |
|---|---|
| `schema` | Version of the object; `1`. |
| `head_sha` | The commit at which the proof worktree was created. |
| `merge_base_sha` | The merge base of `VINT_RUST_BASE` and `HEAD`; the state the production files are put back to. |
| `command` | The test command that was proven. |
| `status` | `PROVEN` when the control run passes and the revert run fails; otherwise `NOT_PROVEN`, `UNPROVABLE` or `BLOCKED`. |
| `detail` | The reason that goes with a status other than `PROVEN`; empty for `PROVEN`. |
| `control_exit` | Exit code of the control run; `null` when the control run timed out. |
| `revert_exit` | Exit code of the revert run; `null` when no revert run was made or when the revert run timed out. |
| `control_seconds` | Wall-clock seconds of the control run, two decimals. |
| `revert_seconds` | Wall-clock seconds of the revert run, two decimals. |
| `cache_seed` | `seeded` when cache directories were mounted into the proof worktree from the measured repository; `cold` when none could be. |
| `cache_mounts` | The paths, relative to the proof worktree, of the cache directories that were mounted into it. |
| `revert_set_size` | Number of paths put back to the merge-base state. |
| `control_compiling` | Crate names of the `Compiling <name> v<version>` lines of the control run, once each. |
| `revert_compiling` | The same for the revert run; `[]` when no revert run was made. |
| `proof_worktree_apparent_bytes` | Sum of `st_blocks * 512` over the regular files below the proof worktree after both runs, symlinks not followed. |
| `free_bytes_before` | Free bytes of the measured repository's filesystem before the proof worktree is created. |
| `free_bytes_after_runs` | Free bytes after both runs, with the proof worktree still present. |
| `free_bytes_after_cleanup` | Free bytes after the proof worktree was removed. |
| `worktree_removed` | `true` when the proof worktree's path no longer exists after the run. |

## Repeating the measurement on another Rust repository

Set the three variables and run the command of row V1 from the kit checkout. The repository must have a warm `target/`, and its working tree should be clean, because the run is meant to leave it unchanged.

```bash
export VINT_RUST_REPO=<absolute path of the Rust repository>
export VINT_RUST_BASE=<commit or ref>
export VINT_RUST_TEST_CMD='cargo test -p <crate> --lib <filter>'
python3 skills/dev-implementation/resources/scripts/prove_epic_tests.py \
  --repo "$VINT_RUST_REPO" --base "$VINT_RUST_BASE" --command "$VINT_RUST_TEST_CMD" \
  --row-timeout 800 --measure-out <path of the evidence file>
```

With `--measure-out` the command exits 0 only when the row is `PROVEN` and the proof worktree was removed. For any other status the triple does not describe a real proof; choose other values instead of reading the numbers.

## History of earlier runs

Three runs preceded the run of record. All three measured the same range of the same private Rust workspace: `HEAD` `92df6f56`, merge base `5a3a88f3`, command `cargo test -p learning-domain --lib shadowing::scorer`, seeded cache, 46 crates compiled in the control run. The range has 185 changed paths.

| Run | When | Status | Control s | Revert s | Reverted paths | Crates recompiled in revert run | Proof worktree apparent bytes | Free bytes before / after runs / after cleanup |
|---|---|---|---|---|---|---|---|---|
| A | before Task 15 | `NOT_PROVEN` "passes without the change" | 8.51 | 0.13 | 82 (no Rust source among them) | none | 9792864256 | 90787442688 / 90442989568 / 90825756672 |
| B | after Task 15, direct invocation of row V1's command | `PROVEN` | 7.29 | 2.04 | 103 | `learning-domain` | 11207344128 | 83518697472 / 83133722624 / 83540758528 |
| C | after Task 15, task runner, superseded by a contract revision | `PROVEN` | 6.09 | 1.66 | 103 | `learning-domain` | 11206692864 | 83530522624 / 83111411712 / 83524235264 |

In run A the measured repository's `canonical_test_globs` matched its Rust source directories, so every Rust source file was kept as a test path and only 82 non-Rust paths were reverted; nothing the test compiles changed. The revert run therefore compiled nothing and the command passed without the change. Task 15 removed that cause. The 82 paths are the reverted paths out of the range's 185 changed paths.

The table lists three runs. It is not a distribution, and the report makes no claim about how much these numbers vary beyond them.

## The run of record

The run of record is the MEASURE run that the task runner makes after this report is written. None of runs A, B and C is the run of record. Its numbers are in `.devtool/epic/verification_integrity/rust_proof_measurement.md`, and the evidence file it was computed from is `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json`.

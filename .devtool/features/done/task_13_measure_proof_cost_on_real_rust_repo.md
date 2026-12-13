---
id: "task_13_measure_proof_cost_on_real_rust_repo"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T12:04:08Z"
completedAt: "2026-12-13T12:04:08Z"
labels: ["measurement", "rust", "quality_gate"]
order: "a13"
review_tier: "full"
---

# Task 13: Measure the Cost of the Proof on a Real Rust Repository

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

The design assumes that a proof worktree seeded from a warm `target/` does not start a cold build and leaves no disk behind. Pool slots rely on the same mechanism, but it was never measured for the proof. This task runs the proof once, in ad hoc mode, on a real Rust repository that Role 1.0 names, and records the result in two documents written at two moments (HLD SE-26): a report under `docs/reports/`, written before the run, that states the method and the history of the earlier runs, and a record in the epic directory, written after the run, that states the numbers of the run of record. It sets no threshold: Role 1.0 reads both documents at Gate 5 and decides whether `enforce` is acceptable there.

## Files

Allowed files:
- `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` (new)
- `.devtool/epic/verification_integrity/rust_proof_measurement.md` (new)

Evidence files:
- `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (new)
- `skills/dev-implementation/resources/scripts/proof_workspace.py` (new)
- `tests/test_vint_prove_reuse_and_faults_integration.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:verification-before-completion` and `d3nexus:doc_quality_check`.
- The measured repository is chosen by Role 1.0 through `Needs` variables, so no path of any machine is written into a task, a script or either document.
- In that repository the run creates one detached worktree under `.worktrees/` and removes it. It changes no branch, index or working file.
- The record is split in two because of done-gate condition 4 (HLD SE-26): the report under `docs/` is the one change outside `.devtool/`, so it must exist before the MEASURE run and stay unchanged; everything written from the run's numbers lives under `.devtool/`, which the tree fingerprint excludes.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` (new): the method report, written before the run of record.
  - `.devtool/epic/verification_integrity/rust_proof_measurement.md` (new): the numbers of the run of record, written after it.
- **Downstream Callers**: `tests/test_vint_prove_reuse_and_faults_integration.py` (the ad hoc mode this task runs).
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: not applicable.

### BDD SCENARIOS

No scenario is assigned to this task; it produces inputs or records for other tasks.

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | MEASURE | `python3 skills/dev-implementation/resources/scripts/prove_epic_tests.py --repo "$VINT_RUST_REPO" --base "$VINT_RUST_BASE" --command "$VINT_RUST_TEST_CMD" --row-timeout 800 --measure-out .devtool/epic/verification_integrity/evidence/rust_proof_measure.json` | exit 0; contains "NEGATIVE_PROOF: status=PASS mode=adhoc" | VINT_RUST_REPO, VINT_RUST_BASE, VINT_RUST_TEST_CMD |
| V2 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_vint_prove_reuse_and_faults_integration.py` | exit 0; contains "passed" | — |
| V3 | TIER-B | `python3 -m json.tool .devtool/epic/verification_integrity/evidence/rust_proof_measure.json && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md .devtool/epic/verification_integrity/rust_proof_measurement.md` | exit 0 | — |

RED: n/a — measurement only, no change to runtime behaviour

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.
- The report under `docs/reports/` needs a change after the MEASURE run has started.

## Decisions Already Made

- **Source**: ad hoc mode and the `--measure-out` fields are defined in Task 08; with `--measure-out` the command exits 0 only when the row is `PROVEN` and the proof worktree was removed. The fields are the keys of the `measurement` dictionary that `prove_command` builds in `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (L491-L512); `control_compiling` and `revert_compiling` are the crate names of the `Compiling <name> v<version>` lines of each run, once each (`COMPILING_RE`, L61). The three variables are documented in the HLD's Verification Environment section.
- **Inputs**: `VINT_RUST_REPO` is the absolute path of a Rust repository with a warm `target/`; `VINT_RUST_BASE` is a commit or ref such that the range from it to `HEAD` contains a production change exercised by the command; `VINT_RUST_TEST_CMD` is one test command in the form a RED row would use. When the row is not `PROVEN`, the triple does not describe a real proof: stop and report, do not pick other values.
- **No thresholds**: this task asserts only that the run completed, the row was `PROVEN` and the worktree was removed. It does not judge the seconds, the list of recompiled crates or the disk numbers.
- **Fixed sequence (HLD SE-26)**: follow these steps in this order, each once:
  1. Write the report `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`.
  2. `python3 skills/dev-implementation/resources/scripts/run_task_checks.py measure .devtool/epic/verification_integrity/task_13_measure_proof_cost_on_real_rust_repo.md`, without `--resume`.
  3. Write the record `.devtool/epic/verification_integrity/rust_proof_measurement.md`.
  4. `python3 skills/dev-implementation/resources/scripts/run_task_checks.py verify .devtool/epic/verification_integrity/task_13_measure_proof_cost_on_real_rust_repo.md`.
  5. Tick the Definition of Done.
  6. `python3 skills/dev-implementation/resources/scripts/run_task_checks.py status .devtool/epic/verification_integrity/task_13_measure_proof_cost_on_real_rust_repo.md`.

  The report is an uncommitted change outside `.devtool/` that exists before step 2, so the measure run's tree fingerprint contains it and the verify run records a patch id for it. The record, the evidence file and the ticked task file live under `.devtool/`, which the fingerprint excludes, so the measure tree, the verify tree and the tree at the done gate are the same. Do not change the report after step 2 has started: the measure run's tree would then differ from the current tree. Do not change the evidence file after step 2: its digest is bound to the measure run. The `SCOPE` row skips paths under `.devtool/` that are not protected, so the record does not count against it.
- **Run of record**: the Verification table changed in this revision, so evidence recorded before it is no longer bound to the table. The run of record is the MEASURE run the task runner makes after this revision (run D). Runs A, B and C below are history; none of their numbers is the run of record.
- **History of earlier runs (HLD SE-25)**: all three runs measured the same range of the same private Rust workspace: `HEAD` `92df6f56`, merge base `5a3a88f3`, command `cargo test -p learning-domain --lib shadowing::scorer`, seeded cache, 46 crates compiled in the control run. The range has 185 changed paths. The report states this table exactly:

| Run | When | Status | Control s | Revert s | Reverted paths | Crates recompiled in revert run | Proof worktree apparent bytes | Free bytes before / after runs / after cleanup |
|---|---|---|---|---|---|---|---|---|
| A | before Task 15 | `NOT_PROVEN` "passes without the change" | 8.51 | 0.13 | 82 (no Rust source among them) | none | 9792864256 | 90787442688 / 90442989568 / 90825756672 |
| B | after Task 15, direct invocation of row V1's command | `PROVEN` | 7.29 | 2.04 | 103 | `learning-domain` | 11207344128 | 83518697472 / 83133722624 / 83540758528 |
| C | after Task 15, task runner, superseded by a contract revision | `PROVEN` | 6.09 | 1.66 | 103 | `learning-domain` | 11206692864 | 83530522624 / 83111411712 / 83524235264 |

  In run A the measured repository's `canonical_test_globs` matched its Rust source directories, so every Rust source file was kept as a test path and only 82 non-Rust paths were reverted; nothing the test compiles changed. Task 15 removed that cause. The report does not say that the `HEAD` of run A is unknown, and it does not call the 82 paths "paths in the diff": they are the reverted paths out of the range's 185 changed paths.
- **New contract — report** (`docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`, English, one H1, no table of contents needed): written for Role 1.0, who decides at Gate 5 whether `enforce` is acceptable on Rust repositories, before step 2 and never changed afterwards. It carries only what is known before the run of record:
  - what is measured and how: the command shape with the crate and filter names of `VINT_RUST_TEST_CMD`, the three `VINT_RUST_*` inputs by name only, and that the proof worktree's cache is seeded from the measured repository's warm `target/`;
  - what each field of the evidence file means, one line per key of the `measurement` dictionary;
  - how to repeat the measurement on another Rust repository: the three variables and the V1 command;
  - the history table above, with its common facts and the paragraph on run A;
  - a pointer to the record for the numbers of the run of record, written as the repository path `.devtool/epic/verification_integrity/rust_proof_measurement.md` in backticks and not as a link, because the record does not exist when the report is written.

  It quotes no number from the run of record, reports measured numbers only, makes no claim about spread beyond these runs, and names no absolute path and no value of `VINT_RUST_REPO`.
- **New contract — record** (`.devtool/epic/verification_integrity/rust_proof_measurement.md`, English, one H1, no table of contents needed): written after step 2 from `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json` only. It states the run of record's `head_sha`, `merge_base_sha`, `command`, `status` and `revert_set_size`, which identify the run; `control_seconds` and `revert_seconds`; whether `control_compiling` is empty or limited to workspace crates; whether `revert_compiling` contains third-party crates; `proof_worktree_apparent_bytes`; `free_bytes_before`, `free_bytes_after_runs` and `free_bytes_after_cleanup` in GiB (bytes divided by 2^30, two decimals); `cache_seed` and `cache_mounts`; and `worktree_removed`. A crate is a workspace crate when its name is the `[package] name` of a workspace member, read from the measured repository's `Cargo.toml` files without running `cargo`. It ends with one paragraph that says what the numbers do and do not show; that paragraph may compare them with the history in the report. It gives no recommendation the numbers do not support and names no absolute path.

## Definition of Done

- [x] The proof ran on the named repository, the row is `PROVEN`, and the proof worktree was removed (V1) — exit 0, status PROVEN, worktree_removed true
- [x] The ad hoc mode suite passes (V2) — exit 0, 44 passed
- [x] The evidence file parses as JSON and both documents pass the document check (V3) — exit 0, 2 documents, 0 findings
- [ ] Role 1.0 has read both documents and decided whether `enforce` is acceptable for Rust repositories (Gate 5)

## Dependencies & Blockers

- Blocked by [Task 08](../../epic/verification_integrity/task_08_prove_reuse_faults_and_cli.md) and [Task 15](../../epic/verification_integrity/task_15_rust_sources_are_not_test_paths_by_routing_globs.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Delete `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json`, `.devtool/epic/verification_integrity/rust_proof_measurement.md` and `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`.

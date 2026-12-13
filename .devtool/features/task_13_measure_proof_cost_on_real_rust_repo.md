---
id: "task_13_measure_proof_cost_on_real_rust_repo"
status: "todo"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T14:30:00+07:00"
completedAt: null
labels: ["measurement", "rust", "quality_gate"]
order: "a13"
review_tier: "full"
---

# Task 13: Measure the Cost of the Proof on a Real Rust Repository

Epic: [verification_integrity](../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

The design assumes that a proof worktree seeded from a warm `target/` does not start a cold build and leaves no disk behind. Pool slots rely on the same mechanism, but it was never measured for the proof. This task runs the proof once, in ad hoc mode, on a real Rust repository that Role 1.0 names, records the numbers, and writes them up in a short report. It sets no threshold: Role 1.0 reads the report at Gate 5 and decides whether `enforce` is acceptable there.

## Files

Allowed files:
- `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` (new)

Evidence files:
- `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json` (new)

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (new)
- `skills/dev-implementation/resources/scripts/proof_workspace.py` (new)
- `tests/test_vint_prove_reuse_and_faults_integration.py` (new)

## Design Rationale & Applicable Skills

- Apply `d3nexus:verification-before-completion` and `d3nexus:doc_quality_check`.
- The measured repository is chosen by Role 1.0 through `Needs` variables, so no path of any machine is written into a task, a script or the report.
- In that repository the run creates one detached worktree under `.worktrees/` and removes it. It changes no branch, index or working file.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` (new): the measurement report.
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
| V3 | TIER-B | `python3 -m json.tool .devtool/epic/verification_integrity/evidence/rust_proof_measure.json && python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` | exit 0 | — |

RED: n/a — measurement only, no change to runtime behaviour

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: ad hoc mode and the `--measure-out` fields are defined in Task 08; with `--measure-out` the command exits 0 only when the row is `PROVEN` and the proof worktree was removed. The three variables are documented in the HLD's Verification Environment section.
- **Inputs**: `VINT_RUST_REPO` is the absolute path of a Rust repository with a warm `target/`; `VINT_RUST_BASE` is a commit or ref such that the range from it to `HEAD` contains a production change exercised by the command; `VINT_RUST_TEST_CMD` is one test command in the form a RED row would use. When the row is not `PROVEN`, the triple does not describe a real proof: stop and report, do not pick other values.
- **No thresholds**: this task asserts only that the run completed, the row was `PROVEN` and the worktree was removed. It does not judge the seconds, the list of recompiled crates or the disk numbers.
- **First run (HLD SE-25)**: the first run of this task, before Task 15, measured `NOT_PROVEN` because the measured repository lists its source directories under `canonical_test_globs`; the measurement is repeated after Task 15 and the report states both runs when the first run's numbers are still available (control 8.51 s, revert 0.13 s, seeded cache, nothing reverted).
- **New contract — report** (`docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`, English, one H1, no table of contents needed): written for Role 1.0, who decides at Gate 5 whether `enforce` is acceptable on Rust repositories. It states, from the evidence file only: the command shape with the crate and filter names, `control_seconds` and `revert_seconds`; whether `control_compiling` is empty or limited to workspace crates; whether `revert_compiling` contains third-party crates; `free_bytes_before` against `free_bytes_after_runs` and against `free_bytes_after_cleanup`, in GiB; `cache_seed` and `cache_mounts`; and `worktree_removed`. It ends with one paragraph that says what the numbers do and do not show. It gives no recommendation the numbers do not support and names no absolute path.

## Definition of Done

- [ ] The proof ran on the named repository, the row is `PROVEN`, and the proof worktree was removed (V1)
- [ ] The ad hoc mode suite passes (V2)
- [ ] The evidence file parses as JSON and the report passes the document check (V3)
- [ ] Role 1.0 has read the report and decided whether `enforce` is acceptable for Rust repositories (Gate 5)

## Dependencies & Blockers

- Blocked by [Task 08](../epic/verification_integrity/task_08_prove_reuse_faults_and_cli.md) and [Task 15](../epic/verification_integrity/task_15_rust_sources_are_not_test_paths_by_routing_globs.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../epic/verification_integrity/verification_integrity.md)
- Rollback: Delete `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json` and `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`.

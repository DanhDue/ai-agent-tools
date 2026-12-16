# Principal Review: verification_and_ledger_hardening

## Round 1

- **Date**: 2026-12-15T20:48:59Z
- **SHA**: 9fdb0026ef0c9d83d17dfc5504cbde63db2588b9
- **Base**: main
- **CLI**: agy
- **Profile**: hoangcongtam690
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/verification_and_ledger_hardening_principal_round1_9fdb002.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/verification_and_ledger_hardening/task_05_utc_timestamp_sorting_in_ledger_readers.md:Decisions Already Made (and verification_and_ledger_hardening.md:Module Contracts §4) | VLH-AR-03 needs `resume_context.py --json --epic demo` to exit 0 on a read-only (0o555/0o444) `.devtool`, but `collect_harvest_data` calls `ensure_ledger(root)` (`scripts/resume_context.py:2663`, `:332-338`), which writes `.devtool/PROJECT_LEDGER.md`. A probe of the fixture with the proposed read-only scan exits 1 with `PermissionError`, so V2 cannot pass under the current Decisions and the implementer has to deviate or Stop-and-Report. Proposed: add a Decision to task_05 and HLD §4: "In `collect_harvest_data`, wrap `ensure_ledger(root)` as `try: ledger_path = ensure_ledger(root) except OSError: ledger_path = root / '.devtool' / 'PROJECT_LEDGER.md'` so read-only harvests never write". Record it as `[SE-04]` in Spec Errata against Spec §3 invariant 2. | fixed in ee7a2648 |
| 2 | Important | .devtool/epic/verification_and_ledger_hardening/task_05_utc_timestamp_sorting_in_ledger_readers.md:Requirement Analysis / Design Rationale / Decisions Already Made | task_05 requires a non-blocking `fcntl.LOCK_SH \| fcntl.LOCK_NB`, but the HLD (§4, line 167) and Spec §2.4.1 require a blocking `LOCK_SH`. Task_05 also justifies this with a false claim: `record_gate_approval` calls `scan_gate_ledger(primary_devtool)` at `scripts/resume_context.py:1745`, before the exclusive lock is taken at `:1747`, not while holding it. Proposed: align task_05 with the Tier 1 design by using `fcntl.flock(fh.fileno(), fcntl.LOCK_SH)` inside `contextlib.suppress(OSError)`, and delete the `L1745` self-deadlock rationale. If non-blocking is wanted, instead update HLD §4 and Spec §2.4.1 to `LOCK_SH \| LOCK_NB` with the correct rationale (the reader never waits on a writer, and `_parse_gate_ledger_jsonl_text` skips a torn trailing line), and add a Spec Errata entry. | fixed in ee7a2648 |
| 3 | Minor | .devtool/epic/verification_and_ledger_hardening/task_05_utc_timestamp_sorting_in_ledger_readers.md:Impact Analysis & Blast Radius | `_load_state_envelope` is cited at `L215-L235` but is defined at `skills/check-tasks/resources/scripts/check_tasks.py:47`. Proposed: change the anchor to `(L47-L62)`. | fixed in ee7a2648 |
| 4 | Minor | .devtool/epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md:Module Contracts §5 item 4 | `slr._split_sequential_subcommands` uses an alias that `check_task_contract.py` doesn't have (`check_task_contract.py:39` imports `_stack_lifecycle_registry as registry`). Proposed: change it to `registry._split_sequential_subcommands`. | fixed in ee7a2648 |
| 5 | Minor | .devtool/epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md:Impact Analysis | the `_stack_lifecycle_registry.py` row lists `tests/test_vint_revert_set_unit.py`, which does not exist. Proposed: replace it with `tests/test_vint_proof_revert_integration.py`. | fixed in ee7a2648 |
| 6 | Minor | .devtool/epic/verification_and_ledger_hardening/task_06_host_memory_gate_env_isolation_in_verify_sh.md:Decisions Already Made (indirect AST check) | `tok.split("::", 1)[0].lstrip("./")` strips every leading `.` and `/` character, so `.hidden/test_x.py` becomes `hidden/test_x.py`. Proposed: strip only literal `./` prefixes with a `removeprefix("./")` loop. | fixed in ee7a2648 |
| 7 | Minor | .devtool/epic/verification_and_ledger_hardening/verification_and_ledger_hardening.md:Module Contracts §5 item 3 | the `FAIL` line regex `^\s*FAIL\b` is narrower than Spec §2.5.3 (`^\s*(?:FAIL\b\|not ok\b\|❌)`), and Spec Errata doesn't record the change. Proposed: add `[SE-05]` noting that `scripts/verify.sh` only emits `  FAIL ` lines (`scripts/verify.sh:34`, `:737`). | fixed in ee7a2648 |
| 8 | Minor | .devtool/epic/verification_and_ledger_hardening/task_03_rust_measurement_report_wording.md:Decisions Already Made | `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md:8` says the report "is not changed afterwards", which the edits contradict. Proposed: add a one-line dated erratum note below line 8 listing the corrected sentences. | fixed in ee7a2648 |
| 9 | Minor | .devtool/epic/verification_and_ledger_hardening/bdd_scenarios.md:VLH-HP-04 and VLH-FR-02 | "an unpackaged HLD ... at Status \"Packaged\"" contradicts itself. Proposed: change it to "an HLD ... at Status \"Packaged\" (not landed)". | fixed in ee7a2648 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-15T21:06:59Z
- **SHA**: b767f2857659326718a8d7d78b961303c78523ed
- **Base**: main
- **CLI**: agy
- **Profile**: hoangcongtam690
- **Model**: claude-opus-5-5-high
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Kind**: principal
- **Scope**: delta from round 1 (9fdb002)
- **Raw log**: `build/reviews/verification_and_ledger_hardening_principal_round2_b767f28.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Verdict: PASS
```

# Principal Review: quality_gate_cache_coverage_and_host_load

## Round 1

- **Date**: 2026-12-18T04:29:15Z
- **SHA**: 847de31067a8be186133b6aa2d438da54eda9d22
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: The design leaves dry-run execution and OOM attribution insufficiently constrained, while several task contracts cannot execute against the candidate’s APIs.
- **Raw log**: `build/reviews/quality_gate_cache_coverage_and_host_load_principal_round1_847de31.raw.log`

### Red-Team Top-3 Risks

1. Plan inspection executes arbitrary cache key commands.
2. Unrelated OOM records or assertion text convert product failures into infrastructure blockers.
3. Incorrect semaphore and CLI contracts prevent acceptance tests from reaching their assertions.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | `.devtool/epic/quality_gate_cache_coverage_and_host_load/task_01_capability_cache_required_outputs_and_schemas.md:138`, Decisions Already Made | `peek()` requires full cache-key validation without defining how to avoid arbitrary `key_commands`. Existing `_capability_cache.py:116-120` executes these commands through `subprocess.run` at lines 78–85; an in-memory probe confirmed that path. Proposed: return an explicit indeterminate cache status when command execution would be required, and add a sentinel test proving `--plan` never launches key commands. Synchronize the spec and HLD. | fixed in 54d2ef73 |
| 2 | Important | `.devtool/epic/quality_gate_cache_coverage_and_host_load/task_03_host_pressure_oom_guard_and_bench_slot.md:124`, Decisions Already Made | A window-scoped `rule_b_critical` record can match despite a different victim PID and no repository identity. The producer stores only truncated command arguments, without repository cwd (`scripts/macos_oom_guard.py:884-890`), so rejecting explicitly different repository paths cannot exclude generic commands from other repositories. Proposed: require positive victim/process-group ancestry or repository identity; remove time-window-only and generic executable-token attribution. Add a concurrent unrelated-victim scenario and synchronize Component Design §3 and HLD LCD-2. | fixed in 54d2ef73 |
| 3 | Important | `.devtool/epic/quality_gate_cache_coverage_and_host_load/task_03_host_pressure_oom_guard_and_bench_slot.md:120`, Decisions Already Made | The prescribed regex fails compilation: the probe reported “global flags not at the start … position 122.” Moving the flag alone still matches `E AssertionError: expected (signal: 9, SIGKILL: kill) in stderr`, allowing an ordinary assertion failure to become `BLOCKED`. Proposed: use a valid scoped/global multiline flag and constrain matching to genuine termination records; add both compilation and quoted-signature traceback tests. | fixed in 54d2ef73 |
| 4 | Important | `.devtool/epic/quality_gate_cache_coverage_and_host_load/task_03_host_pressure_oom_guard_and_bench_slot.md:128`, Decisions Already Made / QGCCH-AR-02 | The task unpacks `(slot_idx, _wait)` and expects `heavy_quality_slot_1.json`. The semaphore yields one `int \| None` (`skills/quality_check/resources/scripts/_host_heavy_semaphore.py:398-400,519`) and writes JSON into the `.lock` descriptor (`:432,493-499`). The disabled-slot probe raised `TypeError`. Proposed: bind `as slot_idx`, use `wait_stats` if needed, and inspect metadata in the locked `.lock` file. Synchronize QGCCH-AR-02 in the canonical BDD. | fixed in 54d2ef73 |
| 5 | Important | `.devtool/epic/quality_gate_cache_coverage_and_host_load/task_03_host_pressure_oom_guard_and_bench_slot.md:129`, Decisions Already Made | `self.fake.requests` does not exist on `Handler`; the server uses the enclosing `fake` variable (`skills/dev-implementation/resources/scripts/test_local_review.py:53-83`). Executing the prescribed amendment in memory raised `AttributeError`. Proposed: append to `fake.requests` in every amended branch. | fixed in 54d2ef73 |
| 6 | Important | `.devtool/epic/quality_gate_cache_coverage_and_host_load/task_02_diff_coverage_not_applicable_and_ratchet_truncation.md:112`, Decisions Already Made / QGCCH-EC-02 | The rounding heuristic contradicts the approved exact downward-truncation contract. The probe converted `89.02999999999999` to `89.03`, whereas exact truncation yields `89.02`; it similarly raises a baseline immediately below `0.8903`. Proposed: remove pre-rounding, preserve `Decimal(str(value))`, and test exact boundaries through integer counts or decimal strings instead of `truncate_pct(0.29 * 100)`. Synchronize QGCCH-EC-02. | fixed in 54d2ef73 |
| 7 | Important | `.devtool/epic/quality_gate_cache_coverage_and_host_load/task_02_diff_coverage_not_applicable_and_ratchet_truncation.md:63`, BDD SCENARIOS / QGCCH-HP-03 | The documented command exits `2` with unsupported arguments before evaluating coverage. The parser accepts positional report paths and `--diff-base` (`skills/quality_check/resources/scripts/check_diff_coverage.py:1596-1600,1650-1655`), not `--coverage-file` or `--base-ref`. Proposed: use `check_diff_coverage.py coverage/lcov.info --diff-base main …` and separate JSON/text invocations; update the canonical BDD. | fixed in 54d2ef73 |
| 8 | Important | `.devtool/epic/quality_gate_cache_coverage_and_host_load/task_04_polyglot_runner_base_ref_plan_nocache_and_attribution.md:87`, BDD SCENARIOS / QGCCH-ST-03 | Combining `--execute` with `--mark-gate4-complete` enters certification and returns before live execution (`skills/quality_check/resources/scripts/verify_polyglot_registry.py:2983-2992`); a mocked probe confirmed execution was never called. Proposed: first execute without the certification flag, validate the generated receipt and mixed check results, then certify separately with the required clean-tree/negative-proof fixtures. Update the canonical BDD. | fixed in 54d2ef73 |

Raw output:

```text
Position: concerns
Strongest-Objection: The design leaves dry-run execution and OOM attribution insufficiently constrained, while several task contracts cannot execute against the candidate’s APIs.
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-18T04:36:32Z
- **SHA**: a51cda849b68191f2fc70bbdc86327600b1e93ed
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: openai
- **Kind**: principal
- **Scope**: delta from round 1 (847de31)
- **Position**: approve
- **Strongest-Objection**: none
- **Raw log**: `build/reviews/quality_gate_cache_coverage_and_host_load_principal_round2_a51cda8.raw.log`

### Red-Team Top-3 Risks

1. none

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|

Raw output:

```text
Position: approve
Strongest-Objection: none
Verdict: PASS
```

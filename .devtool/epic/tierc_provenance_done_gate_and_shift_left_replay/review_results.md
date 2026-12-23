# Cross-Model Review: tierc_provenance_done_gate_and_shift_left_replay

## Round 1

- **Date**: 2026-12-23T00:53:44Z
- **SHA**: 11f31128dd692f0d4765a7c3e1d4f4d3a8dafb4a
- **Base**: ecd956e7
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Position**: concerns
- **Strongest-Objection**: skills/dev-implementation/resources/scripts/task_contract.py:1681 — red-tree==verify-tree exemption applies whenever valid_measure_only holds, even when verify.patch_id is not None (code changed before RED). Proposed: require `verify.get("patch_id") is None` in the exemption (and fold it into valid_measure_only for Condition 4/5), plus a negative test with a code change and a MEASURE row.
- **Raw log**: `build/reviews/tierc_provenance_done_gate_and_shift_left_replay_code_round1_11f3112.raw.log`

### Red-Team Top-3 Risks

1. Important: skills/dev-implementation/resources/scripts/task_contract.py:1681 — red-tree==verify-tree exemption applies whenever valid_measure_only holds, even when verify.patch_id is not None (code changed before RED). Proposed: require `verify.get("patch_id") is None` in the exemption (and fold it into valid_measure_only for Condition 4/5), plus a negative test with a code change and a MEASURE row.
2. Important: skills/dev-implementation/resources/scripts/check_bdd_traceability.py:359 — duplicate-ID detection keys on (classname, name), so pytest parametrized cases (`test_x[a]`, `test_x[b]`) are reported as duplicates and fail report_results (reproduced, rc=1). Proposed: normalize case names by stripping a trailing `[...]` parametrization suffix (and equivalent Dart/Rust param markers) before counting distinct cases, and add a parametrized regression test.
3. Important: skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py:1255 — _resolve_contract_map_hits ignores the canonical contract_map.json domain `exclude` list and top-level `waivers`, while check_epic_readiness.py:365 turns every hit into an unconditional R1 FAIL (reproduced with excluded and waived paths). Proposed: apply each domain's `exclude` (sync_contracts.path_matches_domain semantics) and drop files covered by a matching `waivers[].paths` entry for that domain; add both cases to TPDR-AR-03/AR-04.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-implementation/resources/scripts/task_contract.py:1681 | red-tree==verify-tree exemption applies whenever valid_measure_only holds, even when verify.patch_id is not None (code changed before RED). Proposed: require `verify.get("patch_id") is None` in the exemption (and fold it into valid_measure_only for Condition 4/5), plus a negative test with a code change and a MEASURE row. | fixed in 2691c8d4 |
| 2 | Important | skills/dev-implementation/resources/scripts/check_bdd_traceability.py:359 | duplicate-ID detection keys on (classname, name), so pytest parametrized cases (`test_x[a]`, `test_x[b]`) are reported as duplicates and fail report_results (reproduced, rc=1). Proposed: normalize case names by stripping a trailing `[...]` parametrization suffix (and equivalent Dart/Rust param markers) before counting distinct cases, and add a parametrized regression test. | fixed in 2691c8d4 |
| 3 | Important | skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py:1255 | _resolve_contract_map_hits ignores the canonical contract_map.json domain `exclude` list and top-level `waivers`, while check_epic_readiness.py:365 turns every hit into an unconditional R1 FAIL (reproduced with excluded and waived paths). Proposed: apply each domain's `exclude` (sync_contracts.path_matches_domain semantics) and drop files covered by a matching `waivers[].paths` entry for that domain; add both cases to TPDR-AR-03/AR-04. | fixed in 2691c8d4 |
| 4 | Minor | skills/dev-implementation/resources/scripts/manage_worker_pool.py:2832 | slot security gate appends changed files to arbitrary manifest security commands; the only fallback is an argparse "unrecognized arguments" stderr match, so clap/other CLIs (exit 2 "unexpected argument") produce a spurious MECHANICAL_GATE_FAILED at finalize-slot. Proposed: only append files when the command declares `{files}`/`{changed_files}` or is a recognized scanner; otherwise run the command unmodified. | fixed in 2691c8d4 |
| 5 | Minor | skills/dev-implementation/resources/scripts/replay_task_text.py:1496 | `check_epic_readiness.py --replay` writes an untracked replay_proof.json into the main checkout's epic directory (required amending EVI-AR-01's clean-tree assertion). Proposed: document that the proof must be committed with the packaging commit, or have package_epic stage it explicitly. | fixed in 2691c8d4 |
| 6 | Minor | scripts/_process_safety.py:342 | `_without_unreaped_dead` extends the snapshot budget to 0.15 s after the caller's deadline has expired. Proposed: clamp to `max(0.0, deadline - time.monotonic())` or reserve the margin in the caller instead. | fixed in 2691c8d4 |
| 7 | Minor | skills/dev-implementation/resources/scripts/check_epic_readiness.py:345 | `_hld_declares_contract_map_exemption` ignores its `domain` argument, so any one exemption line in the HLD exempts every domain. Proposed: require the exempted domain name (or "all domains") on the matching line. | fixed in 2691c8d4 |

Raw output:

````text
[Minor] skills/dev-implementation/resources/scripts/manage_worker_pool.py:2832 — slot security gate appends changed files to arbitrary manifest security commands; the only fallback is an argparse "unrecognized arguments" stderr match, so clap/other CLIs (exit 2 "unexpected argument") produce a spurious MECHANICAL_GATE_FAILED at finalize-slot. Proposed: only append files when the command declares `{files}`/`{changed_files}` or is a recognized scanner; otherwise run the command unmodified.
[Minor] skills/dev-implementation/resources/scripts/replay_task_text.py:1496 — `check_epic_readiness.py --replay` writes an untracked replay_proof.json into the main checkout's epic directory (required amending EVI-AR-01's clean-tree assertion). Proposed: document that the proof must be committed with the packaging commit, or have package_epic stage it explicitly.
[Minor] scripts/_process_safety.py:342 — `_without_unreaped_dead` extends the snapshot budget to 0.15 s after the caller's deadline has expired. Proposed: clamp to `max(0.0, deadline - time.monotonic())` or reserve the margin in the caller instead.
[Minor] skills/dev-implementation/resources/scripts/check_epic_readiness.py:345 — `_hld_declares_contract_map_exemption` ignores its `domain` argument, so any one exemption line in the HLD exempts every domain. Proposed: require the exempted domain name (or "all domains") on the matching line.
```
````

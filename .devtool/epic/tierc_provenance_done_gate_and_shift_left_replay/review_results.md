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

## Round 2

- **Date**: 2026-12-23T01:16:27Z
- **SHA**: f8f7b290158cb339fc8f03fad96de2cbec78ab70
- **Base**: ecd956e7
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Scope**: delta from round 1 (11f3112)
- **Position**: concerns
- **Strongest-Objection**: The round-1 waiver fix honours every waiver in the working-tree contract_map.json, while canonical sync_contracts.py honours only waivers added since the merge-base with an active gap, so the shift-left R1 gate now passes old-waiver paths that Gate 4 will reject.
- **Raw log**: `build/reviews/tierc_provenance_done_gate_and_shift_left_replay_code_round2_f8f7b29.raw.log`

### Red-Team Top-3 Risks

1. An old waiver already on main suppresses the R1 contract_map FAIL and the per-task contract_sync shift-left item, and the failure only surfaces at Gate 4.
2. The resolver's bare-directory and character-class patterns in exclude/waiver entries match more files than canonical compile_glob, so the resolver can exclude or waive files that canonical still counts.
3. The HLD exemption domain regex searches the whole line, including the trigger phrase, so a domain named contract, map or sync always counts as exempted.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py:1332 | waivers_by_domain takes every top-level waiver in the working-tree contract_map.json, but sync_contracts.py:2798-2800/3083 honours only waivers absent from the merge-base contract_map and drops those whose gap is missing or inactive (invalid_waiver_ids), so an old waiver gives a false R1 PASS and suppresses the contract_sync shift-left item while the canonical check fails at Gate 4. Proposed: honour only waivers whose id is absent from `git show <base_ref>:.agents/contract_map.json` (base_ref from the map, fallback main) and, when a gap is cited, require it to be ACTIONABLE_PENDING/ACKNOWLEDGED_ACTIVE (or reuse sync_contracts' waiver validation), plus a regression test where the waiver is committed at the base. | fixed in 755acf9b |
| 2 | Minor | skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py:1349 | exclude and waiver patterns go through _path_matches_pattern, which treats a bare `dir` or `dir/` as a prefix and supports `[...]` classes, while canonical compile_glob matches neither (probed: `src/api/x.py` vs `src/api` → resolver True, canonical False). Proposed: match exclude/waiver entries with sync_contracts.compile_glob, or the same glob semantics, for symmetry. | fixed in 755acf9b |
| 3 | Minor | skills/dev-implementation/resources/scripts/check_epic_readiness.py:375 | the domain regex searches the whole stripped line, including the "Contract map exemption" trigger, so a domain named `contract`, `map` or `sync` is always treated as exempted (probed True). Proposed: search only `after_colon` for the domain name and for the "all domains" token. | fixed in 755acf9b |

Raw output:

```text
Position: concerns
Strongest-Objection: The round-1 waiver fix honours every waiver in the working-tree contract_map.json, while canonical sync_contracts.py honours only waivers added since the merge-base with an active gap, so the shift-left R1 gate now passes old-waiver paths that Gate 4 will reject.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-23T01:37:29Z
- **SHA**: 5e054809fc393408fb6cf4598528692991ccb22a
- **Base**: ecd956e7
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic (same-family)
- **Scope**: convergence from round 2 (f8f7b29)
- **Position**: concerns
- **Strongest-Objection**: When base_ref doesn't resolve, the resolver honours every waiver, while canonical sync_contracts.py blocks, so the readiness check passes a case that Gate 4 later blocks.
- **Raw log**: `build/reviews/tierc_provenance_done_gate_and_shift_left_replay_code_round3_5e05480.raw.log`
- **Post-Sweep-SHA**: d7ffbebb8bdace8dacb74156bcdfa1f4d57ba241

### Red-Team Top-3 Risks

1. If merge-base fails, waivers already committed at the base are honoured instead of failing R1.
2. If a file matches an invalid waiver first and a valid one later, canonical marks the domain invalid while the resolver passes it.
3. In the fallback path, the greedy `.{0,80}` trigger regex can still treat "Contract map exemption: none — all domains … waiver" as an all-domains exemption (this was already true before this round).

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | skills/dev-implementation/resources/scripts/resolve_task_quality_plan.py:1310 | _load_baseline_waiver_ids returns an empty set when merge-base/show fails (base_ref unresolvable), so every waiver, including ones committed at the base, suppresses hits while canonical sync_contracts.py BLOCKs. Proposed: raise QualityPlanError (R1 FAIL) when `git merge-base <base_ref> HEAD` fails in a valid git toplevel, instead of falling back to treating all waivers as new. | fixed in d7ffbeb |

Raw output:

```text
Position: concerns
Strongest-Objection: When base_ref doesn't resolve, the resolver honours every waiver, while canonical sync_contracts.py blocks, so the readiness check passes a case that Gate 4 later blocks.
Verdict: PASS
```

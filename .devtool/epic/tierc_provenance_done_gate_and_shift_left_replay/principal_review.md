# Principal Review: tierc_provenance_done_gate_and_shift_left_replay

## Round 1

- **Date**: 2026-12-22T02:00:21Z
- **SHA**: 417adeaa7ff7329ef774321225142d8fcfc7bdcc
- **Base**: main
- **CLI**: codex
- **Profile**: default
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: openai
- **Skipped**: agy: deferred (shares excluded family 'google')
- **Kind**: principal
- **Position**: concerns
- **Strongest-Objection**: The design can accept stale evidence while leaving required readiness and Pre-Review checks unexecuted.
- **Raw log**: `build/reviews/tierc_provenance_done_gate_and_shift_left_replay_principal_round1_417adea.raw.log`

### Red-Team Top-3 Risks

1. RED reuse and same-epic exemptions lack the promised provenance guarantees.
2. Derived evidence remains incompatible with existing audit and replay readers.
3. Pre-Review additions lack valid configuration and execution coverage.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_02_done_gate_measure_rerun_and_same_epic_scope.md:122, Decisions Already Made | Endpoint `git diff --name-only` does not prove every intervening commit touched only `.devtool/`. The read-only probe demonstrated a source edit followed by a revert disappearing from that diff. Proposed: inspect every bounded commit’s changed paths, including merge parents, and add edit/revert and merge-history rejection tests. | fixed in 2a57ff73 |
| 2 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_02_done_gate_measure_rerun_and_same_epic_scope.md:31–34, Requirement Analysis | Derived-evidence support omits sibling readers. `audit_epic.py:155–167` compares every artefact against MEASURE digests; `run_task_checks.py:887–898` does likewise during resume; `replay_task_text.py:345–349` requires derived output before GREEN executes. Active probes reproduced audit and replay rejection. Proposed: assign phase-aware handling to all three readers, update task ownership/dependencies, and test measure → derive during GREEN → verify → resume → committed audit. | fixed in 2a57ff73 |
| 3 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_02_done_gate_measure_rerun_and_same_epic_scope.md:125, Decisions Already Made | The helper excludes nonexistent `layout.task_id`; `EpicLayout` contains only root, epic directory, HLD, scenarios, and evidence (`task_contract.py:123–128`). Collecting sibling declarations also does not establish an earlier completed creator. Proposed: pass the current task identity explicitly, restrict eligibility to completed predecessor tasks with creation evidence, and reject future-task declarations and pre-epic files matched by broad globs. | fixed in 2a57ff73 |
| 4 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_02_done_gate_measure_rerun_and_same_epic_scope.md:35–36, Requirement Analysis | Comparing only the immediately previous verify run loses `rerun_after_failure` on a third successful verification. The runner replaces that record wholesale (`run_task_checks.py:926–945`); the specified algorithm reproduced this loss. Proposed: preserve failure provenance across successful reruns for the same contract, with an explicit reset boundary and a fail → pass → pass test. | fixed in 2a57ff73 |
| 5 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_03_stage3_revise_links_and_readiness_gates.md:26, Requirement Analysis | Reading and copying heartbeat fields back does not satisfy the spec’s atomic preservation guarantee. `read_epic_heartbeat` is separate from the transaction (`scripts/_state_envelope.py:1022–1031`), and supplied stage/slot values overwrite current values (`:881–889`, `:982–996`). An in-memory execution reproduced stale stage and lease restoration. Proposed: omit stage and slot arguments during Stage 3 revision, or preserve them inside one transaction; add an interleaving test against a worker update. | fixed in 2a57ff73 |
| 6 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_03_stage3_revise_links_and_readiness_gates.md:127, Decisions Already Made | `not allow_hist` exempts active tasks as well as completed tasks. `allow_hist` includes `review` and `in-progress` under post-design validation (`check_task_contract.py:324`, `:5346–5349`). Proposed: exempt only `task_status == "done"` and test that active amended tasks still require surgical anchors. | fixed in 2a57ff73 |
| 7 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_03_stage3_revise_links_and_readiness_gates.md:34–36, Requirement Analysis | Contract-map and lockstep checks are assigned to optional `check_baseline`, which returns before baseline work unless explicitly enabled (`check_epic_readiness.py:1271–1272`). Packaging invokes readiness without `--baseline` (`package_epic.py:630–636`), and TPDR-ST-04 tests only the optional invocation. Proposed: place these static checks in unconditional R1 preflight and test default readiness and packaging rejection. | fixed in 2a57ff73 |
| 8 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_04_shift_left_resolver_and_pre_review_gates.md:32, Requirement Analysis | Per-capability `"run_before_review": true` has no defined schema location compatible with existing manifests. Encoding it beside `command` produced `BLOCKED / invalid_command_format`: ordinary Python capabilities must be argument arrays (`validate_python_quality.py:73–124`). Validator changes are outside Allowed files. Proposed: define compatible metadata separately, or explicitly own the required validator/schema changes and test real validation before execution. | fixed in 2a57ff73 |
| 9 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_04_shift_left_resolver_and_pre_review_gates.md:31–32, Requirement Analysis | Strict opt-in activation contradicts the spec’s default-enabled Pre-Review behavior. The lifecycle invokes `--profile pr` without the new flag (`lifecycle_runner.py:5735–5737`). The allowlist also omits existing epic-only `format` and `type_check` capabilities (`.agents/quality/python-quality.json:12–13`). Proposed: define default activation for actual Pre-Review calls and one effective capability-selection function shared by execution, planning, and the web-provider route; verify an invocation without the flag. | fixed in 2a57ff73 |
| 10 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_04_shift_left_resolver_and_pre_review_gates.md:72–75, BDD SCENARIOS | TPDR-EC-04 proves only that discovery returns a filename. It does not prove the gate executes that target unfiltered; existing execution runs manifest capability commands (`verify_polyglot_registry.py:2712–2713`, `:2760–2775`). Proposed: specify runner mapping, execution, and verdict aggregation, then place a failing test outside the original name filter and require the actual Pre-Review command to fail. | fixed in 2a57ff73 |
| 11 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_05_replay_engine_bootstrap_run_and_skill_docs.md:25, Requirement Analysis | Exit `2` plus “No such file” misclassifies broken task commands as environment skips. A read-only probe running Python against a nonexistent contract script matched the proposed SKIP_ENV rule despite Python being available. Proposed: identify missing toolchains through explicit preflight evidence; retain FAIL for missing repository scripts, test targets, and inputs, with negative skip-classification tests. | fixed in 2a57ff73 |
| 12 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_05_replay_engine_bootstrap_run_and_skill_docs.md:31–32, Requirement Analysis | The proof records paths but omits the HLD’s `allowed_files_sha` and task-text binding. Packaging checks only Allowed-file changes after `base_commit`, so changed replay directives can retain an apparently fresh proof. Replay explicitly overlays current task text (`replay_task_text.py:381–390`), making that text an execution input. Supplied-worktree HEAD equivalence is also unspecified. Proposed: define one producer/consumer proof schema binding task contents, expanded Allowed paths, and the actual replay base; validate supplied-worktree identity and test contract-only edits, dirty inputs, and mismatched HEADs. | fixed in 2a57ff73 |
| 13 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_05_replay_engine_bootstrap_run_and_skill_docs.md:90–93, BDD SCENARIOS | TPDR-AR-05 claims out-of-scope-write rejection but tests only a nonzero command. Existing replay executes rows without a SCOPE check (`replay_task_text.py:332–358`), and the new contract specifies only command-exit handling. Proposed: enforce Allowed/protected-path checks around successful Run directives and test an exit-zero command creating an undeclared file, including in a supplied worktree. | fixed in 2a57ff73 |
| 14 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_05_replay_engine_bootstrap_run_and_skill_docs.md:33–46, Skill doc updates / Files | The required Hub `task_01` template update is outside Allowed files. The skill delegates templates to `references/task-template-examples.md` (`skills/dev-designer/SKILL.md:11`), whose Hub Allowed files still omit the acknowledgement carrier (`task-template-examples.md:89–95`). Proposed: add that reference file to task ownership and update its carrier, acknowledgement verification, and handoff guidance alongside the main skill. | fixed in 2a57ff73 |

Raw output:

```text
Position: concerns
Strongest-Objection: The design can accept stale evidence while leaving required readiness and Pre-Review checks unexecuted.
Verdict: CHANGES REQUIRED
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-22T02:39:17Z
- **SHA**: 8299c69acbce3fdd98933b998471e73d74f28ba2
- **Base**: main
- **CLI**: agy
- **Profile**: lixitet
- **Model**: gemini-4-carbon-medium
- **Thinking**: medium
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: google (same-family)
- **Kind**: principal
- **Scope**: delta from round 1 (417adea)
- **Position**: concerns
- **Strongest-Objection**: Measurement-only tasks with RED rows in TPDR-HP-02 deterministically fail Condition 5 at task_contract.py:1541 because fingerprint() strips .devtool/, while top-level run_before_review lacks 6-stack JSON Schema and additive validator coverage.
- **Raw log**: `build/reviews/tierc_provenance_done_gate_and_shift_left_replay_principal_round2_8299c69.raw.log`

### Red-Team Top-3 Risks

1. TPDR-HP-02 combines a measurement-only task (patch_id is None) with a RED-to-verify .devtool/-only ancestor commit on one task, causing task_contract.py:1541 (red["tree"] == verify["tree"]) and prove_epic_tests.py (proof_revert keeps .devtool/) to fail closed.
2. Top-level run_before_review in *-quality.json violates additionalProperties: false in all six *-quality.schema.json files, bypasses _provider_manifest_common.validate_additive_provider_fields, does not propagate into validate_web_quality.run_capabilities without a profile copy, and conflicts with stale immutable DoD text in task_04.
3. Unspecified byte framing between task_03 (reader) and task_05 (writer) for allowed_files_sha and task_contracts_sha, raw glob("task_*.md") without iter_task_files() (*.vi.md leak), and writing replay_proof.json on SKIP_ENV runs undermine strict replay proof verification.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_02_done_gate_measure_rerun_and_same_epic_scope.md:36-37,74-78,123-124 | [INCOMPLETE_FIX] fingerprint() (task_contract.py:1205-1240) excludes .devtool/, so any measurement-only task (verify["patch_id"] is None) with a RED row across .devtool/-only commits has red["tree"] == verify["tree"] and fails Condition 5 at task_contract.py:1541, while prove_epic_tests.py:158 (proof_revert.py:27,128 keeps .devtool/) marks .devtool/-only RED rows NOT_PROVEN; TPDR-HP-02 (also in bdd_scenarios.md:26-29) combines both on a single task. Proposed: Exempt red["tree"] == verify["tree"] at task_contract.py:1541 when the measurement-only predicate holds and red["finished"] <= verify["started"], and split TPDR-HP-02 in bdd_scenarios.md:26-29 and task_02:74-78 into (a) a code-changing task testing RED -> .devtool/-only commit -> code edit -> verify (Condition 5) and (b) a RED: n/a measurement-only task testing MEASURE + (derived) verify + patch_id is None (Conditions 4/8 and audit_epic.py). | fixed in 58af0b5e |
| 2 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_04_shift_left_resolver_and_pre_review_gates.md:31-44,56,117-125 | [INCOMPLETE_FIX] Top-level "run_before_review" violates additionalProperties: false in all 6 skills/*-quality-check/resources/schemas/*-quality.schema.json files and lacks validation in skills/quality_check/resources/scripts/_provider_manifest_common.py::validate_additive_provider_fields; _execute_web_provider (verify_polyglot_registry.py:2434-2472) passes unexpanded manifest_data["profiles"]["pr"] to validate_web_quality.run_capabilities; synthetic downstream_tests placement/filtering is unspecified against reconcile_results (validate_quality_contract.py:745-760); and lines 56 and 125 (immutable DoD) still require --include-fast-epic-static / "run_before_review": true. Proposed: Add _provider_manifest_common.py and all 6 *-quality.schema.json files to task_04 Allowed files/V3/V4 (inserting "run_before_review" after "proof_keep_globs" to preserve tests/test_g4t_capability_cache.py:680, and validating non-boolean string arrays of declared capabilities), pass a shallow-copied manifest with profiles[profile] = _effective_profile_capabilities(...) (intersected with capabilities) into web_mod.run_capabilities, specify that downstream_tests runs as a synthetic check inside the Python provider's execute_provider result whenever pr lacks an unfiltered pytest run covering the target (treating -k/:: as filtered), and update lines 56 and 125 to --no-fast-epic-static and top-level "run_before_review". | fixed in 58af0b5e |
| 3 | Important | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_05_replay_engine_bootstrap_run_and_skill_docs.md:33-34,127 | [INCOMPLETE_FIX] task_03:27 (Wave 2 reader) and task_05:33-34 (Wave 3 writer) define allowed_files_sha and task_contracts_sha without a shared helper or framing for (new)/glob Allowed files absent at base_commit, replay_task_text.py:391-403 copies/globs task_*.md without _epic_docs.iter_task_files() (risking *.vi.md reads/divergence), and writing replay_proof.json on exit-0 SKIP_ENV runs lets --strict-replay-proof pass unexecuted epics. Proposed: Expose a shared compute_replay_proof_digests(root, epic_dir, rev) helper in package_epic.py (using _epic_docs.iter_task_files(), excluding *.vi.md, and hashing sortedAllowed paths with MISSING sentinels for (new)/unmatched globs) imported by replay_task_text.py, filter worktree task overlays/globs in replay_task_text.py through _epic_docs.is_task_markdown, compare both allowed_files_sha and task_contracts_sha in package_epic.py:27, and either skip writing replay_proof.json on SKIP_ENV or record skipped_env_tasks and fail --strict-replay-proof when non-empty. | fixed in 58af0b5e |
| 4 | Minor | .devtool/epic/tierc_provenance_done_gate_and_shift_left_replay/task_03_stage3_revise_links_and_readiness_gates.md:77,134 | [INCOMPLETE_FIX] Impact Analysis (line 77) and immutable Definition of Done (line 134) still reference check_baseline and check_epic_readiness.py --baseline, contradicting Round 2's move of contract_map.json and pr_impact lockstep checks to unconditional R1 check_preflight (lines 34-36, 85-88). Proposed: Update line 77 to reference check_preflight (L130-L320) and line 134 to state unconditional R1 check_epic_readiness.py and package_epic.py enforcement without --baseline. | fixed in 58af0b5e |

Raw output:

```text
Position: concerns
Strongest-Objection: Measurement-only tasks with RED rows in TPDR-HP-02 deterministically fail Condition 5 at task_contract.py:1541 because fingerprint() strips .devtool/, while top-level run_before_review lacks 6-stack JSON Schema and additive validator coverage.
Verdict: CHANGES REQUIRED
```

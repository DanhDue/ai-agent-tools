# Principal Review: gate4_fast_path_and_host_semaphore

## Round 1

- **Date**: 2026-11-28T07:40:09Z
- **SHA**: 93c88d3bd4fce5a96952b22a2e87ab8988a45241
- **Base**: v1.36.0
- **CLI**: codex
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: discarded: tree modified (skills/check-quota/resources/dashboard/quota_dashboard.html)
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/gate4_fast_path_and_host_semaphore_principal_round1_93c88d3.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | .devtool/epic/gate4_fast_path_and_host_semaphore/task_03_code_tree_fast_path_and_polyglot_semaphore_wiring.md:121 | Decisions Already Made: isolation applies only under `VERIFY_SH_ACTIVE`. Normal quality execution launches pytest (`.agents/quality/python-quality.json:7`), whose tests execute nested heavy providers (`tests/test_web_quality_provider.py:67–79`). With K=1, the outer test capability holds the sole slot while its nested provider waits indefinitely; two outer runs can exhaust default K=2 similarly. Proposed: authorize an isolated lock-directory fixture covering existing provider tests under every pytest entry point, and add nested-execution regression coverage. | fixed in a624ac9 |
| 2 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/task_01_host_heavy_semaphore_schemas_and_wave_estimator.md:143 | Decisions Already Made: unlocked fallback on any locking `OSError` includes normal contention (`BlockingIOError`); the specified abort exception also inherits `OSError`. Read-only probes confirmed both classifications. This conflicts with bounded waiting and cancellation. Proposed: handle contention by trying remaining slots/polling, propagate cancellation, and restrict unlocked fallback to explicitly identified lock-infrastructure failures. | fixed in a624ac9 |
| 3 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/task_02_slot_window_title_and_review_vscode_restore.md:46 | Impact Analysis & Blast Radius: `cmd_principal`, `cmd_diff`, and `run_round` do not exist. Actual capture sites include `run_principal_doc:1505`, `run_principal:1862`, `run_adhoc_code:1896`, `run:2102`, and `run_local:2165` in `skills/dev-implementation/resources/scripts/run_external_review.py`; the main epic review path is omitted. Snapshot contracts also alternate between bytes, two-element tuples, and three-element tuples at lines 46/97/98. Proposed: name all five actual sites and standardize one snapshot representation and sentinel contract across spec, HLD, and task. | fixed in a624ac9 |
| 4 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/task_02_slot_window_title_and_review_vscode_restore.md:98 | Decisions Already Made: restoration requires the settings filename to appear in porcelain changes, but `status_lines()` uses default directory-collapsing porcelain (`skills/dev-implementation/resources/scripts/run_external_review.py:675–682`). A new settings file can appear only as `?? .vscode/`; the read-only probe bypassed the proposed guard, contradicting GFHS-EC-03. Proposed: detect settings changes directly from the captured snapshot, or obtain individual untracked paths, while preserving unrelated files in that directory. | fixed in a624ac9 |
| 5 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/gate4_fast_path_and_host_semaphore.md:130 | Module Contracts and CLI Interfaces: ordinary Python dictionary equality accepts non-title JSON type changes. The probe classified `{"editor.tabSize":1}` and `{"editor.tabSize":true}` as equal, authorizing restoration that overwrites a real settings edit. Proposed: require recursive type-sensitive equality outside `window.title`, reject nonstandard JSON constants, and add adversarial preservation tests. | fixed in a624ac9 |
| 6 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/gate4_fast_path_and_host_semaphore.md:138 | Module Contracts and CLI Interfaces: `git status --porcelain -uno` ignores untracked executable inputs. An untracked failing `tests/test_*.py` leaves both the tracked-tree fingerprint and eligibility check unchanged, although the configured pytest command collects it (`.agents/quality/python-quality.json:7`). Existing Gate 4 requires full porcelain cleanliness (`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py:3092–3099`). Proposed: reject nonignored untracked inputs outside explicitly permitted metadata directories and add an untracked-test rejection scenario. | fixed in a624ac9 |
| 7 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/task_04_lifecycle_skill_sync_verify_registry_and_acceptance.md:26 | Files / Impact Analysis & Blast Radius: synchronization omits governing documents that still mandate full verification: `rules/CRITICAL_RULES.md:41`, `skills/dev-lifecycle/references/governance-checklists.md:28`, and `skills/dev-lifecycle/references/orchestration-roles.md:96`. These retain unconditional reruns or require a fresh verifier and current-SHA quality report, conflicting with the proposed receipt-only transition. Proposed: add these paths and affected review-triage references to Allowed files, explicitly define the eligible receipt-rebind exception, and verify consistent evidence requirements across interactive and autonomous flows. | fixed in a624ac9 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-11-28T07:54:48Z
- **SHA**: 06e46796d59dcae7c4fc98e939d96ec9010ba695
- **Base**: v1.36.0
- **CLI**: codex
- **Model**: gpt-6.1-sol
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/gate4_fast_path_and_host_semaphore_principal_round2_06e4679.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | .devtool/epic/gate4_fast_path_and_host_semaphore/task_03_code_tree_fast_path_and_polyglot_semaphore_wiring.md:125, Decisions Already Made | A provider-quality receipt is treated as proof of complete Gate 4 acceptance. `verify_polyglot_registry.py:1583` writes it independently of the integration, BDD, and verifier-report checks required by `lifecycle_runner.py:3013–3032,3111–3135`. An in-memory probe confirmed provider aggregation alone creates the receipt. Proposed: require a separate, SHA-bound complete-Gate-4 acceptance record before rebinding; test that provider PASS followed by integration failure remains ineligible. | fixed in b2ae9d2 |
| 2 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/gate4_fast_path_and_host_semaphore.md:147, Module Contracts and CLI Interfaces §4 | Excluding all `.devtool/` content permits rebinding after BDD or execution-contract amendments. `audit_epic.py:328–330` reports grader amendments without making them failures; a read-only probe confirmed this. Proposed: separately fingerprint scenario and grading inputs, rerun affected Gate 4 checks when they change, and preserve fast rebinding for archival review records. | fixed in b2ae9d2 |
| 3 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/task_01_host_heavy_semaphore_schemas_and_wave_estimator.md:143, Decisions Already Made | Reentrancy is disabled whenever `D3NEXUS_LOCK_DIR` exists, contradicting GFHS-AR-02’s shared-directory nested execution. Probing the specified resolver with the inherited held marker, explicit lock directory, and K=1 returned K=1: the child waits indefinitely for its parent’s slot. Proposed: propagate the held lock-directory identity and bypass reacquisition when it matches the child’s effective directory; test this exact environment. | fixed in b2ae9d2 |
| 4 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/gate4_fast_path_and_host_semaphore.md:113, Module Contracts and CLI Interfaces §1 | The default heavy set excludes this repository’s expensive `architecture` capability. `.agents/quality/python-quality.json:8` launches `scripts/verify.sh`, whose suite executor uses CPU-count concurrency at `scripts/verify.sh:528–532`; classification probing confirmed it bypasses the semaphore. Proposed: configure this manifest’s `heavy_capabilities` to include `test` and `architecture`, add the manifest to task ownership, and test that concurrent architecture runs acquire slots. | fixed in b2ae9d2 |
| 5 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/gate4_fast_path_and_host_semaphore.md:147, Module Contracts and CLI Interfaces §4 | Comparing only the `base_ref` string misses changes to its resolved commit. `check_diff_coverage.py:799–827` resolves that ref and derives the coverage comparison target dynamically; probing confirmed identical ref names can select different targets. Proposed: bind the receipt to the resolved base commit and effective comparison target, rejecting rebinding when either changes. | fixed in b2ae9d2 |
| 6 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/task_02_slot_window_title_and_review_vscode_restore.md:98–102, Decisions Already Made | Type-exact comparison still loses numeric changes through default floating-point JSON parsing. Probes showed `9007199254740992.0` and `9007199254740993.0` compare equal, as do `1e400` and `2e400`; restoration would overwrite a non-title edit. Proposed: parse fractional numbers losslessly, reject nonfinite values, and add both cases to GFHS-ST-01. | fixed in b2ae9d2 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-11-28T08:11:23Z
- **SHA**: 4fcb0ee9fd3632f71db913d441505fa33353a655
- **Base**: v1.36.0
- **CLI**: claude
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Scope**: convergence from round 2 (06e4679)
- **Raw log**: `build/reviews/gate4_fast_path_and_host_semaphore_principal_round3_4fcb0ee.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/gate4_fast_path_and_host_semaphore/task_03_code_tree_fast_path_and_polyglot_semaphore_wiring.md:Decisions Already Made (Complete Gate 4 Certification) | Incomplete fix of Round 2 #1: run_gate4() is told to mark gate4_complete after @quality_check passes, but its gate4-verifier prompt (lifecycle_runner.py:3014-3032) runs only `bash scripts/verify.sh --quiet` and never `verify_polyglot_registry.py --profile epic`, the only receipt writer (verify_polyglot_registry.py:1581-1597); _validate_gate4_report (:3040-3061) does not require a receipt, and sync_gate_ledger(4) at :3124 dirties tracked GATE_LEDGER.md, so marking never succeeds and the AUTO_PASS_CLEAN fast path can never fire in autonomous mode. Proposed: in task_03 Decisions and HLD Module Contracts §4, require `_build_gate4_verifier_prompt` step 5 to run `python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py .agents/quality/check_quality.json --profile epic --execute --base-ref <base_branch>` and report `quality_check_report: build/quality/gate4_receipt.json`; have run_gate4() call mark_gate4_complete_on_receipt(candidate_sha, base_branch) after all candidate checks pass and BEFORE sync_gate_ledger(4); add a GFHS-HP-04 assertion that the built verifier prompt contains `--profile epic` and that marking happens before the ledger write. | fixed in c1c1733 |
| 2 | Minor | .devtool/epic/gate4_fast_path_and_host_semaphore/task_03_code_tree_fast_path_and_polyglot_semaphore_wiring.md:Requirement Analysis / Design Rationale | Still says code_tree_sha excludes all of `.devtool/` and `docs/` and uses `git status --porcelain -uno`, which contradicts the revised REBIND_ALLOWED_METADATA_PATTERNS and `-uall` contract in Decisions Already Made. Proposed: replace both with the allowed-metadata-paths and `-uall` wording. | fixed in c1c1733 |
| 3 | Minor | .devtool/epic/gate4_fast_path_and_host_semaphore/bdd_scenarios.md:GFHS-HP-03 | Still asserts `git status --porcelain -uno` empty, while the revised spec and HLD goals require `-uall`. Proposed: change it to `"git status --porcelain -uall"`, here and in the task_02 copy. | fixed in c1c1733 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

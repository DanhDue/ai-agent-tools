# Principal Review: account_safety_doc_linter_and_shared_contracts

## Round 1

- **Date**: 2026-12-18T04:29:42Z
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
- **Position**: oppose
- **Strongest-Objection**: The proposed process allowlist still authorizes SIGKILL against unrelated executables when their arguments contain an Antigravity path.
- **Raw log**: `build/reviews/account_safety_doc_linter_and_shared_contracts_principal_round1_847de31.raw.log`

### Red-Team Top-3 Risks

1. Unrelated processes pass the supposedly narrow binary allowlist.
2. Keychain settings are mistaken for unlocked status, preserving the GUI-popup hazard.
3. Acknowledgements can record hashes and semantic data that do not reproduce their recorded Hub commit.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | [task_01_account_block_safety_and_visual_companion.md:121](/Users/danhdueexoictif/AllProjects/ai-agent-tools/.worktrees/account_safety_doc_linter_and_shared_contracts-review-43757/.devtool/epic/account_safety_doc_linter_and_shared_contracts/task_01_account_block_safety_and_visual_companion.md:121), Decisions Already Made | Whole-command substring matching does not identify the executable. Read-only probes accepted both a Python job with an Antigravity log-path argument and `yaml-language-server` opening `/tmp/antigravity_homes/tran/.gemini/antigravity/project.yaml`. The protected operation is SIGKILL (`skills/audit-account-block/resources/scripts/audit_account_block.py:154`). Proposed: validate executable identity against trusted binary paths separately from profile arguments; add both negative cases to ASDL-AR-01 and align the spec/HLD allowlist contract. | fixed in ac712e74 |
| 2 | Important | [account_safety_doc_linter_and_shared_contracts.md:160](/Users/danhdueexoictif/AllProjects/ai-agent-tools/.worktrees/account_safety_doc_linter_and_shared_contracts-review-43757/.devtool/epic/account_safety_doc_linter_and_shared_contracts/account_safety_doc_linter_and_shared_contracts.md:160), Least-Confident Decisions / LCD-1 | `show-keychain-info` calls `SecKeychainCopySettings`; success does not establish unlocked status. The designed success branch therefore reaches password lookup without proving its safety. [Apple’s implementation](https://github.com/apple-oss-distributions/Security/blob/main/SecurityTool/macOS/keychain_show_info.c) contradicts the assumption; ASDL-FR-01 mocks only a nonzero settings result and misses it. Proposed: replace settings-based lock detection with a verified, noninteractive credential-read contract, including relock/access-denial handling; update Task 01 and add a locked-keychain case where settings retrieval succeeds. | fixed in ac712e74 |
| 3 | Important | [task_02_doc_linter_hardening_and_quota_hot_reload.md:118](/Users/danhdueexoictif/AllProjects/ai-agent-tools/.worktrees/account_safety_doc_linter_and_shared_contracts-review-43757/.devtool/epic/account_safety_doc_linter_and_shared_contracts/task_02_doc_linter_hardening_and_quota_hot_reload.md:118), Decisions Already Made | Executing every helper before registering it in `sys.modules` breaks the supported Python 3.9 cold-load path. `agy_profile_pool.py:4,122` combines postponed annotations with dataclasses; executing its actual `QuotaVerdict` definition detached reproduced `AttributeError: 'NoneType' object has no attribute '__dict__'` on Python 3.9.6. The current loader registers before execution (`scripts/agy_quota.py:4503`). Proposed: specify transactional module registration with rollback and safe publication, and verify a cold load of the actual pool module on Python 3.9 rather than only `VERSION_TAG` fixtures. | fixed in ac712e74 |
| 4 | Important | [task_02_doc_linter_hardening_and_quota_hot_reload.md:118](/Users/danhdueexoictif/AllProjects/ai-agent-tools/.worktrees/account_safety_doc_linter_and_shared_contracts-review-43757/.devtool/epic/account_safety_doc_linter_and_shared_contracts/task_02_doc_linter_hardening_and_quota_hot_reload.md:118), Decisions Already Made | Nanosecond cache invalidation does not force `spec.loader.exec_module()` to bypass timestamp-based bytecode. An entirely in-memory loader probe returned `v1` after a same-size `v2` edit within the same second. ASDL-AR-02 changes string length, masking this failure. Proposed: execute freshly compiled source bytes or another loader path that guarantees fresh code; add same-second, same-size reload and invalid-source cases with pre-existing bytecode. | fixed in ac712e74 |
| 5 | Important | [bdd_scenarios.md:83](/Users/danhdueexoictif/AllProjects/ai-agent-tools/.worktrees/account_safety_doc_linter_and_shared_contracts-review-43757/.devtool/epic/account_safety_doc_linter_and_shared_contracts/bdd_scenarios.md:83), State Transition Scenarios / ASDL-ST-03 | The fixture links Satellite `shared-contracts` to the Hub’s domain-container directory. `resolve_topology` treats the symlink target itself as the canonical directory (`sync_contracts.py:581–584`) and requires canonical files directly there (`:609–614`). Executing that function against the proposed topology reproduced `TopologyError` before the new guard runs. Proposed: explicitly assign Task 03 the forward topology extension that selects `<resolved_target>/<domain>` for container links, preserves existing domain links, and verifies both layouts and nested worktrees. | fixed in ac712e74 |
| 6 | Important | [2026-12-18-account-safety-doc-linter-and-shared-contracts-design.md:322](/Users/danhdueexoictif/AllProjects/ai-agent-tools/.worktrees/account_safety_doc_linter_and_shared_contracts-review-43757/.devtool/epic/account_safety_doc_linter_and_shared_contracts/2026-12-18-account-safety-doc-linter-and-shared_contracts-design.md:322), Concurrency, Locking, and Pinned Existing-Test Audit | Checking Hub cleanliness before the atomic save does not bind hashes, parsed contracts, and commit provenance. `cmd_ack` hashes files at `sync_contracts.py:1595–1598`, rereads them at `:1609–1616`, and obtains provenance later at `:1622`. An in-memory interleaving reproduced exit 0 with hashes that did not reproduce the recorded commit. Proposed: derive hashes and semantic snapshots from identical bytes tied to one immutable Hub SHA, reject mismatches before saving, and add an interleaved Hub-update test to Task 03. | fixed in ac712e74 |
| 7 | Important | [task_04_polyglot_impact_diff_check_and_manifest_parity.md:120](/Users/danhdueexoictif/AllProjects/ai-agent-tools/.worktrees/account_safety_doc_linter_and_shared_contracts-review-43757/.devtool/epic/account_safety_doc_linter_and_shared_contracts/task_04_polyglot_impact_diff_check_and_manifest_parity.md:120), Decisions Already Made | Annotating discovered callers and paired tests misses repository-level contract gates that only invoke `sync_contracts.py diff-check`. Caller discovery returns immediately without symbols (`check_code_impact.py:125–126`) and otherwise requires symbol matches (`:170–178`); an ordinary paired test need not expose the separate gate. Proposed: discover contract-gate suites independently of symbol references and pairing, and verify a subprocess-only gate with no DTO import and with an empty symbol list. | fixed in ac712e74 |
| 8 | Important | [task_05_verify_section56_and_e2e_acceptance.md:124](/Users/danhdueexoictif/AllProjects/ai-agent-tools/.worktrees/account_safety_doc_linter_and_shared_contracts-review-43757/.devtool/epic/account_safety_doc_linter_and_shared_contracts/task_05_verify_section56_and_e2e_acceptance.md:124), Decisions Already Made / New contract | The permanently registered acceptance suite requires all 20 observations to remain `status: open`, while the rollout explicitly closes them after merging. Subsequent verification therefore fails after the prescribed completion step; the runner includes registered suites on later runs (`scripts/verify.sh:769–772`). Proposed: make the durable test accept valid completed observations and test preservation using isolated fixtures; retain any open-status requirement solely as a pre-merge check. Align ASDL-ST-05 and the DoD. | fixed in ac712e74 |

Raw output:

```text
Position: oppose
Strongest-Objection: The proposed process allowlist still authorizes SIGKILL against unrelated executables when their arguments contain an Antigravity path.
Verdict: CHANGES REQUIRED
```

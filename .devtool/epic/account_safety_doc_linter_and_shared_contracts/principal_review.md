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

## Round 2

- **Date**: 2026-12-18T04:44:40Z
- **SHA**: a4e5324b34139d92da1adb19f346bd8b308a3ba0
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Family**: anthropic
- **Skipped**: codex/default: SKIPPED (quota: 5H=11.0%, 7D=31.0%, status=ACTIVE — below 5h_min_fraction 15.0%, resets=16:08:36 (4h 27m))
- **Kind**: principal
- **Scope**: delta from round 1 (847de31)
- **Position**: concerns
- **Strongest-Objection**: The round-1 fix to `cmd_ack` hashes committed bytes as bare hex instead of the `sha256:`-prefixed form `compute_file_hash` produces, so every committed ack would immediately read as drift and break the `--snapshot` guard.
- **Raw log**: `build/reviews/account_safety_doc_linter_and_shared_contracts_principal_round2_a4e5324.raw.log`

### Red-Team Top-3 Risks

1. `task_03` `cmd_ack` hash format diverges from `compute_file_hash` (`sync_contracts.py:485-489`), so watermarks never match live hashes.
2. The permanently registered ASDL-ST-05 suite depends on a gitignored, machine-local observation log that is missing from worktrees and fresh clones.
3. Executable-only fencing spares wrapper processes such as `node` MCP servers and paths with unquoted spaces outside `.app/Contents/`. LCD-1 accepts this as `If wrong`, but `--fix` may leave orphan Antigravity children running.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Important | .devtool/epic/account_safety_doc_linter_and_shared_contracts/task_03_shared_contracts_hub_guard_fast_scan_and_pin_audit.md:113 (Decisions Already Made, cmd_ack) | [NEW_REGRESSION] The revised binding says `file_hashes[fn] = hashlib.sha256(committed_bytes[fn]).hexdigest()` (bare hex), but `compute_file_hash` (`sync_contracts.py:485-489`), which `check`/`diff-check`/`brief` and the snapshot guard use, returns `"sha256:<hex>"`. Recorded hashes and `snapshot_id` would never equal live values, so a committed ack reports `DRIFT_DETECTED` immediately and `ack --snapshot` fails. Proposed: specify `file_hashes[fn] = "sha256:" + hashlib.sha256(canonical_bytes[fn]).hexdigest()` (or a shared `_hash_bytes()` helper that `compute_file_hash` also uses) for both the committed and `--allow-uncommitted-hub` branches and in `check_hub_commit_reproducibility`, and add an ASDL-ST-03 assertion that a committed ack followed by `check --json` reports `IN_SYNC` with `file_hashes` equal to `compute_file_hash` output. | fixed in 8ee3f66c |
| 2 | Important | .devtool/epic/account_safety_doc_linter_and_shared_contracts/task_05_verify_section56_and_e2e_acceptance.md:125 (Decisions Already Made / New contract; bdd_scenarios.md:92 ASDL-ST-05) | [INCOMPLETE_FIX] of round-1 #8: `skill-observations/` is gitignored (`.gitignore:8`) and absent from worktrees and fresh clones. The 20 entries exist only in the primary checkout's local store, which `observation_log_tools.py:85-135` resolves through the parent of the git common directory. A permanently registered smoke-eligible suite that reads `skill-observations/observation-log/` relative to the repo root fails in the Stage 3 worktree, and any version fails on machines without that local store. Proposed: require the repository check to resolve the directory through `observation_log_tools.resolve_log_dir()` and to `pytest.skip` when the log directory is absent or an ID is missing from both active and archive (matching the existing "observation-log not present (skipped)" precedent in `tests/test_kfhm_observation_log_tooling_integration.py:276`). Keep the deterministic open→actioned archival assertion strictly on the `tmp_path` fixture, and state this in ASDL-ST-05. | fixed in 8ee3f66c |
| 3 | Minor | .devtool/epic/account_safety_doc_linter_and_shared_contracts/task_03_shared_contracts_hub_guard_fast_scan_and_pin_audit.md:113 (Decisions Already Made, cmd_ack) | `--allow-uncommitted-hub` now forces `hub_commit = "uncommitted"` even on a clean, committed Hub, which throws away available provenance and triggers `UNREPRODUCIBLE_HUB_PROOF` on every later `check`. Proposed: when the flag is passed but the Hub is clean and its bytes match `HEAD`, take the committed-bytes branch and record `head_sha`; use `"uncommitted"` only when dirty, unborn or mismatched. | fixed in 8ee3f66c |
| 4 | Minor | .devtool/epic/account_safety_doc_linter_and_shared_contracts/task_04_polyglot_impact_diff_check_and_manifest_parity.md:120 (Decisions Already Made) | `discover_contract_gate_tests(root)` runs unconditionally over the whole repository, but no directory exclusions or test-file filter are named. On large polyglot repos it could walk `target/`, `node_modules/` or `.venv`. Proposed: state that it reuses the expanded `ignored_dirs` and test-path predicate from `check_downstream_callers` and `discover_manifest_parity_tests`, and renders the block only when non-empty. | fixed in 8ee3f66c |

Raw output:

```text
Position: concerns
Strongest-Objection: The round-1 fix to `cmd_ack` hashes committed bytes as bare hex instead of the `sha256:`-prefixed form `compute_file_hash` produces, so every committed ack would immediately read as drift and break the `--snapshot` guard.
Verdict: CHANGES REQUIRED
```

## Round 3

- **Date**: 2026-12-18T05:03:26Z
- **SHA**: 50fbd21a48f7ce6cb17b00a8760860a226be433b
- **Base**: main
- **CLI**: claude
- **Profile**: default
- **Model**: opus
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Family**: anthropic
- **Skipped**: codex/default: SKIPPED (quota: 5H=11.0%, 7D=31.0%, status=ACTIVE — below 5h_min_fraction 15.0%, resets=16:08:36 (4h 6m))
- **Kind**: principal
- **Scope**: convergence from round 2 (a4e5324)
- **Position**: concerns
- **Strongest-Objection**: The live-store branch of ASDL-ST-05 treats any status other than open or actioned as a failure, although the observation tooling defines parked, declined and superseded as valid, so routine triage of one tracked ID would permanently fail a smoke-eligible Section 56 suite.
- **Raw log**: `build/reviews/account_safety_doc_linter_and_shared_contracts_principal_round3_50fbd21.raw.log`

### Red-Team Top-3 Risks

1. A tracked ID that Role 1.0 parks, declines or supersedes instead of closing as actioned makes `test_asdl_e2e_acceptance_integration.py` fail on the primary checkout.
2. `D3NEXUS_OBS_LOG` still takes precedence over `cwd` when `allow_pinned_fallback=False` (`observation_log_tools.py:116-118`), so a developer shell that exports it points the live-store check at a different store.
3. `task_05` skips the live-store check when any of the 20 IDs is absent, but ASDL-ST-05's Then clause checks each ID that is present; the implementer has to choose between the two.

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | .devtool/epic/account_safety_doc_linter_and_shared_contracts/task_05_verify_section56_and_e2e_acceptance.md:125 (Decisions Already Made / New contract; bdd_scenarios.md ASDL-ST-05 Then) | The live-store branch accepts only `status: open` or archived `status: actioned`, but `observation_log_tools.VALID_STATUSES` (`scripts/observation_log_tools.py:22-25`) also allows `parked`, `declined` and `superseded`, so any other triage outcome for a tracked ID permanently fails a smoke-eligible registered suite; the task text also says skip when any ID is absent while the BDD checks each present ID. Proposed: accept any status in `ACTIVE_ROOT_STATUSES` for active entries and any status in `VALID_STATUSES` for `archive/` entries, require non-empty resolution metadata only for `actioned`, and state the same per-present-ID check in both `task_05` and ASDL-ST-05. | fixed in d505e514 |

Raw output:

```text
Position: concerns
Strongest-Objection: The live-store branch of ASDL-ST-05 treats any status other than open or actioned as a failure, although the observation tooling defines parked, declined and superseded as valid, so routine triage of one tracked ID would permanently fail a smoke-eligible Section 56 suite.
Verdict: PASS
```

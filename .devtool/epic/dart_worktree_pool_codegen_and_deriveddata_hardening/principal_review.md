# Principal Review: dart_worktree_pool_codegen_and_deriveddata_hardening

## Round 1

- **Date**: 2026-12-08T12:37:57Z
- **SHA**: e933a2ebd65a697507a6fb5add03eefbbef397c1
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: claude-opus-5.5
- **Thinking**: high
- **Status**: completed
- **Verdict**: CHANGES REQUIRED
- **Kind**: principal
- **Raw log**: `build/reviews/dart_worktree_pool_codegen_and_deriveddata_hardening_principal_round1_e933a2e.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Critical | dart_worktree_pool_codegen_and_deriveddata_hardening.md:Module Contracts and Interfaces (MANAGED_VSCODE_COLOR_KEYS; also design spec §5.3.1, task_01 Decisions Already Made > New contract, bdd_scenarios.md DWPC-EC-02) | the 6-key set leaves out statusBar.inactiveBackground and statusBar.inactiveForeground, which resume_context.py:907,911 writes and verify_polyglot_registry.py:1088,1092 already exempts. It narrows the current behaviour, which strips the whole workbench.colorCustomizations block (_worktree_storage.py:188-191, 3077-3078), so restore_ide_title_noise fails on real --sync-title output and the HP-03 clean exit breaks. Proposed: define MANAGED_VSCODE_COLOR_KEYS as the same 8 keys as verify_polyglot_registry._IDE_TITLE_COLOR_KEYS, rename "6-key" to "8-key" everywhere, and add statusBar.inactiveBackground/inactiveForeground to the EC-02 managed-key fixture. | fixed in 814a95c2 |
| 2 | Critical | task_03_worker_pool_codegen_sync_and_slot_deriveddata_cleanup.md:Decisions Already Made > New contract (link_shared_caches; also design spec §1.1/§5.2.1, task_01 seed contract) | git clean -fd keeps gitignored *.g.dart files (probe confirmed), and seed_codegen_outputs never overwrites existing files (_worktree_storage.py:1979, pinned by tests/test_rwc_codegen_seed.py:188). After sync, slot-2 keeps "// v1" and obsolete.g.dart, so DWPC-ST-02 fails, and sync_merged_slot_codegen later copies those stale slot outputs back into main_wt. Proposed: add a Task 01 contract `refresh_codegen_outputs(src, dst) -> CodegenSeedResult` (or `seed_codegen_outputs(..., replace_existing=False)`, keeping the default) that deletes dst's gitignored codegen outputs for each non-stale package before copying; call it from link_shared_caches on the sync_slot path; correct the §1.1 root-cause text. | fixed in 814a95c2 |
| 3 | Important | task_01_dart_storage_relink_mtime_and_warm_base.md:Decisions Already Made > New contract (relink_dart_tool_paths) | relink is not idempotent when src_root is a path prefix of dst_root: a second pass produced `/x/nexus/.worktrees/epic-slot-1/.worktrees/epic-slot-1/...`. link_shared_caches re-runs it on every sync because materialize_mounts reports pre-existing mounts (_stack_lifecycle_registry.py:2096-2098), and main_wt falls back to repo_root (manage_worker_pool.py:938, 1029). Proposed: require the regex to skip matches already followed by dst_root's suffix relative to src_root (negative lookahead), add an idempotency assertion (relink twice with dst nested under src) to DWPC-EC-01, and in task_03 relink only mounts copied fresh in that call. | fixed in 814a95c2 |
| 4 | Important | task_02_bootstrap_shell_headless_pager_and_gate4_clean_tree.md:Decisions Already Made > New contract (verify_polyglot_registry; also design spec §5.3.1, HLD Module Contracts item 2, bdd_scenarios.md DWPC-ST-01) | rebind_gate4_receipt_if_eligible does not exist; the real function is rebind_gate4_receipt_if_code_unchanged (verify_polyglot_registry.py:1308), which returns status "PASS" with rebound True (L1476-1487), not "ELIGIBLE". Proposed: rename it to rebind_gate4_receipt_if_code_unchanged in all four artefacts and change the ST-01 Then step to: status "PASS", "rebound" True, "gate4_complete" True. | fixed in 814a95c2 |
| 5 | Important | task_04_worktree_gc_deriveddata_multiclone_prune_and_verify_acceptance.md:Decisions Already Made > Source and New contract | `_worktree_storage._has_active_writer_lock(target, cache_name)` does not exist; the real helper is `probe_active_writer_lock(src: Path) -> bool` (_worktree_storage.py:596), keyed by src.name through ACTIVE_LOCK_MARKERS. Proposed: replace both references with `_worktree_storage.probe_active_writer_lock(checkout / cache_name)`. | fixed in 814a95c2 |
| 6 | Important | task_04_worktree_gc_deriveddata_multiclone_prune_and_verify_acceptance.md:BDD SCENARIOS DWPC-FR-02 and New contract | with --prune-caches, the existing _prune_caches_unlocked (worktree_gc.py:448-484) deletes target/ in INACTIVE_UNMERGED worktrees with no writer-lock check, so paused_epic/target is removed before the new lock-checked --prune-cache-dir path runs, and FR-02 fails. Proposed: add to the Task 04 contract that _prune_caches_unlocked skips any cache where probe_active_writer_lock(entry.path / cache_name) is true, recording "skipped:active_lock:<cache_name>", and add tests/test_awso_worktree_gc_and_disk_guard.py to V3 as the pinned suite. | fixed in 814a95c2 |
| 7 | Important | bdd_scenarios.md:DWPC-EC-04 (mirrored in task_04 BDD SCENARIOS) | _has_live_heartbeat treats every slot of an epic as live while <epic>.heartbeat.json is under 6 hours old (worktree_gc.py:41, 157, 203-210; manage_worker_pool.py:236-241), so the idle slot epic_a-slot-1 is protected while slot-2's heartbeat is active, which contradicts the expected removal of epic_a-slot-1/target. Proposed: put the idle slot in a different epic (e.g. ".worktrees/epic_b-slot-1" with a stale epic_b heartbeat), or state that the heartbeat's updated_at is older than LIVE_HEARTBEAT_WINDOW_SEC and slot-2 is protected only by its "working" status. | fixed in 814a95c2 |
| 8 | Important | task_02_bootstrap_shell_headless_pager_and_gate4_clean_tree.md:Decisions Already Made > New contract (DART_TOOL_SEEDED skip; also task_01 _cmd_bootstrap_seed contract) | DART_TOOL_SEEDED=1 checks only the root .dart_tool/package_config.json but skips melos bootstrap entirely (bootstrap_worktree.sh:447-463), which in a multi-package melos repo skips per-package resolution and melos bootstrap hooks. Proposed: emit DART_TOOL_SEEDED=1 only when every _dart_package_dirs(repo_root) package that has .dart_tool/package_config.json in repo_root was seeded into the worktree, and keep running melos bootstrap when melos.yaml declares bootstrap hooks. | fixed in 814a95c2 |
| 9 | Minor | dart_worktree_pool_codegen_and_deriveddata_hardening.md:Module Contracts and Interfaces item 2 / Impact Analysis (agy_dispatch.py) | the file has 1237 lines, not 1250; L732-L742 is the direct launch path (D3NEXUS_HEADLESS at L737) and _run_single_attempt starts at L807 (env at L832-L842), so the labels are swapped (task_02 Impact also maps _run_single_attempt to L715-L755). Proposed: correct the line count and swap the two anchor labels. | fixed in 814a95c2 |
| 10 | Minor | task_01_dart_storage_relink_mtime_and_warm_base.md:Decisions Already Made > Source | `_atomic_replace_venv_file(target: Path, payload: bytes)` at L1148-L1173 is really at L1155-L1173 with parameter `content`, and `_tree_size_no_follow` does not exist (the closest helper is worktree_gc._logical_tree_bytes, worktree_gc.py:216). Proposed: fix the anchor and parameter name, and mark `_tree_size_no_follow` as a new helper with no-symlink-follow semantics. | fixed in 814a95c2 |
| 11 | Minor | 2026-12-08-dart-worktree-pool-codegen-and-deriveddata-hardening-design.md:§8 Verification Strategy | it names tests/test_worktree_storage.py, tests/test_manage_worker_pool.py, tests/test_worktree_gc.py and tests/test_verify_polyglot_registry.py, while the HLD and tasks use the four tests/test_dwpc_*.py suites. Proposed: replace them with the four test_dwpc_* paths. | fixed in 814a95c2 |
| 12 | Minor | task_03_worker_pool_codegen_sync_and_slot_deriveddata_cleanup.md:Decisions Already Made > New contract (merge_slot) | the CodegenMergeSyncResult is discarded, so a failed collision codegen (codegen_rc != 0) after eviction leaves main_wt without generated outputs and no signal. Proposed: print `CODEGEN_MERGE_SYNC=<status>:<codegen_rc>` to stderr and record it in the heartbeat last_event when codegen_ran and codegen_rc != 0. | fixed in 814a95c2 |
| 13 | Minor | dart_worktree_pool_codegen_and_deriveddata_hardening.md:Rollout Strategy and Mitigation | the automatic DerivedData deletion in cleanup_slots_report has no opt-out, and the D3NEXUS_XCODE_DERIVED_DATA_DIR override exists only in task_04. Proposed: add a `D3NEXUS_DERIVED_DATA_GC=0` escape hatch and honour D3NEXUS_XCODE_DERIVED_DATA_DIR inside reap_orphaned_xcode_derived_data in task_01. | fixed in 814a95c2 |
| 14 | Minor | task_02_bootstrap_shell_headless_pager_and_gate4_clean_tree.md:Design Rationale | restoring .vscode/settings.json at bootstrap exit undoes the per-worktree title and colours that bootstrap_worktree.sh:134-144 just synced, whenever settings.json is tracked. Proposed: document this trade-off, or skip --sync-title when .vscode/settings.json is tracked in HEAD. | fixed in 814a95c2 |

Raw output:

```text
Verdict: CHANGES REQUIRED
```

## Round 2

- **Date**: 2026-12-08T12:48:30Z
- **SHA**: 61d7913b63e0b14485ca1b4ea55c7375d541abbf
- **Base**: main
- **CLI**: kiro
- **Profile**: default
- **Model**: claude-opus-5.5
- **Thinking**: high
- **Status**: completed
- **Verdict**: PASS
- **Kind**: principal
- **Scope**: delta from round 1 (e933a2e)
- **Raw log**: `build/reviews/dart_worktree_pool_codegen_and_deriveddata_hardening_principal_round2_61d7913.raw.log`

| # | Severity | Location | Problem | Decision |
|---|----------|----------|---------|----------|
| 1 | Minor | task_01_dart_storage_relink_mtime_and_warm_base.md:Decisions Already Made > New contract (relink_dart_tool_paths) | the negative lookahead is attached only when dst_resolved starts with that same old form, so the unresolved form (e.g. "/tmp/x") gets no lookahead when dst_resolved is "/private/tmp/x/.worktrees/slot", and the probe rewrote "/tmp/x/.worktrees/slot/q" to "/private/tmp/x/.worktrees/slot/.worktrees/slot/q". Proposed: compute the lookahead suffix for each old form against both str(dst_root) and str(dst_root.resolve()) (attach it whenever either starts with old + "/"), and add a symlinked-src_root case to the DWPC-EC-01 test. | fixed in d63260d3 |
| 2 | Minor | task_02_bootstrap_shell_headless_pager_and_gate4_clean_tree.md:Decisions Already Made > New contract (verify_polyglot_registry; also HLD Module Contracts item 2) | the rebind anchor `L1308` is the function definition, while the matching mark_gate4 anchor `L1245` is the `_check_clean_working_tree` call site; the rebind call site is verify_polyglot_registry.py:1377. Proposed: change the rebind anchor to `L1377` (call site) in both artefacts. | fixed in d63260d3 |

Raw output:

```text
Verdict: PASS
```

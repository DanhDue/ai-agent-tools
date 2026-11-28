# Gate 4 Code-Tree Equivalence Fast-Path and Host Heavy-Capability Semaphore — Adversarial BDD Scenarios

- **Epic**: `gate4_fast_path_and_host_semaphore`
- **Prefix**: `GFHS`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)

## Table of Contents

- [Dimension 1 Happy Path Scenarios](#dimension-1-happy-path-scenarios)
- [Dimension 2 Edge Cases and Boundary Conditions](#dimension-2-edge-cases-and-boundary-conditions)
- [Dimension 3 State Transitions and Idempotency](#dimension-3-state-transitions-and-idempotency)
- [Dimension 4 Architecture Isolation and Zero-Bloat Boundaries](#dimension-4-architecture-isolation-and-zero-bloat-boundaries)
- [Dimension 5 Fault Resilience and Fail-Closed Contract Guards](#dimension-5-fault-resilience-and-fail-closed-contract-guards)

## Dimension 1 Happy Path Scenarios

```gherkin
Scenario: [GFHS-HP-01] [Tier C - Integration] Host heavy-capability semaphore bounds concurrent processes to K=2 while static checks execute with zero wait
Given an isolated lock directory with slot_count=2 and 4 concurrent worker processes acquiring heavy_quality_slot_1..2.lock for 0.30 seconds each
When all 4 heavy workers launch simultaneously alongside a non-heavy static check ("lint")
Then the recorded maximum concurrent heavy-worker count never exceeds 2 and all 4 heavy workers complete with exit code 0
And the non-heavy "lint" check bypasses flock acquisition completely and finishes in under 0.10 seconds while both heavy slots are occupied

Scenario: [GFHS-HP-02] [Tier C - Integration] Registry/provider schemas accept host_heavy_concurrency and heavy_capabilities and estimate_heartbeat computes wave max() batches
Given a check_quality.json declaring "host_heavy_concurrency": 2, stack manifests declaring "heavy_capabilities": ["coverage", "test_e2e"], and a 2-task parallel Wave 1 epic where each task touches 4 distinct files
When check-quality.schema.json, validate_quality_contract.py, all 6 "*-quality.schema.json" schemas, all 6 "validate_*_quality.py" validators, and "estimate_heartbeat.py --epic-dir <slug> --wave 1 --json" execute
Then registry and all 6 stack validators return status "PASS" with 0 findings and matching JSON Schema properties
And estimate_heartbeat.py with default parallel_slots=2 reports estimated_sec equal to 5 + max(25 + 4*5, 25 + 4*5) = 50 seconds instead of the linear sum 95 seconds

Scenario: [GFHS-HP-03] [Tier C - Integration] Worker-slot sync_window_title skips -slot-N checkouts and run_external_review restores benign window.title edits
Given a tracked ".vscode/settings.json" containing {"editor.formatOnSave": true, "window.title": "Original"} in both a "-slot-1" pool worktree and an epic review worktree
When resume_context.py::sync_window_title() runs against the "-slot-1" worktree and a fake review CLI mutates only "window.title" to "Updated By Hook" during run_external_review.py
Then the "-slot-1/.vscode/settings.json" file remains byte-for-byte unchanged
And run_external_review.py restores ".vscode/settings.json" to exact before_vscode_settings bytes, records round status "completed" with verdict "PASS", and leaves "git status --porcelain -uno" empty

Scenario: [GFHS-HP-04] [Tier C - Integration] verify_polyglot_registry writes code_tree_sha and lifecycle_runner skips redundant Gate 4 on AUTO_PASS_CLEAN
Given a git repository where verify_polyglot_registry.py --profile epic --execute passed on SHA_1 (writing gate4_receipt.json with repository_sha, verified_code_sha, and code_tree_sha)
When lifecycle_runner.py::step_cross_model_review() commits only ".devtool/epic/<slug>/review_results.md" at SHA_2 with triage action "AUTO_PASS_CLEAN"
Then step_cross_model_review() verifies review_results.md and audit_epic.py, re-binds gate4_receipt.json repository_sha to SHA_2 (preserving verified_code_sha=SHA_1), invokes run_gate4() 0 additional times, and transitions state to "awaiting_finish"

Scenario: [GFHS-HP-05] [Tier C - Integration] Lifecycle skills synchronize fast-path and noop rules, register verify.sh Section 28, and pass caps and reachability
Given updated skill documents ("quality_check", "dev-implementation", "cross-model-review", "finishing-a-development-branch", "dev-lifecycle") and "scripts/verify.sh"
When check_document.py, test_lifecycle_document_contract.py, word/byte cap assertions, verify.sh §8 reachability, and confidentiality scans execute
Then "_host_heavy_semaphore.py" is reachable from tracked documentation, contradictory "After every fix a fresh gate4-verifier reruns Gate 4 in full" prose is absent from cross-model-review/SKILL.md, dev-lifecycle/SKILL.md stays <= 2500 words, and all 4 GFHS test suites are registered under Section 28 of scripts/verify.sh
```

## Dimension 2 Edge Cases and Boundary Conditions

```gherkin
Scenario: [GFHS-EC-01] [Tier C - Integration] D3NEXUS_HEAVY_QUALITY_SLOTS=0 disables locking and REAL_HOME unifies lock directory across isolated profile HOME paths
Given two processes with distinct HOME="/tmp/p1" and HOME="/tmp/p2" sharing REAL_HOME="/tmp/shared_host" (and no D3NEXUS_LOCK_DIR override)
When resolve_lock_dir() and resolve_heavy_slot_count() evaluate both environments and D3NEXUS_HEAVY_QUALITY_SLOTS="0"
Then both profile processes resolve the identical lock path "/tmp/shared_host/.d3nexus/locks", and D3NEXUS_HEAVY_QUALITY_SLOTS="0" resolves slot_count=0 yielding slot_index=None with 0 lock files opened

Scenario: [GFHS-EC-02] [Tier C - Integration] estimate_heartbeat preserves legacy linear behavior for flat --tasks-count callers and batches odd task counts cleanly
Given a 3-task Wave 1 epic with task costs [45s, 35s, 30s] under parallel_slots=2 and a standalone flat call estimate_workload(tasks_count=2, files_count=8) without epic_dir
When estimate_workload() evaluates both inputs
Then the 3-task wave estimates 5 + max(45, 35) + max(30) = 80 seconds, while the flat call without epic_dir preserves backward-compatible parallel_slots=1 returning 5 + 2*25 + 8*5 = 95 seconds

Scenario: [GFHS-EC-03] [Tier C - Integration] run_external_review unlinks newly created window.title-only .vscode/settings.json when absent before review
Given a clean git repository where ".vscode/settings.json" does not exist prior to launching run_external_review.py
When a concurrent hook creates ".vscode/settings.json" containing solely {"window.title": "Transient Title"} during the review CLI execution
Then restore_benign_vscode_window_title() unlinks ".vscode/settings.json" (and removes the empty ".vscode" directory), reports 0 tree_changes, and keeps the review round status "completed"

Scenario: [GFHS-EC-04] [Tier C - Integration] Multi-commit .devtool and docs chain re-binds idempotently while preserving original verified_code_sha
Given a valid gate4_receipt.json written at SHA_1 with verified_code_sha=SHA_1
When commit SHA_2 modifies ".devtool/epic/demo/review_results.md" and commit SHA_3 modifies "docs/architecture/notes.md", and --rebind-if-code-unchanged runs at SHA_2 and again at SHA_3
Then both re-bind calls exit 0, setting repository_sha=SHA_3 and rebound_from_sha=SHA_2 while keeping verified_code_sha=SHA_1 and the original code_tree_sha intact
```

## Dimension 3 State Transitions and Idempotency

```gherkin
Scenario: [GFHS-ST-01] [Tier C - Integration] Non-window.title key or JSON scalar-type mutation in .vscode/settings.json is never overwritten and discards the review round
Given a tracked ".vscode/settings.json" containing {"editor.tabSize": 1, "window.title": "Original"}
When a rogue review subprocess modifies ".vscode/settings.json" to either {"editor.tabSize": 4, "window.title": "Updated"} or {"editor.tabSize": true, "window.title": "Updated"} (int-to-bool type change)
Then in both cases run_external_review.py does NOT overwrite the modified ".vscode/settings.json", records round status containing "discarded: tree modified (.vscode/settings.json)", and leaves the dirty file visible to git status

Scenario: [GFHS-ST-02] [Tier C - Integration] Source-file fix during Cross-Model Review invalidates code-tree equivalence and forces a full Gate 4 run
Given a passing gate4_receipt.json at SHA_1 followed by a review-fixer commit SHA_2 modifying "src/app.py" and ".devtool/epic/demo/review_results.md"
When verify_polyglot_registry.py --rebind-if-code-unchanged and lifecycle_runner.py evaluate SHA_2
Then --rebind-if-code-unchanged exits 1 with status "REBIND_INELIGIBLE" without mutating gate4_receipt.json, and lifecycle_runner.py executes full run_gate4() once on SHA_2

Scenario: [GFHS-ST-03] [Tier C - Integration] Benign window.title mutation during review restores clean working tree so immediate Unit 1 receipt re-bind succeeds
Given a repository with a tracked ".vscode/settings.json" and a valid gate4_receipt.json at SHA_1
When run_external_review.py runs a PASS round during which a background hook rewrites "window.title" in ".vscode/settings.json", commits ".devtool/epic/demo/review_results.md" at SHA_2, and verify_polyglot_registry.py --rebind-if-code-unchanged runs immediately on SHA_2
Then ".vscode/settings.json" matches before_vscode_settings byte-for-byte, "git status --porcelain -uall" is empty, and --rebind-if-code-unchanged exits 0 updating gate4_receipt.json repository_sha to SHA_2

Scenario: [GFHS-ST-04] [Tier C - Integration] Queued polyglot provider refreshes quality_active.json heartbeat while waiting for a busy host heavy slot
Given slot_count=1 where heavy_quality_slot_1.lock is held by an external process for 0.60 seconds and heartbeat_interval=0.15 seconds
When verify_polyglot_registry.py executes a heavy "test" capability on a synthetic provider manifest
Then coordinator heartbeats update quality_active.json at least once with waiting_for_host_slot=True before the lock releases, and the capability subsequently acquires slot 1 and completes with status "PASS"
```

## Dimension 4 Architecture Isolation and Zero-Bloat Boundaries

```gherkin
Scenario: [GFHS-AR-01] [Tier C - Integration] _host_heavy_semaphore maintains 100% Python 3 stdlib purity and zero upward lifecycle imports
Given "skills/quality_check/resources/scripts/_host_heavy_semaphore.py"
When its AST imports are inspected and the module is imported in a clean Python 3 environment
Then 100% of imported modules belong to the Python 3 standard library and it imports neither verify_polyglot_registry, validate_web_quality, check_task_contract, nor lifecycle_runner

Scenario: [GFHS-AR-02] [Tier C - Integration] validate_web_quality shares the host flock pool across peer processes while nested child executions avoid self-deadlock at K=1
Given slot_count=1 in a shared D3NEXUS_LOCK_DIR
When peer verify_polyglot_registry.py and validate_web_quality.run_capabilities() processes contend concurrently, AND an outer verify_polyglot_registry.py (host_heavy_concurrency=1) spawns a "test" subprocess that invokes a nested heavy provider inheriting D3NEXUS_HEAVY_SLOT_HELD="1"
Then peer processes serialize strictly without overlapping in the critical section, while the nested child provider reuses the outer held slot and completes in under 2.0 seconds without deadlocking

Scenario: [GFHS-AR-03] [Tier C - Integration] Tracked repository files contain zero personal path leaks and preserve all lifecycle and governance document contracts
Given all modified skill, rule, reference, schema, script, and test files in the repository
When scanned against PERSONAL_LEAK_PATTERNS ("/Users/<name>", "<profile_homes>/<name>", author handle), scripts/test_lifecycle_document_contract.py, tests/test_fpg_governance_text.py, and tests/test_trc_reviewer_briefs_and_governance.py
Then 0 personal-path matches are found and 100% of lifecycle and governance document contract assertions pass
```

## Dimension 5 Fault Resilience and Fail-Closed Contract Guards

```gherkin
Scenario: [GFHS-FR-01] [Tier C - Integration] Lock-infrastructure open/mkdir failure degrades gracefully with stderr warning while normal flock contention continues polling
Given a lock path blocked by an unopenable path (non-directory file or read-only directory) versus a valid lock file held by another process returning EAGAIN/BlockingIOError
When acquire_heavy_capability_slot executes against both cases
Then the lock-infrastructure open/mkdir error emits one warning to stderr and yields slot_index=None allowing the capability to pass, whereas normal flock EAGAIN/BlockingIOError contention never falls back unlocked and polls until the holder releases

Scenario: [GFHS-FR-02] [Tier C - Integration] Aborted waiter raises HeavySlotAbortedError within 0.50 seconds without triggering unlocked OSError fallback
Given slot_count=1 where heavy_quality_slot_1.lock is held indefinitely by another process
When a waiting caller sets is_aborted() to True after 0.15 seconds
Then acquire_heavy_capability_slot raises HeavySlotAbortedError (not OSError) within 0.50 seconds without running the guarded body unlocked or corrupting the external holder's lock

Scenario: [GFHS-FR-03] [Tier C - Integration] Validator rejects negative or boolean host_heavy_concurrency and malformed heavy_capabilities
Given a check_quality.json with "host_heavy_concurrency": -1 (or true) and a provider manifest with "heavy_capabilities": ["../bad"]
When validate_quality_contract.py and validate_additive_provider_fields() run
Then both fail closed with status "BLOCKED" and finding codes "invalid_host_heavy_concurrency" and "invalid_heavy_capabilities" respectively

Scenario: [GFHS-FR-04] [Tier C - Integration] --rebind-if-code-unchanged fails closed on dirty tracked files, non-ignored untracked test files, base_ref mismatch, or corrupt receipt
Given a repository with a passing gate4_receipt.json at SHA_1 and a ".devtool/epic/demo/review_results.md" commit at SHA_2
When --rebind-if-code-unchanged runs with either (a) an uncommitted edit to a tracked file, (b) an untracked "tests/test_rogue.py" file, (c) a mismatched --base-ref, or (d) corrupt JSON in gate4_receipt.json
Then all four invocations exit 1 without mutating a valid receipt or forging a PASS verdict
```

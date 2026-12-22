# Tier C Provenance, Done-Gate Integrity & Shift-Left Replay Hardening — BDD Scenarios

## Table of Contents

- [Happy Path Scenarios (HP)](#happy-path-scenarios-hp)
- [Edge Case Scenarios (EC)](#edge-case-scenarios-ec)
- [State Transition Scenarios (ST)](#state-transition-scenarios-st)
- [Adversarial & Security Scenarios (AR)](#adversarial--security-scenarios-ar)
- [Failure & Recovery Scenarios (FR)](#failure--recovery-scenarios-fr)

---

## Happy Path Scenarios (HP)

```gherkin
Scenario: [TPDR-HP-01] [Tier C - Integration] Design check validates Tier C provenance across Python, Dart, and Rust nextest stems without mutating live state
Given a temporary git repository with tasks covering "[Tier C - Integration]" scenarios using "tests/test_flow_integration.py", "test/integration/flow_integration_test.dart", and "cargo nextest run -p crate_a --test flow_integration", and a pre-run snapshot of checkout ".devtool/state/" excluding "quality_active.json", ".quality_active.lock", "*.lock", "*.tmp", and ".tmp-*"
When "check_task_contract.py --design" executes on the temporary repository
Then the validator exits 0 with 0 problems after running "result_reports.is_valid_integration_provenance" on every derived classname, and the post-run ".devtool/state/" snapshot matches the pre-run snapshot byte-for-byte

Scenario: [TPDR-HP-02] [Tier C - Integration] Done gate accepts .devtool/-only ancestor commits on code tasks and (derived) Evidence files on RED: n/a measurement-only tasks
Given a temporary git repository with (a) a code-changing task recording RED, landing a ".devtool/"-only contract-amendment commit, editing code, and running verify, and (b) a "RED: n/a" measurement-only task declaring a MEASURE row, primary Evidence file ".devtool/epic/demo/evidence/raw.json", and derived Evidence file ".devtool/epic/demo/evidence/summary.md (derived)"
When "run_task_checks.py" ("red", "measure", "verify", "status") and "audit_epic.py" execute on (a) and (b)
Then "evaluate_done_gate" returns 0 problems for both: (a) passes Condition 5 across the ".devtool/"-only ancestor commit, and (b) passes Condition 4 with "patch_id is None", Condition 8 binding "raw.json" to measure and "summary.md" to verify, and "audit_epic.py" cleanly

Scenario: [TPDR-HP-03] [Tier C - Integration] package_epic --revise preserves Stage 3 heartbeat, --check-only validates without writes, and mirror links keep paragraph-scoped inline code intact
Given a temporary git repository with an active Stage 3 epic heartbeat ("Stage 3: Executing Wave 1") and a completed task containing an unmatched backtick in paragraph 1 and inline code "`routers[action](call)`" in paragraph 2
When "package_epic.py --check-only", "package_epic.py --revise --reason 'SE-01'", and "sync_task_status.py render" execute
Then "--check-only" exits 0 without modifying "handoff.md", "--revise" preserves "Stage 3: Executing Wave 1" in the heartbeat, and the rendered mirror keeps "`routers[action](call)`" verbatim

Scenario: [TPDR-HP-04] [Tier C - Integration] resolve_task_quality_plan relativizes out-of-wrapper paths and emits contract_map, pr_impact, source-audit, and security shift-left guidance
Given a temporary git repository with ".agents/quality/python-quality.json" using "uv --directory apps/worker", ".agents/contract_map.json", a "pr_impact" lockstep rule, "anti_stub", "license", and "security" capabilities, and a task touching "scripts/quality/tool.py"
When "resolve_task_quality_plan.py" resolves the task's Allowed files
Then out-of-wrapper paths are rewritten as "../../scripts/quality/tool.py" via "posixpath.relpath", and the resolved plan emits task-scoped "security", source-audit, "contract_map", and "pr_impact" entries

Scenario: [TPDR-HP-05] [Tier C - Integration] replay_task_text executes Run: directives between RED and GREEN and writes a SHA-bound replay_proof.json
Given a temporary git repository with a command-driven task declaring a "Run:" fenced bash block that generates a tracked output file after RED and before GREEN
When "replay_task_text.py --run-rows" and "check_epic_readiness.py --replay" execute
Then the "Run:" command executes after RED and before GREEN, both commands exit 0, and ".devtool/epic/demo/replay_proof.json" records the current HEAD "base_commit" and task list

Scenario: [TPDR-HP-06] [Tier C - Integration] scripts/verify.sh Section 60 registers all six TPDR integration suites and runs E2E acceptance cleanly
Given the repository "scripts/verify.sh" with Section "60" containing all six "tests/test_tpdr_*_integration.py" suites
When Section "60" entries are parsed and verified against files on disk
Then every registered Section "60" suite path exists, carries a unique TPDR integration filename, and executes cleanly under pytest
```

---

## Edge Case Scenarios (EC)

```gherkin
Scenario: [TPDR-EC-01] [Tier C - Integration] Multi-crate Rust nextest -p warning and Tier A unit result-proven finalize-slot acceptance
Given a temporary git repository with (a) a Rust task whose "HLD Integration results" passes "-p crate_a -p crate_b" with only one "--test" binary stem, and (b) a task covering a "[Tier A - Unit]" scenario tested in-source outside "Integration test roots" whose TIER-C JUnit report recorded PASS
When "check_task_contract.py --design" evaluates (a) and "manage_worker_pool.py" "_run_finalize_mechanical_gates" evaluates (b)
Then (a) emits a multi-crate "--test" coverage warning and (b) passes finalize-slot because the declared TIER-C result report proves the "[Tier A - Unit]" scenario

Scenario: [TPDR-EC-02] [Tier C - Integration] Same-epic (new) test file is exempted from SCOPE (amend) while pre-epic tracked tests remain locked
Given a temporary git repository with a pre-epic tracked test "tests/test_legacy.py" and an epic where Task 01 created "tests/test_epic_shared.py" "(new)" and Task 02 lists "tests/test_epic_shared.py" in Allowed files without "(amend)"
When "run_task_checks.py verify" runs Task 02 after modifying "tests/test_epic_shared.py" only, and then after modifying "tests/test_legacy.py" without "(amend)"
Then modifying "tests/test_epic_shared.py" passes SCOPE with 0 violations, while modifying "tests/test_legacy.py" fails SCOPE with "existing test modified without (amend): tests/test_legacy.py"

Scenario: [TPDR-EC-03] [Tier C - Integration] Done tasks are exempted from check_surgical_anchors and dart analyze whole-package dir triggers a gitignored-codegen warning
Given a temporary git repository with (a) a completed ("status: done") task touching a 250-line file without line anchors under "--allow-existing-done-new", and (b) an active Flutter task touching 2 files under "packages/core/lib/" with gitignored "packages/core/lib/generated/translations.g.dart" while running "fvm dart analyze packages/core/lib"
When "check_task_contract.py --design --allow-existing-done-new" executes
Then task (a) passes with 0 anchor errors and task (b) emits a warning recommending file-scoped "dart analyze" arguments

Scenario: [TPDR-EC-04] [Tier C - Integration] Pre-Review Gate runs fast static epic-only capabilities by default and executes unfiltered downstream test targets for changed source files
Given a temporary git repository with a valid ".agents/quality/python-quality.json" (passing "validate_python_quality.py") declaring a top-level "run_before_review" fast static capability only in the "epic" profile and a changed source module "src/auth/cancel.py" covered by "tests/test_cancel_rbac.py" containing a failing test outside any narrow "-k" filter
When "verify_polyglot_registry.py --profile pr --execute" runs without extra flags
Then the fast static "epic"-only capability executes during the default "pr" Pre-Review run, "discover_downstream_test_targets" executes "tests/test_cancel_rbac.py" unfiltered as a synthetic Pre-Review step, and the aggregated Pre-Review verdict is "FAIL" naming the failing downstream test

Scenario: [TPDR-EC-05] [Tier C - Integration] replay_epic_in_worktree classifies missing-toolchain BLOCKED rows as R8 SKIP (environment) and supports --replay-worktree
Given a temporary git repository whose TIER-B row fails with missing toolchain ("exit 2" / "command not found") inside an unbootstrapped temporary worktree and a pre-bootstrapped worktree passed via "--replay-worktree"
When "check_epic_readiness.py --replay" runs without bootstrap and then with "--replay-worktree"
Then the unbootstrapped run reports "R8 SKIP (environment)" instead of "R8 FAIL", and the "--replay-worktree" run executes inside the supplied worktree without deleting it

Scenario: [TPDR-EC-06] [Tier C - Integration] E2E cross-track check verifies replay_proof.json staleness warning when base commit advances on an Allowed file
Given a temporary git repository with a packaged epic holding "replay_proof.json" bound to commit C1 and a subsequent commit C2 modifying a file listed in Task 01's Allowed files
When "package_epic.py --check-only" runs at commit C2
Then packaging warns that "replay_proof.json" is stale for the modified Allowed file and prompts a fresh replay on C2
```

---

## State Transition Scenarios (ST)

```gherkin
Scenario: [TPDR-ST-01] [Tier C - Integration] Device-bound Tier C2 Needs heuristic inspects RED, GREEN, REGRESSION, and TIER-C rows against recognized runtime tokens
Given tasks whose RED and TIER-C rows run "fvm flutter test integration_test/app_test.dart" with (a) "Needs: SHARE_TEST_DOMAIN" (non-device env var) and (b) "Needs: FLUTTER_DEVICE" (recognized device token)
When "TierCTaxonomy.check_tier_c_rows" evaluates both tasks
Then (a) flags a problem on the RED row and a warning on the TIER-C row because "SHARE_TEST_DOMAIN" is not a recognized device/runtime token, while (b) passes with 0 problems and 0 warnings

Scenario: [TPDR-ST-02] [Tier C - Integration] run_task_checks verify preserves rerun_after_failure across repeated passing reruns and attaches slot diagnostics
Given a temporary git repository with "D3NEXUS_SLOT=1" set in the environment and a task whose REGRESSION row fails on attempt 1, passes on attempt 2, and passes again on attempt 3
When "run_task_checks.py verify" completes attempts 2 and 3
Then "evidence/<task_id>.json" preserves "rerun_after_failure": true and the prior failed row ID across both passing reruns (resetting only on a fresh RED run) and attaches the active slot serialization diagnostic

Scenario: [TPDR-ST-03] [Tier C - Integration] Mid-Stage-3 amendment passes readiness --post-design without rewinding Stage 3, while default R1 readiness and packaging reject unowned contract_map and pr_impact triggers
Given a temporary git repository with (a) Task 01 "status: done", Task 02 "status: todo" amended with a new scenario, and an active Stage 3 heartbeat, and (b) a second epic touching ".agents/contract_map.json" and "pr_impact" lockstep triggers without an ack carrier or counterpart path
When "package_epic.py --revise --reason 'Mid-Stage-3 amendment'" runs on (a) and default "check_epic_readiness.py" + "package_epic.py --check-only" run on (b)
Then (a) passes "--post-design" and preserves the Stage 3 heartbeat atomically, while (b) fails unconditional R1 readiness and packaging without requiring "--baseline"

Scenario: [TPDR-ST-04] [Tier C - Integration] resolve_task_quality_plan surfaces contract_map.json domain hits and pr_impact lockstep counterparts for planned Allowed files
Given a temporary git repository with ".agents/contract_map.json" mapping "src/api/**" and a "pr_impact" lockstep rule pairing "apps/bindings-wasm/src/**" with "apps/web-app/src/wasm/**"
When "resolve_task_quality_plan.py" resolves planned Allowed files touching "src/api/routes.py" and "apps/bindings-wasm/src/lib.rs"
Then the resolved plan reports both the matched "contract_map.json" domain requiring an ack/waiver carrier and the unmatched "pr_impact" lockstep counterpart "apps/web-app/src/wasm/**"

Scenario: [TPDR-ST-05] [Tier C - Integration] Standalone replay_task_text --run-rows exits 3 with SKIPPED summary while check_epic_readiness --replay maps it to R8 SKIP exit 0
Given a temporary git repository with a command-driven task containing zero literal patch directives and zero "Run:" directives
When "replay_task_text.py --run-rows" runs directly and then "check_epic_readiness.py --replay" runs on the same epic
Then standalone "replay_task_text.py --run-rows" prints "SKIPPED:" and exits 3, while "check_epic_readiness.py --replay" emits "R8 SKIP" and exits 0

Scenario: [TPDR-ST-06] [Tier C - Integration] End-to-end Stage 2-to-Stage-3 transition verifies provenance, C2 Needs, Condition 5 amendment, and replay proof together
Given a temporary git repository simulating a two-task epic from Stage 2 readiness through packaging, RED recording, a ".devtool/"-only amendment commit, verify, and finalize-slot
When the full lifecycle script chain executes
Then every gate transitions cleanly to PASS with 0 false-positive blocks
```

---

## Adversarial & Security Scenarios (AR)

```gherkin
Scenario: [TPDR-AR-01] [Tier C - Integration] finalize-slot security scan blocks a fake credential literal in the slot diff before merge commit
Given a temporary git repository with a quality manifest declaring a "security" capability that rejects "sk-live-" literals and a worker slot diff adding "API_KEY = 'sk-live-1234567890'" inside a unit test
When "manage_worker_pool.py" "_run_finalize_mechanical_gates" runs before merging the slot
Then finalize-slot rejects the slot with "MECHANICAL_GATE_FAILED" naming the security violation before any merge commit enters branch history

Scenario: [TPDR-AR-02] [Tier C - Integration] Condition 5 rejects non-.devtool/ commits, edit-plus-revert pairs, merge commits, or >20 commits between red.head and verify.head
Given a temporary git repository with a recorded RED run at commit C1 and subsequent histories containing (a) a commit modifying "src/app.py", (b) a commit modifying "src/app.py" followed by a revert commit so endpoint diff is empty, and (c) a merge commit between C1 and verify.head
When "task_contract.evaluate_done_gate" evaluates each history
Then Condition 5 fails closed on all three with "red and verify were recorded on different commits"

Scenario: [TPDR-AR-03] [Tier C - Integration] package_epic --check-only rejects wrapped errata headings and refuses to mutate handoff.md
Given a temporary git repository whose HLD contains a malformed multi-line wrapped Spec Errata bold heading
When "package_epic.py --check-only" runs
Then it exits non-zero reporting the malformed errata heading and leaves "handoff.md" untouched on disk

Scenario: [TPDR-AR-04] [Tier C - Integration] Out-of-wrapper relpath never escapes repository root or corrupts in-wrapper targets
Given a temporary git repository with wrapper "--directory apps/align-worker" and Allowed files mixing in-wrapper "apps/align-worker/src/core.py" and sibling "scripts/quality/check.py"
When "resolve_task_quality_plan._rewrite_for_wrapper_dir" and "check_task_contract._resolve_target_with_wrapper_dir" round-trip both paths
Then "apps/align-worker/src/core.py" rewrites to "src/core.py", "scripts/quality/check.py" rewrites to "../../scripts/quality/check.py", and both normalize back to their exact repo-relative paths

Scenario: [TPDR-AR-05] [Tier C - Integration] Replay engine rejects an exit-0 Run: directive writing outside Allowed files and cleans up temporary worktrees on non-zero failures
Given a temporary git repository with (a) a task whose exit-0 "Run:" directive creates an undeclared file outside Allowed files (including inside "--replay-worktree"), and (b) a task whose "Run:" directive exits non-zero inside "replay_epic_in_worktree"
When "replay_task" and "replay_epic_in_worktree" execute on (a) and (b)
Then (a) fails closed reporting the out-of-scope write, and (b) returns a non-zero exit code while removing the temporary detached git worktree cleanly

Scenario: [TPDR-AR-06] [Tier C - Integration] Protected kit files (.vscode/settings.json and quota_dashboard.html) remain untouched across all TPDR verification suites
Given the active repository checkout with baseline hashes of ".vscode/settings.json" and "skills/check-quota/resources/dashboard/quota_dashboard.html"
When the TPDR E2E acceptance suite executes
Then neither protected file is modified and no "*.vi.md" file is created or read
```

---

## Failure & Recovery Scenarios (FR)

```gherkin
Scenario: [TPDR-FR-01] [Tier C - Integration] Design gate rejects Tier C test paths lacking integration tokens and check_bdd_traceability rejects duplicate scenario IDs
Given a temporary git repository with (a) a Tier C task naming "tests/test_vint_proof_workspace.py" (no integration token), (b) a Rust Tier C task naming "--test video_bdd" (no integration token), and (c) a JUnit XML report tagging "[TPDR-HP-01]" on two separate test cases
When "check_task_contract.py --design" evaluates (a) and (b) and "check_bdd_traceability.py tests --results" evaluates (c)
Then (a) and (b) both exit 1 naming the invalid integration provenance classname, and (c) exits 1 reporting the duplicate scenario ID

Scenario: [TPDR-FR-02] [Tier C - Integration] Design check flags MEASURE rows reading unwritten Evidence files and Condition 8 rejects missing or mismatched Evidence files
Given a temporary git repository with (a) a task whose MEASURE row reads an Evidence file not written by an earlier row and not tracked at HEAD, and (b) a task whose "(derived)" Evidence file is missing at status time
When "check_task_contract.py --design" evaluates (a) and "evaluate_done_gate" evaluates (b)
Then (a) flags the unwritten MEASURE input and (b) fails Condition 8 naming the missing derived Evidence file

Scenario: [TPDR-FR-03] [Tier C - Integration] Mirror link rewriter recovers cleanly from unmatched backticks without failing R2 mirror parity
Given a temporary git repository with a task file containing an odd number of backticks in one paragraph followed by a code span "`routers[action](call)`" in the next paragraph
When "sync_task_status.py render" writes the mirror and "check_epic_readiness.py" checks R2 mirror parity
Then R2 passes with 0 findings and the mirror file matches the canonical task text after prefix normalization

Scenario: [TPDR-FR-04] [Tier C - Integration] Pre-Review Gate fails fast when a fast static epic-only capability fails so fixes land before Cross-Model Review
Given a temporary git repository where a fast static "epic"-only capability listed in top-level "run_before_review" exits 1
When "verify_polyglot_registry.py --profile pr --execute" executes without extra flags
Then the aggregated Pre-Review verdict is "FAIL" naming the failing fast static capability before external review starts

Scenario: [TPDR-FR-05] [Tier C - Integration] Unbootstrapped replay failure recovers cleanly when re-run with --replay-worktree on a bootstrapped checkout
Given a temporary git repository where bare "replay_epic_in_worktree" reports "R8 SKIP (environment)" due to a missing local binary
When the author supplies a bootstrapped worktree via "--replay-worktree <path>"
Then every task row executes and passes, updating "replay_proof.json" with the current HEAD commit

Scenario: [TPDR-FR-06] [Tier C - Integration] Full TPDR readiness gate passes with 0 FAIL and 30/30 BDD scenarios covered across all 6 tasks
Given the complete "tierc_provenance_done_gate_and_shift_left_replay" epic directory with HLD, 30 BDD scenarios, and 6 task contracts
When "check_bdd_traceability.py plan" and "check_epic_readiness.py" execute
Then traceability reports "30/30 covered — PASS" and readiness reports "0 FAIL"
```

# BDD Scenarios: Verification and Gate Ledger Hardening

- **Epic**: `verification_and_ledger_hardening`
- **Prefix**: `VLH`
- **Dimensions**: Happy Path (`HP`), Edge Cases (`EC`), State Transitions (`ST`), Architecture and Isolation (`AR`), Fault Resilience (`FR`)

Every scenario runs inside a hermetic pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null` and `HOME` and `REAL_HOME` pointing into `tmp_path` (except read-only assertions over tracked kit documentation and `scripts/verify.sh`).

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience Scenarios (FR)](#5-fault-resilience-scenarios-fr)

---

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [VLH-HP-01] [Tier C - Integration] Nested and root build files stay in kept_paths under built-in proof_keep_globs
Given a git repository whose base commit on "main" tracks "crate/.cargo/config.toml", ".cargo/config.toml", "android/gradle/libs.versions.toml", "gradle/libs.versions.toml", "ios/Runner.xcodeproj/project.pbxproj", "Runner.xcodeproj/project.pbxproj" and "src/app.py"
And a feature commit at HEAD modifies all seven files without custom ".agents/quality/*-quality.json" overrides
When "proof_revert.compute_revert_set" runs for the repository and base ref "main"
Then "plan.revert_paths" equals ("src/app.py",)
And "plan.kept_paths" contains "crate/.cargo/config.toml", ".cargo/config.toml", "android/gradle/libs.versions.toml", "gradle/libs.versions.toml", "ios/Runner.xcodeproj/project.pbxproj" and "Runner.xcodeproj/project.pbxproj"

Scenario: [VLH-HP-02] [Tier C - Integration] Wholly untracked build/quality and build/reviews files do not block external review admission
Given a git repository with no ".gitignore" file and no tracked files under "build/"
And untracked files exist at "build/quality/gate4_receipt.json", "build/quality/epic_audit.json", "build/reviews/round1.raw.log" and ".devtool/logs/dispatch.log"
When "run_external_review.status_lines" and "run_external_review.blocking_changes" run for the repository
Then "status_lines" returns []
And "blocking_changes" returns []

Scenario: [VLH-HP-03] [Tier C - Integration] Rust proof measurement reports state exact empty-list, null-timeout, and withheld-path facts with anonymized workspace metadata
Given the tracked documents "docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md" and ".devtool/epic/verification_integrity/rust_proof_measurement.md"
When both documents are read and checked with "check_document.py"
Then "check_document.py" exits with code 0
And both documents contain the line "- **Measured repository**: a private Rust workspace" and neither contains "D3Nexus (a private Rust workspace)"
And "docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md" states that the report withholds "VINT_RUST_REPO" while stating "VINT_RUST_TEST_CMD" and the merge base from "VINT_RUST_BASE", that "revert_compiling" is "[]" when no revert run happened, and that "control_exit" and "revert_exit" are "null" when their run timed out

Scenario: [VLH-HP-04] [Tier C - Integration] All three gate ledger readers agree on UTC chronological ordering across Z, fractional +00:00, and +07:00 offsets
Given a git repository with an HLD ".devtool/epic/alpha/alpha.md" at Status "Packaged" (not landed) and an HLD ".devtool/epic/beta/beta.md" at Status "Packaged" (not landed)
And ".devtool/state/gate_ledger.jsonl" records Gate 4 approved for "alpha" at "2026-12-14T10:00:00Z" and Gate 4 REVOKED for "alpha" at "2026-12-14T10:00:00.500000+00:00"
And ".devtool/GATE_LEDGER.md" records Gate 4 REVOKED for "beta" at "2026-12-14T16:30:00+07:00" and Gate 4 approved for "beta" at "2026-12-14T10:00:00Z"
When "resume_context.check_gate_approval", "back_pressure.awaiting_epics", and "check_tasks.parse_gate_ledger_entries" evaluate the repository
Then "check_gate_approval(root, 'alpha', 4)" returns None and "check_gate_approval(root, 'beta', 4)" returns the entry at "2026-12-14T10:00:00Z"
And "back_pressure.awaiting_epics(root, exclude='demo')" returns ["beta"]
And the last Gate 4 entry for "alpha" in "check_tasks.parse_gate_ledger_entries(root)" has status "REVOKED" while the last Gate 4 entry for "beta" is the "2026-12-14T10:00:00Z" approval

Scenario: [VLH-HP-05] [Tier A - Unit] resolve_host_load_gate evaluates VERIFY_SH_ACTIVE=1 and PYTEST_CURRENT_TEST exemptions independently per signal
Given each hermetic environment marker {"VERIFY_SH_ACTIVE": "1"} and {"PYTEST_CURRENT_TEST": "tests/test_x.py::test_y (call)"}
When "_host_heavy_semaphore.resolve_host_load_gate" runs on the marker alone, on {**marker, "D3NEXUS_HOST_MEMORY_GATE": "4"}, and on {**marker, "D3NEXUS_HOST_LOAD_MAX": "1.25"}
Then for the marker alone it returns None
And for {**marker, "D3NEXUS_HOST_MEMORY_GATE": "4"} it returns a HostLoadGate with "max_load_ratio" equal to 0.0 and "memory_level" equal to 4
And for {**marker, "D3NEXUS_HOST_LOAD_MAX": "1.25"} it returns a HostLoadGate with "max_load_ratio" equal to 1.25 and "memory_level" equal to 0

Scenario: [VLH-HP-06] [Tier C - Integration] Fast-path Gate 4 rebinding succeeds when commits modify only critic_measurement.md, critic_review.json, and critic_design.json
Given a git repository with a certified Gate 4 receipt at commit SHA_1
And commit SHA_2 writes ".devtool/epic/demo/critic_design.json", ".devtool/epic/demo/critic_review.json" and ".devtool/epic/demo/critic_measurement.md" without touching any code or contract file
When "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref develop" runs at SHA_2
Then it exits with code 0 and prints JSON with "status" equal to "PASS", "rebound" equal to true, "repository_sha" equal to SHA_2, and "verified_code_sha" equal to SHA_1

Scenario: [VLH-HP-07] [Tier C - Integration] All seven VLH test suites are registered in Section 49 of scripts/verify.sh and static verification passes
Given the kit repository's "scripts/verify.sh" and the seven test files "tests/test_vlh_proof_keep_globs_integration.py", "tests/test_vlh_review_dirty_check_integration.py", "tests/test_vlh_rust_report_docs_integration.py", "tests/test_vlh_gate_ledger_utc_integration.py", "tests/test_vlh_host_gate_and_contract_warn_integration.py", "tests/test_vlh_rebind_critic_metadata_integration.py" and "tests/test_vlh_e2e_acceptance.py"
When "scripts/verify.sh" is parsed and "bash scripts/verify.sh --static-only --quiet" runs
Then every one of the seven suite paths appears exactly once in "SUITES" under section "49" with runner "pytest"
And "bash scripts/verify.sh --static-only --quiet" exits with code 0 and stdout contains "PASS — safe to publish"
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [VLH-EC-01] [Tier A - Unit] Custom manifest slash-containing proof_keep_globs without **/ remain root-anchored
Given the custom keep-glob tuple ("apps/web/package.json", "**/gradle/**", "Cargo.lock")
When "_stack_lifecycle_registry.is_proof_kept_path" evaluates "apps/web/package.json", "nested/apps/web/package.json", "gradle/wrapper/gradle-wrapper.properties", "mobile/android/gradle/wrapper/gradle-wrapper.properties" and "crates/core/Cargo.lock"
Then it returns True for "apps/web/package.json", "gradle/wrapper/gradle-wrapper.properties", "mobile/android/gradle/wrapper/gradle-wrapper.properties" and "crates/core/Cargo.lock"
And it returns False for "nested/apps/web/package.json"

Scenario: [VLH-EC-02] [Tier C - Integration] NUL-delimited status_lines preserves paths with spaces and quotes and checks both sides of staged renames
Given a git repository tracking "src/old_name.py" and ".vscode/settings.json"
When an untracked file "docs/my \"quoted\" notes.txt" is created and "git mv src/old_name.py build/quality/sneaky_moved.py" is staged
And "run_external_review.status_lines" runs for the repository
Then "status_lines" contains '?? docs/my "quoted" notes.txt'
And "status_lines" contains "R  src/old_name.py -> build/quality/sneaky_moved.py" because the rename origin "src/old_name.py" is not an exempt path

Scenario: [VLH-EC-03] [Tier A - Unit] parse_gate_timestamp_utc and gate_entry_utc_sort_key normalize offsets and order malformed timestamps deterministically
Given four gate entries with timestamps "2026-12-14T17:00:01+07:00", "2026-12-14T10:00:00Z", "not-a-timestamp", and "2026-12-14T10:00:00.250000+00:00"
When the entries are sorted with "resume_context.gate_entry_utc_sort_key"
Then the sorted timestamps appear in the exact order ["2026-12-14T10:00:00Z", "2026-12-14T10:00:00.250000+00:00", "2026-12-14T17:00:01+07:00", "not-a-timestamp"]
And "resume_context.parse_gate_timestamp_utc(None)" and "resume_context.parse_gate_timestamp_utc('')" both return None

Scenario: [VLH-EC-04] [Tier C - Integration] check_task_contract.py --design and check_epic_readiness.py warn on RED, GREEN, and REGRESSION rows invoking full scripts/verify.sh
Given a temporary design repository whose task "task_01_alpha.md" includes a REGRESSION row running "bash scripts/verify.sh --quiet" and whose task "task_02_beta.md" includes a REGRESSION row running "python3 -m pytest -q tests/test_full_verify_spawn.py" where "tests/test_full_verify_spawn.py" calls subprocess.run(["bash", "scripts/verify.sh", "--full"])
When "check_task_contract.py --design" and "check_epic_readiness.py demo" run on the repository
Then "check_task_contract.py --design" exits with code 0 and stderr contains warnings for both "task_01_alpha:V3" and "task_02_beta:V3" mentioning "scripts/verify.sh"
And "check_epic_readiness.py demo" exits with code 0 and stdout contains two "R1 WARN check_task_contract.py --design: warning:" lines and ends with "Result: 0 FAIL, 2 WARN — PASS"

Scenario: [VLH-EC-05] [Tier C - Integration] check_task_contract.py --design emits zero verify.sh warnings for --static-only, VERIFY_SH_ACTIVE=1, TIER-B rows, or read-only text assertions
Given a temporary design repository whose tasks run "bash scripts/verify.sh --static-only --quiet" in REGRESSION, "env VERIFY_SH_ACTIVE=1 python3 -m pytest -q tests/test_full_verify_spawn.py" in REGRESSION, "bash scripts/verify.sh --quiet" in TIER-B, and "python3 -m pytest -q tests/test_reads_verify_text.py" where "tests/test_reads_verify_text.py" only calls Path("scripts/verify.sh").read_text()
When "check_task_contract.py --design --json" runs on those tasks
Then it exits with code 0 and every entry in payload["warnings"] contains no "scripts/verify.sh" warning

Scenario: [VLH-EC-06] [Tier A - Unit] _is_rebind_allowed_metadata_path allows depth-4 critic files and rejects traversal, nested subpaths, and contract files
Given the loaded "verify_polyglot_registry" module
When "_is_rebind_allowed_metadata_path" evaluates ".devtool/epic/demo/critic_measurement.md", ".devtool/epic/demo/critic_review.json", ".devtool/epic/demo/critic_design.json"
Then it returns True for all three paths
When it evaluates ".devtool/epic/demo/sub/critic_measurement.md", ".devtool/epic/../demo/critic_review.json", "/.devtool/epic/demo/critic_design.json", ".devtool/epic/demo/critic_notes.md", ".devtool/epic/demo/handoff.md" and ".devtool/epic/demo/2026-12-16-demo-design.md"
Then it returns False for every one of those six paths

Scenario: [VLH-EC-07] [Tier C - Integration] Cross-component pipeline keeps nested manifests on revert, admits untracked build/quality receipts, and rebinds critic_measurement.md
Given a git repository with no ".gitignore", a modified "android/gradle/libs.versions.toml" and "src/feature.py" since "develop", and a certified Gate 4 receipt in untracked "build/quality/gate4_receipt.json"
When "proof_revert.compute_revert_set" runs against "develop", "run_external_review.blocking_changes" runs on the working tree, and a new commit adding ".devtool/epic/demo/critic_measurement.md" is rebound with "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref develop"
Then "android/gradle/libs.versions.toml" is in "kept_paths" while "src/feature.py" is in "revert_paths"
And "blocking_changes" returns []
And "--rebind-if-code-unchanged" exits with code 0 and sets "rebound" to true
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [VLH-ST-01] [Tier C - Integration] scan_gate_ledger merges JSONL and Markdown in memory without creating disk state, while record_gate_approval hydrates on write
Given a git repository with ".devtool/GATE_LEDGER.md" containing Gate 1 for "demo" and an absent ".devtool/state" directory
When "resume_context.scan_gate_ledger(repo, 'demo')" runs
Then it returns 1 entry with gate equal to 1 and ".devtool/state" still does not exist on disk
When ".devtool/state/gate_ledger.jsonl" is created containing only Gate 2 for "demo" (without Gate 1) and "resume_context.scan_gate_ledger(repo, 'demo')" runs again
Then it returns 2 entries with gates [1, 2] in chronological order without modifying ".devtool/state/gate_ledger.jsonl"
When "resume_context.record_gate_approval" records Gate 3 for "demo"
Then ".devtool/state/gate_ledger.jsonl" on disk is hydrated and holds all 3 entries for gates 1, 2, and 3

Scenario: [VLH-ST-02] [Tier C - Integration] Heavy-slot queuing tests in test_gfhs_fast_path_and_runner.py pass under ambient D3NEXUS_HOST_LOAD_MAX and D3NEXUS_HOST_MEMORY_GATE pressure
Given an ambient environment with "D3NEXUS_HOST_LOAD_MAX=0.01", "D3NEXUS_HOST_MEMORY_GATE=2", and "D3NEXUS_HOST_LOAD_WAIT=1"
When "_run_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat" and "_run_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock" run inside a pytest tmp_path
Then both integration flows complete without TimeoutExpired or "host_busy" blockers and record strict slot serialization

Scenario: [VLH-ST-03] [Tier C - Integration] Consecutive metadata commits touching critic_measurement.md then GATE_LEDGER.md preserve original verified_code_sha
Given a git repository with a certified Gate 4 receipt at code commit SHA_1
When commit SHA_2 updates ".devtool/epic/demo/critic_measurement.md" and "--rebind-if-code-unchanged --base-ref develop" runs
And commit SHA_3 updates ".devtool/GATE_LEDGER.md" and "--rebind-if-code-unchanged --base-ref develop" runs again
Then both rebind runs exit with code 0
And the final receipt has "repository_sha" equal to SHA_3, "verified_code_sha" equal to SHA_1, and "rebound_from_sha" equal to SHA_2

Scenario: [VLH-ST-04] [Tier C - Integration] End-to-end gate ledger lifecycle across approval, +07:00 revocation, and read-only query keeps all three readers consistent
Given a git repository where Gate 4 for epic "alpha" (HLD Status "Packaged") is approved at "2026-12-15T10:00:00Z" in ".devtool/GATE_LEDGER.md"
And a later revocation entry for "alpha" Gate 4 at "2026-12-15T17:00:01+07:00" is recorded in ".devtool/state/gate_ledger.jsonl"
And ".devtool" and ".devtool/state" are chmodded read-only (0o555 / 0o444)
When "resume_context.py --check-gate 4 --epic alpha", "back_pressure.py --epic demo", and "check_tasks.parse_gate_ledger_entries" run
Then "resume_context.py --check-gate 4 --epic alpha" exits with code 1 (revoked) without PermissionError
And "back_pressure.py --epic demo" exits with code 0 and prints "awaiting=0" and "epics=none"
And the final Gate 4 row for "alpha" in "check_tasks.parse_gate_ledger_entries" has status "REVOKED"
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [VLH-AR-01] [Tier A - Unit] Epic test fixtures and git environment stay strictly isolated inside tmp_path
Given a temporary test directory "tmp_path"
When the VLH test fixture builder initializes a scratch git repository and state directory
Then the repository root and ".devtool/state" resolve strictly inside "tmp_path"
And the subprocess git environment sets "GIT_CONFIG_GLOBAL" to "/dev/null" and points "HOME" and "REAL_HOME" inside "tmp_path"

Scenario: [VLH-AR-02] [Tier C - Integration] Rust proof measurement evidence JSON remains untouched while measurement Markdown files pass check_document.py
Given the tracked file ".devtool/epic/verification_integrity/evidence/rust_proof_measure.json"
When "git status --porcelain -- .devtool/epic/verification_integrity/evidence/rust_proof_measure.json" runs and its JSON payload is parsed
Then git status output for the evidence JSON file is empty
And the evidence JSON still parses with "status" equal to "PROVEN" and "revert_set_size" equal to 103

Scenario: [VLH-AR-03] [Tier C - Integration] resume_context.py read-only modes succeed on a 0o555 and 0o444 read-only .devtool tree without PermissionError
Given a git repository with ".devtool/GATE_LEDGER.md" and ".devtool/state/gate_ledger.jsonl" holding Gate 1 and Gate 2 approvals for "demo"
And ".devtool/GATE_LEDGER.md" and ".devtool/state/gate_ledger.jsonl" have mode 0o444 while ".devtool/state" and ".devtool" have mode 0o555
When "resume_context.py --check-gate 2 --epic demo" and "resume_context.py --json --epic demo" run as subprocesses
Then both commands exit with code 0 and empty stderr
And "--check-gate 2" prints JSON with "gate" equal to 2 and "--json" prints JSON whose "gate_approvals" list has length 2

Scenario: [VLH-AR-04] [Tier C - Integration] Updated gate4-speed-guide.md and CHANGELOG.md pass document linting and state per-signal host-gate and nested keep-glob contracts
Given "skills/quality_check/references/gate4-speed-guide.md" and "CHANGELOG.md"
When "check_document.py" runs on both files and their text is inspected
Then "check_document.py" exits with code 0
And "gate4-speed-guide.md" documents that under "VERIFY_SH_ACTIVE=1" or pytest each of "D3NEXUS_HOST_LOAD_MAX" and "D3NEXUS_HOST_MEMORY_GATE" remains off unless that specific variable is set explicitly
And "CHANGELOG.md" mentions "**/.cargo/config.toml", "**/gradle/**", and "**/*.xcodeproj/**"

Scenario: [VLH-AR-05] [Tier C - Integration] Epic B backlog card task_04_drop_design_critic_fold_into_principal_review.md remains preserved in .devtool/features/
Given ".devtool/features/task_04_drop_design_critic_fold_into_principal_review.md"
When its YAML frontmatter is parsed
Then the file exists at ".devtool/features/task_04_drop_design_critic_fold_into_principal_review.md"
And its frontmatter has "status" equal to "backlog" and "epic" equal to "project_charter_backpressure_followups"
```

## 5. Fault Resilience Scenarios (FR)

```gherkin
Scenario: [VLH-FR-01] [Tier C - Integration] Non-exempt untracked files inside an un-ignored build/ directory fail closed in status_lines and blocking_changes
Given a git repository with no ".gitignore" file and no tracked files under "build/"
And untracked files exist at "build/quality/gate4_receipt.json", "build/reviews/round1.raw.log", and "build/rogue.txt"
When "run_external_review.status_lines" and "run_external_review.blocking_changes" run for the repository
Then "status_lines" returns ["?? build/rogue.txt"]
And "blocking_changes" returns ["?? build/rogue.txt"]

Scenario: [VLH-FR-02] [Tier C - Integration] back_pressure.py fails closed with exit code 2 and status=stop on unparsable timestamps in JSONL or GATE_LEDGER.md
Given a git repository with the oss charter and an HLD ".devtool/epic/alpha/alpha.md" at Status "Packaged" (not landed)
When ".devtool/state/gate_ledger.jsonl" holds a Gate 4 entry for "alpha" whose "timestamp" is "not-an-iso-date" and "scripts/back_pressure.py --epic demo" runs
Then it exits with code 2, stdout starts with "BACK_PRESSURE: status=stop", and stderr contains "timestamp"
When ".devtool/state/gate_ledger.jsonl" is removed and ".devtool/GATE_LEDGER.md" holds a Gate 4 row for "alpha" whose Timestamp cell is "2026-99-99" and "scripts/back_pressure.py --epic demo" runs
Then it exits with code 2, stdout starts with "BACK_PRESSURE: status=stop", and stderr contains "timestamp"

Scenario: [VLH-FR-03] [Tier C - Integration] _assert_verify_sh_passes surfaces FAIL suite lines ahead of truncated stdout tails and slot helpers reap child processes on error
Given a synthetic CompletedProcess with returncode 1 whose stdout has "  FAIL [§23] tests/test_broken_suite.py (1.20s)" followed by 60 trailing non-FAIL log lines
When "test_ohk_docs_and_acceptance._assert_verify_sh_passes" runs with VERIFY_SH_ACTIVE unset
Then it raises AssertionError whose message contains "FAIL [§23] tests/test_broken_suite.py" before the 40-line tail
And when a heavy-slot peer wait raises an exception mid-flight, the cleanup helper terminates and reaps spawned child Popen handles so "poll()" is non-None

Scenario: [VLH-FR-04] [Tier C - Integration] Fast-path Gate 4 rebinding rejects commits pairing critic_measurement.md with any modified contract or task file
Given a git repository with a certified Gate 4 receipt at commit SHA_1
And commit SHA_2 modifies both ".devtool/epic/demo/critic_measurement.md" and ".devtool/epic/demo/task_01_demo.md" (content change)
When "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref develop" runs at SHA_2
Then it exits with code 1 and prints JSON with "status" equal to "REBIND_INELIGIBLE", "rebound" equal to false, and "reason" containing ".devtool/epic/demo/task_01_demo.md"

Scenario: [VLH-FR-05] [Tier C - Integration] Combined fault guard rejects corrupt timestamps, rogue build files, and mixed contract rebind attempts simultaneously
Given a scratch git repository with the oss charter, an un-ignored "build/dist/bundle.js" alongside "build/quality/gate4_receipt.json", a corrupt Gate 4 timestamp in ".devtool/state/gate_ledger.jsonl", and a commit touching ".devtool/epic/demo/bdd_scenarios.md" after certification
When "run_external_review.blocking_changes", "scripts/back_pressure.py --epic demo", and "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref develop" each run
Then "blocking_changes" returns ["?? build/dist/bundle.js"]
And "scripts/back_pressure.py --epic demo" exits with code 2 and prints "status=stop"
And "verify_polyglot_registry.py --rebind-if-code-unchanged --base-ref develop" exits with code 1 and prints "REBIND_INELIGIBLE"
```

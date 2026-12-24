# Account-Block Safety, Visual Companion Stability, Document Linter Hardening, Quota Hot-Reload, Shared Contracts, and Polyglot Impact Analysis BDD Scenarios

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience and Error-Handling Scenarios (FR)](#5-fault-resilience-and-error-handling-scenarios-fr)

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [ASDL-HP-01] [Tier C - Integration] audit_account_block preserves native .pb conversation trajectories across --audit and --fix, suppresses 0 foreign trajectories labels, and keeps live stores untouched
Given an isolated "tmp_path" profile directory containing native "<uuid_pb>.pb" and "<uuid_db>.db" conversation files under ".gemini/antigravity/conversations/", matching rows in "conversation_summaries.db", and an "agyhub_summaries_proto.pb" blob, plus a second profile with 0 stale SQLite conversations and a non-UUID "agyhub_summaries_proto.pb" blob, alongside a pre-run snapshot of the checkout ".devtool/state/" excluding "quality_active.json", ".quality_active.lock", "*.lock", and "*.tmp"
When "audit_account_block.collect_profile_local_conversations()", "audit_profile()", "remediate_single_profile()", and "print_audit_report()" execute against those isolated profiles
Then both "<uuid_pb>" and "<uuid_db>" are retained in "local_convs", the first profile reports "stale_conversation_count == 0" and "stale_proto_summaries == False" and retains both SQLite summary rows and "agyhub_summaries_proto.pb" after "--fix", the second profile prints "Stale proto cache (agyhub_summaries_proto.pb)" without printing "0 foreign trajectories", and the post-run ".devtool/state/" snapshot excluding heartbeat and lock files matches the pre-run snapshot byte-for-byte

Scenario: [ASDL-HP-02] [Tier C - Integration] check_document resolves local file:/// URIs with fragments, ignores headings inside CommonMark fenced blocks, and narrows plan-task ToC checks to numbered tasks
Given a temporary Markdown document linking to an existing target via "file:///<tmp_target_with_spaces>#L10-L20", embedding "## Fenced H2" and "### Task 9: Fenced Task" inside triple-backtick, quadruple-backtick, and tilde ("~~~") code blocks, and containing unfenced prose heading "### Task Contract Additions" alongside numbered "### Task 1: Implement Parser" (with only "## Overview" and "### Task 1: Implement Parser" listed in "## Table of Contents")
When "check_document.check_file(doc_path, require_toc=True)" and "check_document.heading_structure(doc_path)" execute
Then "check_file()" returns 0 findings (resolving the percent-encoded "file:///" URI, ignoring all fenced headings, and accepting unlisted prose "### Task Contract Additions"), while removing "### Task 1: Implement Parser" from the ToC produces a "plan task missing from Table of Contents: Task 1: Implement Parser" finding

Scenario: [ASDL-HP-03] [Tier C - Integration] sync_contracts separates PENDING_RFCS from DRIFT_DETECTED when canonical files match the watermark while keeping --strict non-zero with strict_failure_reason
Given a temporary Satellite workspace whose canonical "api_contract.md", "architecture_and_flow.md", and "gaps_and_rfcs.md" hashes match ".agents/contract_sync.json" while "gaps_and_rfcs.md" still contains one unacknowledged open entry "RFC-042"
When "sync_contracts.py check --json", "sync_contracts.py check --strict --json", and "sync_contracts.py brief" execute, and then "api_contract.md" is modified without "ack" and "sync_contracts.py check --strict --json" runs again
Then the watermark-matched "check --json" exits 0 with "status == 'PENDING_RFCS'", "files_in_sync == True", "has_drift == False", and "pending_rfc_count == 1", "check --strict --json" exits 1 with "strict_failure_reason == 'pending_rfcs'", "brief" renders "PENDING_RFCS", and modifying "api_contract.md" transitions "status" to "'DRIFT_DETECTED'" with "files_in_sync == False" and "strict_failure_reason == 'contract_drift'"

Scenario: [ASDL-HP-04] [Tier C - Integration] check_code_impact scans polyglot .rs, .astro, .tsx, and .jsx callers and pairs cross-extension, crate-level, and inline Rust #[cfg(test)] suites
Given a temporary polyglot repository containing "src/components/QuotaCard.astro" paired with "tests/QuotaCard.test.ts" and imported by "src/pages/Dashboard.tsx", "crates/token_meter/src/lib.rs" paired with "crates/token_meter/tests/token_meter_integration.rs" and called from "crates/cli/src/main.rs", and "crates/inline_only/src/parser.rs" containing an inline "#[cfg(test)]" module
When "check_code_impact.run_impact_analysis()" executes for those source files and their exported symbols
Then "report.callers" includes both "src/pages/Dashboard.tsx" and "crates/cli/src/main.rs", and "find_paired_test()" resolves "tests/QuotaCard.test.ts" for "QuotaCard.astro", "crates/token_meter/tests/token_meter_integration.rs" for "crates/token_meter/src/lib.rs", and "crates/inline_only/src/parser.rs" for the inline "#[cfg(test)]" module with "has_test_file == True"

Scenario: [ASDL-HP-05] [Tier C - Integration] End-to-end Hub and symlinked Satellite workflow coordinates committed-Hub ack, polyglot manifest impact analysis, and tracked-link document validation
Given an isolated "tmp_path" git Hub repository ("shared-contracts/nexus/") and a git Satellite repository linking "shared-contracts" via relative symlink, modifying "pubspec.yaml" (covered by "test/workspace_manifest_parity_test.dart"), "src/ui/Badge.tsx" (paired with "tests/Badge.spec.ts"), and "tests/test_contract_gate.py" (invoking "sync_contracts.py diff-check"), plus a tracked design doc linking only to git-tracked files
When "sync_contracts.py brief", committed-Hub "sync_contracts.py ack --domain nexus --epics EPIC-1", "sync_contracts.py diff-check", "check_code_impact.run_impact_analysis()", and "check_document.check_file(..., require_toc=True, check_tracked_links=True)" execute end-to-end
Then "brief", "ack", and "diff-check" exit 0 with zero "UNREPRODUCIBLE_HUB_PROOF" warnings, "check_code_impact" discovers "test/workspace_manifest_parity_test.dart" in "manifest_parity_tests" and flags "tests/test_contract_gate.py" in "contract_gate_tests", and "check_document.check_file()" returns 0 findings
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [ASDL-EC-01] [Tier C - Integration] audit_account_block exempts benign authStateWithContextSentinelKey signedOut rows on verified isolated profiles while catching host bleed, cross-profile mismatches, and unauthenticated signedOut tokens
Given four isolated "tmp_path" profiles: (A) "trananh" with "lastLoginUsername == 'user05@example.com'", matching ".gemini/jetski-standalone-oauth-token" ("id_token_email == 'user05@example.com'"), and base64 "authStateWithContextSentinelKey" containing "\"state\":\"signedOut\""; (B) "unauth" with base64 "signedOut" in "oauthToken" and no "lastLoginUsername" or "antigravity.authSync"; (C) "mismatch" with "lastLoginUsername == 'user03@example.com'" and primary email "'user04@example.com'"; and (D) "bleed" with "owner@example.com" inside "oauthToken"
When "audit_profile()" and "remediate_single_profile()" evaluate profiles A, B, C, and D
Then profile A reports "identity_bleed == False" and "--fix" preserves its benign sentinel row, whereas profiles B, C, and D each report "identity_bleed == True", and "--fix" repairs profile C's "lastLoginUsername" to "'user04@example.com'" and purges the bleeding "oauthToken" rows on B and D

Scenario: [ASDL-EC-02] [Tier C - Integration] check_document stateDiagram-v2 transition lexer lint flags post-colon semicolons, double hyphens, and arrows while passing state alias declarations and notes
Given a Markdown document containing a "stateDiagram-v2" Mermaid block with valid lines ("state \"Sync: A --> B; retry -- fast\" as Syncing", "note right of Syncing: A --> B; ok", "Idle --> Syncing : start_job") and three invalid transition lines ("Syncing --> Failed : timeout; retry", "Syncing --> Done : step1 -> step2", "Failed --> Idle : backoff -- reset")
When "check_document.check_file(doc_path)" executes
Then "check_file()" emits zero findings for the "state ... as Syncing" declaration, the "note right of" line, and "Idle --> Syncing : start_job", and emits exactly 3 transition-label findings identifying "';'", "'->'", and "'--'" on the three invalid transition lines

Scenario: [ASDL-EC-03] [Tier C - Integration] sync_contracts scan_target_codebase bounds git ls-files -z scans to 2 MiB skipping .gitignore-excluded .venv and data trees while preserving #2437 unknown-to-concrete field parity
Given a temporary git Satellite repository whose ".gitignore" excludes ".venv/" and "data/" (containing synthetic "> 3 MiB" and poison token files that would match "/v1/poison" if read) alongside tracked "src/client.py" referencing "/v1/sync" and an untracked "> 2.5 MiB" oversized "src/huge_generated.py" containing "/v1/oversized", plus a Hub "api_contract.md" evolving a JSON response field from "null" ("unknown") to "\" concrete \"" ("string") outside acknowledged scope
When "sync_contracts.scan_target_codebase()" runs on the git repository (and on a non-git "tmp_path" copy) and "sync_contracts.py check --ignore-unacked-out-of-scope" evaluates the "unknown -> string" transition
Then "scan_target_codebase()" completes in "< 1.5s", marks "/v1/sync" as "'FOUND_IN_CODE'", marks both "/v1/poison" (in ".venv/" / "data/") and "/v1/oversized" ("> 2 MiB") as "'MISSING_IN_CODE'" across git and non-git fallback paths, and "check --ignore-unacked-out-of-scope" exits 0 without flagging "unknown -> string" as a breaking type change

Scenario: [ASDL-EC-04] [Tier C - Integration] check_code_impact pairs short 2-to-3-character stems via conventional filenames first and restricts content fallback to import statements without false local-variable matches
Given a temporary repository containing "crates/store/src/db.rs", "src/lib/ui.ts", an unrelated test "tests/test_billing.py" containing local variable "db = {'total': 1}" with no "db" import, a genuine module consumer test "crates/store/tests/store_smoke.rs" containing "use store::db;", and a filename-matched test "tests/ui.test.ts"
When "check_code_impact.find_paired_test()" runs first without any genuine "db" test, then after adding "crates/store/tests/store_smoke.rs", and on "src/lib/ui.ts"
Then without "store_smoke.rs", "find_paired_test(root, db_rs)" returns "None" (refusing to match local variable "db" inside "tests/test_billing.py"), adding "store_smoke.rs" pairs "db.rs" with "crates/store/tests/store_smoke.rs" via its "use store::db;" import line, and "src/lib/ui.ts" pairs directly with "tests/ui.test.ts"

Scenario: [ASDL-EC-05] [Tier C - Integration] Cross-subsystem C-B3-14 acceptance verifies native .pb preservation, narrow process allowlist, ANTIGRAVITY_AGENT Visual Companion foreground env, and agy_quota sibling reload together
Given isolated "tmp_path" profile fixtures, a fake "node" shim capturing "start-server.sh" environment variables under "ANTIGRAVITY_AGENT=1", and an isolated copy of stateless sibling helper module "_process_safety.py" loaded through "agy_quota._load_sibling_module()"
When "audit_account_block.audit_profile()", "is_antigravity_profile_process()", "start-server.sh --project-dir <tmp_dir>", and "agy_quota._load_sibling_module()" (before and after mutating the isolated helper file's bytes and mtime) execute in sequence
Then ".pb" trajectories remain clean, third-party "yaml-language-server" and Docker processes return "False" on "is_antigravity_profile_process()", "start-server.sh" runs in foreground with "BRAINSTORM_OWNER_PID == ''", and "_load_sibling_module()" returns the updated module attributes immediately on "(st_mtime_ns, st_size)" change
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [ASDL-ST-01] [Tier C - Integration] Visual Companion start-server.sh auto-enables foreground under ANTIGRAVITY_AGENT, preserves explicit BRAINSTORM_OWNER_PID overrides, and clears owner PID in foreground mode
Given a temporary project directory and a stub "node" executable on "PATH" that records its received arguments and "BRAINSTORM_OWNER_PID" environment variable before exiting 0
When "start-server.sh --project-dir <proj>" executes under (1) "ANTIGRAVITY_AGENT=1" with "BRAINSTORM_OWNER_PID" unset, (2) "--foreground" with "ANTIGRAVITY_AGENT" unset and "BRAINSTORM_OWNER_PID" unset, (3) "--foreground" with explicit "BRAINSTORM_OWNER_PID=42424", and (4) explicit "BRAINSTORM_OWNER_PID=''" in background mode
Then cases (1) and (2) both run synchronously in foreground mode passing "BRAINSTORM_OWNER_PID == ''" to "node", case (3) preserves "BRAINSTORM_OWNER_PID == '42424'", and case (4) preserves empty "BRAINSTORM_OWNER_PID == ''" without overwriting it from "ps -o ppid="

Scenario: [ASDL-ST-02] [Tier C - Integration] check_document --check-tracked-links rejects untracked targets and invalidates _TRACKED_INDEX_CACHE immediately in-process when git add updates the index
Given a temporary git repository accessed via a symlinked parent directory containing committed "docs/spec.md" linking to a newly written untracked file "docs/diagram.mmd" (both via relative link and "file:///")
When "check_document.check_file(spec_md, check_tracked_links=True)" runs in-process before "git add docs/diagram.mmd", then "git add docs/diagram.mmd" stages the target without committing, and "check_document.check_file(spec_md, check_tracked_links=True)" runs a second time in the same Python process across multiple documents sharing the repository
Then the pre-"git add" call reports "link target is untracked and will not exist in a worktree" for "docs/diagram.mmd", the post-"git add" call detects the updated "<git_dir>/index" "(st_mtime_ns, st_size)" key and returns 0 findings, and checking additional documents at the same index state reuses "_TRACKED_INDEX_CACHE" with 0 extra "git ls-files" subprocesses

Scenario: [ASDL-ST-03] [Tier C - Integration] sync_contracts resolves Satellite container and domain symlinks across root and nested worktrees, binds cmd_ack to single-read committed Hub bytes, and warns on unreproducible Hub commits
Given a git Hub repository at "<tmp>/hub" with committed "shared-contracts/nexus/api_contract.md", a container-symlinked git Satellite repository at "<tmp>/sat_container" ("shared-contracts" -> "../hub/shared-contracts", plus a nested ".worktrees/epic_demo" worktree), and a domain-symlinked Satellite repository at "<tmp>/sat_domain" ("shared-contracts" -> "../hub/shared-contracts/nexus")
When "hub/shared-contracts/nexus/api_contract.md" is edited without committing (or mutated concurrently between cleanliness inspection and byte verification) and Satellite runs (1) "sync_contracts.py ack --domain nexus --epics E1", (2) "sync_contracts.py ack --domain nexus --epics E1 --allow-uncommitted-hub" followed by "sync_contracts.py check --json" and "sync_contracts.py diff-check", and (3) "git commit" in Hub followed by clean "sync_contracts.py ack --domain nexus --epics E1" and "sync_contracts.py check --json" across both container (root + nested worktree) and domain symlink topologies
Then step (1) fails closed with exit 1 printing "ERROR: UNCOMMITTED_HUB_CONTRACTS" without modifying ".agents/contract_sync.json" (both on pre-existing dirty files and interleaved Hub byte mutations), step (2) records "hub_commit_sha == 'uncommitted'" with "sha256:"-prefixed "file_hashes" matching "compute_file_hash()" and emits "WARNING: UNREPRODUCIBLE_HUB_PROOF" in both "check" ("warnings" array) and "diff-check", and step (3) resolves "<tmp>/hub/shared-contracts/nexus" cleanly in both container and domain topologies, records the committed 40-hex Hub SHA (even if "--allow-uncommitted-hub" is passed on a clean committed Hub) with "file_hashes" equal to "compute_file_hash()" output, and reports "status == 'IN_SYNC'" with 0 warnings in "check --json" and "diff-check"

Scenario: [ASDL-ST-04] [Tier C - Integration] check_code_impact distinguishes measured 0.0% coverage, tests-present-without-report, and NO_PAIRED_TEST_NO_REPORT in JSON and Markdown outputs
Given a temporary repository containing three modified source files: "src/measured_zero.py" (with an LCOV entry recording 0 of 10 lines hit and no paired test), "src/tested_unmeasured.py" (paired with "tests/test_tested_unmeasured.py" and no coverage report), and "src/untested_unmeasured.py" (with neither a paired test nor a coverage report)
When "check_code_impact.check_test_coverage()" and "format_markdown_report()" evaluate all three files
Then "src/measured_zero.py" reports "coverage_percent == 0.0" and "coverage_state == 'MEASURED'" ("0.0% Measured Coverage"), "src/tested_unmeasured.py" reports "coverage_state == 'TESTS_PRESENT_NO_REPORT'", and "src/untested_unmeasured.py" preserves numeric "coverage_percent == 0.0" with "coverage_state == 'NO_PAIRED_TEST_NO_REPORT'" and renders "Unknown Coverage — No Paired/Nested Test Found, No Coverage Report"

Scenario: [ASDL-ST-05] [Tier C - Integration] Isolated obs-close fixtures verify open-to-actioned archival preservation, worktree-safe resolve_log_dir checks active or archived entries when present, and #2437 code invariants hold
Given an isolated "tmp_path" observation-log fixture containing open observation entries exercised before and after "observation_log_tools.close_observations()", "observation_log_tools.resolve_log_dir(cwd=REPO_ROOT, allow_pinned_fallback=False)" resolving the primary checkout's gitignored observation store across linked worktrees for the 20 tracked IDs ("0037", "0040", "0047", "0051", "2032", "2034", "2061", "2062", "2075", "2175", "2211", "2224", "2316", "2322", "2323", "2358", "2364", "2397", "2425", "2437"), and "sync_contracts._merge_field_types"
When the isolated "tmp_path" archival transition, "sync_contracts.extract_json_fields()", and the optional common-dir observation-log check execute
Then the isolated "tmp_path" fixture transitions deterministically from "status: open" in "observation-log/" to "status: actioned" in "observation-log/archive/" with non-empty resolution metadata, "extract_json_fields()" preserves concrete field types across mixed concrete-and-"null" JSON array rows per commit "5766aff2", and when the local observation store is present (skipping cleanly when the directory is absent) each present tracked ID holds a valid "observation_log_tools.ACTIVE_ROOT_STATUSES" status in "observation-log/" or "observation_log_tools.VALID_STATUSES" status in "observation-log/archive/" (requiring non-empty resolution metadata when "status == 'actioned'")
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [ASDL-AR-01] [Tier C - Integration] is_antigravity_profile_process and terminate_profile_processes validate executable identity separately from arguments, enforce exact profile boundaries, and spare Docker VMs, Python jobs, and third-party LSPs
Given candidate command lines targeting profile "tran": (1) "/Applications/Antigravity.app/Contents/Resources/app/extensions/antigravity/bin/language_server_macos_arm --user-data-dir /tmp/antigravity_homes/tran", (2) "/opt/profiles/demo/.gemini/antigravity/bin/language_server --profile /tmp/antigravity_homes/tran", (3) "/opt/homebrew/bin/yaml-language-server --stdio /tmp/antigravity_homes/tran/.gemini/antigravity/project.yaml", (4) "python3 /opt/scripts/worker.py --log /tmp/antigravity_homes/tran/.gemini/antigravity/daemon.log", (5) "dart language-server --client-id=vscode /tmp/antigravity_homes/tran/app", (6) "com.docker.virtualization --disk /tmp/antigravity_homes/tran/Docker.raw", and (7) "/Applications/Antigravity.app/Contents/MacOS/Electron --user-data-dir /tmp/antigravity_homes/trananh"
When "audit_account_block.is_antigravity_profile_process(cmd, 'tran')" and "terminate_profile_processes('tran')" (with mocked "pgrep", "ps", and "os.kill") evaluate those processes
Then only genuine Antigravity executables (1) and (2) return "True" and receive "SIGKILL", while "yaml-language-server" opening a ".gemini/antigravity" path (3), "python3" logging under ".gemini/antigravity" (4), "dart language-server" (5), Docker VM (6), and prefix-overlapping sibling profile "trananh" (7) all return "False" and receive zero signals

Scenario: [ASDL-AR-02] [Tier C - Integration] agy_quota _load_sibling_module cold-loads Python 3.9 postponed-annotation dataclasses, bypasses stale same-second same-size .pyc bytecode under concurrent threads, and updates compute_server_code_mtime
Given the repository's real "scripts/agy_profile_pool.py" ("from __future__ import annotations" + "@dataclass QuotaVerdict") and a temporary stateless helper module with pre-compiled "__pycache__/*.pyc" bytecode wired into "agy_quota._load_sibling_module()" and "agy_quota._WATCHED_SIBLING_PATHS"
When "_load_sibling_module()" cold-loads "agy_profile_pool" when absent from "sys.modules", and 8 worker threads concurrently invoke "_load_sibling_module()" while the temporary helper is rewritten within the same wall-clock second with an identical byte size ("VERSION_TAG = 'v1'" -> "VERSION_TAG = 'v2'", bumping "st_mtime_ns" by "+1000" ns within the same integer second)
Then cold-loading real "agy_profile_pool.py" succeeds with "QuotaVerdict" intact, zero threads observe a partially initialized module, post-update calls immediately return "mod.VERSION_TAG == 'v2'" (ignoring stale 1-second ".pyc" bytecode), and "compute_server_code_mtime()" returns a changed positive integer fingerprint

Scenario: [ASDL-AR-03] [Tier C - Integration] sync_contracts detect_watermark_pinning_tests filters synthetic 40-hex fixtures and gates --fail-on-pinned-tests strictly on high-confidence live-repo pins
Given a Satellite git repository transitioning Hub watermark SHA from "prev_sha = '8f4b2c91e3d7056a1c4e9b2071d3f8a65c2e4190'" to "new_sha = '3c079eeb41a8d62f905c1e73b4a908d2f6e1c547'" containing: (1) "tests/test_mock_schema.py" using "'a' * 40", "'0' * 40", "'deadbeef' * 5", and "tmp_path / 'contract_sync.json'"; (2) "tests/test_advisory_allowlist.py" mentioning "\"hub_commit_sha\"" alongside an unrelated non-synthetic 40-hex SHA without ".agents/contract_sync.json" or "prev_sha"; and (3) "tests/test_live_pin.py" asserting "prev_sha" against ".agents/contract_sync.json"
When "sync_contracts.py ack --fail-on-pinned-tests" runs first with only (1) and (2) present, and then runs a second Hub SHA transition with (3) present (both with and without "--fail-on-pinned-tests")
Then with only (1) and (2) present, synthetic/tmp_path file (1) produces 0 matches, heuristic file (2) is reported as "confidence == 'advisory'", and "ack --fail-on-pinned-tests" exits 0; with live-pin file (3) present, file (3) is reported as "confidence == 'high'", default "ack" exits 0 with "WARNING: WATERMARK_PINNING_TESTS_DETECTED", and "ack --fail-on-pinned-tests" exits 1

Scenario: [ASDL-AR-04] [Tier C - Integration] check_code_impact discovers sync_contracts.py diff-check contract-gate suites independently of symbol references and pairing
Given a temporary repository modifying "src/dto/user_dto.py" where "tests/test_user_dto.py" imports "UserDto", while standalone contract gate "tests/test_contract_parity.py" invokes "subprocess.run([..., 'sync_contracts.py', 'diff-check'])" with zero "UserDto" or DTO imports
When "check_code_impact.run_impact_analysis(root, ['src/dto/user_dto.py'], [], 'main')" (empty symbol list) and "run_impact_analysis(root, ['src/dto/user_dto.py'], ['UserDto'], 'main')" execute along with "format_markdown_report()"
Then both runs populate "report.contract_gate_tests == ['tests/test_contract_parity.py']" (excluding "tests/test_user_dto.py") and render "[EPIC_BOUNDARY_CONTRACT_GATE — route to final contract-ack task REGRESSION only]" for "tests/test_contract_parity.py" in Markdown

Scenario: [ASDL-AR-05] [Tier C - Integration] scripts/verify.sh Section 56 registers all 5 ASDL integration suites and updated remediation and Visual Companion docs pass check_document.py
Given the repository's "scripts/verify.sh", "skills/audit-account-block/references/profile-isolation-and-remediation.md", and "skills/dev-brainstorming/visual-companion.md"
When "scripts/verify.sh" Section "56" entries are parsed and "check_document.check_file()" runs against both updated Markdown reference documents
Then Section "56" registers "tests/test_asdl_account_block_and_companion_integration.py", "tests/test_asdl_check_document_and_quota_reload_integration.py", "tests/test_asdl_sync_contracts_integration.py", "tests/test_asdl_check_code_impact_integration.py", and "tests/test_asdl_e2e_acceptance_integration.py" with "tests/test_asdl_e2e_acceptance_integration.py" marked smoke-eligible ("True"), and "check_document.check_file()" returns 0 findings on both reference documents
```

## 5. Fault Resilience and Error-Handling Scenarios (FR)

```gherkin
Scenario: [ASDL-FR-01] [Tier C - Integration] _resolve_profile_primary_email runs unlock-keychain -p unconditionally before any -w secret read even if show-keychain-info succeeds on a locked keychain, and terminate_profile_processes fails closed on empty ps lookup
Given an isolated "tmp_path" profile with no jetski token file and a physical "Library/Keychains/locked_prof.keychain-db" file where mocked "security show-keychain-info" and metadata-only "security find-generic-password -s gemini <kc>" exit 0 on the locked keychain while "security unlock-keychain -p" exits 1 (plus a relock/access-denial case where "-w" exits 36), alongside a mocked "pgrep" PID whose "ps -p <pid> -o command=" lookup returns empty stdout
When "audit_account_block._resolve_profile_primary_email()" and "terminate_profile_processes()" execute
Then "_resolve_profile_primary_email()" never skips "unlock-keychain -p" based on "show-keychain-info", invokes "security unlock-keychain" strictly with "-p", invokes secret-reading "find-generic-password ... -w" 0 times when "unlock-keychain -p" exits 1 (and returns "None" quietly when "-w" fails after relock), and "terminate_profile_processes()" sends 0 "SIGKILL" signals to the empty-command PID

Scenario: [ASDL-FR-02] [Tier C - Integration] check_document handles invalid file:// hosts and non-git --check-tracked-links safely, and agy_quota _load_sibling_module rolls back sys.modules and preserves cached modules on SyntaxError or runtime failure with pre-existing .pyc
Given a non-git scratch directory containing a Markdown doc with broken "file://remote.example.com/etc/passwd" and "file:///nonexistent_asdl_target_999.md" links, plus an already-cached sibling helper module in "agy_quota._SIBLING_MOD_CACHE" (with pre-existing "__pycache__/*.pyc" bytecode) whose file on disk is overwritten first with invalid syntax ("def broken(:\n") and next with a runtime load failure ("raise RuntimeError('boom')\n")
When "check_document.check_file(doc_path, check_tracked_links=True)" executes in the non-git directory and "agy_quota._load_sibling_module()" attempts to reload both broken versions
Then "check_file()" reports "link does not resolve" on both invalid "file://" URIs without crashing on the non-git "--check-tracked-links" probe, and "_load_sibling_module()" raises "SyntaxError" and "RuntimeError" respectively (never masking broken source with stale ".pyc" bytecode) while rolling back "sys.modules" and keeping the previously cached valid module intact in "_SIBLING_MOD_CACHE" and "sys.modules"

Scenario: [ASDL-FR-03] [Tier C - Integration] sync_contracts cmd_ack bypasses git dirty checks on non-git scratch directories while failing closed on unborn-HEAD git Hub repositories unless --allow-uncommitted-hub is passed
Given (A) a non-git "tmp_path" workspace containing "shared-contracts/demo/" canonical contract files, and (B) a "git init" Hub repository with canonical contract files in "shared-contracts/demo/" but zero commits (unborn "HEAD")
When "sync_contracts.py ack --domain demo --epics E1" runs on workspace A, runs without "--allow-uncommitted-hub" on workspace B, and then runs with "--allow-uncommitted-hub" on workspace B
Then workspace A succeeds with exit 0 ("in_git == False"), workspace B without "--allow-uncommitted-hub" fails closed with exit 1 ("ERROR: UNCOMMITTED_HUB_CONTRACTS") leaving ".agents/contract_sync.json" unwritten, and workspace B with "--allow-uncommitted-hub" exits 0 recording "hub_commit_sha == 'uncommitted'"

Scenario: [ASDL-FR-04] [Tier C - Integration] check_code_impact discovers workspace-manifest parity tests across pubspec.yaml, Cargo.toml, package.json, and pnpm-workspace.yaml while skipping ignored build directories
Given a temporary polyglot monorepo modifying "pubspec.yaml", "Cargo.toml", "package.json", and "pnpm-workspace.yaml", containing parity tests ("test/pubspec_packages_test.dart" reading "pubspec.yaml" + "workspace", "tests/cargo_members.rs" reading "Cargo.toml" + "members", "tests/pkg_workspaces.test.ts" reading "package.json" and "pnpm-workspace.yaml" + "packages") plus decoy files under "target/debug/" and "node_modules/"
When "check_code_impact.run_impact_analysis()" executes on the four manifest files
Then "report.manifest_parity_tests" contains all three genuine parity test paths and zero files from "target/" or "node_modules/", each manifest entry in "report.coverage" has "has_test_file == True" (preventing false "UNPROTECTED CODE" failures), and "format_markdown_report()" renders the "Manifest Parity Suites" section

Scenario: [ASDL-FR-05] [Tier C - Integration] scripts/verify.sh passes bash -n syntax validation and verify.sh --static-only exits 0 with Section 56 registered
Given the repository's updated "scripts/verify.sh" with Section "56" appended to the "SUITES" registry
When "bash -n scripts/verify.sh" and "env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet" execute
Then both commands exit with code 0 with zero syntax errors, duplicate suite collisions, or static governance violations
```

# Quality Providers, Worktree Bootstrap, and Stage 4 Integration BDD Scenarios

## Table of Contents

- [1. Happy Path Scenarios (HP)](#1-happy-path-scenarios-hp)
- [2. Edge Case and Boundary Scenarios (EC)](#2-edge-case-and-boundary-scenarios-ec)
- [3. State Transition Scenarios (ST)](#3-state-transition-scenarios-st)
- [4. Architecture and Isolation Scenarios (AR)](#4-architecture-and-isolation-scenarios-ar)
- [5. Fault Resilience and Error-Handling Scenarios (FR)](#5-fault-resilience-and-error-handling-scenarios-fr)

## 1. Happy Path Scenarios (HP)

```gherkin
Scenario: [QPBS-HP-01] [Tier C - Integration] run_playwright_harness forwards dashed --test-cmd flags via argparse.REMAINDER and audit_ui_state_and_styles passes clean pages with Vietnamese reduplicatives and live-store sentinel intact
Given a temporary web project containing "src/styles.css" defining ".hero-card", "src/index.html" linking "styles.css" and rendering Vietnamese prose "Chạy song song và từ từ tăng tốc", and a stub test runner invoked via "--cwd <proj> --test-cmd <python> -c ... --no-install --project chromium", alongside a pre-run snapshot of checkout ".devtool/state/" excluding "quality_active.json", ".quality_active.lock", "*.lock", "*.tmp", and ".tmp-*"
When "run_playwright_harness.main()" and "audit_ui_state_and_styles.run_all_ui_reviews()" execute against the temporary project
Then "run_playwright_harness.main()" exits 0 forwarding "--no-install" and "--project chromium" intact to the child command, "audit_ui_state_and_styles.run_all_ui_reviews()" returns "status == 'PASS'" with 0 findings (exempting "song song" and "từ từ"), and the post-run ".devtool/state/" snapshot matches the pre-run snapshot byte-for-byte

Scenario: [QPBS-HP-02] [Tier C - Integration] validate_pool_mounts accepts cow_copy on mutable build dirs and scaffold_quality_manifest emits heavy_capabilities and iOS ArchTests cow_copy mounts
Given temporary Android, iOS (with an "ArchTests/" directory), and Flutter repositories
When "scaffold_quality_manifest.scaffold_quality_manifests()" generates ".agents/quality/" manifests and "validate_pool_mounts()", "validate_android_config()", "validate_ios_config()", and "validate_flutter_config()" validate them
Then every generated mobile manifest declares a non-empty "heavy_capabilities" list, the iOS registry includes "{'path': 'ArchTests/.build', 'mode': 'cow_copy', 'optional': True}", "validate_pool_mounts()" returns 0 findings for "cow_copy" on ".gradle", ".build", "ArchTests/.build", ".dart_tool", and "target", and all three mobile validators return "status == 'PASS'"

Scenario: [QPBS-HP-03] [Tier C - Integration] _worktree_storage sweeps stale non-debug Cargo profiles, bootstrap_worktree invokes ensure_bindings_flutter.sh, and sync_contracts accepts multi-value --rfc flags
Given a temporary Rust repository with a stale "target/llvm-cov-target" profile older than 14 days and a fresh "target/release" profile, a temporary Flutter worktree containing executable "scripts/ensure_bindings_flutter.sh" writing a marker file, and a temporary Satellite workspace with "RFC-001" and "RFC-002" in "gaps_and_rfcs.md"
When "sweep_stale_rust_profiles()" runs, "bootstrap_worktree.sh" runs on the Flutter worktree, and "sync_contracts.py ack --rfc RFC-001 RFC-002" followed by "sync_contracts.py check --rfc RFC-001 RFC-002 --strict" execute
Then "target/llvm-cov-target" is removed while "target/release" is preserved, "scripts/ensure_bindings_flutter.sh" executes idempotently creating its marker file, and both "sync_contracts.py" commands exit 0 acknowledging and verifying both "RFC-001" and "RFC-002"

Scenario: [QPBS-HP-04] [Tier C - Integration] integrate_branch accepts hyphenated scope titles and emits changed_test_files while sdd-workspace anchors main and linked worktrees to one directory
Given a temporary git repository with a linked worktree ".worktrees/epic-b", an epic branch adding "tests/test_new_feature.py" and "src/mod.py", and a plan file "docs/plans/demo.md"
When "integrate_branch.py verify-tier --base main --format json" and "integrate_branch.py land --base main --verified <sha> --title '[BATCH-2B] Land feature'" execute, and "sdd-workspace docs/plans/demo.md" runs from both the main checkout and ".worktrees/epic-b"
Then "verify-tier" returns "changed_test_files == ['tests/test_new_feature.py']", "land" exits 0 creating a two-parent merge commit with title "'[BATCH-2B] Land feature'", and both "sdd-workspace" invocations print the exact same canonical path under the primary checkout root

Scenario: [QPBS-HP-05] [Tier C - Integration] End-to-end Batch 2B acceptance verifies Section 58 registration in scripts/verify.sh, static kit checks, and cross-subsystem provider/bootstrap/Stage 4 flows
Given the live repository "scripts/verify.sh" and isolated "tmp_path" fixtures exercising Playwright harness forwarding, mobile pool_mounts validation, sync_contracts multi-value "--rfc", integrate_branch "--strategy merge", and "sdd-workspace" anchoring
When "scripts/verify.sh" Section "58" registration is audited, "env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet" runs, and the cross-subsystem workflow executes
Then Section "58" registers all 5 "tests/test_qpbs_*_integration.py" suites with "test_qpbs_e2e_acceptance_integration.py" smoke-eligible, "--static-only --quiet" exits 0, and every cross-subsystem check exits 0
```

## 2. Edge Case and Boundary Scenarios (EC)

```gherkin
Scenario: [QPBS-EC-01] [Tier C - Integration] audit_ui_state_and_styles excludes .next, .svelte-kit, and .nuxt build outputs, preserves public stylesheets, and catches spaced className assignments while keeping true duplicate prose flagged on the same line
Given a temporary web project with unreferenced classes inside ".next/out.html", ".svelte-kit/generated.html", and ".nuxt/app.html", a public stylesheet "public/styles.css" defining ".pub-btn", a DOM script "src/view.js" containing "el.className = 'ghost-badge'" and "const subclass = 'ignored'", and "src/page.html" referencing ".pub-btn" and containing allowed Vietnamese reduplicatives followed by a real duplicate on one line "luôn luôn và mãi mãi hello hello"
When "audit_ui_state_and_styles.run_all_ui_reviews()" executes
Then 0 findings originate from ".next/", ".svelte-kit/", or ".nuxt/", ".pub-btn" in "src/page.html" produces 0 "orphaned_class" findings, "src/view.js" produces an "orphaned_class" finding for "'ghost-badge'" (ignoring "'subclass'"), and "src/page.html" flags "'hello'" as "duplicate_text" while emitting 0 findings for "luôn luôn" and "mãi mãi"

Scenario: [QPBS-EC-02] [Tier C - Integration] Mobile validators reject docs and .devtool paths inside capability_cache.test.closure while sweeping only aged non-symlink *.profraw files
Given a mobile manifest whose "capability_cache.test.closure" includes "docs" and ".devtool/epic", and a temporary directory containing an old regular "stale.profraw" (mtime 120s ago), a fresh "fresh.profraw" (mtime 2s ago), and a symlink "link.profraw" pointing to an outside file
When "validate_flutter_config()", "validate_android_config()", "validate_ios_config()", and "sweep_stale_profraw()" execute
Then all three validators return "status == 'BLOCKED'" with finding code "'non_hermetic_test_closure'", and "sweep_stale_profraw()" deletes only "stale.profraw" while preserving "fresh.profraw", "link.profraw", and the symlink target

Scenario: [QPBS-EC-03] [Tier C - Integration] maybe_trigger_warm_base triggers on target size (with single-fire hysteresis per SHA) or stamp age while preserving fresh for legacy stamps without finished_at, and sync_contracts accepts mixed repeated and multi-value --rfc flags
Given a temporary Rust repository whose warm stamp matches "HEAD" under four cases: (A) stamp lacks "finished_at" and "target/" is small, (B) stamp "finished_at" is 10 days old, (C) stamp is fresh and "target/" exceeds "D3NEXUS_WARM_TARGET_MAX_GB=0.0001" with no "size_triggered_sha", and (D) same oversized "target/" after stamp records "size_triggered_sha == HEAD", plus a Satellite workspace with "RFC-001", "RFC-002", and "RFC-003"
When "maybe_trigger_warm_base()" runs for cases A, B, C, and D, and "sync_contracts.py ack --rfc RFC-001 RFC-002 --rfc RFC-003" executes
Then cases A and D return "'fresh'" with 0 spawns, cases B and C each return "'spawned'", and "sync_contracts.py ack" records all 3 RFCs ("['RFC-001', 'RFC-002', 'RFC-003']") in ".agents/contract_sync.json"

Scenario: [QPBS-EC-04] [Tier C - Integration] integrate_branch preflight warns on abbreviated and full SHA-pinned refs in GATE_LEDGER.md and handoff.md while ignoring *.vi.md mirrors
Given a temporary git repository on an epic branch ahead of "main" by 2 commits whose 8-char and 40-char SHAs appear in ".devtool/GATE_LEDGER.md" and ".devtool/epic/demo/handoff.md", plus a ".devtool/epic/demo/handoff.vi.md" file containing another SHA
When "integrate_branch.py preflight --base main --format json" executes
Then "sha_pinned_refs" lists the matched SHAs from ".devtool/GATE_LEDGER.md" and ".devtool/epic/demo/handoff.md" (and excludes "handoff.vi.md"), and "warnings" includes a recommendation to use "--strategy merge"

Scenario: [QPBS-EC-05] [Tier C - Integration] Cross-subsystem edge check confirms SDD_WORKSPACE per-slug override, leading -- stripping in Playwright harness, and off-board plan/state overlap excluding sentinel and ledger files
Given "SDD_WORKSPACE" set to a custom temporary base directory, "run_playwright_harness.main()" called with "--test-cmd -- <python> -c ... --flag", and a temporary repo with an off-board plan in "docs/superpowers/plans/p1.md" touching "src/shared.py" alongside ".devtool/state/quality_active.json", ".devtool/state/run.lock", ".devtool/state/gate_ledger.jsonl", and ".devtool/state/<epic_dir>.md" (each mentioning "src/shared.py")
When "sdd-workspace", "run_playwright_harness.main()", and "sync_task_status.analyze_epic_conflicts()" execute
Then "sdd-workspace" prints "<SDD_WORKSPACE>/<slug>" (preserving per-plan isolation), "run_playwright_harness.main()" strips the leading "--" and exits 0, and "analyze_epic_conflicts()" reports "docs/superpowers/plans/p1.md" in "off_board_overlaps" while ignoring "quality_active.json", "run.lock", "gate_ledger.jsonl", and "<epic_dir>.md"
```

## 3. State Transition Scenarios (ST)

```gherkin
Scenario: [QPBS-ST-01] [Tier C - Integration] audit_ui_state_and_styles scopes orphaned_class checks to page-linked local stylesheets only on full standalone documents with fully resolvable literal links and falls back to repo-wide sheets otherwise
Given a temporary web project with "src/a.css" defining ".only-in-a", "src/b.css" defining ".only-in-b", a standalone full document "src/page.html" ("<!DOCTYPE html><html>...") linking only "<link rel='stylesheet' href='a.css'>" while referencing both ".only-in-a" and ".only-in-b", a full Jinja page "src/mixed.jinja2" ("<!DOCTYPE html><html>...") linking both "a.css" and "{{ url_for('static', filename='b.css') }}" while referencing ".only-in-b", a Jinja child "src/child.jinja2" starting with "{% extends 'base.jinja2' %}" linking "a.css" while referencing ".only-in-b", and a partial "src/fragment.jsx" with no "<link>" tags referencing ".only-in-b" and ".nowhere"
When "audit_ui_state_and_styles.audit_orphaned_classes_and_styles()" runs
Then "src/page.html" flags ".only-in-b" with message containing "'not defined in any stylesheet linked by this page.'" while passing ".only-in-a", both "src/mixed.jinja2" and "src/child.jinja2" fall back to repo-wide sheets and pass ".only-in-b", and "src/fragment.jsx" passes ".only-in-b" while flagging ".nowhere" with message containing "'not defined in any stylesheet of the repository.'"

Scenario: [QPBS-ST-02] [Tier C - Integration] validate_flutter_quality run_capabilities transitions from PASS to BLOCKED when explicit 12 GiB disk headroom guard is enabled and free space drops below 12 GiB
Given a temporary Flutter repository with a valid manifest and mocked "shutil.disk_usage()" returning 20 GiB free on the first run and 8 GiB free on the second run
When "validate_flutter_quality.run_capabilities(..., min_free_gb=12.0)" executes for both runs
Then the 20 GiB run executes the test capability and returns "status == 'PASS'", while the 8 GiB run halts before executing the test command and returns "status == 'BLOCKED'" with a "'low_disk_space'" blocker

Scenario: [QPBS-ST-03] [Tier C - Integration] warm_base sweeps succeeded step hashes even when an optional Cargo step fails, honors D3NEXUS_WARM_SWEEP=0, and surfaces skipped sweep warnings via bootstrap-seed
Given a temporary Rust repository running "warm_base()" where (1) required "cargo check" succeeds with captured artifact JSON while optional "cargo clippy" exits 1, (2) "D3NEXUS_WARM_SWEEP=0" is set with an old "target/custom-prof" dir present, and (3) a warm stamp records "sweep_status == 'skipped'"
When "_worktree_storage.warm_base()" and "bootstrap-seed" execute
Then run (1) writes "sweep_status == 'swept'" in "target/.d3nexus-warm.json" evicting stale hashes not in the succeeded required step, run (2) preserves "target/custom-prof" with "sweep_status == 'disabled'", and for run (3) "bootstrap-seed" prints a "WARM_SWEEP_WARNING=" line

Scenario: [QPBS-ST-04] [Tier C - Integration] integrate_branch rebase --strategy merge preserves branch commit SHAs across merge, verify-tier, and land
Given a temporary git repository where "main" advances by 1 non-conflicting commit after an epic branch records commit SHA "<orig_sha>" and pins "<orig_sha>" in ".devtool/epic/demo/handoff.md"
When "integrate_branch.py rebase --base main --strategy merge", "integrate_branch.py verify-tier --base main --format json", and "integrate_branch.py land --base main --verified <merged_head> --title '[BATCH-2B] Merge preserving SHAs'" execute
Then "<orig_sha>" remains an ancestor of "<merged_head>" (zero history rewrite), "verify-tier" returns "tier == 'clean'" with "changed_test_files", and "land" exits 0 updating "main" to the verified tree

Scenario: [QPBS-ST-05] [Tier C - Integration] check-conflicts transitions from clean active status to reporting sibling HLD ordering notes, skipped backlog epics, and shared runtime-surface warnings
Given a temporary repository with target "epic_a" (touching "lib/features/player/player_sheet.dart" with contract "dismiss the open sheet"), a sibling "epic_b" in "backlog" whose HLD Status is "Packaged (queued)" and contains "epic_a must rebase on epic_b", and a sibling "epic_c" touching "lib/features/player/player_header.dart" referencing "navigator" and "the current modal"
When "sync_task_status.py check-conflicts epic_a --json" runs
Then exit code is 0 (0 active task overlaps), "skipped_backlog_epics" contains "epic_b", "sibling_ordering_notes" surfaces the "epic_a must rebase on epic_b" note with "epic_b"'s Status, and "runtime_surface_warnings" flags the shared player navigator/sheet surface interaction with "epic_c"
```

## 4. Architecture and Isolation Scenarios (AR)

```gherkin
Scenario: [QPBS-AR-01] [Tier C - Integration] audit_ui_state_and_styles base-ref filtering shares REDUPLICATIVE_ALLOWLIST, spaced CLASS_REF_PATTERN, and page-linked stylesheet scope so pre-existing findings are suppressed consistently
Given a temporary git repository whose "main" branch already has "src/view.js" with "el.className = 'old-orphan'", "src/a.css" defining ".in-a", "src/b.css" defining ".in-b", and full document "src/page.html" linking only "a.css" while referencing ".in-b" (pre-existing page-scoped orphan) and "song song"
When a feature branch edits an unrelated line in "src/view.js" and "src/page.html" and adds "el.className = 'new-orphan'" and "audit_ui_state_and_styles.run_all_ui_reviews(base_ref='main')" runs
Then "'old-orphan'" and pre-existing page-scoped "'.in-b'" are both suppressed by base-ref filtering, "'new-orphan'" is reported as "orphaned_class", and "song song" emits 0 findings

Scenario: [QPBS-AR-02] [Tier C - Integration] validate_pool_mounts forbids mode symlink on mutable build, lock, and coverage directories while permitting symlink on read-only package stores
Given registry "pool_mounts" entries testing "mode: 'symlink'" on ".gradle", ".build", "ArchTests/.build", "build", "packages/*/.dart_tool", and "target" alongside "mode: 'symlink'" on "node_modules" and "Pods"
When "_provider_manifest_common.validate_pool_mounts()" runs
Then all 6 mutable build/lock/coverage entries produce finding code "'forbidden_symlink_pool_mount'" recommending "'cow_copy'", while "node_modules" and "Pods" produce 0 findings

Scenario: [QPBS-AR-03] [Tier C - Integration] sweep_stale_rust_profiles respects symlinks, nested .cargo-lock holders, criterion baselines, and running Rust processes without touching target/debug
Given a temporary Rust "target/" directory containing "target/debug" (old mtime), a symlinked "target/release" pointing outside, a locked "target/aarch64-apple-darwin/debug" holding an exclusive flock on a nested ".cargo-lock", an old "target/criterion" baseline dir, and an unlocked stale "target/custom-prof" (containing ".fingerprint" with mtime 20 days ago)
When "_worktree_storage.sweep_stale_rust_profiles()" executes
Then "target/debug", symlinked "target/release" (and its external target), nested-locked "target/aarch64-apple-darwin", and "target/criterion" are all untouched, while only unlocked stale "target/custom-prof" is removed

Scenario: [QPBS-AR-04] [Tier C - Integration] check_epic_file_conflicts preserves its exact dict[str, list[str]] contract while analyze_epic_conflicts isolates extended diagnostics
Given a temporary repository with active overlapping tasks in "epic_other" and an off-board plan in "docs/superpowers/plans/p2.md"
When "sync_task_status.check_epic_file_conflicts()" and "sync_task_status.analyze_epic_conflicts()" execute
Then "check_epic_file_conflicts()" returns strictly "{'epic_other': ['src/app.py']}" (matching pinned regression suites), while "analyze_epic_conflicts()" wraps it under "'active_conflicts'" alongside "'off_board_overlaps'", "'skipped_backlog_epics'", "'sibling_ordering_notes'", and "'runtime_surface_warnings'"

Scenario: [QPBS-AR-05] [Tier C - Integration] Batch 2B isolation boundary leaves sibling-owned files untouched and passes check_document across all modified skill docs
Given the modified skill documentation files "skills/sync-shared-contracts/SKILL.md" and "skills/subagent-driven-development/SKILL.md"
When "check_document.py" runs on both files and git diff is inspected against Batch 2B's owned module list
Then "check_document.py" exits 0 with 0 findings and no sibling-owned file ("verify_polyglot_registry.py", "package_epic.py", "scripts/dev_config.py", "scripts/resume_context.py") is modified
```

## 5. Fault Resilience and Error-Handling Scenarios (FR)

```gherkin
Scenario: [QPBS-FR-01] [Tier C - Integration] run_playwright_harness rejects empty --test-cmd and bare -- separator cleanly with exit code 2
Given CLI invocations "['--cwd', '<tmp>', '--test-cmd']" and "['--cwd', '<tmp>', '--test-cmd', '--']"
When "run_playwright_harness.main()" parses each argv vector
Then both invocations fail fast with SystemExit code 2 and stderr containing "'--test-cmd requires at least one command token'"

Scenario: [QPBS-FR-02] [Tier C - Integration] Mobile preflight reports low_disk_space cleanly when disk usage is below 12 GiB and handles permission errors during profraw sweep without crashing
Given a temporary repository with mocked "shutil.disk_usage()" returning 5 GiB free and an unreadable directory inside the tree during "sweep_stale_profraw()"
When "validate_android_quality.run_preflight()" and "validate_ios_quality.run_preflight()" execute
Then both return "status == 'BLOCKED'" with finding code "'low_disk_space'" and raise no unhandled "OSError"

Scenario: [QPBS-FR-03] [Tier C - Integration] validate_flutter_quality run_capabilities fails closed with BLOCKED when scripts/ensure_bindings_flutter.sh exits non-zero
Given a temporary Flutter repository with an executable "scripts/ensure_bindings_flutter.sh" that prints an error to stderr and exits 1, and a test capability that would otherwise pass
When "validate_flutter_quality.run_capabilities()" executes
Then it aborts before running the test capability and returns "status == 'BLOCKED'" with blocker code "'ffi_bindings_preflight_failed'"

Scenario: [QPBS-FR-04] [Tier C - Integration] integrate_branch rebase --strategy merge stops with exit 2 on merge conflicts, refuses verify-tier mid-merge, and restores backup cleanly on --abort
Given a temporary git repository where both "main" and the epic branch modify the same line of "src/conflict.py"
When "integrate_branch.py rebase --base main --strategy merge" runs, then "integrate_branch.py verify-tier --base main" runs mid-merge, and then "integrate_branch.py rebase --base main --abort" runs
Then the merge command exits 2 reporting "'src/conflict.py'" in "conflicts", "verify-tier" refuses with exit 3 while the merge is unresolved, and "--abort" exits 0 restoring "HEAD" to "backup/<branch>" with a clean working tree

Scenario: [QPBS-FR-05] [Tier C - Integration] sdd-workspace falls back safely outside a worktree and fails with exit 2 on missing plan files
Given a missing plan path "/nonexistent/plan.md" and a valid plan file inside a non-worktree git repository
When "sdd-workspace" executes on both inputs
Then the missing plan path exits 2 with "'no such plan file'" on stderr, and the valid plan resolves cleanly to "<repo_root>/.superpowers/sdd/<slug>" with a self-ignoring ".gitignore"
```

# Manual Smoke Walkthrough Checklist: Quality Providers Bootstrap And Stage4 Integration

> [!NOTE]
> 2-minute manual sanity check extracted automatically from canonical BDD Happy Path scenarios.
> Run through these 3–5 high-leverage user journeys before final sign-off.

| Step | Target (URL / CLI) | Action | Observable Outcome |
| :---: | :--- | :--- | :--- |
| 1 | Web Preview UI | "run_playwright_harness.main()" and "audit_ui_state_and_styles.run_all_ui_reviews()" execute against the temporary project | "run_playwright_harness.main()" exits 0 forwarding "--no-install" and "--project chromium" intact to the child command, "audit_ui_state_and_styles.run_all_ui_reviews()" returns "status == 'PASS'" with 0 findings (exempting "song song" and "từ từ"), and the post-run ".devtool/state/" snapshot matches the pre-run snapshot byte-for-byte |
| 2 | CLI / Workspace Root | "scaffold_quality_manifest.scaffold_quality_manifests()" generates ".agents/quality/" manifests and "validate_pool_mounts()", "validate_android_config()", "validate_ios_config()", and "validate_flutter_config()" validate them | every generated mobile manifest declares a non-empty "heavy_capabilities" list, the iOS registry includes "{'path': 'ArchTests/.build', 'mode': 'cow_copy', 'optional': True}", "validate_pool_mounts()" returns 0 findings for "cow_copy" on ".gradle", ".build", "ArchTests/.build", ".dart_tool", and "target", and all three mobile validators return "status == 'PASS'" |
| 3 | `scripts/ensure_bindings_flutter.sh` | "sweep_stale_rust_profiles()" runs, "bootstrap_worktree.sh" runs on the Flutter worktree, and "sync_contracts.py ack --rfc RFC-001 RFC-002" followed by "sync_contracts.py check --rfc RFC-001 RFC-002 --strict" execute | "target/llvm-cov-target" is removed while "target/release" is preserved, "scripts/ensure_bindings_flutter.sh" executes idempotently creating its marker file, and both "sync_contracts.py" commands exit 0 acknowledging and verifying both "RFC-001" and "RFC-002" |
| 4 | `integrate_branch.py verify-tier --base main --format json` | "integrate_branch.py verify-tier --base main --format json" and "integrate_branch.py land --base main --verified <sha> --title '[BATCH-2B] Land feature'" execute, and "sdd-workspace docs/plans/demo.md" runs from both the main checkout and ".worktrees/epic-b" | "verify-tier" returns "changed_test_files == ['tests/test_new_feature.py']", "land" exits 0 creating a two-parent merge commit with title "'[BATCH-2B] Land feature'", and both "sdd-workspace" invocations print the exact same canonical path under the primary checkout root |
| 5 | `scripts/verify.sh` | "scripts/verify.sh" Section "58" registration is audited, "env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet" runs, and the cross-subsystem workflow executes | Section "58" registers all 5 "tests/test_qpbs_*_integration.py" suites with "test_qpbs_e2e_acceptance_integration.py" smoke-eligible, "--static-only --quiet" exits 0, and every cross-subsystem check exits 0 |

## Sign-off
- [ ] All steps completed manually with expected outcomes verified.
- **Reviewer / Date:** __________________

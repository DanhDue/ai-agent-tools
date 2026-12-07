# Release Notes: d3nexus v1.42.0

- **Release Date:** December 7, 2026
- **Version:** `1.42.0`
- **Git Tag:** `v1.42.0`, `d3nexus--v1.42.0`

---

## Executive Summary

`v1.42.0` ships **Dev-Lifecycle & Task-Observer Remediation** (`0a8cfdb7`), **Claude Quota Keychain Sync & Tasks Dashboard Epic Hygiene** (`138a3dfc`), and **12 Production Bug Fixes (`#2058`, `#2249`, `#2293`, `#2310`, `#2312`, `#2314`, `#2317`, `#2318`, `#2319`, `#2320`, `#2328`, `#2330`)** (`4dc9d167`) across worker-pool APFS CoW caching, Rust `sccache` configuration, task contract validation, headless subagent dispatch, external review pre-checks, shared contract scanning, secondary worktree `.vscode/settings.json` hygiene, and Web/Rust/Flutter quality providers.

---

## 1. Worker Pool APFS CoW Mtimes, `sccache` Incremental Guard & Outbound Slot Symlinks (`#2312`, `#2314`, `#2058`)

- **Worker-pool slot mtime mirroring & duplicate test-binary pruning (`manage_worker_pool.py`, `scripts/_worktree_storage.py`, `#2312`)**:
  - `link_shared_caches()` (invoked during `init_slots` and `sync_slot`) now calls `mirror_source_mtimes(main_wt, slot_wt)` whenever `cow_copy` mounts (such as `target/`) are materialized, preventing checkout-time `.rs` mtimes from invalidating CoW-cloned Cargo fingerprints across `slot-1` and `slot-2`.
  - `prune_duplicate_rust_test_binaries()` removes superseded multi-hash executable test binaries and matching `.d` files in `target/debug/deps` across waves while disambiguating Cargo `.fingerprint` unit metadata and preserving `.rlib`/`.rmeta`/proc-macro libraries.
- **Opt-in `sccache` on incremental Cargo builds (`scripts/_worktree_storage.py`, `#2314`)**:
  - `build_rust_cache_env()` skips auto-injecting `RUSTC_WRAPPER=sccache` by default when Cargo incremental compilation is active (`CARGO_INCREMENTAL` unset or `!= "0"`), eliminating uncacheable `-C incremental` wrapper spawns alongside APFS CoW `target/` caches.
  - Explicit `D3NEXUS_SCCACHE=1` (or cold `CARGO_INCREMENTAL=0`) activates `sccache`, pairs `D3NEXUS_SCCACHE=1` with `CARGO_INCREMENTAL=0`, and anchors `SCCACHE_BASEDIRS` to the shared repository/worktree parent prefix.
- **Outbound `symlink` leaf validation inside pooled slots (`_stack_lifecycle_registry.py`, `#2058`)**:
  - `_load_pool_mounts_with_errors()` passes `allow_symlink_leaf=(raw_mode == "symlink")` so `PoolWorkspaceStrategy.from_repo(slot_wt)` validates outbound slot symlinks (`node_modules`, `.venv`) cleanly without weakening `cow_copy` or `..` traversal guards.

---

## 2. Task Contract Validators, Wrapper Path Resolution & Headless Dispatch (`#2249`, `#2330`, `#2319`)

- **Whole-crate Rust in-source unit-test check (`check_task_contract.py`, `dev-designer/references/*`, `#2249`)**:
  - `check_rust_insource_unit_tests()` flags Rust tasks modifying existing `<crate>/src/*.rs` in crates containing `#[cfg(test)]` / `#[test]` when every non-RED verification row only targets `--test <integration_bin>`, guiding authors to run `cargo test -p <crate> --lib` in `REGRESSION`.
- **Non-chdir `uv --project` vs chdir `uv --directory` (`_stack_lifecycle_registry.py`, `check_task_contract.py`, `#2330`)**:
  - Excludes non-chdir `uv --project` / `--project=` from `_extract_monorepo_dir_wrapper()` and normalizes `..` segments via `posixpath.normpath` in `_resolve_target_with_wrapper_dir()`.
- **Device/live `Downstream Callers` catch-22 & PTY `stdin` isolation (`check_task_contract.py`, `task_contract.py`, `agy_dispatch.py`, `dev_config.py`, `#2319`)**:
  - Exempts `integration_test/` and HLD `live`/`needs:` paths from host `Downstream Callers` row requirements, allows `TIER-C`/`REGRESSION` rows with declared `Needs:` that record `BLOCKED ("unset: <VAR>")` on headless hosts to defer when host test rows pass, and sets `stdin=subprocess.DEVNULL` (with `start_new_session=True` on `zsh -ic` preflight/wave children) to prevent `SIGTTIN` stalls.

---

## 3. External Review Live-BDD Filter, Contract Sync Route Matcher & Worktree Title Hygiene (`#2318`, `#2317`, `#2320`)

- **Rust `.rs` & Cargo `--test` exclusion on skipped live BDD suites (`run_external_review.py`, `#2318`)**:
  - `collect_facts()` includes `.rs` test files and named Cargo `--test <stem>` / `--test=<stem>` targets when filtering BDD scenario IDs covered solely by skipped `Integration results (live, needs: ...)` commands.
- **Same-file parameterized route matching & satellite `--domain` auto-detection (`sync_contracts.py`, `dev-brainstorming/SKILL.md`, `#2317`)**:
  - `scan_target_codebase()` matches ordered route segments (`{param}`, `:param`, `$param`, `${...}`) and 2-tier HTTP verb compatibility within the same file instead of a global cross-file substring bag, and `resolve_default_domain()` auto-detects the satellite domain across `brief`, `check`, and `ack`.
- **Secondary worktree tracked `.vscode/settings.json` guard (`resume_context.py`, `sync_contracts.py`, `verify_polyglot_registry.py`, `run_external_review.py`, `#2320`)**:
  - `sync_window_title()` skips mutating git-tracked `.vscode/settings.json` inside secondary git worktrees (`.git` file), and clean-tree verifiers tolerate benign `window.title` / bar-color metadata diffs.

---

## 4. Quality Check Providers, Dev-Lifecycle Remediation & Quota/Tasks Hygiene (`#2328`, `#2293`, `#2310`, `0a8cfdb7`, `138a3dfc`)

- **Monorepo `ui_review` short-circuit & Playwright worktree port probing (`audit_ui_state_and_styles.py`, `run_playwright_harness.py`, `#2328`)**:
  - Short-circuits monorepo `ui_review` with `NOT_APPLICABLE` (`scope_unmodified`) when the repository diff against `--base-ref` touches zero UI files under `--project-root`, and adds `is_port_available()`, `resolve_worktree_port()`, and `--auto-worktree-port` to avoid host port collisions and detect early `webServer` exits.
- **Disk headroom protection (`validate_rust_quality.py`, `validate_flutter_quality.py`, `#2293`, `#2310`)**:
  - Prunes `target/debug/incremental` before `cargo llvm-cov` when free disk headroom drops below `10 GiB`, and reaps inactive `lsof`-verified `$TMPDIR/flutter_tools.*` (`flutter_test_*`) bundles before and after Flutter test runs.
- **Dev-Lifecycle remediation & Quota/Tasks updates (`0a8cfdb7`, `138a3dfc`)**:
  - Ships `d3nexus obs-search|obs-close|lifecycle-runner|check-spec-path`, `observation_log_tools.py check`, canonical `_state_envelope.py` multi-slot pool isolation, unified Stage 2/3 contract validators, bounded idle-stall watchdogs, real-time `dispatch --log` streaming, `--profile` review pinning, hypervisor/Docker process safety (`_process_safety.py`), Claude Keychain OAuth sync (`agy_quota.py`), and `check-tasks` Section II epic state hygiene.

---

## Verifications & Quality Gates Passed

- `bash scripts/verify.sh --full`: **189 test suites PASS** (`PASS — safe to publish`), including Sections 42 and 43.
- `@quality_check` (`--profile epic`): **GATE_VERDICT: PASS** (`architecture`, `format`, `lint`, `test`, `type_check` all `GATE_PASS`).

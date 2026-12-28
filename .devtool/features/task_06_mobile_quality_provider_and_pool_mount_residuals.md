---
id: "task_06_mobile_quality_provider_and_pool_mount_residuals"
status: "backlog"
priority: "medium"
assignee: null
epic: "mobile_quality_provider_parity_followups"
dueDate: null
created: "2026-12-28T11:25:00+07:00"
modified: "2026-12-28T11:25:00+07:00"
completedAt: null
labels: ["quality_check", "mobile", "worker_pool", "cache"]
order: "a06"
---

# Follow-up 06: Mobile Quality Provider Parity and Pool-Mount Residuals

Source: observations `#2338` (open mobile parity gaps) and `#2337` (residual gaps left after `validate_pool_mounts` landed in epic `3f636f58`), triaged on 2026-12-28.

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`dev-designer` or `writing-plans` before anyone implements it.

## Problem

Epic `3f636f58` delivered part of `#2337` and `#2338` in the kit: `validate_pool_mounts` in
`skills/quality_check/resources/scripts/_provider_manifest_common.py` rejects `symlink` mounts on
`.gradle`, `.build`, `build`, `.dart_tool`, and `target` (`forbidden_symlink_pool_mount`), the
scaffolder writes `cow_copy` mounts, default `heavy_capabilities` exist for Flutter/Android/iOS,
the `docs`/`.devtool` test-closure check exists, and `run_preflight()` / `--preflight` helpers
live in the three mobile validators.

The items below remain open.

## Open Items — Kit (`ai-agent-tools`)

1. **Wire `run_preflight()` / `--preflight` (from `#2338`).** Nothing currently invokes
   `run_preflight` (`verify_polyglot_registry.py` has no reference, and no mobile quality skill
   documents `--preflight`). Wire it into the registry/runner flow or document and test the exact
   invocation contract.
2. **Mobile `capability_cache` closure templates and checker (from `#2338`).** Add hermetic
   `capability_cache` closure templates and a `check_cache_closures.py` equivalent for Android,
   iOS, and Flutter providers so doc/ledger-only commits do not invalidate heavy mobile gates.
3. **Gradle batching and configuration-cache guidance (from `#2338`).** Document and reflect
   batched `./gradlew` invocations and `org.gradle.configuration-cache=true` (plus `maxParallelForks`
   and daemon heap guidance) in `setup_quality_check` / `android-quality-check`.
4. **Stale-build and DerivedData pruning (from `#2338`).** Add `< 12 GiB` stale-build /
   DerivedData / KSP pruning guidance and validator/preflight hooks for Android and iOS.
5. **Pool-loader symlink guard (from `#2337`).** `_stack_lifecycle_registry.py`'s pool loader
   has no forbidden-symlink check and still creates symlinks for worker slots provisioned before
   a gate runs. Enforce the same mutable build-directory check there as `validate_pool_mounts`.
6. **Extend `warm-base --stack` beyond `rust` and `dart` (from `#2337`).** Add Android/iOS
   `warm-base` support (or document the explicit boundary) for APFS `cow_copy` slot seeding.
7. **Host-level shared cache guidance for Android and iOS (from `#2337`).** Update
   `android-quality-check`, `ios-quality-check`, and `setup_quality_check` to direct immutable
   shared caches to host user-level locations (`~/.gradle/caches/build-cache-1`, SwiftPM global
   package cache) while keeping per-worktree mutable dirs isolated via `cow_copy`.

## Open Items — Target Mobile Repositories (Separate Epics, Not Kit Commits)

Track and execute these inside each target repository:

- **Android (`android_digital_wallet`)**: Enable `org.gradle.configuration-cache=true` (verify
  plugin compatibility), tune JUnit `maxParallelForks` and daemon heap across worktrees, add
  `heavy_capabilities` + hermetic `capability_cache` closures guarded by
  `check_cache_closures.py`, switch `.gradle`/`build` `pool_mounts` to `cow_copy` + global
  `~/.gradle/caches/build-cache-1`, and add `< 12 GiB` disk preflight and stale-build cleanup.
- **iOS (`ios_digital_wallet`)**: Switch `.build` and `ArchTests/.build` `pool_mounts` from
  `symlink` to `cow_copy`, add `heavy_capabilities` + `capability_cache` closures for `lint`,
  `architecture`, and `acceptance` (plus stamp reuse where suites overlap), and add pre/post
  `*.profraw` and DerivedData `< 12 GiB` `ENOSPC` hygiene guards.
- **Flutter (`nexus`)**: Port transitive Merkle per-package LCOV slice caching and Longest-Job-First
  higher-worker scheduling into `scripts/run_flutter_tests.py`, prune `docs` and `.devtool/**`
  from `capability_cache.test.closure`, and add a `check_cache_closures.py` regression test.

## Acceptance Direction

- Split kit work from per-repo epics when scheduling.
- Confirm each kit guard against real provider manifests with negative tests in `tmp_path`
  fixtures before release.
- Re-check live target-repo manifests before opening each target-repo epic, because state may
  have moved since 2026-12-08.

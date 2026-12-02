# ios_digital_wallet: plugin adaptation and Gate 4 speed plan (handoff prompt)

Paste this into a session opened in
`/Users/danhdueexoictif/AllProjects/digital_wallet/ios_digital_wallet`. Use
`/d3nexus:dev-brainstorming` then `/d3nexus:writing-plans` (one plan, not an epic). Stop for design
approval before editing anything.

## Preconditions

- The installed d3nexus plugin contains the `gate4_throughput` epic (planned release 1.38.0). Check:
  `python3 "$D3NEXUS_KIT"/skills/quality_check/resources/scripts/verify_polyglot_registry.py --help | grep -- --no-fail-fast`
  must print a line. If it prints nothing, stop: the plugin is too old.
- `git status --porcelain` is empty (it was on 2026-12-01; branch `develop`, no extra worktree).
- Read `$D3NEXUS_KIT/skills/quality_check/references/gate4-speed-guide.md` first.
- Related but separate: the staged skill updates for observations `#2036` to `#2038`
  (`docs/tmp/ios-native-quality-check-adaptation-prompt.md` in the kit repository) change the kit,
  not this repository. This plan does not depend on them.

## Current state (2026-12-01)

- `.agents/quality/ios-quality.json` is registered as provider `ios-core` with profiles `pr`,
  `epic`, `scheduled` and `release`, and `pool_mounts` is declared. The repository is already
  wired to the plugin; this plan brings it up to the current contract.
- Telemetry holds 36 runs: 25 `epic` passed, 1 `epic` failed, 10 `pr` passed, most on one day.
  That is too thin to rank bottlenecks with confidence.
- The manifest declares no `heavy_capabilities`. `architecture`
  (`swift test --package-path ArchTests`) is the slowest recorded capability and does not count
  as heavy.
- In every profile `architecture` is third, after `format` and `lint` and before the cheap checks
  `boundaries`, `license`, `anti_stub`, `security` and the audit and impact checks.
- `test` (`./scripts/test_packages.sh`) writes `.build/coverage/lcov.info`; `coverage` and
  `diff_coverage` read it.

## Scope

1. **Measure.** Three `--profile epic --execute` runs on a clean `develop`, the first after
   removing `.build` for `ArchTests` (cold) and two warm. Record per-capability durations.
2. **Declare `heavy_capabilities`**: `architecture`, `test`, `coverage`, `diff_coverage`,
   `acceptance`. Add `lint` only if step 1 shows `swiftlint --strict` takes more than a few
   seconds.
3. **Order cheap before heavy** in every profile: move `boundaries`, `license`, `anti_stub`,
   `security` and the audit and impact checks ahead of `architecture`. One run then reports every
   cheap failure before fail-fast stops at the first heavy capability.
4. **Declare `capability_cache` for `architecture`**: closure `ArchTests`, `Packages`, `Features`
   and `App`; key command `swift --version`. Confirm against what the architecture tests read
   (`Project.swift`, `Tuist/` and `Workspace.swift` belong in the closure if the tests parse the
   project graph).
5. **Consider `capability_cache` for `test`** only after step 1: closure `Packages`, `Features`,
   `App` and `scripts/test_packages.sh`; artifact `.build/coverage/lcov.info`. Skip it if `test`
   is already fast when nothing changed.
6. **Validate the manifest** against the plugin's current schema with
   `/d3nexus:setup_quality_check` in inspection mode, and fix any key it reports.
7. **Isolate shared test state.** Read "Host load gate and worktree tokens" in the speed guide.
   Key every resource the test suites share at run time (database or schema name, fixed port,
   temp path) on `D3NEXUS_WORKTREE_ID`, falling back to a constant when the variable is unset.

## Verification

- Second `epic` run on an unchanged tree: `architecture` reports
  `cache_hit: reused PASS from <sha>`.
- A documentation-only commit after a passing run: `architecture` still hits. Editing one file
  under `Packages/`: it misses and runs.
- Break formatting on purpose: every cheap capability still reports; `architecture`, `test` and
  `coverage` are `BLOCKED` with `skipped_after_failure`.
- `/d3nexus:quality_check` profile `epic` returns PASS on the final commit, with the before and
  after durations recorded in the plan.

## Constraints

- No `git push` without explicit permission. Commit format `[QUALITY] <title>`, no trailer lines.
- Do not change any coverage floor in `.agents/quality/coverage_floors.json`.
- Do not remove a capability from a profile.

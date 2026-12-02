# ios_digital_wallet: plugin adaptation and Gate 4 speed plan (handoff prompt)

Open a session in
`/Users/danhdueexoictif/AllProjects/digital_wallet/ios_digital_wallet`
and paste the whole block below into it. Use the copy button of the block; everything inside
the block is the prompt.

````markdown
# ios_digital_wallet: plugin adaptation and Gate 4 speed plan

Use `/d3nexus:dev-brainstorming` then `/d3nexus:writing-plans` (one plan, not an epic). Stop for design
approval before editing anything.

## Preconditions

- The installed d3nexus plugin is release 1.38.0 or later: it contains the `gate4_throughput` epic
  and the host load gate. Each of these two commands must print a line; if either prints nothing,
  stop: the plugin is too old.
  `python3 "$D3NEXUS_KIT"/skills/quality_check/resources/scripts/verify_polyglot_registry.py --help | grep -- --no-fail-fast`
  `grep -m1 D3NEXUS_HOST_LOAD_MAX "$D3NEXUS_KIT"/skills/quality_check/references/gate4-speed-guide.md`
- `git status --porcelain` is empty (it was on 2026-12-02; branch `develop`, no extra worktree).
- Read `$D3NEXUS_KIT/skills/quality_check/references/gate4-speed-guide.md` first, including its
  section "Host load gate and worktree tokens".
- Other agent sessions share this host. A run that ends `BLOCKED` with blocker code `host_busy`
  means the host was overloaded, not that the candidate is wrong: run the gate again when the host
  is idle and never start a fix round for it.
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
   Time every measured run on a settled host: start it only when the first number of
   `sysctl -n vm.loadavg` is below half the CPU count, and leave two minutes between runs. A run
   started right after another heavy run waits 30 to 60 s at the host load gate; a run whose
   stderr shows `[waiting for host load]` is not a valid timing.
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
- Do not set any `D3NEXUS_HOST_*` variable in repository files or manifests; they are per-host
  settings. A `host_busy` result is never fixed in code.
````

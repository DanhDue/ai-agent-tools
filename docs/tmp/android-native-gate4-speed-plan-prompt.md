# android_digital_wallet: plugin adaptation and Gate 4 speed plan (handoff prompt)

Open a session in
`/Users/danhdueexoictif/AllProjects/digital_wallet/android_digital_wallet`
and paste the whole block below into it. Use the copy button of the block; everything inside
the block is the prompt.

````markdown
# android_digital_wallet: plugin adaptation and Gate 4 speed plan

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

## Current state (2026-12-01)

- `.agents/quality/android-quality.json` is registered as provider `android-core` with profiles
  `pr`, `epic`, `scheduled` and `release`, and `pool_mounts` is declared. The repository is
  already wired to the plugin; this plan brings it up to the current contract.
- Telemetry holds 5 runs, all `epic` and all passed. That is too thin to rank bottlenecks.
- The manifest declares no `heavy_capabilities`. `format` (`spotlessCheck`), `lint` (`detekt`),
  `bcv` (`apiCheck`) and `architecture` (`:konsist-test:test`) are four separate Gradle
  invocations and none of them counts as heavy, so fail-fast never stops before them and they are
  not bounded by the host heavy-slot limit.
- `acceptance` (`./scripts/acceptance_check.sh`) is defined but appears in no profile.
- `coverage` and `diff_coverage` run `jacocoTestReport` on the `.exec` files that `test` left
  behind. `gradle.properties` enables `org.gradle.parallel` and `org.gradle.caching`; the
  configuration cache is not enabled.

## Scope

1. **Measure.** Three `--profile epic --execute` runs on a clean `develop`: one after
   `./gradlew --stop` (cold daemon) and two warm. Record per-capability durations. In the logs
   under `build/quality/android-core/runs/`, check that `test` executed tests rather than
   reporting every task `UP-TO-DATE`, `FROM-CACHE` or `NO-SOURCE`.
   Time every measured run on a settled host: start it only when the first number of
   `sysctl -n vm.loadavg` is below half the CPU count, and leave two minutes between runs. A run
   started right after another heavy run waits 30 to 60 s at the host load gate; a run whose
   stderr shows `[waiting for host load]` is not a valid timing.
2. **Declare `heavy_capabilities`**: `format`, `lint`, `bcv`, `architecture`, `test`, `coverage`,
   `diff_coverage`, `acceptance`. A declared list replaces the default heavy set, so it must name
   every heavy capability, as this one does. The cheap Python checks already come first in every
   profile, so no reordering is needed.
3. **Decide `acceptance`.** Either add it to profile `release` (as `ios_digital_wallet` does) or
   remove the capability. A defined capability that no profile runs is dead configuration.
4. **Gradle configuration time.** If step 1 shows that each Gradle capability spends more than a
   few seconds configuring, evaluate `org.gradle.configuration-cache=true`. Adopt it only if every
   capability still passes and the warm total drops measurably. Keep one capability per check so
   reports stay separate.
5. **Do not declare `capability_cache` for Gradle tasks.** Gradle's own up-to-date checks and
   build cache already cover them, and a second cache on top can return a stale PASS.
6. **Validate the manifest** against the plugin's current schema with
   `/d3nexus:setup_quality_check` in inspection mode, and fix any key it reports.
7. **Isolate shared test state.** Read "Host load gate and worktree tokens" in the speed guide.
   Key every resource the test suites share at run time (database or schema name, fixed port,
   temp path) on `D3NEXUS_WORKTREE_ID`, falling back to a constant when the variable is unset.

## Verification

- Break formatting on purpose (`spotlessCheck` fails): `lint`, `bcv`, `architecture`, `test` and
  `coverage` are `BLOCKED` with `skipped_after_failure`, and the run ends in seconds.
- Two sessions running Gate 4 at once on this host do not run more than the host heavy-slot limit
  of Gradle capabilities together.
- `/d3nexus:quality_check` profile `epic` returns PASS on the final commit, with the before and
  after durations recorded in the plan.

## Constraints

- No `git push` without explicit permission. Commit format `[QUALITY] <title>`, no trailer lines.
- Do not change any coverage floor in `.agents/quality/coverage_floors.json`.
- Do not merge the Gradle checks into one invocation; per-capability results are part of the
  quality contract.
- Do not set any `D3NEXUS_HOST_*` variable in repository files or manifests; they are per-host
  settings. A `host_busy` result is never fixed in code.
````

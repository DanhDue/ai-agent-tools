# nexus: Gate 4 speed plan (handoff prompt)

Open a session in
`/Users/danhdueexoictif/AllProjects/nexus`
and paste the whole block below into it. Use the copy button of the block; everything inside
the block is the prompt.

````markdown
# nexus: Gate 4 speed plan

Use `/d3nexus:dev-brainstorming` then `/d3nexus:writing-plans` (one plan, not an epic). Stop for design
approval before editing anything.

## Preconditions

- The installed d3nexus plugin is release 1.38.0 or later: it contains the `gate4_throughput` epic
  and the host load gate. Each of these two commands must print a line; if either prints nothing,
  stop: the plugin is too old.
  `python3 "$D3NEXUS_KIT"/skills/quality_check/resources/scripts/verify_polyglot_registry.py --help | grep -- --no-fail-fast`
  `grep -m1 D3NEXUS_HOST_LOAD_MAX "$D3NEXUS_KIT"/skills/quality_check/references/gate4-speed-guide.md`
- No epic is in flight and `git status --porcelain` is empty. On 2026-12-02 the checkout had 7
  modified files and no extra worktree.
- Read `$D3NEXUS_KIT/skills/quality_check/references/gate4-speed-guide.md` first, including its
  section "Host load gate and worktree tokens".
- Other agent sessions share this host. A run that ends `BLOCKED` with blocker code `host_busy`
  means the host was overloaded, not that the candidate is wrong: run the gate again when the host
  is idle and never start a fix round for it.

## Measured baseline (telemetry up to 2026-12-01)

- `flutter-core`: 42 runs, median 34 s, p90 102 s, 21% failed. `test` is 76% of the time, and 6 of
  the 9 failed runs failed in `test`.
- The configuration is already sound: `test` writes the lcov file and `coverage` and
  `diff_coverage` read it. Only `test` is worth optimizing. This is a small plan.

## Scope

1. **Re-measure.** One `--profile epic --execute` run on a clean `develop`; record per-capability
   durations.
   Time every measured run on a settled host: start it only when the first number of
   `sysctl -n vm.loadavg` is below half the CPU count, and leave two minutes between runs. A run
   started right after another heavy run waits 30 to 60 s at the host load gate; a run whose
   stderr shows `[waiting for host load]` is not a valid timing.
2. **Declare `capability_cache` for `test`**: closure `lib`, `packages`, `test`, `pubspec.lock`
   and `pubspec.yaml`; artifacts `.ci-reports/lcov.info` and `.ci-reports/lcov_meta.json`; key
   command `fvm flutter --version`.
   - First read what `scripts/run_flutter_tests.py` writes into `lcov_meta.json` and what
     `scripts/check_lcov_threshold.py --verify-meta` checks. If the meta file binds the report to
     a commit, a restored report will fail verification on a later commit. In that case either
     bind the meta to the closure content instead, or do not cache `test`.
   - Add `features` or other directories to the closure only if the tests read them.
3. **Order cheap before heavy** in profiles `pr` and `epic`. `analyze` is heavy and is second
   today, so a `format` failure blocks the cheap checks after it. Move `boundaries`,
   `architecture`, `anti_stub`, `security`, the audit and impact checks and `license` ahead of
   `analyze`.
4. **Isolate shared test state.** Read "Host load gate and worktree tokens" in the speed guide.
   Key every resource the test suites share at run time (database or schema name, fixed port,
   temp path) on `D3NEXUS_WORKTREE_ID`, falling back to a constant when the variable is unset.

## Verification

- Second `epic` run on an unchanged tree: `test` reports `cache_hit: reused PASS from <sha>`, and
  `coverage` and `diff_coverage` pass on the restored files.
- A documentation-only commit after a passing run: `test` still hits.
- Edit one file under `lib/`: `test` misses and runs.
- `/d3nexus:quality_check` profile `epic` returns PASS on the final commit.

## Constraints

- This repository is a Satellite: `shared-contracts/` is a read-only symlink. Never stage it.
- No `git push` without explicit permission. Commit format `[QUALITY] <title>`, no trailer lines.
- Do not change any coverage threshold or remove a capability from a profile.
- Do not set any `D3NEXUS_HOST_*` variable in repository files or manifests; they are per-host
  settings. A `host_busy` result is never fixed in code.
````

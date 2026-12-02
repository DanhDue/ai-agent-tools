# nexus: Gate 4 speed plan (handoff prompt)

Paste this into a session opened in `/Users/danhdueexoictif/AllProjects/nexus`. Use
`/d3nexus:dev-brainstorming` then `/d3nexus:writing-plans` (one plan, not an epic). Stop for design
approval before editing anything.

## Preconditions

- The installed d3nexus plugin contains the `gate4_throughput` epic (planned release 1.38.0). Check:
  `python3 "$D3NEXUS_KIT"/skills/quality_check/resources/scripts/verify_polyglot_registry.py --help | grep -- --no-fail-fast`
  must print a line. If it prints nothing, stop: the plugin is too old.
- No epic is in flight and `git status --porcelain` is empty. On 2026-12-01 the checkout had 9
  modified files and one extra worktree.
- Read `$D3NEXUS_KIT/skills/quality_check/references/gate4-speed-guide.md` first.

## Measured baseline (telemetry up to 2026-12-01)

- `flutter-core`: 42 runs, median 34 s, p90 102 s, 21% failed. `test` is 76% of the time, and 6 of
  the 9 failed runs failed in `test`.
- The configuration is already sound: `test` writes the lcov file and `coverage` and
  `diff_coverage` read it. Only `test` is worth optimizing. This is a small plan.

## Scope

1. **Re-measure.** One `--profile epic --execute` run on a clean `develop`; record per-capability
   durations.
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

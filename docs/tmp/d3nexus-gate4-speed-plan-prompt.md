# D3Nexus: Gate 4 speed plan (handoff prompt)

Paste this into a session opened in `/Users/danhdueexoictif/AllProjects/D3Nexus`. Use
`/d3nexus:dev-brainstorming` then `/d3nexus:writing-plans` (one plan, not an epic). Stop for design
approval before editing anything.

## Preconditions

- The installed d3nexus plugin contains the `gate4_throughput` epic (planned release 1.38.0). Check:
  `python3 "$D3NEXUS_KIT"/skills/quality_check/resources/scripts/verify_polyglot_registry.py --help | grep -- --no-fail-fast`
  must print a line. If it prints nothing, stop: the plugin is too old.
- No epic is in flight in this repository and `git status --porcelain` is empty. On 2026-12-01 the
  checkout had 25 modified files and one extra worktree; start at an epic boundary.
- Read `$D3NEXUS_KIT/skills/quality_check/references/gate4-speed-guide.md` first. It defines
  `heavy_capabilities`, `capability_cache`, fail-fast and where timings are recorded.

## Measured baseline (telemetry up to 2026-12-01)

| Provider | Runs | Median | p90 | Failed | Where the time goes |
|---|---|---|---|---|---|
| `rust-core` | 79 | 162 s | 736 s | 18% | `acceptance` 37% and `coverage` 27% of repository time |
| `web-quality` | 60 | 98 s | 191 s | 35% | one merged `web` step, no per-capability data |
| `python-core` | 41 | 8 s | 17 s | 4% | negligible |

- Since `scripts/quality/cached_cap_runner.py` landed, `acceptance` and `coverage` hit its cache in
  0 of 6 runs; `wasm` and `ffi` in 3 of 6.
- The cache key is one closure per stack. `WEB_CLOSURE_PATHS` contains `crates`, `features` and
  `apps/server/src`, and the Rust closure reaches into the web app, so most changes invalidate
  both stacks.
- `build/quality/cache` is not in `pool_mounts`, so every epic worktree starts with an empty cache.
- About 33 minutes of heavy capabilities ran after a cheap check had already failed. Fail-fast in
  the new plugin removes this without any change here.

## Scope

1. **Re-measure.** One `--profile epic --execute` run on a clean `develop`. Record per-capability
   durations for all three providers; the web provider now reports each capability separately.
2. **Accept the new manifest key.** Find every repository-local validator or key whitelist for
   `.agents/quality/*-quality.json` and make it accept the top-level `capability_cache` key.
3. **Declare `capability_cache` per capability**, each with its own `closure`, in this order of
   value: rust `acceptance`, rust `coverage`, web `test_e2e`, web `coverage`, rust `wasm`, rust
   `ffi`, python `coverage`.
   - Derive each closure from what the capability's command actually reads, not from the stack.
     A Rust capability lists the web app only if it compiles or reads it.
   - `artifacts`: the files today passed to `--restore-artifact` (for example
     `target/llvm-cov/lcov.info`, `build/coverage/web-lcov.info`,
     `build/test-results/playwright.xml`).
   - `key_commands`: toolchain versions the runner cannot see (`cargo --version`, `node --version`).
4. **Retire the repository-local cache runner** once step 3 is proven: capability commands become
   the direct commands, `cache_enable` and `cache_purge` leave the profiles, and
   `scripts/quality/cached_cap_runner.py` with its tests is removed. Profiles `scheduled` and
   `release` never read the kit cache, so no purge step is needed.
5. **Declare `heavy_capabilities`** for `web-quality` (`test_unit`, `coverage`, `test_e2e`, and
   `type_check` if step 1 shows it is slow) and `python-core` (`test`, `coverage`, `type_check`).
   Without the key only `test`, `coverage`, `diff_coverage` and `acceptance` count as heavy.
6. **Order cheap before heavy** in profiles `pr` and `epic` of `rust-core`: move `license`,
   `anti_stub`, `security` and the audit and impact checks ahead of `check` and `clippy`, so one
   run reports every cheap failure before fail-fast stops at the first heavy capability.
7. **Isolate shared test state.** Read "Host load gate and worktree tokens" in the speed guide.
   Key every resource the test suites share at run time (database or schema name, fixed port,
   temp path) on `D3NEXUS_WORKTREE_ID`, falling back to a constant when the variable is unset.

## Verification

- Second `epic` run on an unchanged tree: every cached capability reports
  `cache_hit: reused PASS from <sha>`.
- Edit one file under `apps/learning-web/src` only: Rust `acceptance` and `coverage` still hit;
  web capabilities miss.
- Edit one file under `crates/`: the Rust capabilities miss.
- A new worktree hits the cache without any copy step (records live under the git common
  directory).
- Break formatting on purpose: no heavy capability starts; the skipped ones are `BLOCKED` with
  `skipped_after_failure`.
- `/d3nexus:quality_check` profile `epic` returns PASS on the final commit.

## Constraints

- This repository is the Hub: do not change `shared-contracts/` in this plan.
- No `git push` without explicit permission. Commit format `[QUALITY] <title>`, no trailer lines.
- Do not raise or lower any coverage floor. Do not remove a capability from a profile except
  `cache_enable` and `cache_purge` in step 4.

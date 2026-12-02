# D3Nexus: Gate 4 speed plan (handoff prompt)

Open a session in
`/Users/danhdueexoictif/AllProjects/D3Nexus`
and paste the whole block below into it. Use the copy button of the block; everything inside
the block is the prompt.

````markdown
# D3Nexus: Gate 4 speed plan

Use `/d3nexus:dev-brainstorming` then `/d3nexus:writing-plans` (one plan, not an epic). Stop for design
approval before editing anything.

## Preconditions

- The installed d3nexus plugin is release 1.38.0 or later: it contains the `gate4_throughput` epic
  and the host load gate. Each of these two commands must print a line; if either prints nothing,
  stop: the plugin is too old.
  `python3 "$D3NEXUS_KIT"/skills/quality_check/resources/scripts/verify_polyglot_registry.py --help | grep -- --no-fail-fast`
  `grep -m1 D3NEXUS_HOST_LOAD_MAX "$D3NEXUS_KIT"/skills/quality_check/references/gate4-speed-guide.md`
- No epic is in flight in this repository and `git status --porcelain` is empty. On 2026-12-02 the
  checkout was clean on `develop` with three extra worktrees; start at an epic boundary.
- Read `$D3NEXUS_KIT/skills/quality_check/references/gate4-speed-guide.md` first. It defines
  `heavy_capabilities`, `capability_cache`, fail-fast, where timings are recorded, and in "Host
  load gate and worktree tokens" the `host_busy` result and the `D3NEXUS_*` tokens.
- Other agent sessions share this host. A run that ends `BLOCKED` with blocker code `host_busy`
  means the host was overloaded, not that the candidate is wrong: run the gate again when the host
  is idle and never start a fix round for it.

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
   Time every measured run on a settled host: start it only when the first number of
   `sysctl -n vm.loadavg` is below half the CPU count, and leave two minutes between runs. A run
   started right after another heavy run waits 30 to 60 s at the host load gate; a run whose
   stderr shows `[waiting for host load]` is not a valid timing.
   `rust-core` p90 was 736 s, longer than the gate's 600 s wait budget, so a second session that
   reaches Gate 4 while one such run is in progress can end `BLOCKED` `host_busy`. Count every
   `host_busy` result seen during this plan and report the count; do not tune it here.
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
5. **Declare `heavy_capabilities` only where the default set is not enough.** Without the key the
   heavy set is `test`, `test_unit`, `test_e2e`, `coverage`, `diff_coverage`, `acceptance`, `wasm`
   and `ffi`, so `web-quality` and `python-core` are already covered except for `type_check`.
   Declare the key for a provider only if step 1 shows its `type_check` (or another capability
   outside that set) is slow. A declared list replaces the default set: list every heavy
   capability of the provider in it, not only the additions.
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
- Do not set any `D3NEXUS_HOST_*` variable in repository files or manifests; they are per-host
  settings. A `host_busy` result is never fixed in code.
````

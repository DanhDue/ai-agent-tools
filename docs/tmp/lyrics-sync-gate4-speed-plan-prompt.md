# lyrics-sync: Gate 4 speed plan (handoff prompt)

Open a session in
`/Users/danhdueexoictif/AllProjects/lyrics-sync`
and paste the whole block below into it. Use the copy button of the block; everything inside
the block is the prompt.

````markdown
# lyrics-sync: Gate 4 speed plan

Use `/d3nexus:dev-brainstorming` then `/d3nexus:writing-plans` (one plan, not an epic). Stop for design
approval before editing anything.

## Preconditions

- The installed d3nexus plugin is release 1.38.0 or later: it contains the `gate4_throughput` epic
  and the host load gate. Each of these two commands must print a line; if either prints nothing,
  stop: the plugin is too old.
  `python3 "$D3NEXUS_KIT"/skills/quality_check/resources/scripts/verify_polyglot_registry.py --help | grep -- --no-fail-fast`
  `grep -m1 D3NEXUS_HOST_LOAD_MAX "$D3NEXUS_KIT"/skills/quality_check/references/gate4-speed-guide.md`
- No epic is in flight and `git status --porcelain` is empty. On 2026-12-02 an epic was running
  here (38 modified files, two extra worktrees); start at an epic boundary.
- Read `$D3NEXUS_KIT/skills/quality_check/references/gate4-speed-guide.md` first, including its
  section "Host load gate and worktree tokens".
- Other agent sessions share this host. A run that ends `BLOCKED` with blocker code `host_busy`
  means the host was overloaded, not that the candidate is wrong: run the gate again when the host
  is idle and never start a fix round for it.

## Measured baseline (telemetry up to 2026-12-01)

| Provider | Runs | Median | p90 | Failed | Where the time goes |
|---|---|---|---|---|---|
| `python-core` | 117 | 183 s | 249 s | 51% | `coverage` 52%, `test` 25% |
| `web-quality` | 95 | 13 s | 62 s | 21% | one merged `web` step |

- The problem is the failure rate, not raw speed. 30 failed runs failed first in `coverage` and 15
  in `test`, each after about three minutes.
- The latest `coverage` failure was one failing test out of 6,647, not a threshold miss. The
  runner does not tell the two apart.
- `test` uses a fixed `-n 4` on a 14-core, 64 GB host.
- About 34 minutes of heavy capabilities ran after a cheap check had already failed. Fail-fast in
  the new plugin removes this without any change here.

## Scope

1. **Re-measure.** One `--profile epic --execute` run on a clean `develop`; record per-capability
   durations. For the last 20 failed `coverage` runs in `build/quality/python-core/runs/`, count
   test failures against threshold misses.
   Time every measured run on a settled host: start it only when the first number of
   `sysctl -n vm.loadavg` is below half the CPU count, and leave two minutes between runs. A run
   started right after another heavy run waits 30 to 60 s at the host load gate; a run whose
   stderr shows `[waiting for host load]` is not a valid timing.
2. **Make `coverage` say why it failed.** `scripts/run_python_coverage.py` exits with distinct
   codes for "tests failed" and "threshold missed", and prints the failing test ids first. Add
   tests for both paths.
3. **Order cheap before heavy** in profiles `pr` and `epic` of `python-core`. `type_check` is
   heavy and is third today, so a `format` or `lint` failure blocks `boundaries`, `architecture`,
   `anti_stub`, `security`, the audit and impact checks and `schema` as well. Move those cheap
   capabilities ahead of `type_check`.
4. **Declare `capability_cache`** for:
   - `coverage`: closure `src`, `tests`, `pyproject.toml`, `uv.lock`,
     `scripts/run_python_coverage.py`, `.agents/quality/coverage_floors.json`; artifacts
     `build/quality/coverage.xml` and `build/quality/coverage.json`; key command
     `uv run python --version`.
   - `acceptance`: closure `src`, `tests/acceptance`, `pyproject.toml`, `uv.lock`.
   - Do not cache `diff_coverage`: its result depends on the base ref, which is not in the key.
   Confirm each closure against what the command reads before declaring it.
5. **Measure test workers.** Three runs each of `-n 4` and `-n 8` for `test` on the same commit
   and an idle host. Adopt `-n 8` only if the median improves by at least 20% and no test becomes
   flaky. Record the numbers in the plan.
6. **Check `heavy_capabilities` of `web-quality`.** No declaration is needed for `test_unit`,
   `coverage` and `test_e2e`: without the key the heavy set is `test`, `test_unit`, `test_e2e`,
   `coverage`, `diff_coverage`, `acceptance`, `wasm` and `ffi`. Declare the key only if step 1
   shows `type_check` or `lint` is slow, and then list every heavy capability, because a declared
   list replaces the default set.
7. **Isolate shared test state.** Read "Host load gate and worktree tokens" in the speed guide.
   Key every resource the test suites share at run time (database or schema name, fixed port,
   temp path) on `D3NEXUS_WORKTREE_ID`, falling back to a constant when the variable is unset.
8. **Take wall-clock budgets out of the parallel run.** On 2026-12-02 a gate run passed 7,545
   tests and failed two on millisecond budgets (61 ms against 50 ms; 659 ms against 150 ms).
   List the tests that assert a wall-clock budget, mark them, and run them in a serial step
   outside `-n`, or replace the assertion with a bound that does not depend on host load.

## Verification

- A deliberately failing test makes `coverage` exit with the "tests failed" code and name the
  test; a lowered fixture threshold produces the other code.
- Second `epic` run on an unchanged tree: `coverage` and `acceptance` report
  `cache_hit: reused PASS from <sha>`, and `diff_coverage` still passes on the restored
  `coverage.xml`.
- Edit one file under `src/lyrics_sync/preview/static` only: decide from step 4 whether `coverage`
  should miss (the closure is all of `src`) and record the choice.
- Break formatting on purpose: every cheap capability still reports; no heavy capability starts.
- `/d3nexus:quality_check` profile `epic` returns PASS on the final commit.

## Constraints

- This repository is a Satellite: `shared-contracts/` is a read-only symlink. Never stage it.
- No `git push` without explicit permission. Commit format `[QUALITY] <title>`, no trailer lines.
- Do not change any coverage threshold or remove a capability from a profile.
- Do not set any `D3NEXUS_HOST_*` variable in repository files or manifests; they are per-host
  settings. A `host_busy` result is never fixed in code.
````

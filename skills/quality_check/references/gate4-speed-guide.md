# Gate 4 Speed Guide

Measured and configuration-based recommendations for the repositories that run `quality_check`. They
are inputs for a plan inside each repository; this kit changes none of them. Measurements come from
the 2026-12-01 telemetry of the `gate4_throughput` epic.

## Table of Contents

- [Reading timings and declaring speed-ups](#reading-timings-and-declaring-speed-ups)
- [How heavy steps share the host](#how-heavy-steps-share-the-host)
- [Host load gate and worktree tokens](#host-load-gate-and-worktree-tokens)
- [Tuning a new host](#tuning-a-new-host)
- [D3Nexus](#d3nexus)
- [lyrics-sync](#lyrics-sync)
- [nexus](#nexus)
- [android_digital_wallet](#android_digital_wallet)
- [ios_digital_wallet](#ios_digital_wallet)

## Reading timings and declaring speed-ups

- **Where the time goes**: `.devtool/state/quality_active.json` records one step per capability with
  its duration, and `build/quality/<provider>/runs/<run_id>/<cap>.log` keeps its output. The web
  provider reports each web capability as its own step, not one `web` step. Rank capabilities by
  their share of a provider's time across runs, and look at which capability failed in the failed runs.
- **Queue time**: a capability's `duration` includes the time it queued. A capability that took a
  host heavy slot also records `slot_wait_seconds` (until the slot was held) and
  `host_load_wait_seconds` (inside the load gate), 0.0 when it did not wait, rounded to 3
  decimals, on its check in the provider result and on its step in `quality_active.json`.
  `run_task_checks.py` records `slot_wait_seconds` and `test_state_wait_seconds` on each row it
  ran under a slot or the test-state lock, in `runs.<red|verify|measure>.rows[]` of the task
  evidence JSON. Other checks, steps and rows carry no such field, and none of them enters a
  verdict, hash or fingerprint.
- **Capability order**: a provider runs its capabilities in the declared order, with one exception in
  every profile: a fast static capability declared after the first heavy one runs just before that
  one. These are `format`, `lint`, `type_check`, `ui_audit`, `ui_review`, `style_audit`,
  `divergence`, `license`, `anti_stub`, `boundaries`, `security`, `pr_diff_audit`, `contracts` and
  `contract_diff`, unless the manifest declares the name heavy; none of them may read the output of a
  heavy capability. `--plan` shows the resulting order. In profiles `pr` and
  `epic`, once a capability has failed, the next heavy capability and every later one are recorded
  `BLOCKED` with blocker code `skipped_after_failure`; `--no-fail-fast` runs them all, and profiles
  `scheduled` and `release` always do. List other cheap capabilities before heavy ones.
- **`heavy_capabilities`**: the capabilities that take a host heavy slot
  ([How heavy steps share the host](#how-heavy-steps-share-the-host)) and that fail-fast treats as
  expensive. Without the key the heavy set is `test`,
  `test_unit`, `test_e2e`, `coverage`, `diff_coverage`, `acceptance`, `wasm` and `ffi`. A declared
  list replaces that set, so it must name every heavy capability, not only the additions.
- **`capability_cache`**: an optional top-level map from capability name to `closure` (required),
  `artifacts`, `required_outputs` and `key_commands`. A passing run is reused while the tracked
  `closure` is unchanged and every `required_outputs` path in the active worktree is unchanged too;
  the check then reports `cache_hit: reused PASS from <sha>` (shown as `(cache_hit: <short_sha>)`
  in `--compact` output). Records live under `<git common dir>/d3nexus/quality-cache/` and are
  shared by every worktree; profiles `scheduled` and `release` never read them. Use `--plan` to
  preview dry-run cache hits via `_capability_cache.peek()` without side effects, and `--no-cache`
  to force live execution while refreshing clean `PASS` records.
  - `closure`: repo-relative paths whose content decides the result. Entries are tracked
    directories or files; no glob or pathspec syntax (`*`, `?`, `[`, a leading `:`). A path that is
    not tracked at `HEAD` leaves the capability uncached and it runs live. **Derive `closure`
    mechanically** — trace every `import`/`export`/`part` directive, config/manifest file read,
    fixture/data read, and codegen/build configuration touched by the capability rather than
    eyeballing top-level directories (omitting a workspace manifest, sibling feature dir, or
    shared script produces false stale `PASS` cache hits).
  - `artifacts`: repo-relative files the capability writes; they are restored on a hit. **Never
    cache a capability whose restored artifacts stamp a commit SHA, timestamp, or run-specific
    metadata** that downstream validators compare against `HEAD`.
  - `required_outputs`: safe repo-relative file or non-empty directory paths (no globs or `..`)
    that must already exist in the active worktree before a cache hit is served or stored (for
    example `"required_outputs": ["target/bindings.wasm", "pkg"]`). When any path is absent or an
    empty directory, lookup misses with `required_output_missing` without partial writes and runs
    the capability live. The record keeps a content digest of each path, so output left by an older
    build, or an extra file in a listed directory, misses with `required_output_changed`. A build
    that does not write the same bytes every time therefore hits only where that output was built.
    A directory that holds a linked folder, or anything that cannot be read, is never cached
    (`required_output_unreadable`), so do not list `node_modules` or similar dependency folders.
  - `key_commands`: argv lists whose output joins the key, for toolchain versions the runner cannot see.
  - **Split `coverage` vs `diff_coverage` & `base_ref_moved`**: Keep full-suite `coverage` free of `{base_ref}` and isolate `{base_ref}` inside `diff_coverage`. `verify_polyglot_registry.py --plan` warns whenever a heavy capability embeds `{base_ref}`, and `_capability_cache.lookup()` / `peek()` miss with reason `base_ref_moved` when `base_sha` or `merge_base_sha` changes.
  - **3-run verification protocol**: before adopting any new `capability_cache` entry, prove it in
    3 runs — (1) cold run populates cache and passes, (2) clean warm repeat hits cache (`cache_hit`)
    with valid restored artifacts, and (3) mutating one closure input misses cache and re-executes.
- Repository-local manifest key whitelists must accept `capability_cache` (and any other additive
  schema field) before a manifest declares it.
- After per-capability web events, re-measure the web provider before changing its profile.

```json
{
  "heavy_capabilities": ["test", "coverage"],
  "capability_cache": {
    "coverage": {
      "closure": ["src", "tests", "pyproject.toml"],
      "artifacts": ["coverage.xml"],
      "key_commands": [["python3", "--version"]]
    }
  }
}
```

## How heavy steps share the host

### Machine-Wide Heavy-Gate Turn (`heavy_gate_turn.lock`)

In addition to per-step heavy slots, every `epic` and `release` gate run acquires the exclusive
machine-wide lock `$REAL_HOME/.d3nexus/locks/heavy_gate_turn.lock` (resolving past
`antigravity_homes/<profile>`) and records sanitized holder metadata (repo, epic, phase, pid,
started — no emails or profile names) in `heavy_gate_holder.json`. Kernel `flock` releases
immediately on `SIGKILL`. Configure the wait limit with `D3NEXUS_GATE_TURN_WAIT` (default `7200` s).
Inspect the live holder via `d3nexus landing-queue status`.

All repositories on a host share one set of slots under `$REAL_HOME/.d3nexus/locks/`. A slot also
says how many cores its step uses. A heavy step starts at once when no other one runs; beside others
it starts when all of this holds, and waits with `[waiting for host slot]` otherwise:

- a slot is free;
- its cores and those of the running steps are together at most the core count of the host;
- the host has at least 8 GB of available memory and 8 GB of free disk.

A step that was never measured is charged 6 cores (`pytest` 4, `type_check` and `mypy` 2,
`diff_coverage` 1), and never more than half the budget. The runner measures each heavy step that
passes and keeps its need per project in `heavy_step_costs.json` beside the locks, so all worktrees
of a project share it. A measurement only raises the charge, because it misses processes that ended
between two samples. A step too short for three measurements keeps the default. Slots free
themselves when their process ends, also after a kill. Waiting steps have no order among
themselves, so small ones can overtake a large one; after ten minutes its cores are no longer
counted and a free slot is enough.

A Cargo step that starts alone gets more jobs than the usual 6 (the budget minus 2) and is still
charged 6, so another step may join it. An explicit `CARGO_BUILD_JOBS` wins.

| Setting | Default | Meaning |
|---|---|---|
| `D3NEXUS_HEAVY_CPU_BUDGET` | CPU count | Cores that heavy steps may use together; `0` turns the budget off and leaves only the slot count |
| `host_heavy_concurrency` in `check_quality.json`, or `D3NEXUS_HEAVY_QUALITY_SLOTS` | `4` | Highest number of heavy steps at once for this project; `0` turns the slots off. A project with a lower number may wait while the host has room |

Commands typed by hand belong in the same queue. `scripts/verify.sh` queues by itself. For anything
else use `d3nexus heavy-run [--cores <n>] [--max-wait <s>] -- <command>`: it waits up to ten minutes
and then runs the command anyway, with low priority and four Cargo jobs. The command guard refuses a
Cargo command for a whole workspace in an agent session and names the command to run; one limited
with `-p <crate>`, `--test <name>` or `--bin <name>` runs at once.

A run says what competed with it. `GATE_WARN: short="free disk 4.1 GiB" run=<id>` at the start means
that memory or disk is short. A `GATE_STEP: status=FAIL` line ends with `beside=<project>:<step>,...`
for heavy steps of other runs, `load=<ratio>` for a load above one per core and `short="..."`. The
result stays `FAIL`: the note is a reason to run the step again on a quiet host before changing code,
not a reason to pass it.

## Host load gate and worktree tokens

Before the first heavy capability of a run starts, and after it holds its host heavy slot, the
runner samples the host every 5 s. Once the host has been found idle, later heavy capabilities of
the same run start without another check, because from then on the load on the host is the run's
own. While the host is busy it waits and prints heartbeat lines ending in
`[waiting for host load]`. When the wait budget of the run is used up, the capability is
`BLOCKED` with blocker code `host_busy`: the candidate was not evaluated, so retry when the host
is idle and do not change code in response. The gate does not protect a capability that is
already running. The cores charged to other heavy steps are added to the limit, because the budget
has already let them in.

| Setting | Default | Meaning |
|---|---|---|
| `D3NEXUS_HOST_LOAD_MAX` | `1.0` | Highest allowed 1-minute load divided by the CPU count; `0` turns the load signal off (also `--host-load-max <float>` on `verify_polyglot_registry.py`) |
| `D3NEXUS_HOST_MEMORY_GATE` | `2` | macOS memory pressure level that blocks: `2` warning or above, `4` critical only, `0` off (also `--host-memory-gate {0,2,4}` on `verify_polyglot_registry.py`) |
| `D3NEXUS_HOST_LOAD_WAIT` | `600` | Seconds one runner process may wait in total, across all its capabilities |
| `VERIFY_SH_WORKERS` | CPU count minus the 1-minute load, at least `2` | Suite workers of the kit's own `scripts/verify.sh` |
| `D3NEXUS_VERIFY_HOST_LOAD_MAX` | `1.0` with `--host-load-gate` | Outer-only `scripts/verify.sh --host-load-gate` load ratio ceiling (`exit 75` `BLOCKED: host_busy` when exceeded; bypassed under `VERIFY_SH_ACTIVE=1` or `D3NEXUS_HEAVY_SLOT_HELD_DIR`) |

The gate is off wherever host heavy slots are off. Under `VERIFY_SH_ACTIVE=1` or pytest,
`D3NEXUS_HOST_LOAD_MAX` and `D3NEXUS_HOST_MEMORY_GATE` each default to off (`0`) independently
and remain off unless that specific variable is set explicitly. Both `verify_polyglot_registry.py`
and `scripts/verify.sh` scrub inherited `D3NEXUS_HOST_MEMORY_GATE`, `D3NEXUS_HOST_LOAD_MAX`, and
`D3NEXUS_HOST_LOAD_WAIT` from child processes so outer overrides never leak into nested hermetic
suites.

On standing macOS memory pressure (`memory_pressure`), `host_busy` attaches top-5 RSS processes
(`[top RSS: ...]`) and does not decay by waiting — stop after 1 blocked run and ask Role 1.0 to
free memory or approve `--host-memory-gate 4`. A verified `SIGKILL` surfaces as `BLOCKED` instead of
product `FAIL` in three cases, which use the Rule B limits of `scripts/macos_oom_guard.py`:

- The guard recorded a Rule B kill with less than 8 GB of free disk: `host_low_swap_disk`, with
  `d3nexus worktree-gc` and `target/debug/incremental` cleanup guidance. `worktree-gc` keeps a
  worktree in the bucket `IN_USE_PROTECTED` while a process uses it and for 6 hours after its last
  commit; `--quiet-hours <n>` changes the second limit, and `0` turns it off.
- The guard recorded any other kill: `host_oom_guard_kill`.
- The guard recorded nothing, free disk is below 5 GB and the host is under memory pressure now
  (`kern.memorystatus_level` at most 25, or reclaimable RAM below 15%): `host_low_swap_disk`.

### Unconditional `10.0 GiB` / `20.0 GiB` Heavy-Gate Disk Floor & Mid-Run Base Checks

Before any `epic`/`release` command executes, `preflight_low_swap_disk()` enforces an automatic
free-disk floor (`10.0` GiB when no other heavy step holds a slot, `20.0` GiB when `other_heavy_steps()`
detects a concurrent heavy step; unconditional even without memory pressure; override with
`D3NEXUS_GATE_MIN_FREE_DISK_GB` or per-project `gate_min_free_disk_gb` in
`.agents/quality/check_quality.json`, and scaled to `max(floor, 1.25 * peak_disk_gib)` when measured
peak disk usage is available), plus the
optional memory floor (`D3NEXUS_GATE_MIN_FREE_MEMORY_GB` or registry `gate_min_free_memory_gb`);
`GATE_WARN` is emitted separately by `_QualityRunCoordinator.warn_if_host_is_short()`. Below the
effective disk floor, the gate exits `BLOCKED` with `host_low_swap_disk` recommending
`d3nexus worktree-gc` and `target/debug/incremental` without deleting a valid prior PR receipt.
Non-gate callers retain the Rule B `5.0 GiB` + memory-pressure floor below.

Whenever the live base branch moves mid-run (`end_base_sha != start_base_sha`), the runner emits
`BASE_MOVED_DURING_RUN:` (listing overlapping branch-modified files, or `no overlap`) (Obs `2538`)
and always leaves `landing_certified: false`. Pre-Review runs invoked
with `--base-ref <base_pin_sha>` record `base_mode: "pinned"` and `landing_certified: false`; they
upgrade to `base_mode: "branch"` / `landing_certified: true` during `--finalize-pre-review` only
when live base and merge-base still match (otherwise `pinned_base_not_landing_certified`).

Swap in use is reported but never decides, because macOS keeps swap allocated long after memory
pressure ends.

A process that runs inside a held heavy slot never applies the gate, so nested runs do not wait
on the load of the run that started them (`scripts/host_tuning.py bench` also acquires a host
heavy slot across benchmark rounds). Set these variables on the command that runs the gate, not
with `export` in a shell profile.

To turn the gate off completely, set both `D3NEXUS_HOST_LOAD_MAX=0` and
`D3NEXUS_HOST_MEMORY_GATE=0`; each one alone turns off only its own signal. The wait budget is
charged once per waiting capability, so two providers that wait at the same time use it up in
half the wall-clock time.

A run started within about a minute of another heavy run on the same host waits for the 1-minute
load to fall, typically 30 to 60 s. `host_busy` is never a defect in the candidate: do not start
a fix round for it; run the gate again when the host is idle.

Every child process of the quality runner, of `run_task_checks.py` and of a kit dispatch gets:

| Variable | Value |
|---|---|
| `D3NEXUS_WORKTREE_ID` | Eight hex characters, unique per working tree on the host |
| `D3NEXUS_SLOT` | The slot number, only inside a pool slot worktree |

Key shared test state on `D3NEXUS_WORKTREE_ID`: a database or schema suffix, a port offset, a
temp directory name. When hashing `D3NEXUS_WORKTREE_ID` into a TCP port offset, probe
`127.0.0.1:<candidate>` for existing host listeners and advance to the next free port (or use
`run_playwright_harness.py --auto-worktree-port` / `resolve_worktree_port`) so unrelated host
daemons cannot collide under `strictPort: true`. A test that asserts a millisecond budget stays
sensitive to host load even with the gate; run such tests in a serial step or assert a bound that
does not depend on load.

Slot worktrees isolate checkout, venv and caches, not what suites share at run time: a test
database or schema, a fixed port, a temp path. Until a repository keys that state on the tokens
above, `run_task_checks.py` runs the `RED`, `GREEN`, `REGRESSION` and `TIER-C` rows of a pool slot
one at a time per repository. It holds `test-state-<key>.lock` in the heavy-slot lock directory
(`<key>` names the repository, so all its worktrees share the lock), takes it before the host heavy
slot and never waits for it while holding one, and prints `run_task_checks: waiting for the
repository test-state lock` when it has to wait. `TIER-B` and `MEASURE` rows never wait, and the
quality runner is not affected.

| Setting | Default | Meaning |
|---|---|---|
| `test_state_isolation` in `.agents/quality/check_quality.json` | `shared` | `slot` opts the project out: its fixtures key on `D3NEXUS_SLOT` or `D3NEXUS_WORKTREE_ID`, or its suites share nothing; absent or `shared` locks |
| `D3NEXUS_TEST_STATE_LOCK` | unset | `0` turns the lock off; `1` forces it even outside a slot and over `test_state_isolation` |

The lock is off under `VERIFY_SH_ACTIVE=1` or pytest unless `D3NEXUS_LOCK_DIR` or
`D3NEXUS_TEST_STATE_LOCK` is set explicitly.

## Tuning a new host

The defaults were chosen on a 14-core, 64 GB workstation. On another machine, do not re-derive them:
read what the kit has recorded, then time only the settings that differ.

```bash
python3 scripts/host_tuning.py report --root <repository>
python3 scripts/host_tuning.py bench --values 4,8,12 --runs 3 --env CARGO_BUILD_JOBS -- <command>
python3 scripts/host_tuning.py bench --values 4,8 -- <command> --workers {value}
```

`report` prints the host's cores, memory and pressure, then, from `quality_active.json`, the task
evidence and the dispatch ledger, the share of each capability's time spent waiting on heavy slots
and host load (under 2% is not a bottleneck, 10% or more is a candidate for tuning), the waits per
task row, and how much of an epic's wall time had two workers running. It has nothing to say until a
few Gate 4 runs and one epic wave have been recorded on that machine.

`bench` runs the command once per value, alternating the values run by run, and starts each run only
when the 1-minute load is at most 0.4 times the core count (default; `--max-load`), so a busy host
does not favour one value. A run that starts on a busy host after `--settle-seconds` is flagged
noisy and still counted. Compare medians only when the same runs passed for every value.

Each stack has its own setting: pytest-xdist `--workers` (lyrics-sync), `CARGO_BUILD_JOBS` and
`RUST_TEST_THREADS` (D3Nexus), `NEXUS_TEST_JOBS` and `flutter test --concurrency` (nexus). A value
measured for one does not carry over to another.

## D3Nexus

- **Measured**: `rust-core` ran 79 times, median 162 s, p90 736 s, 18% failed; `acceptance` is 37%
  and `coverage` 27% of repository time. `web-quality` ran 60 times, median 98 s, 35% failed, as a
  single `web` step. Since `scripts/quality/cached_cap_runner.py` landed, `acceptance` and `coverage`
  hit its cache in 0 of 6 runs.
- **Bottleneck**: the one per-stack closure, `RUST_CLOSURE_PATHS`, includes `apps/learning-web/src`,
  so a web change invalidates Rust results.
- **Recommendation**: declare a `capability_cache` entry with its own `closure` for each of
  `acceptance`, `coverage`, `wasm`, `ffi`, web `coverage` and `test_e2e`; then retire the
  repository-local cache runner.

## lyrics-sync

- **Measured**: `python-core` ran 117 times, median 183 s, p90 249 s, 51% failed; `coverage` is 52%
  and `test` 25% of its time. `web-quality` ran 95 times, median 13 s, 21% failed. Later capabilities
  spent 34 minutes after a cheap capability had already failed.
- **Bottleneck**: most failures happen inside `coverage` after about three minutes.
- **Recommendation**: make `scripts/run_python_coverage.py` report test failures and threshold
  misses with distinct exit codes; declare `capability_cache` for `coverage` and `acceptance`; measure
  eight test workers (`-n 8`) against the current four (`-n 4`).

## nexus

- **Measured**: `flutter-core` ran 42 times, median 34 s, p90 102 s, 21% failed; `test` is 76% of
  its time.
- **Bottleneck**: `test`.
- **Recommendation**: declare `capability_cache` for `test` with a mechanically derived `closure`
  covering all tracked inputs (`melos.yaml`, `pubspec.yaml`, `pubspec.lock`, `analysis_options.yaml`,
  `lib`, `features`, `packages`, `test`, and any test runner scripts under `scripts`). The data
  justifies no other change.

## android_digital_wallet

- **Measured**: 3 recorded runs, all under 25 s. That is too thin to rank bottlenecks.
- **Configuration**: the manifest declares no `heavy_capabilities`, so only `test`, `coverage`,
  `diff_coverage` and `acceptance` are heavy. `spotlessCheck`, `detekt`, `apiCheck` and
  `:konsist-test:test` run as four separate Gradle invocations before `test`.
- **Recommendation**: declare `heavy_capabilities` so the Gradle-backed `format`, `lint`, `bcv` and
  `architecture` capabilities are bounded by the host slot limit together with `test` and `coverage`.
  Rely on Gradle's own up-to-date checks rather than `capability_cache` for Gradle tasks.

## ios_digital_wallet

- **Measured**: 27 recorded runs on one day, all under 25 s. That is too thin to rank bottlenecks.
- **Configuration**: `architecture` (`swift test --package-path ArchTests`) is the slowest recorded
  capability and is not heavy by default.
- **Recommendation**: declare `heavy_capabilities` including `architecture`, so a failed `format` or
  `lint` stops before it; consider `capability_cache` for `architecture` with `closure` `ArchTests`,
  `Packages` and `Features`.

# Gate 4 Host Contention Hardening Design

- **Date**: 2026-12-02
- **Repository**: `ai-agent-tools`
- **PIC**: huynhminhtien0510
- **Status**: Done (Gate 1 Approved 2026-12-02; landed `16cb567b`, released in `v1.38.0`)
- **Target release**: 1.38.0
- **Next step**: Completed and merged into `main` (`16cb567b`)

## Table of Contents

- [Overview](#overview)
- [Evidence](#evidence)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Component 1: Wait on the Process, Not on Its Output](#component-1-wait-on-the-process-not-on-its-output)
- [Component 2: Host Load Gate](#component-2-host-load-gate)
- [Component 3: Worktree Isolation Tokens](#component-3-worktree-isolation-tokens)
- [Error Handling and Edge Cases](#error-handling-and-edge-cases)
- [Risks and Assumptions](#risks-and-assumptions)
- [Verification Plan](#verification-plan)

## Overview

Several agent sessions on one host run quality checks at the same time. Three open observations
show three separate effects: a worker that waits forever after its test run has finished, a Gate 4
run that goes red because another session loads the host, and two pool slots whose test suites
collide on shared run-time state. This design fixes each with the smallest change that removes the
cause. It adds no supervising process or thread.

It replaces, for release 1.38.0, the earlier idea of porting branch
`feat/bg-task-watchdog-and-stall-detection`. That branch detects idle processes; the hang recorded
in the observation log has a different cause (Component 1). Idle-stall detection for dispatched
models stays a requirement of the follow-up runner-first AUTO MODE epic.

## Evidence

| Observation | Symptom | Cause |
|---|---|---|
| `2136` | A headless worker kept sleeping five minutes after its full test run had ended | It waited with a `grep` loop for a summary line bordered by `=====`; the project runs `pytest -q`, whose summary has no border, so the pattern never matched |
| `2120` | Three of five full-suite runs were red on a tree identical to one that had just passed | Another repository's session ran pytest workers; 1-minute load was 17 to 51 on a 14-core host. The run passed in 118.6 s once load was under 9 |
| `2111` | Two pool slots failed tests that pass alone | Slots isolate the checkout, the virtualenv and tool caches, but suites still share a test database, fixed ports and temp paths |

Verified in the code on `main` on 2026-12-02:

- `scripts/verify.sh` schedules `os.cpu_count()` suite workers with no override.
- `_host_heavy_semaphore.resolve_heavy_slot_count` returns 0 (no slot) under `VERIFY_SH_ACTIVE=1`
  or pytest unless a lock setting is explicit, so the kit's own suite is never queued.
- The heavy-slot limit (default 2) counts capabilities, not load, and sees only commands the kit
  launches. A command an agent types directly is outside it.
- Slot worktrees are named `<epic_dir>-slot-<n>`. The three places that build a child environment
  (`scripts/agy_dispatch.py`, `run_task_checks.py`, `verify_polyglot_registry.py`) all go through
  `scripts/_worktree_storage.py::build_toolchain_env` and know the working tree root.

## Goals and Non-Goals

### Goals

1. A worker that backgrounds a long command never waits on the text of its log alone.
2. A quality run does not start its first heavy capability while the host is overloaded, and an
   overloaded host produces `BLOCKED` with code `host_busy`, never `FAIL`.
3. Every child process the kit launches can tell its worktree apart from every other worktree on
   the host through the environment.
4. Gate 4 on an idle host is not measurably slower than before this change.

### Non-Goals

- Idle-stall detection, live log streaming, or `agy --print-timeout` (follow-up epic).
- Any change to `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`.
- Changing the heavy-slot count, its lock directory, or which capabilities are heavy.
- Rewriting the kit's load-sensitive browser tests with condition-based waits (observation `2120`,
  second half).
- The rerun-and-classify rule and rerun evidence proposed in observation `2111`, items 2 and 3.
- Editing fixtures in consumer repositories. Component 3 only provides the tokens.

## Shared Contract Warnings

Not applicable: `ai-agent-tools` has no `shared-contracts/` directory.

## Component 1: Wait on the Process, Not on Its Output

Text only, in `skills/dev-implementation/references/worker-execution-rules.md`. No `SKILL.md` and
no file under `rules/` changes.

The rule, for any long command a worker runs in the background:

- Wait for the process to exit (the harness's background-task completion, `wait <pid>`, or a loop
  on `kill -0 <pid>`), read the exit code, then read the log.
- Never wait on a pattern over the log text alone; the final line of a tool varies with its flags.
- If a pattern wait cannot be avoided, pair it with a liveness check of the process and a deadline.

The addition is at most six lines. A contract test asserts the rule is present.

## Component 2: Host Load Gate

### Behaviour

Before the first heavy capability of a run starts, after it holds its host heavy slot, the runner
samples two host signals: the 1-minute load average and, on macOS, the kernel memory pressure level
(`sysctl -n kern.memorystatus_vm_pressure_level`: 1 normal, 2 warning, 4 critical). While the load
divided by the CPU count is above a threshold, or memory pressure is at or above the configured
level, it waits and emits the existing heartbeat line with a `waiting_for_host_load` marker. When
the wait budget runs out, the capability is recorded `BLOCKED` with blocker code `host_busy` and a
summary that names the signal, says the candidate was not evaluated and says the run should be
retried.

The gate decides only whether a capability may start. It does not protect a capability that is
already running when the host becomes busy; see Risks and Assumptions.

The host is checked once per runner process. After it has been found idle, later heavy
capabilities of the same run start without another check: measured on the kit, a run's own `test`
capability leaves a load ratio of 1.6 to 2.3, which no threshold that still detects foreign load
could let through.

```mermaid
flowchart TD
    A["First heavy capability of the run is next"] --> B["Acquire host heavy slot"]
    B --> C{"Load above threshold or memory pressure at or above the configured level?"}
    C -->|no| D["Run the capability"]
    C -->|yes| E{"Wait budget left?"}
    E -->|yes| F["Sleep, emit heartbeat: waiting for host load"]
    F --> C
    E -->|no| G["Record BLOCKED, code host_busy"]
```

### Placement and settings

- The sampling and waiting logic lives in
  `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` as one function with an
  injectable load reader and clock, so tests never depend on real host load.
- `verify_polyglot_registry.py` calls it in the capability runner between slot acquisition and
  process start, and maps an exhausted wait to `BLOCKED` / `host_busy`.
- The gate runs only where host heavy-slot locking is active, so it is off wherever the slot is
  off. The note under the settings table covers `VERIFY_SH_ACTIVE=1` and pytest.

| Setting | Default | Meaning |
|---|---|---|
| `D3NEXUS_HOST_LOAD_MAX` | `1.0` | Highest allowed `load1 / cpu_count`; `0` turns the load signal off |
| `D3NEXUS_HOST_LOAD_WAIT` | `600` | Wait budget in seconds for one runner process, shared by all its capabilities |
| `D3NEXUS_HOST_MEMORY_GATE` | `2` | Memory pressure level that blocks: `2` warning or above, `4` critical only, `0` off |

Host signals are sampled every 5 s. Under `VERIFY_SH_ACTIVE=1` or pytest the gate is off unless
`D3NEXUS_HOST_LOAD_MAX` or `D3NEXUS_HOST_MEMORY_GATE` is set explicitly. A process that runs inside
a held heavy slot (`D3NEXUS_HEAVY_SLOT_HELD_DIR` set) never applies the gate.

The default threshold comes from observation `2120`: the suite was green at a ratio of about 0.64
and red from about 1.2 upward.

### Suite workers of the kit

`scripts/verify.sh` reads `VERIFY_SH_WORKERS` (integer of at least 1) and uses it in place of
`os.cpu_count()`. Unset keeps today's behaviour. This gives a session a way to run the kit suite
politely beside other sessions.

### Interaction with existing behaviour

- A `host_busy` result is a `BLOCKED` capability, so the existing aggregation (`FAIL` over
  `BLOCKED` over `PASS`) and fail-fast (`skipped_after_failure` for later heavy capabilities) apply
  unchanged.
- The slot stays held during the wait. This is intended: releasing it would let another heavy
  capability start on the same overloaded host.

## Component 3: Worktree Isolation Tokens

One function, `worktree_tokens`, in `scripts/_worktree_storage.py`, applied by `agy_dispatch.py`,
`run_task_checks.py` and the quality runner's entry point, sets two variables. The values are
always recomputed from the working tree; an inherited value is replaced.

| Variable | Value | Set when |
|---|---|---|
| `D3NEXUS_WORKTREE_ID` | First 8 hex characters of the SHA-256 of the real path of the working tree root | Always |
| `D3NEXUS_SLOT` | The `<n>` of a `<epic_dir>-slot-<n>` worktree directory name | Only in a pool slot worktree |

`D3NEXUS_SLOT` distinguishes the slots of one epic. `D3NEXUS_WORKTREE_ID` is unique across epics
and repositories on the host, which a slot number alone is not: two epics both have a slot 1.

Documentation:

- `skills/quality_check/references/gate4-speed-guide.md` names both variables and what a project's
  fixtures should derive from them (database or schema suffix, port offset, temp directory name).
- The five per-repository prompts in `docs/tmp/` gain one scope step each: key shared test state on
  `D3NEXUS_WORKTREE_ID`.
- The `lyrics-sync` prompt gains a second step for its wall-clock assertions (see Risks and
  Assumptions): move tests that assert a millisecond budget out of the parallel `test` and
  `coverage` runs into a serial step, or assert on a bound that does not depend on host load.

## Error Handling and Edge Cases

- `os.getloadavg()` unavailable or raising `OSError`: the gate is skipped and the capability runs.
- `os.cpu_count()` returns `None`: treat as 1.
- Non-numeric or negative setting values: fall back to the default.
- The run is aborted while waiting: the wait ends through the same abort check the slot wait uses.
- The working tree root cannot be resolved: neither token is set; nothing fails.
- `VERIFY_SH_WORKERS` invalid: fall back to `os.cpu_count()`.

## Risks and Assumptions

- **Foreign load after the first check.** The host is checked once per run, so load that another
  session adds after the run's first heavy capability is not detected before a later capability
  starts. The heavy-slot limit still applies. Checking before every heavy capability was measured
  and rejected: the run waited 30 to 60 s on its own load before each later capability.
- **Back-to-back runs wait.** A run started within about a minute of another heavy run on the same
  host waits for the 1-minute load to fall. Measured on the kit: 30 to 45 s before the first heavy
  capability. Goal 4 is therefore stated for a host whose load has settled.
- **Millisecond budgets stay fragile.** On 2026-12-02 a `lyrics-sync` gate run passed 7,545 tests
  and failed two on wall-clock budgets: 61 ms against 50 ms, and 659 ms against 150 ms. The gate
  lowers how often this happens, because the suite no longer starts on a loaded host. It cannot
  remove it: load can arrive after the suite has started, and the suite's own parallel workers
  compete with such a test. A 50 ms budget in a parallel suite is a property of the test, so the
  durable fix belongs to the repository (Component 3, documentation).
- **Memory signal is macOS-only.** On other systems only the load signal is used. If the `sysctl`
  call fails, the memory signal is skipped.
- **Threshold from one data point.** The default rests on one day of observation on one host. It
  is a setting, not a constant, for that reason.
- **Long foreign load.** A foreign job that loads the host for longer than the wait budget turns
  Gate 4 into `BLOCKED`. That is the intended verdict; the summary tells the reader to retry.
- **Tokens are inert until adopted.** Component 3 removes no collision by itself. The benefit
  arrives when each repository's fixtures use the tokens.
- **Assumption.** A `BLOCKED` / `host_busy` capability is read by lifecycle agents as "retry
  later", not as a defect to fix. The summary text is written to make that reading the obvious one.
  Before release 1.38.0 the rule was added to `skills/quality_check/SKILL.md`, the governance
  checklists and the Gate 4 reference of `dev-implementation`: wait and run the gate again, never
  a fix round, stop for Role 1.0 after three `host_busy` results in a row. The lifecycle runner's
  own triage does not classify `host_busy` yet; that is a requirement of the follow-up runner-first
  AUTO MODE epic.

## Verification Plan

Tests are written first and registered in `scripts/verify.sh`.

1. Load gate, with an injected load reader and clock:
   - below the threshold: the capability starts at once, no heartbeat marker;
   - above then below: waits, emits the marker, then runs;
   - above for the whole budget: `BLOCKED` with code `host_busy`, and the command never starts;
   - memory pressure at or above the configured level with low load: waits; with
     `D3NEXUS_HOST_MEMORY_GATE=0`: runs;
   - `D3NEXUS_HOST_LOAD_MAX=0`: no load sampling at all;
   - load reader raises `OSError`: the capability runs;
   - after the host was found idle once, a later call does not sample again.
2. `verify.sh` honours `VERIFY_SH_WORKERS` and ignores an invalid value.
3. Tokens: a `-slot-3` worktree root yields `D3NEXUS_SLOT=3`; a primary checkout yields no
   `D3NEXUS_SLOT`; two different roots yield different `D3NEXUS_WORKTREE_ID`; inherited values are
   replaced.
4. Contract test: the wait rule is present in `worker-execution-rules.md`; existing size-cap tests
   still pass unchanged.
5. Measurement for Goal 4: three `--profile epic --execute` runs of the kit on an idle host before
   and after; the median may not rise by more than 10%.
6. `scripts/verify.sh` passes and `/d3nexus:quality_check` profile `epic` returns PASS.

On completion, observation `2136` is resolved; `2120` and `2111` are updated with what was
delivered and what remains open.

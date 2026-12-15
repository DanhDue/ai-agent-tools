---
id: "task_06_host_memory_gate_env_isolation_in_verify_sh"
status: "backlog"
priority: "medium"
assignee: null
epic: "project_charter_backpressure_followups"
dueDate: null
created: "2026-12-16T01:44:00+07:00"
modified: "2026-12-16T01:44:00+07:00"
completedAt: null
labels: ["quality_gate", "testing", "tooling"]
order: "a06"
---

# Follow-up 06: Isolate Host-Gate Env Overrides From VERIFY_SH_ACTIVE Nested Tests (Obs 2419 / 2421)

Source epic: [project_charter_backpressure](../epic/project_charter_backpressure/project_charter_backpressure.md) (Done, merged as `db572658`).
Observed during Stage 3 Pre-Review Gate and recorded in task-observer entries `2419` and `2421`.

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`writing-plans` or `dev-brainstorming` before anyone implements it.

## Problem

Under `VERIFY_SH_ACTIVE=1` or pytest, the host load gate in `verify_polyglot_registry.py` / `_host_heavy_semaphore.py`
is disabled only when *neither* `D3NEXUS_HOST_LOAD_MAX` nor `D3NEXUS_HOST_MEMORY_GATE` is set explicitly
(`skills/quality_check/references/gate4-speed-guide.md:85-86`).

When macOS `kern.memorystatus_vm_pressure_level` stays at `2` (WARN) because of unrelated workstation apps while CPU
load is low, running a gate with `D3NEXUS_HOST_MEMORY_GATE=4` alone propagates that environment variable into
`bash scripts/verify.sh --suites-only --full` and into `tests/test_gfhs_fast_path_and_runner.py`. That disables the
`VERIFY_SH_ACTIVE=1` exemption and inadvertently turns `D3NEXUS_HOST_LOAD_MAX=1.0` back **on** inside nested
`verify_polyglot_registry.py` subprocesses while `verify.sh`'s 14 parallel workers drive 1-minute load above `29/14`.
As a result, two tests hit `subprocess.TimeoutExpired` after `10.0s`:

- `tests/test_gfhs_fast_path_and_runner.py::TestGfhsFastPathAndRunner_Integration::test_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat`
- `tests/test_gfhs_fast_path_and_runner.py::TestGfhsFastPathAndRunner_Integration::test_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock`

Setting both `D3NEXUS_HOST_LOAD_MAX=0 D3NEXUS_HOST_MEMORY_GATE=4` immediately made all `238/238` suites pass.

## Evidence

- Task-observer logs `skill-observations/observation-log/2419-*.md` and `2421-*.md`.
- `skills/quality_check/references/gate4-speed-guide.md:78-96`.
- Pre-Review Gate attempt 2 failed exclusively on those 2 tests (`237/238` suites passed); attempt 3 and Gate 4
  (`--profile epic`) passed `238/238` with both variables set.

## Workaround Today

Pass both `D3NEXUS_HOST_LOAD_MAX=0 D3NEXUS_HOST_MEMORY_GATE=4` (never `D3NEXUS_HOST_MEMORY_GATE=4` alone) on the
`verify_polyglot_registry.py` command when running on a macOS host with persistent level-2 memory pressure.

## Proposed Direction

1. Evaluate each host-gate signal's `VERIFY_SH_ACTIVE=1`/pytest exemption independently (setting
   `D3NEXUS_HOST_MEMORY_GATE` must not silently activate `D3NEXUS_HOST_LOAD_MAX=1.0` inside `VERIFY_SH_ACTIVE=1`),
   and/or strip ambient `D3NEXUS_HOST_*` overrides inside `test_gfhs_fast_path_and_runner.py` fixtures that do not
   test the host gate.
2. Bundle the sibling items from observation `2419`: warn in readiness/contract check when a task `REGRESSION` row
   invokes `scripts/verify.sh`, print failing suite names on nested verify failures, and reap orphan `run_web_peer.py`
   helpers on test timeout.

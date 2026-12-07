---
name: full-auto-off
description: Use when the user invokes /full-auto-off or asks to disable Full Auto Mode and restore standard interactive gate confirmations and circuit-breaker halts in dev-lifecycle.
---

# Full Auto Mode (Off)

## Overview

Immediately disarms opt-in **Full Auto Mode** (`armed: false`) and restores standard interactive `d3nexus:dev-lifecycle` confirmations (Gate 1, Gate 2 Unified Confirmation, and Circuit-Breaker `ESCALATE` halts) while preserving all recorded Decision Ledgers for Gate 5 audit.

## Disarm & Audit Commands

1. Disarm Full Auto Mode with the operator's reason and verify current state:

```bash
d3nexus full-auto off --reason "<user reason or manual disarm>"
d3nexus full-auto status --json
```

2. Optionally inspect decisions recorded prior to disarm:

```bash
d3nexus full-auto render-report --epics <epic_slug>
```

## Immediate Effects

- `full_auto_mode.json` updates atomically (`armed: false`, `disarmed_at`, `disarmed_reason`) under `<primary_root>/.devtool/state/.full_auto.lock`.
- `.devtool/state/full_auto_decisions.<epic_slug>.jsonl` and `completed_epics` remain preserved on disk for audit.
- `resume_context.py --gate 1|2 --by full-auto` rejects immediately with exit `2`.
- `sync_task_status.py check-prereqs --allow-gate4-worktree` reverts to requiring merged `Status: Done` prerequisites.
- `d3nexus:dev-lifecycle`, `d3nexus:principal-review`, `d3nexus:cross-model-review`, and `lifecycle_runner.py` immediately restore baseline interactive pauses and `ESCALATE` halts.

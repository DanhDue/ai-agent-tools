---
id: "task_05_utc_timestamp_sorting_in_ledger_readers"
status: "backlog"
priority: "high"
assignee: null
epic: "project_charter_backpressure_followups"
dueDate: null
created: "2026-12-16T01:44:00+07:00"
modified: "2026-12-16T01:44:00+07:00"
completedAt: null
labels: ["back_pressure", "gate_ledger", "bug"]
order: "a05"
---

# Follow-up 05: Align Gate Ledger Readers to UTC Chronological Timestamp Sorting

Source epic: [project_charter_backpressure](../epic/project_charter_backpressure/project_charter_backpressure.md) (Done, merged as `db572658`).
Raised by the Code Pass Critic ([critic_review.json](../epic/project_charter_backpressure/critic_review.json), item `C-1`),
verified `true` by Role 2.1, and marked `follow-up` by Role 1.0 at Gate 5
([critic_measurement.md](../epic/project_charter_backpressure/critic_measurement.md)).

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`writing-plans` or `dev-brainstorming` before anyone implements it.

## Problem

`scripts/back_pressure.py:224` sorts merged JSONL + Markdown gate ledger entries lexicographically by
`str(entry.get("timestamp", ""))` before picking the last Gate 4 entry per normalized slug. Meanwhile,
`scripts/resume_context.py:541-546` (`_gate_entry_sort_key`, added in Cross-Model Review Round 2 fix `3e07c45c`) parses
timestamps to UTC via `scripts/_state_envelope.py:_parse_iso_datetime`.

Because ASCII `'Z'` (`90`) > `'.'` (`46`) > `'+'` (`43`), an approval at `2026-12-14T10:00:00Z` sorts *after* a later
revocation at `2026-12-14T10:00:00.500000+00:00` (and non-UTC offsets such as `+07:00` invert order across hours). On
the same ledger, `resume_context.check_gate_approval` treats Gate 4 as `REVOKED` while `back_pressure.awaiting_epics`
still counts it as awaiting finish (or hides an active approval when event types are swapped).
`skills/check-tasks/resources/scripts/check_tasks.py:3009` shares the same lexical timestamp sort.

## Evidence

- `scripts/back_pressure.py:224`: `merged.sort(key=lambda entry: str(entry.get("timestamp", "")))` (as of `db572658`).
- `scripts/resume_context.py:541-546`: `_gate_entry_sort_key` normalizing `Z` and offsets to UTC via
  `scripts/_state_envelope.py:87-100`.
- `skills/check-tasks/resources/scripts/check_tasks.py:3009`: lexical timestamp sorting in dashboard ledger reader.
- Exposure today is bounded: all three live gate-ledger writers (`resume_context.record_gate_approval`,
  `resume_context.revoke_gate_approval`, `LifecycleRunner.sync_gate_ledger` / `_sync_gate_ledger_fallback`) emit
  `datetime.now(timezone.utc).isoformat()` (`+00:00`; 145/145 rows of `.devtool/GATE_LEDGER.md` end with `+00:00`).
  Mixed `Z` or non-UTC offsets enter only via hand edits, migrations, or external scripts.

## Proposed Direction

Share a read-only UTC-normalizing ledger key/sort helper (e.g., reusing `resume_context._gate_entry_sort_key` and
`_gate_entry_key`) in `scripts/back_pressure.py` and `skills/check-tasks/resources/scripts/check_tasks.py`, while
preserving `back_pressure.py`'s strict fail-closed validation (`PCB-FR-04`, SE-08) and keeping `resume_context.py`'s
locked hydration and writes separate (`PCB-AR-09`, SE-12). Add regression tests covering mixed `Z` vs `.500000+00:00`
and non-UTC offset approval/revocation pairs.

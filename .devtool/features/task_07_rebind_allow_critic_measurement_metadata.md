---
id: "task_07_rebind_allow_critic_measurement_metadata"
status: "backlog"
priority: "low"
assignee: null
epic: "project_charter_backpressure_followups"
dueDate: null
created: "2026-12-16T01:44:00+07:00"
modified: "2026-12-16T01:44:00+07:00"
completedAt: null
labels: ["quality_gate", "critic", "tooling"]
order: "a07"
---

# Follow-up 07: Allow `critic_measurement.md` in `--rebind-if-code-unchanged` Metadata Patterns

Source epic: [project_charter_backpressure](../epic/project_charter_backpressure/project_charter_backpressure.md) (Done, merged as `db572658`).
Observed during Stage 4 Gate 5 commit `979f2a7b` and recorded in task-observer entry `2421`.

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`writing-plans` before anyone implements it.

## Problem

After full Gate 4 (`--profile epic` + `--mark-gate4-complete`) passed at `89c35ef5`, recording Role 1.0's Gate 5
dispositions in `.devtool/epic/project_charter_backpressure/critic_measurement.md` (`979f2a7b`) and Gate 5 in
`.devtool/GATE_LEDGER.md` (`612a10a7`) caused `verify_polyglot_registry.py --rebind-if-code-unchanged --profile epic --base-ref main`
to exit `1` with:

```json
{
  "status": "REBIND_INELIGIBLE",
  "rebound": false,
  "reason": "non_metadata_paths_changed: .devtool/epic/project_charter_backpressure/critic_measurement.md"
}
```

Although `code_tree_sha` excludes `.devtool/` and `critic_measurement.md` is purely a post-review critic log (never
part of code, tests, HLD, BDD, or task contracts), it is absent from `REBIND_ALLOWED_METADATA_PATTERNS`.

## Evidence

- `skills/quality_check/resources/scripts/verify_polyglot_registry.py`: `REBIND_ALLOWED_METADATA_PATTERNS`.
- Commits `979f2a7b` and `612a10a7` on `project_charter_backpressure` (`code_tree_sha` unchanged from `89c35ef5`).
- Task-observer log `skill-observations/observation-log/2421-*.md`.

## Proposed Direction

Add `.devtool/epic/*/critic_measurement.md` (and confirm `critic_review.json` / `critic_design.json` are covered) to
`REBIND_ALLOWED_METADATA_PATTERNS`, keeping grading/contract artefacts (`task_*.md`, `bdd_scenarios.md`, HLD, spec)
strictly excluded, and add a unit/integration regression test.

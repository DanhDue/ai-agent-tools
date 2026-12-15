---
id: "task_04_drop_design_critic_fold_into_principal_review"
status: "backlog"
priority: "high"
assignee: null
epic: "project_charter_backpressure_followups"
dueDate: null
created: "2026-12-16T01:44:00+07:00"
modified: "2026-12-16T01:44:00+07:00"
completedAt: null
labels: ["review", "critic", "architecture"]
order: "a04"
---

# Follow-up 04: Drop Separate Design Critic Pass and Fold Into Principal Review Round 1 (With ADR)

Source epic: [project_charter_backpressure](../epic/project_charter_backpressure/project_charter_backpressure.md) (Done, merged as `db572658`).
Approved as Option A by Role 1.0 on 2026-12-15 and confirmed at Gate 5 on 2026-12-16
([critic_measurement.md](../epic/project_charter_backpressure/critic_measurement.md)).

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`dev-brainstorming` and `dev-designer` (plus `decision-records` for the ADR) before anyone implements it.

## Problem

Running `--kind critic --target design` as a separate Gate 2 stage duplicates most of Principal Review while adding
significant latency and quota cost:

- Three recorded Design Critic passes on `project_charter_backpressure` (`agy / gemini-4-neon-xhigh`) took `1833 s`
  (`511 + 707 + 615 s`), mostly finding defects introduced by successive revisions.
- A hermetic blind Codex Principal Review Round 1 (`codex / gpt-6.1-sol`) on the exact pre-critic design commit
  `ac1323f6` finished in `414 s` (19% faster than Pass 1 alone), overlapped `5/7` Pass-1 true defects + `1` Pass-2
  defect, and found `1` net-new live technical bug (`C6`) with `0` false positives.
- By contrast, the single **Code Pass Critic** (`--kind critic --target code`) stayed fast (`< 120 s` on
  `design_time_risk_prompts`, `156 s` on `project_charter_backpressure`) and caught `1` verified true cross-module
  defect per epic that every prior review round and task review missed.

## Evidence

- Measurement record & Blind Codex A/B comparison:
  [critic_measurement.md](../epic/project_charter_backpressure/critic_measurement.md) (sections
  `Design Pass`, `Blind Codex A/B Run on the Pre-Critic Design (ac1323f6)`, `Code Pass`, and `Gate 5 Dispositions`).
- Affected kit areas: `run_external_review.py` (`--kind critic --target design`, `critic-decision`),
  `critic_review.py`, `full_auto_mode.py` / `resume_context.py` (Gate 2 Full Auto design-critic outcome check),
  `principal-review` prompt template, `dev-designer` / `dev-lifecycle` / `full-auto-on` reference docs, and `docs/adr/`.

## Desired Outcome

1. Drop the separate `--kind critic --target design` Gate 2 step (and simplify the Full Auto Gate 2 design-critic
   outcome plumbing) while **keeping** the Code Pass Critic (`--kind critic --target code`) before Gate 4.
2. Fold the design critic's one distinct prompt instruction — an explicit overall `Position` and `Strongest Objection`
   targeting core assumptions and recovery flows, paired with cross-family reviewer diversity — into Principal Review
   Round 1.
3. Record an Architecture Decision Record (`docs/adr/`) capturing the empirical data from `critic_measurement.md`
   and the rationale for Option A.

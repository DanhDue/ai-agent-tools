---
id: "task_03_rust_measurement_report_wording"
status: "backlog"
priority: "low"
assignee: null
epic: "verification_integrity_followups"
dueDate: null
created: "2026-12-13T21:28:26+07:00"
modified: "2026-12-13T21:28:26+07:00"
completedAt: null
labels: ["documentation"]
order: "a03"
---

# Follow-up 03: Correct Two Sentences in the Rust Proof Measurement Report

Source epic: [verification_integrity](../epic/verification_integrity/verification_integrity.md) (Done, merged as `40873464`).
Deferred to Role 1.0 by the Role 2.1 fix plan of cross-model review round 1
([fix_plan_round1.md](../epic/verification_integrity/fix_plan_round1.md), item D).

This is a backlog card, not a task contract. It is a documentation fix; `writing-plans` or a direct edit with a
document check is enough.

## Problem

`docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` has two sentences the Task 13 reviewer
found inaccurate:

1. Line 24: "a field that belongs to a run that did not happen is null". This is wrong for `revert_compiling`,
   which is an empty list `[]` when the revert run did not happen, and it leaves out that `control_exit` and
   `revert_exit` are null for a run that timed out.
2. Line 14: "the report names them and never gives their values". This overstates: the report gives the test
   command's shape, which equals its value, and the merge base, which is the value of `VINT_RUST_BASE`. Only the
   repository path is withheld.

The reviewer also noted that this report and `.devtool/epic/verification_integrity/rust_proof_measurement.md` name
the measured repository. The name is neither a path nor a secret, but Role 1.0 may prefer "a private Rust
workspace" in a kit document.

## Evidence

- `skills/dev-implementation/resources/scripts/prove_epic_tests.py` L462 and L506: `revert_compiling` is `[]` for a
  missing run (line numbers as of `466947e7`).
- The report could not be edited during the epic: Spec Erratum SE-26 (HLD line 700) froze it once the MEASURE row
  had run, because the measurement was bound to the tree that contained it. The epic is finished, so that reason
  no longer applies.
- Editing the report changes no verdict: the audit binds `evidence/rust_proof_measure.json` and its commit, not
  the report (`audit_epic.py` L155-163 and L181-183).

## Decision Needed From Role 1.0

Approve the two corrections, and say whether the repository name stays or is replaced in both documents.

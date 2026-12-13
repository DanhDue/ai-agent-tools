---
id: "task_01_keep_globs_match_nested_build_files"
status: "backlog"
priority: "high"
assignee: null
epic: "verification_integrity_followups"
dueDate: null
created: "2026-12-13T21:28:26+07:00"
modified: "2026-12-13T21:28:26+07:00"
completedAt: null
labels: ["quality_gate", "negative_proof", "contract"]
order: "a01"
---

# Follow-up 01: Built-In Proof Keep Globs Do Not Match Nested Build Files

Source epic: [verification_integrity](../epic/verification_integrity/verification_integrity.md) (Done, merged as `40873464`).
Deferred to Role 1.0 by the Role 2.1 fix plan of cross-model review round 1
([fix_plan_round1.md](../epic/verification_integrity/fix_plan_round1.md), item C).

This is a backlog card, not a task contract. It has no Verification table yet. Route it through
`dev-brainstorming` and `dev-designer` (or `writing-plans`) before anyone implements it.

## Problem

The negative proof keeps some paths at `HEAD` while it reverts the rest of the diff: build manifests, lock files
and build configuration, listed per stack as `proof_keep_globs`. A built-in glob that contains `/` is matched
against the whole path from the repository root. In a repository where the project is nested, the same file one
level down is not kept. A read-only probe showed these are **not** kept:

- `android/gradle/libs.versions.toml`
- `ios/Runner.xcodeproj/project.pbxproj`
- `crate/.cargo/config.toml`

When the epic changed such a file, the revert run puts the old version back, the build breaks for a reason that
has nothing to do with the test, the runner exits non-zero after the control run passed, and the row is classified
`PROVEN`. That is a wrong verdict in the unsafe direction: a test that proves nothing can be counted as proof.

## Evidence

- `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py`: glob matching at L2511-2515; built-in
  keep globs at L433-438, L555 and L596-602 (line numbers as of `466947e7`).
- HLD, lines 183-185: a glob without `/` is matched against the file name and any other glob against the whole path. This is the frozen contract, so the behaviour is as
  designed; that is why it was not fixed inside the epic.
- First noted by the Task 02 reviewer, confirmed by the round 1 fix planner.

## Workaround Today

A project can override `proof_keep_globs` in its stack manifest and list its nested paths.

## Decision Needed From Role 1.0

Whether built-in keep globs should match at any depth (for example by anchoring them as `**/<glob>`), or stay
root-anchored with the override documented as required for nested projects. Either choice changes or restates an
HLD contract, so it needs a spec erratum or a small epic, a regression test with a nested fixture for each stack,
and a line in `CHANGELOG.md`.

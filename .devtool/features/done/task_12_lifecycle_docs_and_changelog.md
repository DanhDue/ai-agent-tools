---
id: "task_12_lifecycle_docs_and_changelog"
status: "done"
priority: "high"
assignee: null
epic: "verification_integrity"
dueDate: null
created: "2026-12-13T14:30:00+07:00"
modified: "2026-12-13T11:00:06Z"
completedAt: "2026-12-13T11:00:06Z"
labels: ["documentation", "quality_gate"]
order: "a12"
review_tier: "full"
---

# Task 12: Document the Proof, the Existing-Test Lock, (amend) and the Human-Read Flag in Skills and References

Epic: [verification_integrity](../../epic/verification_integrity/verification_integrity.md)

## Requirement Analysis

The scripts now enforce rules that no skill or reference describes. This task updates the prose that agents read, so that designers write `(amend)` correctly, implementers stop instead of editing old tests, verifiers run the proof before the audit, and the Gate 5 prompt opens with the flag. It changes no script.

## Files

Allowed files:
- `skills/dev-implementation/SKILL.md`
- `skills/dev-implementation/references/gate4-semantic-integrity.md`
- `skills/dev-implementation/references/worker-execution-rules.md`
- `skills/dev-lifecycle/SKILL.md`
- `skills/dev-lifecycle/references/orchestration-roles.md`
- `skills/dev-lifecycle/references/governance-checklists.md`
- `skills/dev-designer/SKILL.md`
- `skills/dev-designer/references/verification-rows.md`
- `skills/dev-designer/references/verification-row-grammar.md`
- `skills/dev-designer/references/task-template-examples.md`
- `skills/quality_check/SKILL.md`
- `CHANGELOG.md`

Read-only context:
- `.devtool/epic/verification_integrity/verification_integrity.md`
- `.devtool/epic/verification_integrity/2026-12-13-verification-integrity-design.md`
- `skills/dev-implementation/resources/scripts/prove_epic_tests.py` (new)
- `skills/dev-implementation/resources/scripts/proof_revert.py` (new)
- `skills/dev-implementation/resources/scripts/proof_workspace.py` (new)
- `CLAUDE.md`
- `scripts/verify.sh`

## Design Rationale & Applicable Skills

- Apply `d3nexus:writing-skills` and `d3nexus:doc_quality_check`.
- `SKILL.md` files stay concise: each gets a short rule and a link, and the detail goes into a reference file.
- Section 8 of `scripts/verify.sh` requires every supporting file under `skills/` to be referenced by a skill, so the three new scripts must be named in a skill or reference.

## Impact Analysis & Blast Radius

- **Target Files & Symbols**:
  - `skills/dev-implementation/SKILL.md` (Phase 4 steps and Phase 4.1 report, L270-L345): run `d3nexus prove-tests` before `audit_epic.py --require-proof`; open the Gate 5 prompt with the `HUMAN_READ_REQUIRED:` line quoted verbatim and its reasons in plain words.
  - `skills/dev-implementation/references/gate4-semantic-integrity.md`: new section on the negative-test proof (statuses, control and revert runs, revert set, proof worktree, receipt, report mode), naming the three new proof scripts by file name.
  - `skills/dev-implementation/references/worker-execution-rules.md`: implementers and fixers stop and report when a pre-existing test must change; quote the `TASK_CHECKS:` line verbatim.
  - `skills/dev-lifecycle/SKILL.md` and `skills/dev-lifecycle/references/governance-checklists.md`: Gate 4 machine acceptance criteria gain the proof receipt; the commands show `--require-proof`.
  - `skills/dev-lifecycle/references/orchestration-roles.md`: an interactive Orchestrator builds reviewer and verifier briefs with `--emit-prompt brief` and appends no implementer prose.
  - `skills/dev-designer/SKILL.md` and its three references: the `(amend)` marker with its reason and rules, and one worked `Allowed files` example.
  - `skills/dev-designer/references/task-template-examples.md` (204 lines): the `(amend)` bullet and its worked `Allowed files` example under `### Canonical Section Layout`, item 4 **Files** (L32-L38).
  - `skills/quality_check/SKILL.md`: the new integrity switch key and the proof binding of the Gate 4 certification flag.
  - `CHANGELOG.md`: an entry under the unreleased heading.
- **Downstream Callers**: `tests/test_lte_docs_and_rules.py`, `tests/test_tto_docs_and_slimming.py`, `scripts/test_lifecycle_document_contract.py`.
- **Cross-Platform Bridges**: none.
- **Target Coverage Threshold**: not applicable to prose; the static suite and the document check are the gates.

### BDD SCENARIOS

No scenario is assigned to this task; it produces inputs or records for other tasks.

## Verification

| ID | Phase | Command | Expect | Needs |
|----|-------|---------|--------|-------|
| V1 | REGRESSION | `python3 -m pytest -q --tb=short --maxfail=3 tests/test_lte_docs_and_rules.py tests/test_tto_docs_and_slimming.py && python3 scripts/test_lifecycle_document_contract.py` | exit 0 | — |
| V2 | TIER-B | `python3 "$D3NEXUS_KIT/skills/doc_quality_check/resources/scripts/check_document.py" skills/dev-implementation/SKILL.md skills/dev-implementation/references/gate4-semantic-integrity.md skills/dev-implementation/references/worker-execution-rules.md skills/dev-lifecycle/SKILL.md skills/dev-lifecycle/references/orchestration-roles.md skills/dev-lifecycle/references/governance-checklists.md skills/dev-designer/SKILL.md skills/dev-designer/references/verification-rows.md skills/dev-designer/references/verification-row-grammar.md skills/dev-designer/references/task-template-examples.md skills/quality_check/SKILL.md && bash scripts/verify.sh --static-only --quiet` | exit 0 | — |
| V3 | TIER-B | `grep -c 'prove_epic_tests.py' skills/dev-implementation/references/gate4-semantic-integrity.md && grep -c 'proof_revert.py' skills/dev-implementation/references/gate4-semantic-integrity.md && grep -c 'proof_workspace.py' skills/dev-implementation/references/gate4-semantic-integrity.md && grep -c '(amend)' skills/dev-designer/references/verification-row-grammar.md && grep -c 'HUMAN_READ_REQUIRED' skills/dev-implementation/SKILL.md && grep -c 'verification_integrity' skills/quality_check/SKILL.md && grep -c 'require-proof' skills/dev-lifecycle/references/governance-checklists.md` | exit 0 | — |

RED: n/a — documentation only, no runtime behaviour

## Stop and Report If

- A command, path, symbol or anchor named in this task does not match the repository.
- A Verification row fails for a reason other than its Expect.
- The work needs a change to a file outside Allowed files, or to a protected path.
- The work needs a change to this task's Verification table, Definition of Done criteria (ticking `- [x]` with result notes after verify is expected), Allowed files or Covers line.
- A variable named in the Needs column is unset.

## Decisions Already Made

- **Source**: `CLAUDE.md` requires `SKILL.md` frontmatter to be exactly `name` and `description` and asks for concise `SKILL.md` files with the bulk in `references/`. The HLD's Module Contracts section is the source for every command, status, reason code and line format; copy them, do not paraphrase them.
- **New contract — wording**: state each rule once, in the reference that owns it, and link to it from the `SKILL.md` files. Use the exact tokens `PROVEN`, `NOT_PROVEN`, `UNPROVABLE`, `BLOCKED`, `EXEMPT`, `(amend)`, `HUMAN_READ_REQUIRED:`, `NEGATIVE_PROOF:`, `EPIC_AUDIT:`, `TASK_CHECKS:` and the five reason codes.
- **New contract — implementer rule** (`worker-execution-rules.md`): when a pre-existing test must change and the task has no `(amend)` bullet for it, stop and report. Only Role 2.1 adds the bullet, through the fix-planner or epic-update path.
- **New contract — Gate 5 prompt** (`dev-implementation/SKILL.md` Phase 4.1): the prompt's first line is the `HUMAN_READ_REQUIRED:` line from the audit, quoted verbatim, followed by one sentence per reason code in plain words.
- **New contract — migration note** (`quality_check/SKILL.md` and `CHANGELOG.md`): a project with an epic in flight sets `"verification_integrity": "report"` in `.agents/quality/check_quality.json` until that epic lands. State that in `enforce` mode a Gate 4 receipt certified by an earlier release cannot be rebound with `--rebind-if-code-unchanged` until `d3nexus prove-tests` has written a passing receipt, so the first Gate 4 after the upgrade takes the full path.
- **New contract — rules that surprise** (`gate4-semantic-integrity.md`): a control run that ran no tests is `BLOCKED`; a `BLOCKED` receipt is never reused; when an unsplittable Rust file was reverted whole, failing `rust` rows are `UNPROVABLE`, and such a file is locked whole by the existing-test lock, so the remedy is to move its tests into one trailing `#[cfg(test)]` module. In `verification-row-grammar.md`, state that a project's configured `test_routing` globs count as test paths for the lock and for the proof, except that a routing glob never classifies a `.rs` file as a test path (HLD SE-25), and document the optional `proof_keep_globs` manifest key.
- No Vietnamese file is opened, created or edited.

## Definition of Done

- [x] Every changed document passes `check_document.py` and the static suite, including the reference check for the three new scripts (V2) — exit 0, 11 documents checked, 0 findings; verify.sh --static-only PASS (section 8 ok)
- [x] The proof, the lock, `(amend)`, the flag, the switch and `--require-proof` are each described in the file named for them (V3) — exit 0, 7 greps matched
- [x] Existing documentation suites pass (V1) — exit 0, 10 passed and 22 passed
- [ ] Role 1.0 has read the changed Gate 4 and Gate 5 wording (Gate 5)

## Dependencies & Blockers

- Blocked by [Task 04](../../epic/verification_integrity/task_04_task_checks_fail_closed_and_scope_lock.md), [Task 08](../../epic/verification_integrity/task_08_prove_reuse_faults_and_cli.md), [Task 09](../../epic/verification_integrity/task_09_gate4_binding_and_integrity_mode.md), [Task 10](../../epic/verification_integrity/task_10_audit_existing_tests_proof_and_flag.md), [Task 11](../../epic/verification_integrity/task_11_runner_report_and_cold_diff_briefs.md) and [Task 15](../../epic/verification_integrity/task_15_rust_sources_are_not_test_paths_by_routing_globs.md).

## References & Rollback

- Reference HLD: [verification_integrity.md](../../epic/verification_integrity/verification_integrity.md)
- Rollback: Revert the eleven documents and `CHANGELOG.md`.

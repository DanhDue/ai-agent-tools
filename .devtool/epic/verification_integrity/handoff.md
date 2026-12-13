# Handoff: verification_integrity

## Table of Contents

- [Status](#status)
- [Identifiers](#identifiers)
- [Read First](#read-first)
- [Resume Prompt](#resume-prompt)
- [Execution Guardrails for Receiving LLM](#execution-guardrails-for-receiving-llm)
- [Open Notes](#open-notes)
- [Revisions](#revisions)
- [Rules for the Receiving Agent](#rules-for-the-receiving-agent)

## Status

- **Packaged**: 2026-12-13
- **Design commit**: `a2d90316`
- **Base branch**: `main`
- **PIC / Assigned Profile**: `khangatuaon248` (e.g. `danhdue`, `buivantrong8901`, `huynhminhtien0510`)
- **Gates passed**: 1 (spec), 2 (HLD and task breakdown)
- **Next**: Stage 3, `dev-implementation`. Gate 3 (execution order) is automated upon entry.

## Identifiers

| Placeholder | Value |
|-------------|-------|
| `<epic_dir>` | `verification_integrity` |
| `<epic_slug>` | `verification_integrity` |

These are usually different strings. Never derive one from the other.

## Read First

1. `.devtool/epic/verification_integrity/verification_integrity.md` — the HLD. Its Kanban Tasks Breakdown lists the 16 tasks.
2. `.devtool/epic/verification_integrity/bdd_scenarios.md` — the behavioural contract.
3. `.devtool/epic/verification_integrity/2026-12-13-verification-integrity-design.md` — the approved source spec.
4. `.devtool/epic/verification_integrity/principal_review.md`, when present — Principal Review rounds and decisions.

## Resume Prompt

```text
[PERSONA: Role 2.2 Orchestrator]
Use the d3nexus:dev-implementation skill for the `verification_integrity` epic, following `skills/dev-lifecycle/references/orchestration-roles.md`.
Read .devtool/epic/verification_integrity/handoff.md first. Write all internal orchestration, plans, code comments, and commits strictly in English.
You are the Role 2.2 Orchestrator (config key `orchestrator`; open this session on that model — see `python3 scripts/dev_config.py status`).
Run: python3 scripts/resume_context.py --role orchestrator --epic verification_integrity
Apply the Execution Guardrails for Receiving LLM before presenting Gate 3 (Role 2.2 Orchestrator never reads/edits `src/` or `tests/` or runs test suites in the main session).
Gates 1 and 2 are passed; do not re-run brainstorming or design.
Gate 3 runs automatically: compute wave order via `python3 skills/dev-implementation/resources/scripts/compute_execution_order.py verification_integrity --parallel`, monitor `python3 scripts/estimate_heartbeat.py`, own all `manage_worker_pool.py` calls (`sync --slot <1|2> --task <task_id> [--wave <k>] --status working|review`, `triage-fix`, `finalize-slot`, `merge`, `cleanup`; enforce the 2-pass task review cap and 1 fix pass via Two-Tier Risk Assessment), dispatch Role 2.3 Programmer subagents (`python3 scripts/dev_config.py dispatch --persona programmer --mode write ...`, a two-task wave with ONE `dev_config.py dispatch-wave ... --jobs-file <wave.json>` so both run concurrently, or `workspace:"share"` where supported, with `--emit-prompt brief`) and Role 2.1 `task-reviewer`/`fix-planner` subagents (`--mode read-only`), run `python3 scripts/dev_config.py quota-check` before each wave, write `resume_context.py --checkpoint subagent_returned|wave_merged` as you go, verify gating/Gate 4 independently, and run Cross-Model Review before Stage 4 landing.
```

## Execution Guardrails for Receiving LLM

Fast executor models and receiving agents MUST adhere to these four hard guardrails throughout implementation:

1. **Bounded context protocol**:
   - Step 1: Read only the active task file (`.devtool/features/task_*.md`).
   - Step 2: Read only the exact files declared in `Allowed files` and `Read-only context`.
   - Step 3: Look up exact symbol definitions identified under `## Decisions Already Made`.
   Undirected whole-repository searches (`grep`, `find`, `list_dir`) are forbidden unless an unresolved import explicitly requires symbol lookup.
2. **Strict spec fidelity**: Frozen constants, defaults, retry counts, fallback conditions, signatures, and call paths under `## Decisions Already Made` and the HLD are hard contracts. Any mismatch causes STOP and report rather than an executor-side simplification.
3. **Zero test fakery**: Tests import or invoke real production symbols and do not reconstruct retry loops, progress math, callback behavior, or configuration resolution.
4. **No contract repair by the executor**: The receiver never edits Verification tables, Allowed files, Definition of Done, Covers lines, protected paths, or frozen contract facts.

## Open Notes

- Task 13 needs VINT_RUST_REPO, VINT_RUST_BASE and VINT_RUST_TEST_CMD from Role 1.0 before wave 6; without them its MEASURE row is BLOCKED. The Gate 4 verifier of this epic must run the candidate prove-tests from the epic worktree before the audit and before --mark-gate4-complete (HLD, Rollout Strategy, Self-application).

## Revisions

- **2026-12-13 (`6354603e`)**: Initial Stage 2 packaging
- **2026-12-13 (`6354603e` -> `dce44a87`)**: Stage 3 contract revision SE-21: Tier C test files renamed to carry an integration or e2e token required by the done-gate JUnit provenance rule (Task 06 BLOCKED)
- **2026-12-13 (`dce44a87` -> `c6d2b3a3`)**: Stage 3 contract revision SE-22 (Role 1.0 decision 2026-12-13): the design-time RED and GREEN same-command warning is dropped; Task 03 and Task 12 revised. Role 1.0 also confirmed the Task 13 inputs (D3Nexus, base 5a3a88f3, cargo test -p learning-domain --lib shadowing::scorer)
- **2026-12-13 (`c6d2b3a3` -> `1c459c5c`)**: Stage 3 contract revision SE-23: audit_epic.build_report keeps its two-value return; new build_audit returns the human-read reasons; Task 10 REGRESSION row covers the two pre-existing callers (Task 10 BLOCKED)
- **2026-12-13 (`1c459c5c` -> `2650bacb`)**: Stage 3 contract revision SE-24: review dirty check ignores build/quality; Task 11 carries the two regression repairs (Task 11 BLOCKED on V3)
- **2026-12-13 (`2650bacb` -> `e69d78f2`)**: Stage 3 epic update SE-25 (Role 1.0 decision 2026-12-13): routing globs never classify .rs paths; Task 15 and scenario VINT-EC-18 added; Tasks 12, 13, 14 depend on Task 15; Task 15 amends one epic-created test
- **2026-12-13 (`e69d78f2` -> `ad2451e6`)**: Stage 3 contract revision: Task 11 REGRESSION row runs test_run_external_review.py in its own pytest session (pre-existing test-order pollution)
- **2026-12-13 (`ad2451e6` -> `a2d90316`)**: Stage 3 revision: Task 13 report in two documents (SE-26); add Task 16 suite repairs (SE-27); Task 12 line-range anchor

## Rules for the Receiving Agent

- Do not re-run `dev-brainstorming` or `dev-designer`. Raise a wrong or missing document at Gate 3.
- Gate 3 computes wave-parallel execution automatically via `compute_execution_order.py verification_integrity --parallel`, estimates wave heartbeat via `estimate_heartbeat.py`, dispatches independent wave tasks across isolated slots (`manage_worker_pool.py init|sync|triage-fix|finalize-slot|merge|cleanup` / `workspace:"share"` subagents — pass `--task <task_id> [--wave <k>] --status working|review` on `sync` or use `sync_task_status.py task <task_id> in-progress|review` in single-worktree mode before dispatch/review, enforce the 2-pass task review cap and 1 fix pass, then finalize via `finalize-slot` or `done` + commit in slot before `merge`), and pauses via `resume_context.py --pending-decision` only on Choice A gates or `CRITICAL_CONFLICT`.
- Unless the design commit is `uncommitted`: if `git log a2d90316..main -- .devtool/epic/verification_integrity` lists any commit besides the `Package epic for handoff` commit, the documents changed after packaging. The documents win, and this file may be stale. Comparing against the base branch keeps the epic branch's own task commits out of the check.
- This file is updated only by `package_epic.py --revise`, which records each re-anchoring under `## Revisions` and clears any pending revision decision for this epic.
- Never edit a task's Verification table, Definition of Done, Allowed files or a protected path; stop and report.
- On a missing CLI, failed authentication or exhausted quota there is no automatic fallback and no retry: write `--checkpoint model_unavailable`, record a blocker with the fallback command, and stop. In low-quota mode finish the wave in flight, write `--checkpoint low_quota_stop`, print `--emit-prompt implement`, and stop.

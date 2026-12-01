# Handoff: gate4_throughput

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

- **Packaged**: 2026-12-01
- **Design commit**: `9c5380ba`
- **Base branch**: `main`
- **PIC / Assigned Profile**: `huynhminhtien0510` (e.g. `danhdue`, `buivantrong8901`, `huynhminhtien0510`)
- **Gates passed**: 1 (spec), 2 (HLD and task breakdown)
- **Next**: Stage 3, `dev-implementation`. Gate 3 (execution order) is automated upon entry.

## Identifiers

| Placeholder | Value |
|-------------|-------|
| `gate4_throughput` | `gate4_throughput` |
| `gate4_throughput` | `gate4_throughput` |

These are usually different strings. Never derive one from the other.

## Read First

1. `.devtool/epic/gate4_throughput/gate4_throughput.md` — the HLD. Its Kanban Tasks Breakdown lists the 8 tasks.
2. `.devtool/epic/gate4_throughput/bdd_scenarios.md` — the behavioural contract.
3. `.devtool/epic/gate4_throughput/2026-12-01-gate4-throughput-design.md` — the approved source spec.
4. `.devtool/epic/gate4_throughput/principal_review.md`, when present — Principal Review rounds and decisions.

## Resume Prompt

```text
[PERSONA: Role 2.2 Orchestrator]
Use the d3nexus:dev-implementation skill for the `gate4_throughput` epic, following `skills/dev-lifecycle/references/orchestration-roles.md`.
Read .devtool/epic/gate4_throughput/handoff.md first. Write all internal orchestration, plans, code comments, and commits strictly in English.
You are the Role 2.2 Orchestrator (config key `orchestrator`; open this session on that model — see `python3 scripts/dev_config.py status`).
Run: python3 scripts/resume_context.py --role orchestrator --epic gate4_throughput
Apply the Execution Guardrails for Receiving LLM before presenting Gate 3 (Role 2.2 Orchestrator never reads/edits `src/` or `tests/` or runs test suites in the main session).
Gates 1 and 2 are passed; do not re-run brainstorming or design.
Gate 3 runs automatically: compute wave order via `python3 skills/dev-implementation/resources/scripts/compute_execution_order.py gate4_throughput --parallel`, monitor `python3 scripts/estimate_heartbeat.py`, own all `manage_worker_pool.py` calls (`sync --slot <1|2> --task <task_id> [--wave <k>] --status working|review`, `triage-fix`, `finalize-slot`, `merge`, `cleanup`; enforce the 2-pass task review cap and 1 fix pass via Two-Tier Risk Assessment), dispatch Role 2.3 Programmer subagents (`python3 scripts/dev_config.py dispatch --persona programmer --mode write ...`, or `workspace:"share"` where supported, with `--emit-prompt brief`) and Role 2.1 `task-reviewer`/`fix-planner` subagents (`--mode read-only`), run `python3 scripts/dev_config.py quota-check` before each wave, write `resume_context.py --checkpoint subagent_returned|wave_merged` as you go, verify gating/Gate 4 independently, and run Cross-Model Review before Stage 4 landing.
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

- Stage 3 of this epic follows the released order (full Gate 4 before review); the new Pre-Review Gate order applies from the next epic. Work in .worktrees/gate4_throughput on branch epic/gate4_throughput.

## Revisions

- **2026-12-01 (`2535826f`)**: Initial Stage 2 packaging
- **2026-12-01 (`2535826f` -> `bd898f99`)**: Role 1.0 widened Task 01: isolate tests/test_rwc_rust_cache_env.py from ambient CARGO_BUILD_JOBS in dispatched workers ([SE-17])
- **2026-12-01 (`bd898f99` -> `6b35fce5`)**: Task 02 also updates the pinned case of test_auto_triage_gate_classifications ([SE-18]); Role 1.0 standing authorization for this epic: tests that pin exactly the behaviour the approved design changes may be added to Allowed files via --revise without a pause and are listed at Gate 5
- **2026-12-01 (`6b35fce5` -> `42498b05`)**: Role 1.0: kit manifest verify.sh commands run with --quiet to keep the TTO-EC-02 quiet-output guarantee; G4T-HP-12, Task 04 and Task 08 updated ([SE-19])
- **2026-12-01 (`42498b05` -> `2016fde6`)**: Role 1.0: fix unresolvable capability_cache closure entries inside this epic as a Fix commit after the last task ([SE-20])
- **2026-12-01 (`2016fde6` -> `9c5380ba`)**: Role 1.0: Task 08 also aligns docs/lifecycles.en.md, autonomous-mode.md and the pinned diagram test with the Pre-Review Gate order ([SE-21])

## Rules for the Receiving Agent

- Do not re-run `dev-brainstorming` or `dev-designer`. Raise a wrong or missing document at Gate 3.
- Gate 3 computes wave-parallel execution automatically via `compute_execution_order.py gate4_throughput --parallel`, estimates wave heartbeat via `estimate_heartbeat.py`, dispatches independent wave tasks across isolated slots (`manage_worker_pool.py init|sync|triage-fix|finalize-slot|merge|cleanup` / `workspace:"share"` subagents — pass `--task <task_id> [--wave <k>] --status working|review` on `sync` or use `sync_task_status.py task <task_id> in-progress|review` in single-worktree mode before dispatch/review, enforce the 2-pass task review cap and 1 fix pass, then finalize via `finalize-slot` or `done` + commit in slot before `merge`), and pauses via `resume_context.py --pending-decision` only on Choice A gates or `CRITICAL_CONFLICT`.
- Unless the design commit is `uncommitted`: if `git log 9c5380ba..main -- .devtool/epic/gate4_throughput` lists any commit besides the `Package epic for handoff` commit, the documents changed after packaging. The documents win, and this file may be stale. Comparing against the base branch keeps the epic branch's own task commits out of the check.
- This file is updated only by `package_epic.py --revise`, which records each re-anchoring under `## Revisions` and clears any pending revision decision for this epic.
- Never edit a task's Verification table, Definition of Done, Allowed files or a protected path; stop and report.
- On a missing CLI, failed authentication or exhausted quota there is no automatic fallback and no retry: write `--checkpoint model_unavailable`, record a blocker with the fallback command, and stop. In low-quota mode finish the wave in flight, write `--checkpoint low_quota_stop`, print `--emit-prompt implement`, and stop.

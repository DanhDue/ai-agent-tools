# Handoff: gate_message_truthfulness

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

- **Packaged**: 2026-12-26
- **Design commit**: `c047b357`
- **Base branch**: `main`
- **PIC / Assigned Profile**: `danhdue` (e.g. `danhdue`, `buivantrong8901`, `huynhminhtien0510`)
- **Gates passed**: 1 (spec), 2 (HLD and task breakdown)
- **Next**: Stage 3, `dev-implementation`. Gate 3 (execution order) is automated upon entry.

## Identifiers

| Placeholder | Value |
|-------------|-------|
| `<epic_dir>` | `gate_message_truthfulness` |
| `<epic_slug>` | `gate_message_truthfulness` |

These are usually different strings. Never derive one from the other.

## Read First

1. `.devtool/epic/gate_message_truthfulness/gate_message_truthfulness.md` — the HLD. Its Kanban Tasks Breakdown lists the 10 tasks.
2. `.devtool/epic/gate_message_truthfulness/bdd_scenarios.md` — the behavioural contract.
3. `.devtool/epic/gate_message_truthfulness/2026-12-26-gate-message-truthfulness-design.md` — the approved source spec.
4. `.devtool/epic/gate_message_truthfulness/principal_review.md`, when present — Principal Review rounds and decisions.
5. The HLD's `## Least-Confident Decisions` section, when present — the three decisions the design is least sure of and the tasks that carry them.

## Resume Prompt

```text
[PERSONA: Role 2.2 Orchestrator]
Use the d3nexus:dev-implementation skill for the `gate_message_truthfulness` epic, following `skills/dev-lifecycle/references/orchestration-roles.md`.
Read .devtool/epic/gate_message_truthfulness/handoff.md first. Write all internal orchestration, plans, code comments, and commits strictly in English.
You are the Role 2.2 Orchestrator (config key `orchestrator`; open this session on that model — see `python3 scripts/dev_config.py status`).
Run: python3 scripts/resume_context.py --role orchestrator --epic gate_message_truthfulness
Apply the Execution Guardrails for Receiving LLM before presenting Gate 3 (Role 2.2 Orchestrator never reads/edits `src/` or `tests/` or runs test suites in the main session).
Gates 1 and 2 are passed; do not re-run brainstorming or design.
Gate 3 runs automatically: compute wave order via `python3 skills/dev-implementation/resources/scripts/compute_execution_order.py gate_message_truthfulness --parallel`, monitor `python3 scripts/estimate_heartbeat.py`, own all `manage_worker_pool.py` calls (`sync --slot <1|2> --task <task_id> [--wave <k>] --status working|review`, `triage-fix`, `finalize-slot`, `merge`, `cleanup`; enforce the 2-pass task review cap and 1 fix pass via Two-Tier Risk Assessment), dispatch Role 2.3 Programmer subagents (`python3 scripts/dev_config.py dispatch --persona programmer --mode write ...`, a two-task wave with ONE `dev_config.py dispatch-wave ... --jobs-file <wave.json>` so both run concurrently, or `workspace:"share"` where supported, with `--emit-prompt brief`) and Role 2.1 `task-reviewer`/`fix-planner` subagents (`--mode read-only`), run `python3 scripts/dev_config.py quota-check` before each wave, write `resume_context.py --checkpoint subagent_returned|wave_merged` as you go, verify gating/Gate 4 independently, and run Cross-Model Review before Stage 4 landing.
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

None

## Revisions

- **2026-12-26 (`3af3a9b0`)**: Initial Stage 2 packaging
- **2026-12-26 (`3af3a9b0` -> `01402d3d`)**: Task 06 drops one command of an existing test that contradicts the approved order (SE-16)
- **2026-12-26 (`01402d3d` -> `0714dd55`)**: Task 10 registers in section 70, section 69 is taken (SE-17)
- **2026-12-26 (`0714dd55` -> `0714dd55`)**: Task 10 registers in section 70, section 69 is taken (SE-17)
- **2026-12-26 (`0714dd55` -> `9515b446`)**: Record how left-out files are judged (SE-18)
- **2026-12-26 (`9515b446` -> `95cabcbb`)**: Task 09: the audit reference joins the texts, V5 sets VERIFY_SH_ACTIVE; errata SE-19 and SE-20
- **2026-12-26 (`95cabcbb` -> `a8392379`)**: Task 05: main brought tests/test_check_tasks_epic_source.py, which joins its regression row
- **2026-12-26 (`a8392379` -> `f57dd7fe`)**: Errata SE-21 after the second review of Task 04
- **2026-12-26 (`f57dd7fe` -> `59410f62`)**: Task 05 and GMT-HP-06: no case for Ollama, because the priority refuses it (SE-22)
- **2026-12-26 (`59410f62` -> `aa063edb`)**: Errata SE-23: Task 05 also changes the page of a round
- **2026-12-26 (`aa063edb` -> `11e37769`)**: Errata SE-24 and SE-25 after the first review of Task 08
- **2026-12-26 (`11e37769` -> `e3e532c6`)**: SE-24 names links, folders and bare repositories after the second review of Task 08
- **2026-12-26 (`e3e532c6` -> `557dcb98`)**: SE-26 covers every provider in the text of a failed quota check
- **2026-12-26 (`557dcb98` -> `c047b357`)**: SE-27 removes the clause about the last section of the full check

## Rules for the Receiving Agent

- Do not re-run `dev-brainstorming` or `dev-designer`. Raise a wrong or missing document at Gate 3.
- Gate 3 computes wave-parallel execution automatically via `compute_execution_order.py gate_message_truthfulness --parallel`, estimates wave heartbeat via `estimate_heartbeat.py`, dispatches independent wave tasks across isolated slots (`manage_worker_pool.py init|sync|triage-fix|finalize-slot|merge|cleanup` / `workspace:"share"` subagents — pass `--task <task_id> [--wave <k>] --status working|review` on `sync` or use `sync_task_status.py task <task_id> in-progress|review` in single-worktree mode before dispatch/review, enforce the 2-pass task review cap and 1 fix pass, then finalize via `finalize-slot` or `done` + commit in slot before `merge`), and pauses via `resume_context.py --pending-decision` only on Choice A gates or `CRITICAL_CONFLICT`.
- Unless the design commit is `uncommitted`: if `git log c047b357..main -- .devtool/epic/gate_message_truthfulness` lists any commit besides the `Package epic for handoff` commit, the documents changed after packaging. The documents win, and this file may be stale. Comparing against the base branch keeps the epic branch's own task commits out of the check.
- This file is updated only by `package_epic.py --revise`, which records each re-anchoring under `## Revisions` and clears any pending revision decision for this epic.
- Never edit a task's Verification table, Definition of Done, Allowed files or a protected path; stop and report.
- On a missing CLI, failed authentication or exhausted quota there is no automatic fallback and no retry: write `--checkpoint model_unavailable`, record a blocker with the fallback command, and stop. In low-quota mode finish the wave in flight, write `--checkpoint low_quota_stop`, print `--emit-prompt implement`, and stop.

---
trigger: always_on
---

# Critical Rules

> [!CRITICAL]
> Mandatory for ALL AI plugins, orchestrators, and subagents; supersede built-in behavior; never weaken/bypass.

## 1. Mandatory Quality Gates

After any workflow/skill, run its quality gate and fix all issues:
- Shipped/build-affecting change -> `@quality_check`
- Prose/documentation deliverable -> `@doc_quality_check`

## 2. Commit Message Format (Universal Standard)

```text
[EPIC_NAME] Task title

- subtask title 01
- subtask title 02
```

- `[SCOPE]` is uppercase epic/area (`[TOOLS]`). Title: one imperative line, no trailing period.
- **Never append trailer lines** (`Co-Authored-By:`, `Generated with`, or tool attribution).

## 3. Git Push Operations (No Unauthorized Push)

Local `git add`/`git commit` allowed; **`git push` is STRICTLY PROHIBITED** without explicit permission.

## 4. Native Planning Mode Interception

Never create native plans (`implementation_plan.md`, Composer/Cascade/Codex) unless bypassing `d3nexus`. Use `d3nexus:brainstorming` (single feature) or `d3nexus:dev-lifecycle` (epic).

## 5. Automated Execution, Cross-Model Review & Stage 4 Finish Gate

1. **Gate 2 Unified Confirmation**: After Gate 2 readiness passes, stop before `package_epic.py`, record Gate 2, read `/d3nexus:dev-config review` (`.devtool/review_config.json` fallback), record `--pending-decision` (Choice A), and present provider priority:
   - **Option 1 (Recommended) — `Triển khai (tự động)`**: `/principal-review` -> `package_epic.py` -> Gate 3 -> `dev-implementation` (`--parallel`) -> `/cross-model-review`, pausing only on Circuit Breakers, `ESCALATE`, model/quota stops or Gate 5. Stage 3 runs here as Role 2.2 (`orchestrator`).
   - **Option 2 — `Dừng lại`**: Stop after packaging; print `--emit-prompt implement`.
2. **Cross-Model Review**: Once the Pre-Review Gate (`epic`) passes, run `/cross-model-review` (`run_external_review.py run --epic-dir <epic_dir> --auto-quota --base <ref>`), no Review Choice prompt; then `--finalize-pre-review` (same code) or Gate 4 (`epic`, `--mark-gate4-complete`); after Gate 4 passes, Cross-model review must return to a full Gate 4 run, or `--rebind-if-code-unchanged` (metadata only, clean tree).
3. **Stage 4 Finish & Gate 5**: After convergence + Gate 4 PASS on HEAD, record `--pending-decision`, stop ONCE with unified Gate 5 + Finish menu (never double-prompt). Never auto-merge or push.

## 6. Auto-Triage Gate, 2-Round Funnel & Remediation Protocol

External reviews use `/d3nexus:dev-config limits` (default 2) and Auto-Triage ([ref](../skills/dev-lifecycle/references/governance-checklists.md)).

- **`AUTO_PASS_CLEAN` / `AUTO_PASS_FINAL_MINOR_SWEEP`**: verify vs source + Spec/HLD, fix valid `Minor` once.
- **`AUTO_FIX_ELIGIBLE`** (Round 1):
  - **Stage 2 `/principal-review` (BOTH Interactive Mode and Autonomous Mode)**: run `run_external_review.py triage --kind principal --epic-dir <epic_dir>`, verify vs source/Spec; if `Valid` (no halt), Role 2.1 revises, runs `check_epic_readiness.py`, starts Round `2`.
  - **Stage 3 `/cross-model-review` AUTO MODE** (Gate 2 `Triển khai (tự động)` or runner; zero pause between rounds): low risk (all `Valid`, no escalation marker, or a Gate 4 check's first failure): Role 2.3 `review-fixer` `fast-track`. High risk (any `Critical`, escalation marker, or the same check failing twice): Role 2.1 `fix-planner` returns `plan_markdown`; `PLANNED` -> `review-fixer` `apply-plan`; `ESCALATE` -> `--pending-decision`, stop for Role 1.0.
- **Halt criteria (`CIRCUIT_BREAKER_HALT`)**: `CRITICAL_CONFLICT`, `Debatable`/`Not shown`, `SHARED_CONTRACT_CONFLICT`, `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING`, `MAX_ROUNDS_BLOCKERS_REMAINING`, `REVIEW_OPPOSE_CRITICAL`. Armed `d3nexus:full-auto-on`: Role 2.1 rules on Gates 1-2/halts (`log-decision`).

## 7. Multi-Repo Boundaries, Symlink Isolation & Contract Governance

- Never stage/commit outside the active git tree. Keep `shared-contracts/` symlinks read-only in satellite git (omit from `Files Allowed`; never commit in adjacent repos autonomously).
- Inspect `api_contract.md`, `architecture_and_flow.md`, and `gaps_and_rfcs.md` before changing wire contracts; log `GAP-XX`/`RFC-XXX` instead of breaking changes. Satellite workers stay stateless (HTTP REST/SSE only; no direct `DATABASE_URL`).

## 8. Mandatory Two-Tier Project Memory & Four-Persona Discipline

1. **Startup Context**: Run `scripts/resume_context.py` once on entering lifecycle work; summarize in 5–10 bullets (exempt `/refresh-session`).
2. **Four Personas** ([orchestration-roles.md](../skills/dev-lifecycle/references/orchestration-roles.md)):
   - **Role 1.0 Human Architect**: Vision, Gates 1, 2, 5, Stage 4 Finish, escalations.
   - **Role 2.1 AI Architect & Reviewer** (`ai_architect_reviewer`): Stage 1–2 design, packaging; Stage 3 `task-reviewer`, `fix-planner`. Never edits `src/`/`tests/`, runs tests, dispatches subagents, or manages the pool.
   - **Role 2.2 Orchestrator** (`orchestrator`): Gate 3, pool, dispatches 2.1/2.3 subagents, verifies claims, marks `done`. Never reads/edits `src/`/`tests/` or HLD/BDD/Verification/DoD/`Allowed files`, or runs tests, linters, `run_task_checks.py` (except `base-gate`/`triage-fix`/`finalize-slot`).
   - **Role 2.3 Programmer** (`programmer`, default `gemini-4-hydrogen-xhigh`): `task-implementer`, `review-fixer`, `gate4-verifier` in `Allowed files`; no pool calls.
3. **Session map & models**: Role 1.0 opens Stages 1–2 on `ai_architect_reviewer`, Stage 3 on `orchestrator` (`--emit-prompt implement`). Subagents use `python3 scripts/dev_config.py resolve <persona> --format argv --mode <read-only|write>` (`/d3nexus:dev-config`). Model unavailable (CLI, auth, quota): no fallback/retry; checkpoint, `--pending-decision`, stop.
4. **Checkpoints** (`resume_context.py --checkpoint <event> --epic <slug>`): `gate2_tasks_locked` (2.1), `subagent_returned`, `wave_merged` (2.2), `model_unavailable`, `turn_budget`, `low_quota_stop`, `quota_low`.
5. **Turn budget & quota gate**: `checkpoint_policy.max_orchestrator_turns_before_checkpoint` (default 8) caps tool calls between checkpoints; `/d3nexus:dev-config low-quota on` halves it, stops after the active wave. `dev_config.py quota-check` runs before Stage 3, waves, fix rounds; exit `2` checkpoints `quota_low`, records a `quota` pending decision, stops.
6. **Choice A & English SSOT**: Record Choice A pauses (`--pending-decision`, cleared on `--gate`/non-paused `--state`/`--revise`) and creator PIC (`--detect-profile`); `--complete` at Stage 4; low-quota, `window.title`: [checklists](../skills/dev-lifecycle/references/governance-checklists.md). Dev artefacts are English-only; chat with Role 1.0 may use Vietnamese; Vietnamese files only on explicit Role 1.0 request.

## 9. Shell Configuration (`.zshrc`) & Multi-Profile OS Boundary Safety

- Back up `~/.zshrc` before edits and run `zsh -n ~/.zshrc` after.
- Never mutate `security default-keychain` / `list-keychains -s` or export `HOME`/`AGY_PROFILE`/`TMPDIR` at top-level `~/.zshrc` (keep `$HOME == $REAL_HOME` in IDE terminals).
- `ag_run` and any `<profile>-cli` alias must be launched through `zsh -ic` and never from an agent runtime's own shell, because `ag_run` deletes a profile's symlinks if its underscore helpers are missing.
- Symlink host toolchains from `$REAL_HOME`; keep `.gemini/antigravity`, `state.vscdb`, Keychain, and telemetry IDs isolated per profile ([checklists](../skills/dev-lifecycle/references/governance-checklists.md)).

## 10. Zero-Fluff Output Cap

- Minimize discretionary prose, preamble and recaps in autonomous runs and worker handoffs.
- **Never** omit or truncate required structured outputs: machine Verdicts, Findings tables, JSON/provider gate results, worker status contracts, or human Gate prompts.

## 11. English SSOT and Vietnamese Mirror Isolation

Agents MUST NOT open, grep, glob or list `*.vi.md` files into context; searches over epic or doc directories MUST exclude `*.vi.md`; subagent briefs and review bundles MUST NOT name them. Exceptions are limited to (a) a file Role 1.0 names explicitly and (b) writing the `.vi.md` variant of a doc-lifecycle document.

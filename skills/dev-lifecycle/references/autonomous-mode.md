# Autonomous Mode Reference Guide

## 1. Overview & Four-Persona Governance

Autonomous Mode executes software development epics from inception to completion without unnecessary interactive pauses. `lifecycle_runner.py` is the Role 2.2 Orchestrator and coordinates the other personas through the bindings in `/d3nexus:dev-config` (see [orchestration-roles.md](orchestration-roles.md)):

1. **Human Architect (Role 1.0)**: Owns system strategy, gate milestone sign-offs, and critical conflict resolutions. Halted only when high-risk or domain requirement conflicts occur, when a `fix-planner` returns `ESCALATE`, when a model or quota stop occurs, or when final merge approval is needed.
2. **AI Architect & Reviewer (Role 2.1, `ai_architect_reviewer`)**: Drafts fix plans for high-risk findings through a read-only `fix-planner` dispatch (returns `plan_markdown`; the runner writes `fix_plan_round<N>.md`) and classifies each plan against the five halt criteria (`PLANNED` or `ESCALATE`). It is also the design authority for Stage 2 revisions. The runner no longer rules `APPROVED`/`ADJUSTED` on plans.
3. **Orchestrator (Role 2.2, `orchestrator`)**: The runner itself. Routes findings by risk, dispatches Role 2.1 and Role 2.3 subagents, enforces the turn budget exactly, writes checkpoints, and halts with `MODEL_UNAVAILABLE` on the first persona subagent quota, authentication, or missing-CLI failure (no fallback, no retry on persona bindings). By contrast, external reviews in `PRINCIPAL_REVIEW` and `CROSS_MODEL_REVIEW` delegate candidate walking to `run_external_review.py` (nested `(provider, profile)` exhaustion with `max_headroom` `agy` pool leases and `argonWeekly` / `gemini5h` / `claude5h` bucket checks) and halt with `REVIEW_PROVIDERS_EXHAUSTED` (exit `3`) only after every eligible candidate pair is spent, or `REVIEW_EXECUTION_FAILED` (exit `2`) on non-eligibility review failures.
4. **Programmer (Role 2.3, `programmer`)**: Executes implementation tasks and applies code fixes (`review-fixer` in `fast-track` or `apply-plan` mode) inside isolated git worktrees. Resolved through `dev_config.py resolve programmer` (default `gemini-4-hydrogen-xhigh`, effort `xhigh`) and dispatched through `dev_config.py dispatch` and the agy profile pool. Never alters architectural boundaries without a `PLANNED` fix plan.

## 2. CLI Flags & Invocation

The Autonomous Lifecycle Runner is invoked via:

```bash
python3 skills/dev-lifecycle/resources/scripts/lifecycle_runner.py --epic <epic_slug> [OPTIONS]
```

### Supported Flags

- `--epic <slug>`: **(Required)** Epic identifier slug matching `.devtool/epic/<epic_slug>/`.
- `--resume`: Resumes execution from the recorded state in `.devtool/state/<epic>.pipeline.json`.
- `--config <path>`: Path to runner configuration JSON file.
- `--reset-stage <stage>`: Resets state machine to a specific stage (`initialized`, `principal_review`, `implementation`, `cross_model_review`, `awaiting_finish`).
- `--confirm-fixes`: Confirms proposed fixes while in `awaiting_principal_confirmation`.
- `--reject-fixes`: Rejects proposed fixes while in `awaiting_principal_confirmation` and halts.
- `--programmer-model <model>`: One-off model override for the Programmer; the default comes from the `programmer` binding in `/d3nexus:dev-config` (kit default `gemini-4-hydrogen-xhigh`).
- `--programmer-effort <effort>`: One-off reasoning effort for the Programmer (`xhigh`, `high`, `medium`, `low`; normalized per CLI; default from the `programmer` binding, `xhigh`).
- `--architect-model <model>` (alias `--assistant-model`): One-off model override for the AI Architect & Reviewer.
- `--root <path>`: Workspace root path (defaults to current working directory).
- `--dry-run`: Simulates execution without spawning child subprocesses.

## 3. State Machine Stages

```mermaid
stateDiagram-v2
    [*] --> INITIALIZED
    INITIALIZED --> PRINCIPAL_REVIEW: probe OK
    PRINCIPAL_REVIEW --> AWAITING_PRINCIPAL_CONFIRMATION: critical/domain conflict
    AWAITING_PRINCIPAL_CONFIRMATION --> PRINCIPAL_REVIEW: confirm-fixes
    AWAITING_PRINCIPAL_CONFIRMATION --> HALTED: reject-fixes
    PRINCIPAL_REVIEW --> IMPLEMENTATION: AUTO_PASS_CLEAN / AUTO_PASS_FINAL_MINOR_SWEEP
    PRINCIPAL_REVIEW --> HALTED: CIRCUIT_BREAKER_HALT / REVIEW_PROVIDERS_EXHAUSTED
    IMPLEMENTATION --> CROSS_MODEL_REVIEW: tasks committed + Pre-Review Gate PASS
    CROSS_MODEL_REVIEW --> AWAITING_FINISH: converged + Gate 4 PASS
    CROSS_MODEL_REVIEW --> HALTED: CRITICAL_CONFLICT / CIRCUIT_BREAKER_HALT / REVIEW_PROVIDERS_EXHAUSTED
    AWAITING_FINISH --> [*]: /finishing-a-development-branch
```

Before the first wave the runner tests the base branch (`d3nexus base-gate run`) and halts with `BASE_GATE_RED` when a red check has no owner. The Pre-Review Gate runs `@quality_check` profile `epic` before `CROSS_MODEL_REVIEW`. After convergence the runner completes that receipt when only metadata changed and the review record and the audit pass (`--finalize-pre-review`); otherwise Gate 4 runs in full.

1. **`INITIALIZED`**: Model capabilities probed via headless CLI before state initialization.
2. **`PRINCIPAL_REVIEW`**: Stage 2 Principal Review automation with two-round cross-family Merged Red-Team review (max 2 rounds: Phase A Red-Team Critique + Phase B Contract Audit, Round 2 Shared-State Symmetry) and nested `(provider, profile)` candidate exhaustion (same-family candidates follow the cross-family ones with a warning, also on load-bearing epics, which only `--strict-cross-family` stops with exit `3` instead) before running `triage`.
3. **`AWAITING_PRINCIPAL_CONFIRMATION`**: Human checkpoint halted strictly when critical risks, business requirement conflicts, or shared contract conflicts occur.
4. **`IMPLEMENTATION`**: Stage 3 topological task execution with process group isolation and per-task commits.
5. **`CROSS_MODEL_REVIEW`**: Stage 3 two-round cross-family Merged Red-Team code review convergence loop (max 2 rounds, Round 2 Shared-State Symmetry, nested `(provider, profile)` candidate exhaustion with a same-family fallback and a warning, also on load-bearing epics, where only `--strict-cross-family` stops with exit `3` instead; zero post-convergence critic commit); high-risk findings go to a Role 2.1 `fix-planner`.
6. **`AWAITING_FINISH`**: Candidate certified; final executive report displayed; developer prompted for `/finishing-a-development-branch`.
7. **`HALTED`**: Execution stopped due to circuit breaker trip, `FIX_PLAN_ESCALATE`, persona `MODEL_UNAVAILABLE` (a `model_unavailable` checkpoint precedes the halt), `REVIEW_PROVIDERS_EXHAUSTED` (exit `3` after all external review `(provider, profile)` candidates are spent, writing `quota_low` or `model_unavailable`), `REVIEW_EXECUTION_FAILED` (exit `2` before a completed round is recorded), a quota stop, process error, or rejected fix proposal.

## 4. Auto-Triage Gate & Circuit Breakers

| Action / Verdict | Trigger Condition | Autonomous Action |
|---|---|---|
| `AUTO_PASS_CLEAN` | 0 findings in review round | Packages epic (Stage 2) or advances immediately to next stage without pause. |
| `AUTO_PASS_FINAL_MINOR_SWEEP` | 0 Critical, 0 Important, only Minor findings | Applies Minor sweep, commits, packages epic (Stage 2), and advances to next stage without extra review round. |
| `AUTO_FIX_ELIGIBLE` | Critical/Important findings, no contract conflict | Low risk: a Role 2.3 `review-fixer` runs `fast-track`. High risk: a Role 2.1 `fix-planner` returns `plan_markdown` (runner writes `fix_plan_round<N>.md`); `PLANNED` is applied by a `review-fixer` in `apply-plan` mode, `ESCALATE` halts. Commits code/docs and decisions, and enters next round (no mid-loop Stage 2 packaging). |
| `CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)` | Finding conflicts with `shared-contracts/` | Halts immediately. Strictly prohibited from auto-fixing contract conflicts. |
| `CIRCUIT_BREAKER_HALT (FIX_LOOP)` | Previously fixed file re-reported with `[INCOMPLETE_FIX]` or `[NEW_REGRESSION]` in the Problem cell (an untagged finding there is a new finding) | Halts immediately. Prevents cyclic code edits. |
| `CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)` | Armed Full Auto Mode and external reviewer records `Position: oppose` with `>= 1` `Critical` finding | Hard-halts immediately without Role 2.1 overrule, disarms Full Auto Mode, and escalates to Human Architect (non-critical `oppose`/`concerns` logs a rule entry and continues). |
| `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)` | Round 2 completes with unresolved Critical | Halts immediately (or consumes the single `+1` post-Round-2 Arbiter pass under armed Full Auto) and outputs Top 3 Highest-Risk Findings. |
| `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)` | Round 2 completes with unresolved Important blockers (0 Critical) | Halts immediately (no silent auto-pass or unforced Round 3; eligible for the single `+1` post-Round-2 Arbiter pass under armed Full Auto) and outputs Top 3 Highest-Risk Findings. |

## 5. Multi-Round Executive Report Synthesis

Upon review convergence and full Gate 4 PASS, the runner renders a synthesized Executive Report:
- Aggregates the Top 3 Highest-Risk Findings from across all review rounds.
- Displays resolution SHA and verification status for each finding.
- Halts cleanly at `AWAITING_FINISH` to prompt the developer for `/finishing-a-development-branch` (merge to base branch or other actions).


## 6. Checkpoints, Turn Budget & Quota Stops

- The runner writes a checkpoint (`resume_context.py --checkpoint <event>`) after every subagent return (`subagent_returned`) and wave merge (`wave_merged`), and on `turn_budget`, `model_unavailable`, `low_quota_stop` and `quota_low`. It enforces `checkpoint_policy.max_orchestrator_turns_before_checkpoint` exactly (halved in low-quota mode).
- Before Stage 3, each wave and each `/cross-model-review` fix round it runs the quota gate (`dev_config.py quota-check`). Insufficient quota writes `quota_low`, records a `quota` pending decision with recovery commands, and stops without starting a new wave.
- `/d3nexus:dev-config low-quota on` makes the runner finish the task or wave in flight, write `low_quota_stop`, print the resume prompt, and stop.
- Resume from the latest checkpoint with `python3 scripts/resume_context.py --epic <epic_slug>`.

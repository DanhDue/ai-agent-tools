# Principal Review Loop Procedure

Principal Review is a cross-model review of an epic's architecture and task designs against the source repository before implementation begins. Role 2.1 AI Architect & Reviewer runs this whole procedure (Stage 2) and owns its revisions; Role 2.2 Orchestrator starts only at Stage 3. It catches grounded misunderstandings, missing contracts, and scope regressions while fixing them in documents is cheap.

## Procedure

1. **End of Stage 2 — Gate 2 Unified Confirmation (Provider/Model Priority & Execution Mode, No Packaging Yet)**:
   Once Gate 2 passes (write `python3 scripts/resume_context.py --checkpoint gate2_tasks_locked --epic <epic_slug>` right after recording it) and readiness checks (`check_epic_readiness.py <epic_dir>`) succeed (design docs & tasks committed when `auto_commit: true`, Gate 2 recorded, and `resume_context.py --state --epic <epic_slug> --status "Stage 2: Ready for Principal Review"` saved), do **NOT** run `package_epic.py` or create `handoff.md` yet.
   Read resolved review settings via `/d3nexus:dev-config review` and `/d3nexus:dev-config limits` (`CLI flags > .agents/config/personas.json > $REAL_HOME/.d3nexus/personas.json > .devtool/review_config.json` read-only legacy fallback `> scripts/personas.default.json`; defaults: `provider_priority: ["claude", "codex", "kiro", "agy"]` and `max_principal_review_passes: 2`; `.devtool/review_config.json` is never auto-seeded), display each provider's configured `model` and `effort` / `thinking_level` (`Claude CLI`, `Codex CLI`, `Kiro CLI`, `Antigravity CLI`), stop calling tools, and ask the developer ONCE for both the **provider/model priority order** and the **execution mode**:

   > Gate 2 passed and Stage 2 design is saved (`/save-context`). Confirm the provider/model priority order for reviews (`/principal-review` and `/cross-model-review`) and execution mode:
   > - **Default priority**: `Claude -> Codex -> Kiro -> Argon` (showing configured models/efforts from `/d3nexus:dev-config review`, with `.devtool/review_config.json` fallback).
   > - **Custom priority / model override**: e.g., `Codex -> Claude -> Kiro -> Argon` or a single-provider `--cli <provider> --model <model>`.
   > - 1. **Triển khai (tự động)** (Recommended) — run `/principal-review` (zero-pause across rounds unless halted) -> package `handoff.md` -> automatically enter Stage 3 (`d3nexus:dev-implementation`, automated Gate 3 & TDD) -> `/cross-model-review` without pausing again.
   > - 2. **Dừng lại** — run `/principal-review` -> package `handoff.md` -> Dừng lại ở đây để tôi lấy prompt cho một AI Agents khác triển khai.

   Quote verbatim, above the provider priority, the `DESIGN_RISKS` block of the readiness output, the `Cross-family review eligible:` line and the `Excluded families:` line printed by `python3 scripts/dev_config.py review --epic <epic_dir>` (in place of the `Cross-family review eligible:` line, the warning of the same command when that line names no eligible provider outside the design family); when an archived epic still holds a historical `critic_design.json` record, note its position and strongest objection ([rules](../../dev-designer/references/design-risk-sections.md#gate-2-quoting-rules)).

   State in the prompt that option 1 continues Stage 3 in this session, so Role 2.2 Orchestrator runs on this session's model, and name the configured `orchestrator` binding (`python3 scripts/dev_config.py status`). When the two differ, note that option 2 allows opening a new session on the `orchestrator` model with the printed prompt.

   Add the recommendation when it applies:
   - When the epic was designed by a different or fast model (judged from the HLD's `Author` line or the developer's word), cross-model review is strongly recommended before committing to implementation. Recommend using each CLI's strongest reasoning model (for Antigravity CLI: `agy --model "Gemini 4 Argon (Medium)"`; for Kiro CLI: `claude-opus-5.5` or `gpt-5.6-sol`).
   - Never choose for the developer. Always wait for explicit priority/model and execution mode confirmation at Gate 2.

2. **Automatic `/principal-review` Invocation (Immediate Confirmation Clear)**:
   As soon as the developer confirms or provides the provider/model priority order, **immediately** clear the Gate 2 confirmation alert on the Tasks UI (`python3 scripts/resume_context.py --state --epic <epic_slug> --status "In progress: Principal Review"`), persist any custom priority/model override via `/d3nexus:dev-config review` (or pass `--provider-priority <list>` with `--auto-quota`, or single-provider `--cli <provider> --model <model>` — `--model` cannot be combined with `--auto-quota`), and **automatically invoke `d3nexus:principal-review`**.

3. **Run Principal Review & Auto-Convergence Loop (Max 2 Rounds, No Mid-Loop Packaging)**:
   Round 1 runs Full Scope (Phase A Red-Team Critique + Phase B Contract Audit); Round 2 runs Delta Verification (`Verify-Then-Close` + Shared-State Symmetry):
   ```bash
   python3 "$SKILL_DIR"/resources/scripts/run_external_review.py run --kind principal --epic-dir <epic_dir> --base <base_branch> [--auto-quota [--provider-priority <order>] | --cli <claude|codex|kiro|agy> [--model <model>]]
   ```
   - If another session holds uncommitted non-bookkeeping files in the shared checkout, `run_external_review.py` exits `2` with the dirty file list; run the review from a clean linked worktree at `HEAD` (`git worktree add <path> --detach HEAD`) instead of touching the other session's files.
   - `run_external_review.py` partitions `--auto-quota` candidates cross-family first and walks nested `(provider, profile)` pairs (including `max_headroom` `agy` pool leases with model-entitlement and `argonWeekly` / `gemini5h` / `claude5h` bucket checks); failed attempts write only to `build/reviews/` without modifying `principal_review.md`. When all cross-family candidates are exhausted, `--auto-quota` falls back to a same-family reviewer with a `stderr` warning, also on a load-bearing epic (Stage 2 `R10` or charter diff), and records `- **Family**: <family> (same-family fallback)` and `- **Skipped**:`; only `--strict-cross-family` stops a load-bearing epic there with exit `3` (`EXIT_CANDIDATES_EXHAUSTED`) instead.
   - A readiness FAIL prints the precondition banner (`handoff.md` is NOT required before packaging): the CLI is never invoked. Fix the named failures as an epic revision and re-run.
   - If no reviewer that the run may use is left (every eligible `(provider, profile)` candidate is exhausted), `run_external_review.py` exits `3` (`EXIT_CANDIDATES_EXHAUSTED`; `lifecycle_runner.py` halts with `REVIEW_PROVIDERS_EXHAUSTED`) without writing a round: checkpoint `quota_low` or `model_unavailable`, record `--pending-decision` (`quota` or `blocker`) with the per-pair summary, and stop without invoking `triage`.
   - On completion of each verdict round (`exit 0` or `exit 1`; only completed verdict rounds are written to `.devtool/epic/<epic_dir>/principal_review.md`, recording `- **CLI**:`, `- **Profile**:`, `- **Family**:`, `- **Position**:`, `- **Strongest-Objection**:`, and `### Red-Team Top-3 Risks`), commit the recorded round:
     ```bash
     git commit -m "[<EPIC_NAME>] Record Principal Review round <n>"
     ```
   - Run triage and evaluate `## Auto-Triage Gate`:
     ```bash
     python3 "$SKILL_DIR"/resources/scripts/run_external_review.py triage --kind principal --epic-dir <epic_dir>
     ```
     Verify every finding against source at the round's SHA and approved Spec/HLD per [document-triage.md](../../principal-review/references/document-triage.md). In **both** interactive and autonomous modes, once all findings verify as `Valid` (or objective `False positive`) with zero halt triggers, **do NOT pause or ask the developer to confirm applying the fixes or advancing to Round `2`** — immediately auto-apply verified `Valid` fixes as Role 2.1 (inline or a `principal-reviser` subagent on the `ai_architect_reviewer` binding) and advance cleanly to Round `2` without pausing. Stop calling tools and escalate to the Human Architect **only** on `CRITICAL_CONFLICT`, `Debatable` trade-offs, `CIRCUIT_BREAKER_HALT (SHARED_CONTRACT_CONFLICT)`, `CIRCUIT_BREAKER_HALT (FIX_LOOP)`, `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_CRITICAL_REMAINING)`, `CIRCUIT_BREAKER_HALT (MAX_ROUNDS_BLOCKERS_REMAINING)`, or armed Full Auto `CIRCUIT_BREAKER_HALT (REVIEW_OPPOSE_CRITICAL)`.
   - If the round produces revisions (`AUTO_FIX_ELIGIBLE`, `AUTO_PASS_FINAL_MINOR_SWEEP` sweep, or escalated fixes confirmed by the developer):
     - Commit the document revisions first:
       ```bash
       git commit -m "[<EPIC_NAME>] Revise epic after Principal Review round <n>"
       ```
     - Record decisions in `.devtool/epic/<epic_dir>/principal_review.md` using the revision commit SHA (`fixed in <sha>` or `dismissed: <developer's rationale>`) and commit:
       ```bash
       git commit -m "[<EPIC_NAME>] Record Principal Review decisions for round <n>"
       ```
     - Run `python3 skills/dev-implementation/resources/scripts/check_epic_readiness.py <epic_dir>` and **automatically proceed to the next review round** (`Round 2`). Do **NOT** run `package_epic.py` mid-loop.

4. **Post-Review Packaging, `/save-context` & Implementation Prompt**:
   Once Principal Review converges (`AUTO_PASS_CLEAN` or `AUTO_PASS_FINAL_MINOR_SWEEP` after any minor sweep commits):
   - Run packaging (initial package creates `handoff.md`; pass `--revise --reason "Revise after Principal Review"` only if `handoff.md` already exists):
     ```bash
     python3 skills/dev-implementation/resources/scripts/package_epic.py <epic_dir> [--revise --reason "Revise after Principal Review"]
     ```
   - Commit if `auto_commit: true`: `[<EPIC_NAME>] Package epic for handoff`.
   - Persist `/save-context` and emit/print the implementation prompt and `handoff.md` path:
     ```bash
     python3 scripts/resume_context.py --state --epic <epic_slug> --status "Stage 2: Packaged & Ready"
     python3 scripts/resume_context.py --emit-prompt implement --epic <epic_slug>
     ```

5. **Post-Package Transition (Honor Gate 2 Unified Confirmation — Zero Re-Prompt)**:
   - **If `1. Triển khai (tự động)` was already selected at Gate 2 Unified Confirmation**: **do NOT pause or ask for confirmation again.** Immediately verify `python3 "$SKILL_DIR"/resources/scripts/run_external_review.py check --kind principal --epic-dir <epic_dir>` exits 0 and confirm via `git log -1 --format=%s -- .devtool/epic/<epic_dir>` that no un-packaged epic commit landed after `[<EPIC_NAME>] Package epic for handoff` (re-run `package_epic.py <epic_dir> --revise` if needed), then **automatically invoke `d3nexus:dev-implementation`**.
   - **If `2. Dừng lại` was selected at Gate 2 Unified Confirmation**: stop cleanly here; keep the printed implementation prompt and `handoff.md` path for another AI Agent.
   - **Only when `/principal-review` was invoked standalone** (outside Gate 2 Unified Confirmation, with no execution mode chosen yet): stop calling tools and present the two options with the printed implementation prompt above (naming the configured `orchestrator` binding from `python3 scripts/dev_config.py status`):
     - `1. **Triển khai (tự động)**` — automatically enter Stage 3 (`d3nexus:dev-implementation`, automated Gate 3 & TDD).
     - `2. **Dừng lại**` — Dừng lại ở đây để tôi lấy prompt cho một AI Agents khác triển khai.

## Guidelines and References

For detailed guidelines on how to verify reviewer claims, assess validity, and record decisions, refer to [review-triage.md](../../cross-model-review/references/review-triage.md) and [document-triage.md](../../principal-review/references/document-triage.md).

# Fix passes and risk routing

### 4. The fix loop

The loop triggers only when Pass 1 reports `CHANGES_REQUESTED` with `>= 1` `BLOCKER` (or an unconfirmed ⚠️ item in standalone mode). Hard cap: `max_task_review_passes = 2` and `max_fix_passes = 1` (zero Fix Pass 2).

Before the loop starts, two routes leave it immediately:

- Log `NON_BLOCKING_OBSERVATION` / Minor findings under `Observations (Non-Blocking)` / `"observations"` (and record deferred minors in the ledger in standalone mode). Non-blocking observations never trigger `CHANGES_REQUESTED` or a fix pass.
- A finding labeled plan-mandated — or any finding that conflicts with what the plan's text requires — is yours to rule on in standalone mode: weigh the finding against the plan text, decide with the spec as the binding authority, and ledger the ruling before you act on it.

**Epic lifecycle routing (Two-Tier Risk Assessment Gate + `max_task_review_passes = 2`, `max_fix_passes = 1`).** In an epic:
- On Pass 1 `CHANGES_REQUESTED` (`>= 1` `BLOCKER`), run `manage_worker_pool.py sync ... --status working --no-reset --review-file <p1.json>` (`fix = 1`) and dispatch Role 2.3 `task-implementer` with `pass1_blockers` only (`run_task_checks.py verify`, uncommitted).
- Run Tier 1 `manage_worker_pool.py triage-fix <epic> --slot <N> --task <id>` against `pass1_tree_sha`. When `ELIGIBLE_FOR_SHORT_CIRCUIT` (`<= 30` non-test lines), Role 2.2 evaluates `bounded_diff` vs. `pass1_blockers` (Tier 2 `RiskAssessment`): `LOW` calls `finalize-slot --mode tier2-short-circuit --risk-level LOW` (skipping Pass 2); `MEDIUM`/`HIGH` runs `triage-fix --record-tier2` and enters Pass 2.
- On Tier 1 `HIGH_RISK` or Tier 2 `MEDIUM`/`HIGH`, run `sync ... --status review` (`review = 2`) and dispatch fresh Role 2.1 `task-reviewer` (`--review-pass 2 --pass1-tree-sha <sha> --blockers-file <p1_blockers.json>`; Delta-Only scope, `DIRECT_REGRESSION` only). Once Pass 2 finishes with green mechanical gates, call `finalize-slot --mode pass2-complete --review-file <p2.json>` (logs residual remarks to `review_audit_notes.jsonl`, zero Fix Pass 2).
- For Cross-Model Review or Gate 4 failures, route by risk: low risk (all `Valid`, no escalation marker, first check failure) -> `review-fixer` `fast-track`; high risk (any `Critical`, escalation marker, twice-failing check) -> Role 2.1 `fix-planner` (`--mode read-only`) returning `plan_markdown` and `PLANNED` (Orchestrator writes `fix_plan_round<N>.md`; `review-fixer` runs `apply-plan`) or `ESCALATE` (`--pending-decision`, stop for Role 1.0). Write `--checkpoint subagent_returned` after each return.

**Standalone fix round (`max_fix_passes = 1`, `max_task_review_passes = 2`):**
Send the open `BLOCKER` findings verbatim to the implementer (or fresh implementer), re-run the covering tests / `run_task_checks.py verify`, append the fix report, confirm the covering tests/command/output, package `scripts/review-package PLAN_FILE FIX_BASE HEAD` (or `WORKTREE`), and dispatch [re-review-prompt.md](../re-review-prompt.md) in **Delta-Only** mode (`DIRECT_REGRESSION` only). After Pass 2, finalize with green gates (or park any residual findings with explicit rulings at the cap — never run a second fix pass). Append to the ledger: `Task <N>: fix round 1/1 (<X> addressed, <Y> open — <finding one-liners>; commits <a7>..<b7>)`.

Never fix findings yourself in the controller session — your context stays clean for coordination, and controller fixes skip review.

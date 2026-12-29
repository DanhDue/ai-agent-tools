---
name: dev-lifecycle
description: Use this skill to orchestrate epic-scale work from idea to merged branch. It owns the sequence and the five approval gates connecting dev-brainstorming, dev-designer, dev-implementation, and quality_check — which skill runs next, what each stage must hand over, and what to do when a gate fails. Activate it when a request spans multiple components or needs an HLD plus a Kanban task breakdown, when routing an approved spec, or whenever it is unclear which epic stage the work is currently in.
---

# Development Lifecycle

Epic-scale orchestrator owning **sequence and gates only**; each stage's *how* stays in its skill.

**Announce at start:** "I'm using the dev-lifecycle skill to orchestrate the `<epic_slug>` epic."

**Enter every stage via its skill.** Doing its work yourself skips its gate.

## When NOT to use this

- Single feature, bugfix, or one plan → `dev-brainstorming` then `writing-plans`.
- Already mid-stage → invoke its skill directly.

## The Sequence

Lifecycle diagrams: [lifecycles.en.md](../../docs/lifecycles.en.md). Runtime sequence:

1. **Stage 1 (Inception & Spec)**: `dev-brainstorming` -> Gate 1 approval -> Route to `dev-designer` (epic) or `writing-plans` (non-epic).
2. **Stage 2 (Architecture & Tasks)**: `dev-designer` (Role 2.1) -> Gate 2 Unified Confirmation (`--checkpoint gate2_tasks_locked`, provider priority + **Triển khai (tự động)** vs **Dừng lại**) -> `/principal-review` (max 2 rounds, cross-family Red-Team, zero-pause on `Valid`) -> `package_epic.py` & implement prompt -> auto-enter Stage 3 if **Triển khai (tự động)** (else stop).
3. **Stage 3 (Automated Execution & Audit)**: Role 2.2 Orchestrator coordinates only -> `dev-implementation` -> Automated Gate 3 (wave order & 2-slot pool) -> dispatches Role 2.3 Programmer subagents (`dev_config.py dispatch`; default `gemini-4-hydrogen-xhigh`) for `task-implementer`, `review-fixer` and fresh `gate4-verifier`, plus Role 2.1 `task-reviewer` and `fix-planner` -> Pre-Review Gate (`--profile epic`) -> `/cross-model-review` (max 2 rounds, cross-family Red-Team) -> Gate 4 (`--finalize-pre-review`, or a full run after a code change).
4. **Stage 4 (Finish & Archival)**: Landing turn (`d3nexus landing-queue`, finishing turn order — distinct from `d3nexus back-pressure` WIP cap; no peer-chat merge ordering) -> Gate 5 Sign-off & Finish -> `finishing-a-development-branch` (archive, rebase, verify-tier, `--no-ff` merge, explicit push confirmation).

<HARD-GATE>
- **Orchestrator boundary (Role 2.2, Stage 3)**: never read/edit `src/` or `tests/`, never edit task Verification tables / DoD / `Allowed files`, never run tests, linters, `run_task_checks.py` or `verify-tier` in the main session. Delegate TDD/fixes/Gate 4 to Role 2.3 and reviews/fix plans to Role 2.1 via `dev_config.py resolve` (never `Model="flash"`), verifying claims independently. Matrix: [orchestration-roles.md](references/orchestration-roles.md).
- Persona dispatch forbids model fallback or retry (checkpoint `model_unavailable`, stop); external reviews exhaust `(provider, profile)` pairs and stop on exit `3` (`--pending-decision`). Run `dev_config.py quota-check` before Stage 3, each wave and fix round; exit `2` stops.
- Never create `implementation_plan.md`; specs live in `docs/superpowers/specs/` or `.devtool/epic/<epic_dir>/`.
- Package (`package_epic.py`) only after `/principal-review` converges. Under Gate 2 **Triển khai (tự động)**, never re-prompt during `/principal-review` (`Valid` findings) or after packaging — run `d3nexus:dev-implementation`, Gate 3, worktree bootstrap, and Pre-Review Gate -> Cross-model review -> Gate 4 automatically; Finish stays at Stage 4 (Gate 5).
</HARD-GATE>

## Document Contract

Every dev artefact is English-only and a single file. Specs, HLDs, BDD scenarios and non-epic plans carry a linked ToC covering every `##` section: `YYYY-MM-DD-<topic>-design.md`, `<epic_dir>.md`, `bdd_scenarios.md`, `docs/superpowers/plans/YYYY-MM-DD-<feature>.md`; legacy `.en.md` files are accepted, not produced. `task_*.md` and `handoff.md` stay English-only (`handoff.md` still requires a ToC). Vietnamese mirrors are not SSOT: never open or create one unless Role 1.0 asks ([rule 11](../../rules/CRITICAL_RULES.md#11-english-ssot-and-vietnamese-mirror-isolation)).

Authoring standards (Markdown quality, `Depends on epic`): [governance-checklists.md](references/governance-checklists.md#8-authoring-standards-from-the-dev-lifecycle-skill).

## The Five Gates

Every gate except Gate 4 requires **human approval**; never self-approve. Record, query, or revoke `.devtool/GATE_LEDGER.md` via `resume_context.py --gate <1..5>`, `--check-gate <1..5>`, and `--revoke-gate <1..5>`.

| Gate | Name | Approver | Enforced in | Handoff artefact |
|------|------|----------|-------------|------------------|
| **1** | Spec Approved | User | `dev-brainstorming` | `YYYY-MM-DD-<topic>-design.md` |
| **2** | HLD & Task Breakdown | User | `dev-designer` | `<epic_dir>.md` + `bdd_scenarios.md` + `task_*.md` |
| **3** | Execution Order | Automated (Role 2.2 Orchestrator) | `dev-implementation` Phase 1 / Resume | auto-resolved order + bootstrapped worktree |
| **4** | Quality LGTM & Check 2 | `audit_epic.py` + `check_bdd_traceability.py` + `quality_check` | `dev-implementation` Phase 4 | `audit_epic.py` + 🟢 report + coverage + BDD traceability + merge-ready branch |
| **5** | Developer Kanban Sign-Off & Finish | User | `dev-implementation` Phase 4.1 / Stage 4 | User confirmation for branch finishing and archival |

## Stages

### Resuming an Epic

An epic with `task_*.md` in `.devtool/epic/<epic_dir>/` is past Gate 2 (`Packaged` or interrupted in Stage 3). Announce "Gates 1 and 2 already passed; resuming at Stage 3", invoke `dev-implementation`, and let Entry-Point Detection choose where to start (report base, epic branch, and worktree state separately). Never redo Stage 1 or 2; route changes to `dev-designer` Updating an Existing Epic (or `package_epic.py --reground` if unstarted).

### Autonomous Mode (`/dev-lifecycle --autonomous`)

`d3nexus lifecycle-runner --epic <epic_slug> --base <base_ref>` (`lifecycle_runner.py`) drives Stages 2–3:
- **Four personas**: 1.0 Human Architect, 2.1 AI Architect & Reviewer (`fix-planner`), 2.2 Orchestrator (the runner), 2.3 Programmer (default `gemini-4-hydrogen-xhigh`); bindings from `/d3nexus:dev-config`.
- **Hygiene & Checklists**: Rule 3 bounded reads (`StartLine`/`EndLine` > 200 lines) and Rule 5 Zero-Fluff Cap (keep Verdicts, Findings, gate results); see [governance-checklists.md](references/governance-checklists.md).
- **Automation**: Auto Gate 3 order, process timeouts, auto-triage, risk routing to `fix-planner` (`PLANNED`/`ESCALATE`), turn-budget checkpoints, quota gate.
- **Safety**: Circuit breakers on contract conflicts, fix loops, and max rounds; final Top 3 report halts at `AWAITING_FINISH`.
- See [references/autonomous-mode.md](references/autonomous-mode.md).

### Stage 1 — Inception & Spec → `dev-brainstorming`

**Invoke `d3nexus:dev-brainstorming`.** Gate 1 is its user-approval step.
- **Entry:** raw idea or supplied brief (read-only premise check in `dev-brainstorming`). **Exit (Gate 1):** approved spec passing self-review.
- **Routing:** **Epic-scale code** → move spec to `.devtool/epic/<epic_dir>/`, update links, enter `dev-designer` (Stage 2). **Everything else** → `writing-plans`. Route decomposed sub-project specs independently; never merge multiple specs into one epic.

### Stage 2 — Architecture & Tasks → `dev-designer`

**Invoke `d3nexus:dev-designer`.**
- **Entry:** Gate 1 spec in `.devtool/epic/<epic_dir>/`. **Exit (Gate 2):** user-confirmed task list and granularity.
- **3-Tier Document Separation:**
  - `<epic_dir>.md` (HLD): System overview & Feature Maintenance Map (1 Architecture diagram, optional Sequence diagram, canonical entry points — no duplicate Gherkin).
  - `bdd_scenarios.md`: Adversarial edge-case, boundary, exception, and rollback suite across 5 dimensions.
  - `task_*.md`: Self-contained LLM Execution SSOT loaded one task at a time in Stage 3.

### Handoff Choice

Follow [references/principal-review.md](references/principal-review.md) across Stage 2 -> Principal Review -> Packaging -> Stage 3:

- **Gate 2 Unified Confirmation (Tasks & AUTO MODE):** After Gate 2 and `check_epic_readiness.py <epic_dir>` pass, save Gate 2 & state (`--status "Stage 2: Ready for Principal Review"`, `--checkpoint gate2_tasks_locked`), read `/d3nexus:dev-config review` (`.devtool/review_config.json` fallback; caps via `/d3nexus:dev-config limits`), stop calling tools, and present the **provider/model priority** order:
  1. **(Recommended) Phê duyệt & Chạy AUTO MODE xuyên suốt (Triển khai (tự động)):** Run `/principal-review` -> `handoff.md` -> `/dev-implementation` (2-slot pool) -> `/cross-model-review` without pausing; Stage 3 uses this session's model (state `orchestrator` binding). Halts ONLY on Circuit Breakers, `ESCALATE`, model/quota stops, or Gate 5.
  2. **Phê duyệt & Handoff Mode (Dừng lại):** Run `/principal-review` -> `handoff.md` -> stop cleanly (new session on the `orchestrator` model).
- **Automatic `/principal-review` (Zero-Pause):** Run `d3nexus:principal-review` (`--auto-quota`/`--provider-priority`/`--cli`, default 2 rounds; mid-loop runs `check_epic_readiness.py`, never `package_epic.py`). Auto-fix `Valid` findings without pausing; halt only on the halt triggers.
- **End-of-Review Packaging:** On convergence, run `python3 skills/dev-implementation/resources/scripts/package_epic.py <epic_dir> [--revise --reason "<reason>"]` (omit `--revise` when `handoff.md` is absent):
1. **Preflight:** `python3 "$SCRIPTS"/check_epic_readiness.py <epic_dir>` (runs `check_task_contract.py --design`). First line prints task count.
2. Copy `references/handoff-template.md` to `.devtool/epic/<epic_dir>/handoff.md` (`<N>` is the task count the preflight printed) and lint via `python3 "$CHECK_DOC" --require-toc .devtool/epic/<epic_dir>/handoff.md`.
3. Verify the dated `Packaged (<date>)` Status `package_epic.py` wrote (keeps `queued behind`, checks `R7`, rolls back on failure; legacy `<epic_dir>.en.md`):
   ```bash
   grep -n -E '^- \*\*Status\*\*: Packaged' \
     .devtool/epic/<epic_dir>/<epic_dir>.md
   ```
   If previously queued, use `"Packaged (queued behind <epic>)"` in Open Notes. Commit `[<EPIC_NAME>] Package epic for handoff` (`auto_commit: true`).
4. Run `/save-context` (`--state --epic <epic_slug> --status "Stage 2: Packaged & Ready"`), print `handoff.md` path and **`python3 scripts/resume_context.py --emit-prompt implement --epic <epic_slug>`**.
5. If Gate 2 chose **Triển khai (tự động)**, invoke `d3nexus:dev-implementation` without pausing; if **Dừng lại**, stop.

### Stage 3 — Isolated Execution → `dev-implementation`

**Entry:** Gate 2 passed, `/principal-review` packaged (`handoff.md`), **Triển khai (tự động)** or resume.
**Exit (Gate 5):** Gate 4 🟢 LGTM, user approves Kanban.

- **Prerequisites & Concurrency**: If `Depends on epic:` is declared, run `sync_task_status.py check-prereqs <epic_dir>`. If queued behind another epic, run `sync_task_status.py check-conflicts <epic_dir>` and `sync_task_status.py promote <epic_dir> [--force]`.
- **Gate 3 (Automated)**: Orchestrator runs `compute_execution_order.py --parallel`, bootstraps worktree + 2-slot pool, and records `--gate 3` (halting ONLY on cyclic DAG or unresolvable prerequisites).
- **Wave Execution (Orchestrator + Subagents)**: Orchestrator owns `manage_worker_pool.py` (`sync working`, `sync review`, `triage-fix`, `finalize-slot`, `merge`, `cleanup`).
  - **Programmer (Role 2.3 `task-implementer`, every task)**: Runs `check_code_impact.py` and full mechanical `Verification` (`RED -> GREEN -> REGRESSION -> TIER-B -> TIER-C` via `run_task_checks.py`), covering module + *Downstream Callers* `REGRESSION` and `TIER-B` across all `Allowed files` (plus `lint-imports`/contract checks), then ticks all `## Definition of Done` `- [x]` checkboxes with brief mechanical notes (e.g. `exit 0, 42 passed`).
  - **LLM Review (Role 2.1 `task-reviewer` & `/cross-model-review`, selective)**: Skipped on routine mechanical tasks; runs at semantic/architectural boundaries, non-empty `deviations_from_task`, or high-risk tasks (`review_tier: "full"`, `security`/`architecture`/`concurrency`/`contract` labels, or `> 2` non-test modules via `git diff --name-only`; 2-pass review cap, 1 fix pass, Two-Tier Risk Assessment) and Gate 4 synthesis. After `cleanup`, fresh `gate4-verifier` runs the Pre-Review Gate, then Gate 4.

**Automated Review Pipeline (Pre-Review Gate → Cross-Model Review → Gate 4)**:
When the Pre-Review Gate (`audit_epic.py`, traceability, `--profile epic`) passes:
1. **Zero-Pause Transition**: Run `run_external_review.py run --epic-dir <epic_dir> --base <base_ref> --auto-quota` & `triage`.
2. **Fixer Loop (Max 2 Rounds)**: Route by risk: `fast-track` `review-fixer` (all `Valid`, no escalation marker) or Role 2.1 `fix-planner` returning `plan_markdown` (Orchestrator writes `fix_plan_round<N>.md`; `PLANNED` -> `apply-plan`; `ESCALATE` -> stop for Role 1.0). Role 2.3 fixer applies fixes, runs **Tier 1 scoped tests only**, commits `[<EPIC_NAME>] Fix ...`, records `fixed in <sha>` in `review_results.md`; Orchestrator scope-checks `git diff --name-only`. On convergence (zero post-convergence critic commit; [critic-review.md](../dev-implementation/references/critic-review.md)), Gate 4 is `--finalize-pre-review` when only metadata changed since the Pre-Review Gate, else a full `gate4-verifier` run (`--profile epic`, `--mark-gate4-complete`; later metadata: `--rebind-if-code-unchanged`); then `--gate 4`. Halt on `SHARED_CONTRACT_CONFLICT`, `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING`/`MAX_ROUNDS_BLOCKERS_REMAINING` (Round 2), or `REVIEW_OPPOSE_CRITICAL`.
3. **Transition to Stage 4**: On convergence + Gate 4 PASS, render Top 3 Highest-Risk Findings and prompt Human Architect for **Stage 4 Finish Decision & Gate 5 Sign-off**.

- **Zero-Pause, Test Efficiency & Anti-Test-Bloat**: Finish belongs in Stage 4 / Gate 5. Require `@pytest.mark.parametrize` (no copy-pasted per-input tests), ban boilerplate language/Pydantic-default/getter tests, enforce `scope="module"`/`scope="session"` read-only/server/browser fixtures, and follow Tier 1 (scoped files), Tier 2 (no e2e) and Tier 3 (once per epic) as in [governance-checklists.md](references/governance-checklists.md#52-tiered-test-execution-protocol-when-running-tests). Never delete deps/reports or fake fixtures, or hardcode `sha256:` contract digests in tests ([rule](../dev-implementation/references/worker-execution-rules.md)).

**Gate 4 Machine Acceptance Criteria:**
Gate 4 grants `🟢 LGTM` only when:
1. `audit_epic.py --require-proof` exits 0 (committed evidence matches Verification tables, DoD checkboxes ticked, graders disclosed, no unauthorised existing-test change) beside a passing `d3nexus prove-tests` receipt ([proof, lock, flag](../dev-implementation/references/gate4-semantic-integrity.md)).
2. `check_bdd_traceability.py tests --results` (result-based traceability) exits 0.
3. `@quality_check` returns aggregated verdict of **PASS** with `profile: "epic"` against `<base_ref>` bound to candidate `repository_sha`, certified via `--mark-gate4-complete`, or `--finalize-pre-review` when only metadata changed.

Gate 4 conditions:
1. **Contract**: profile `epic`, `base_ref`, candidate `repository_sha`.
2. **Aggregation**: `FAIL > BLOCKED > PASS`.
3. **No Partial Approvals**: `BLOCKED` cannot approve.
4. **Candidate Immutability**: A 🟢 verdict belongs strictly to the tested SHA. If commits change after Gate 4, a fresh traceability check and epic quality run are required before landing.

On failure, route back to `dev-implementation` with defect report; land fixes as `[EPIC_NAME] Fix <what>` commits and re-run Gate 4 in full.

**Gate 5 Developer Kanban Review & Sign-Off:**
Completed tasks stay in `.devtool/features/done/`. Stop calling tools and present the report, opening with the audit's `HUMAN_READ_REQUIRED:` line and `review-report`; on approval advance to Stage 4 (adjustments land as Fix commits and re-run full Gate 4).

### Stage 4 — Finish Branch → `finishing-a-development-branch`

**Entry:** Gate 5 passed, landing turn claimed. **Exit:** Rebased, verified, merged `--no-ff`, archived in `.devtool/epic/<epic_dir>/`. Rules: [landing queue](references/governance-checklists.md#24-landing-queue-heavy-gate-turn--two-phase-coordination).

## When a Gate Fails

| Gate | On failure, return to |
|------|----------------------|
| 1 | Stage 1 — revise spec, re-run self-review |
| 2 | Stage 2 — adjust task breakdown |
| 3 | Stage 3 Phase 1 — reorder tasks manually |
| 4 | Stage 3 — fix findings as Fix commits, re-run traceability and quality_check in full |
| 5 | Stage 3 — apply user adjustments as Fix commits, re-run Gate 4 in full |

Never advance on a partial pass or re-run isolated checks.

## Red Flags

- Writing to `implementation_plan.md` or any native planning artifact.
- Skipping `dev-brainstorming` because scope seems clear, or skipping Stage 2 on an approved epic-scale spec.
- Merging sub-project specs into one epic, or redoing design when task files exist (use Updating an Existing Epic).
- Creating a worktree before resolving the dependency DAG (recreating an existing epic worktree in Resume Procedure is allowed).
- Running `package_epic.py` before `/principal-review` completes, packaging without preflight, or re-prompting during `/principal-review` (`Valid` findings) or after packaging when Gate 2 chose **Triển khai (tự động)**.
- Merging to `develop` without Gate 4 🟢 or manually instead of `integrate_branch.py land`; pushing without explicit permission.
- Granting Gate 4 without a passing traceability check on the same SHA, or without a passing `audit_epic.py`; reusing a Gate 4 PASS after review rounds, finding decisions, or Fix commits change SHA.
- Marking `status: "done"` (or `completedAt`) with any `- [ ]` in `## Definition of Done`, omitting `REGRESSION` or full `Allowed files` `TIER-B` coverage, or ticking checkboxes/evidence by hand without `run_task_checks.py`.
- Changing Verification tables, Allowed files, or protected paths without stopping to ask.
- Prompting developer for intermediate Review Choice or Gate 3 confirmation pauses, or advancing to Stage 4 (Finish) without Cross-Model Review convergence and Gate 5 sign-off.
- Launching `agy`, `ag_run` or `<profile>-cli` from an agent shell instead of `dev_config.py dispatch`.
- Prohibited: picking the review CLI for the developer or picking an Ollama model without asking (run `ollama list` first).
- Acting on review findings before presenting the triage from `run_external_review.py triage` (verify against source & Spec/HLD; visibility log only).
- Acting on a Principal Review finding before verifying against source/Spec and running triage (auto-fix `Valid` findings without pausing when zero halt triggers apply).
- Writing `dismissed` decisions in `review_results.md` without explicit developer words.
- Starting a task while integration with `develop` is failing.
- Invoking `finishing-a-development-branch` or archiving `.devtool/features/done/` tasks before Gate 5 sign-off, or leaving completed tasks/draft specs unarchived after integration.
- Opening or creating a `*.vi.md` mirror (not SSOT), or translating `task_*.md`.

## Stage Skills

| Stage | Skill | Gate it enforces |
|-------|-------|------------------|
| 1 | `dev-brainstorming` | 1 |
| 2 | `dev-designer` | 2 |
| 3 | `dev-implementation` | 3, triggers 4, and enforces 5 |
| 3 (verification) | `quality_check` + `check_bdd_traceability.py` | 4 |
| 4 | `finishing-a-development-branch` | — |

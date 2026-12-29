---
name: principal-review
description: Performs Shift-Left architectural and task design document reviews (HLD, BDD, Tasks, RFC) against source code before implementation begins.
---

<SUBAGENT-STOP>
If invoked inside a headless `run_external_review.py` reviewer session (`D3NEXUS_EXTERNAL_REVIEW=1`), STOP reading this orchestration skill immediately: do NOT invoke `run_workflow`, `invoke_subagent`, `Task`, or `run_external_review.py`; perform the read-only review directly in this single non-interactive session and end with the `Verdict:` schema from your prompt.
</SUBAGENT-STOP>

# Principal Review

## Overview

Principal Review provides rigorous, cross-model architectural inspection of High-Level Designs (HLDs), BDD scenarios, Kanban task breakdowns, and standalone RFC documents against the active source codebase.

Operating on the principle of **Shift-Left Quality Assurance**, it catches misunderstandings, missing contracts, scope regressions, and symbol drift before implementation starts, when resolving them in documents is an order of magnitude faster and cheaper than debugging in code.

**Announce at start:** "I'm using the principal-review skill to conduct an architectural review."

## Two Modes of Operation

### 1. In-Lifecycle Mode (Post-Gate 2 Auto-Review -> Package/Handoff)

Automatically invoked at the end of Stage 2 (`dev-lifecycle` / `dev-designer`) after all epic artefacts pass Gate 2 and mechanical readiness checks and the developer specifies the provider/model priority order. Packaging (`package_epic.py` / `handoff.md`) runs **at the end** of Principal Review once convergence is reached.

- **Trigger**: Automatic immediately after developer confirms the `/principal-review` provider/model priority order at the end of Stage 2 (or standalone `/principal-review` on an epic).
- **Scope**: Evaluates all epic artefacts in `.devtool/epic/<epic_dir>/`:
  - Architecture spec (`*-design.md`)
  - Canonical HLD (`<epic_dir>.md`)
  - BDD scenarios (`bdd_scenarios.md`)
  - Legacy `.en.md` names are accepted for these three; Vietnamese mirrors are not SSOT, so never review or open them
  - All Kanban tasks (`task_*.md`)
  - Packaging record (`handoff.md`, when already present)
- **Execution** (pass `--cli agy --profile <agy_profile>` to pin a specific Antigravity profile):
  ```bash
  python3 skills/dev-implementation/resources/scripts/run_external_review.py run \
    --kind principal --epic-dir <epic_dir> --base <base_branch> [--auto-quota [--provider-priority <order>] | --cli <claude|codex|kiro|agy> [--model <model>]]
  ```
- **Persistence**: Completed verdict rounds only are recorded in `.devtool/epic/<epic_dir>/principal_review.md` (with `- **CLI**:`, `- **Profile**:`, `- **Family**:`, `- **Position**:`, `- **Strongest-Objection**:`, and `### Red-Team Top-3 Risks`); non-verdict attempts log only to git-ignored `build/reviews/`. External CLIs run inside a detached `review_worktree` pinned to `HEAD`, and passing `--new-revision` archives superseded rounds under `## Superseded Rounds` to start a fresh Round 1 epoch after substantive redesigns. When another session holds dirty files in the shared checkout, run the review from a clean linked worktree at `HEAD` (`git worktree add <path> --detach HEAD`).

### 2. Ad-Hoc Mode (Standalone Documents)

Invoked on-demand to review standalone design documents, architecture proposals, or RFCs without requiring an epic directory.

- **Trigger**: Developer invokes `/principal-review <path>` (e.g. `/principal-review docs/rfc/payment-service.md`).
- **Scope**: Target markdown document and the active git repository context at `HEAD`.
- **Pre-validation**:
  1. The target file path must exist on disk.
  2. The document must contain structural headings (e.g. `# Title`, `## Overview`).
- **Execution** (pass `--cli agy --profile <agy_profile>` to pin a specific Antigravity profile):
  ```bash
  python3 skills/dev-implementation/resources/scripts/run_external_review.py run \
    --kind principal --doc <path> --base <base_branch> [--auto-quota | --cli <claude|codex|kiro|agy> [--model <model>]]
  ```
- **Streaming & Visibility**:
  - The review output and triage table stream directly to stdout.
  - Standalone `--doc` reviews persist invocation-unique raw logs (`*.raw.log`) and full Phase A + Phase B triage reports (`*.md`) under `build/reviews/` (git-ignored) without creating `principal_review.md`.
  - No epic directory is created or required.

## The Review & Triage Loop

1. **Pre-Check**:
   - For epics, `check_epic_readiness.py` runs first (enforcing R1–R11, BDD Scenario Count Parity `Count(bdd_scenarios.md) == Count(task_acceptance.md)`, and `check_task_contract.py --design`). If any check fails, or if `max_principal_review_passes` (default: `2`, via `/d3nexus:dev-config limits --principal-review N`, or `--max-rounds N`) has already been reached without `--force`, review halts immediately with `[PRECONDITION BLOCKED]` without calling external model CLIs (0 credits used).
   - For standalone docs, structural validation checks that the file exists and has valid headings.

2. **Cross-Family Nested `(provider, profile)` Candidate Exhaustion, 2-Round Merged Red-Team Funnel & Shared Context**:
   - **Quota-Aware Cross-Family Candidate Walk (`Claude -> Codex -> Kiro -> Argon`)**: Configured via layered `/d3nexus:dev-config review` and `/d3nexus:dev-config limits` (`CLI flags > .agents/config/personas.json > $REAL_HOME/.d3nexus/personas.json > .devtool/review_config.json` read-only fallback `> scripts/personas.default.json`; defaults: `provider_priority: ["claude", "codex", "kiro", "agy"]`, `max_principal_review_passes: 2`). Runtime `last_used_provider` is isolated in `.devtool/state/review_runtime.json` without mutating `.devtool/review_config.json`. Under `--auto-quota`, `run_external_review.py` partitions candidates cross-family first (providers outside the epic's `design_families` run ahead of same-family providers; unknown-family models are never treated as cross-family) and walks nested `(provider, profile)` loops — resolved `provider_priority` outer (`--auto-quota`) or a single targeted provider (`--cli <provider>` or sticky default; `--model` requires single-provider mode and is rejected with `--auto-quota`), and provider profiles inner (`default` for `claude`/`codex`/`kiro`, or leased `agy` pool profiles from `agy_profile_pool.py` ordered by `max_headroom` in the model's exact quota bucket). Pre-launch checks enforce `review.quota_thresholds` (defaults: Claude/Codex `5H >= 15%` AND `7D > 2%`; Kiro `Monthly Credits >= 3%` AND `>= 15.0 credits`; `agy` model entitlement plus model-bucket matching across `argonWeekly` `>= 10%` [plus `gemini5h >= 15%` when `sharedPool`], `gemini5h` `>= 15%` AND `geminiWeekly > 2%`, or third-party `claude5h` `>= 15%` AND `claudeWeekly > 2%`). Reviewers of `claude` and `kiro` run in the macOS sandbox, so a caller that is in a sandbox itself skips them with `sandbox unavailable: <cause>`; runtime quota, auth, disabled-account, or unentitled-model failures advance to the next `(provider, profile)` pair without writing to `principal_review.md`. If all cross-family candidates are exhausted, `--auto-quota` falls back to a same-family reviewer with a `stderr` warning, also on a load-bearing epic (Stage 2 `R10` task `Allowed files` or charter diff), and records `- **Family**: <family> (same-family fallback)` and `- **Skipped**:`; only `--strict-cross-family` stops a load-bearing epic there with exit `3` (`EXIT_CANDIDATES_EXHAUSTED`) instead. Rounds are recorded **only** when a valid verdict is produced (capturing `- **CLI**: <provider>`, `- **Profile**: default|pool`, `- **Family**: <family>`, `- **Position**:`, and `- **Strongest-Objection**:`). If no reviewer that the run may use is left (every eligible `(provider, profile)` candidate is exhausted), `run_external_review.py` exits `3` (`EXIT_CANDIDATES_EXHAUSTED`) with a per-pair ledger (preflight runs before `check_epic_readiness.py` and prints `resets=<time> (<countdown>)` on `5H`/`7D` quota skips so wait windows are immediately actionable); checkpoint `quota_low` or `model_unavailable`, record `--pending-decision` (`decision-kind quota` or `blocker`), and stop without running `triage`.
   - **2-Round Merged Red-Team Convergence Funnel (Max 2 Rounds)**:
     - **Round 1 (`Scope: full`)**: Two-phase review placing **Phase A — Red-Team / Adversarial Critique** (`Position: approve | concerns | oppose`, `Strongest-Objection`, `Top-3-Risks`, attacking `LCD-1`..`LCD-3` and `DESIGN_RISKS` first) ahead of **Phase B — Contract, Dynamic Probing & Traceability Audit** (`P1`–`P9` + Exhaustive Per-File Pass anti-drip-feed rule).
     - **Round 2 (`Scope: delta`)**: Verifies `fixed in <sha>` items (`Verify-Then-Close`), enforces **Rule 4 — Shared-State & Sibling-Reader/Writer Symmetry Rule** (inspecting sibling readers/writers/locks of shared state modified by Round 1 fixes even outside `prev_sha..curr_sha` diff hunks), and prohibits new `Minor` findings on untouched files. A Round 2 record without `Scope: delta` (such as `Scope: full (diff over the limit)`) does not confirm repair of prior findings. Unresolved `Critical` or `Important` blockers after Round 2 trigger `CIRCUIT_BREAKER_HALT` (`MAX_ROUNDS_CRITICAL_REMAINING` or `MAX_ROUNDS_BLOCKERS_REMAINING`) with no unforced Round 3.
   - **Shared Context & Anti-Fix-Loop Prompt Strategies**: `.devtool/epic/<epic_dir>/principal_review.md` acts as the persistent Shared Context SSOT across rounds (`Earlier Rounds Shared Context Ledger`). `delta_round_context()` injects the **Universal Anti-Ping-Pong Guardrail** (both single-model and mixed-model), the **Previously Fixed Locations Registry (`Verify-Then-Close`)**, **Diff-Hunk Isolation**, and **Rule 4 Shared-State Symmetry**. See [document-triage.md](references/document-triage.md) for the complete triage specification.

3. **Role Matrix (Role 2.1 AI Architect & Reviser) & Auto-Triage Gate** — see [orchestration-roles.md](../dev-lifecycle/references/orchestration-roles.md):
   - **Role 2.1 AI Architect & Reviewer (Stage 2 main session)**: runs `run_external_review.py run --kind principal --base <base_branch>` & `triage` synchronously and inspects the triage table; it never edits `src/`/`tests/`, runs test suites, or spawns and waits on subagents. In autonomous mode `lifecycle_runner.py` dispatches the reviser through `dev_config.py resolve ai_architect_reviewer`.
   - **`principal-reviser` (Role 2.1)**: Document revisions are Role 2.1 work (CRITICAL_RULES §8), so whenever findings exist (`AUTO_FIX_ELIGIBLE` or `AUTO_PASS_FINAL_MINOR_SWEEP`) the revision runs inline in the Stage 2 session or as a same-model subagent on the `ai_architect_reviewer` binding (`python3 scripts/dev_config.py resolve ai_architect_reviewer --format argv --mode write`; the in-runtime tool must pin that model). The reviser is read-only on `src/`/`tests/` and edits only `.devtool/epic/<epic_dir>/` docs and task prose:
     1. Verify every finding against actual source code and the approved Spec/HLD per [document-triage.md](references/document-triage.md).
     2. **Escalate instead of editing** when any finding is `Debatable`, `Not shown`, a `CRITICAL_CONFLICT`, or touches `shared-contracts/`: return `status: ESCALATE` with the reasons. *(Armed exception: when `d3nexus:full-auto-on` is armed, Role 2.1 arbitrates non-fatal `Debatable`, `Not shown`, and resolvable contract/design trade-offs by comparing 2–3 options, logging the ruling via `d3nexus full-auto log-decision`, and revising consistently instead of `ESCALATE`, halting before Gate 5 only on the Hard-Halt Safety Floor — including `REVIEW_OPPOSE_CRITICAL` when `Position: oppose` accompanies `>= 1` `Critical` finding, whereas non-critical `oppose`/`concerns` logs `REVIEW_OPPOSE_NON_CRITICAL`/`REVIEW_CONCERNS_RECORDED` and continues.)*
     3. **Otherwise revise**: edit the epic docs per each finding's `PROPOSED ACTION` (if the same defect is reported a second time or marked `[INCOMPLETE_FIX]`, redesign the underlying mechanism rather than layering another patch on the first revision), commit `[<EPIC_NAME>] Revise epic after Principal Review round <n>`, record `fixed in <sha>` in `principal_review.md`, commit `[<EPIC_NAME>] Record Principal Review decisions for round <n>`, and return the `principal-reviser` JSON summary.
   - **Independent check (Role 2.1)**: run `check_epic_readiness.py <epic_dir>` itself (must exit 0) and `git diff --name-only <pre_sha>..HEAD` (any path outside `.devtool/epic/<epic_dir>/` or the epic's task files halts with `CRITICAL_CONFLICT`).
   - **Halt Triggers (`CIRCUIT_BREAKER_HALT` / Escalation)**: Stop immediately and record `python3 scripts/resume_context.py --pending-decision "Resolve Principal Review blocker (<reason>)" --decision-kind blocker --epic <epic_slug>` ONLY on reviser `ESCALATE`, `CRITICAL_CONFLICT`, `Debatable` trade-offs, `SHARED_CONTRACT_CONFLICT`, `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING`, `MAX_ROUNDS_BLOCKERS_REMAINING`, or armed Full Auto `REVIEW_OPPOSE_CRITICAL` (when `d3nexus:full-auto-on` is armed, halt before Gate 5 only on the Hard-Halt Safety Floor):
     ```markdown
     Principal Review Triage: Round <N> (<CLI>)
     *(or `Principal Review Triage: <doc_path> (<CLI>)`)*

     • Candidate SHA: <commit_sha>
     • Reviewer: <CLI> ( <model> )
     • Profile: <profile>
     • Thinking Level: <Light | Low | Medium | High | Extra High | None>
     • Verdict: <VERDICT> (<count> <Severity> findings)
     ```

4. **Round Progression, Convergence & Post-Review Packaging (`package_epic.py` + `/save-context`)**:
   - **Intermediate Rounds (`Round n -> n+1`)**: Once the reviser returns `REVISED` and the `check_epic_readiness.py` run exits 0, Role 2.1 immediately triggers Round `n+1` (never running `package_epic.py` mid-loop). **Never pause to ask the developer to confirm applying verified `Valid` fixes or advancing to Round `n+1`.** Sub-step heartbeats (`--phase fixing` / `--phase verifying`) are emitted during execution.
   - **Upon Convergence (`AUTO_PASS_CLEAN` or `AUTO_PASS_FINAL_MINOR_SWEEP`)**:
     - Run `python3 skills/dev-implementation/resources/scripts/package_epic.py <epic_dir>` (`--revise --reason "Revise after Principal Review round <n>"` if `handoff.md` exists). It writes the dated `Packaged (<date>)` Status itself (keeping `queued behind <epic>`), checks readiness `R7`, and rolls back on failure, so no manual status command follows. Commit `[<EPIC_NAME>] Package epic for handoff`.
     - Record Gate 2 (`python3 scripts/resume_context.py --gate 2 --epic <epic_slug> --approved "Passed Principal Review round <n> and packaged"`), save state (`--state --epic <epic_slug> --status "Stage 2: Packaged & Ready"`), and print `python3 scripts/resume_context.py --emit-prompt implement --epic <epic_slug>` + `handoff.md` path.
     - In autonomous mode (`lifecycle_runner.py`), OR in interactive mode when **Triển khai (tự động)** was already confirmed at Gate 2 Unified Confirmation: **do NOT pause or ask for confirmation again** — transition directly to `d3nexus:dev-implementation` without stopping. When **Dừng lại** was confirmed at Gate 2, stop cleanly here. Only in standalone interactive mode (no prior Gate 2 execution mode chosen), state the configured `orchestrator` binding in the prompt (Stage 3 would otherwise run on this session's model), record `--pending-decision "Choose Triển khai (tự động) vs Dừng lại" --decision-kind choice_a`, stop calling tools, and ask **Triển khai (tự động)** vs **Dừng lại**.

## Guidelines & Reference Documents

Read these on demand, not up front. `run_external_review.py` loads the prompt template and review rules itself, so do not open them to run a review.

- [Prompt Template](references/principal-review-prompt.md): The read-only instruction template sent to reviewer CLIs (script-consumed; do not read).
- [Review Rules](references/principal-review-rules.md): Severity definitions (Critical, Important, Minor) and source grounding standards (script-consumed; do not read).
- [Document Triage Protocol](references/document-triage.md): Step-by-step decision verification and revision loop enforcement (read at step 3 only).
- [Verification Row Grammar](../dev-designer/references/verification-row-grammar.md) (read only when a finding concerns Verification rows): Canonical Verification table grammar rules (including `\|` pipe escaping, `env VAR=val` prefixing, slash-containing search pattern rules, and portable CLI usage). Escaped pipes `\|` in table command cells are unescaped by `task_contract.py` and must not be flagged as syntax errors.
- [UI and Test Lessons](../dev-implementation/references/ui-and-test-lessons.md) (read only when reviewing a manual step that mutates tracked files, or a revision that suppresses a stored write): sections `Manual Steps Mutating Tracked Files` and `Stored-Value Write Guards and Readers`.

---
name: cross-model-review
description: Reviews implemented code, commits, and diffs using external frontier models (Claude CLI, Codex CLI, Antigravity CLI, Kiro CLI) or local Ollama models with evidence-grounded triage.
---

<SUBAGENT-STOP>
If invoked inside a headless `run_external_review.py` reviewer session (`D3NEXUS_EXTERNAL_REVIEW=1`), STOP reading this orchestration skill immediately: do NOT invoke `run_workflow`, `invoke_subagent`, `Task`, or `run_external_review.py`; perform the read-only review directly in this single non-interactive session and end with the `Verdict:` schema from your prompt.
</SUBAGENT-STOP>

# Cross-Model Review

## Overview

Cross-Model Review conducts Shift-Right independent code reviews on implemented software commits and diffs using external frontier models (Claude CLI, Codex CLI, Antigravity CLI, Kiro CLI) or local models (Ollama).

Operating on the principle of **Shift-Right Verification**, it catches code quality issues, missing test coverage, subtle concurrency regressions, architectural drift, and spec deviations before code is merged to main.

**Announce at start:** "I'm using the cross-model-review skill to conduct an independent code review."

## Two Modes of Operation

### 1. In-Lifecycle Mode (Automated Stage 3 Review after Pre-Review Gate PASS)

Invoked automatically after all tasks of an epic are implemented and the Pre-Review Gate (`audit_epic.py`, BDD traceability, `@quality_check --profile epic`) returns PASS.

- **Trigger**: Automatic transition from `dev-implementation` upon Pre-Review Gate PASS (zero intermediate confirmation pauses). At round 1 the runner refuses a SHA without a passing `epic` receipt in `build/quality/gate4_receipt.json`; pass `--no-receipt-check` for a standalone review.
- **Scope**: Evaluates all task commits, diffs against base branch, audit disclosures, and integration test traceability in `.devtool/epic/<epic_dir>/` (English SSOT only — never open, grep, or review `*.vi.md` Vietnamese mirrors).
- **Execution**:
  - External CLI (`--auto-quota` or explicit `--cli` following shared priority `Claude -> Codex -> Kiro -> Argon` from `/d3nexus:dev-config review`, with `.devtool/review_config.json` read-only fallback; pass `--cli agy --profile <agy_profile>` to pin a specific Antigravity profile):
    ```bash
    python3 skills/dev-implementation/resources/scripts/run_external_review.py run \
      --epic-dir <epic_dir> --base <base_branch> [--auto-quota | --cli <claude|codex|kiro|agy> [--model <model>]]
    ```
  - Local Ollama:
    ```bash
    python3 skills/dev-implementation/resources/scripts/run_external_review.py run \
      --epic-dir <epic_dir> --base <base_branch> --cli ollama --model <model>
    ```
- **Persistence**: Completed verdict rounds only are recorded into `.devtool/epic/<epic_dir>/review_results.md` (with `- **CLI**:`, `- **Profile**:`, `- **Family**:`, `- **Position**:`, `- **Strongest-Objection**:`, and `### Red-Team Top-3 Risks`); non-verdict external CLI attempts log only to git-ignored `build/reviews/`.

### 2. Ad-Hoc Mode (Arbitrary Git Branch or Commits)

Invoked on-demand to review a feature branch, pull request diff, or specific commit range without requiring an epic directory.

- **Trigger**: Developer invokes `/cross-model-review --base <base> [--commits <range>] [--auto-quota | --cli <claude|codex|ollama|kiro|agy> [--model <model>]]`.
- **Scope**: Evaluates the commit range and diff against `--base` (or `--commits <range>`).
- **Execution** (pass `--cli agy --profile <agy_profile>` to pin a specific Antigravity profile):
  ```bash
  python3 skills/dev-implementation/resources/scripts/run_external_review.py run \
    --base <base_branch> [--commits <range>] [--auto-quota | --cli <claude|codex|kiro|agy> [--model <model>]]
  ```
- **Streaming & Visibility**:
  - The review output and formatted triage table stream directly to stdout.
  - Ad-hoc code reviews persist invocation-unique raw logs (`*.raw.log`) and full Phase A + Phase B triage reports (`*.md`) under `build/reviews/` (git-ignored) for inspection.
  - No epic directory is required, and no `review_results.md` is created.

## Preconditions & Safeguards

1. **Clean Working Tree & Fast Mechanical Pre-Checks (< 5s, 0 Credits on Failure)**:
   - The runner enforces a clean git working tree before invoking any model (`commit or stash your changes before a review`). Bookkeeping paths in `scripts/_bookkeeping_paths.py` (`.devtool/state/`, sibling `.devtool/epic/<other>/`, a `window.title`-only `.vscode/settings.json` edit) never count; the Gate 4 clean-tree check uses the same list.
   - Before invoking any external reviewer CLI, `run_external_review.py` runs fast mechanical pre-checks:
     - **Max Rounds Guard (`max_cross_model_review_passes`, default `2`)**: Refuses a round beyond the resolved `max_cross_model_review_passes` limit (configured via `/d3nexus:dev-config limits --cross-model-review N`, or `--max-rounds N`) unless `--force` is passed (`[PRECONDITION BLOCKED] — Max review rounds (<N>) reached`).
     - **Gate 4 Epic Audit (`audit_epic.py`)**: Including the **Anti-Stub Enforcer** (`! git grep -n -E "def .+_stub\(|raise NotImplementedError|# STUB" src/`).
     - **Python Mechanical Gates** (when `.agents/quality/python-quality.json` is present): `anti_stub`, `importlinter_coverage` (`verify_importlinter_coverage.py`), and `self_probe` (`pre_review_self_probe.py`), plus Blast-Radius Scoped `Integration results:` and `check_bdd_traceability.py tests --results`.
     - **Effective Environment & Task `Needs:` Preflight**: Before executing HLD `Integration results:` commands, `collect_facts()` builds `effective_env` (`os.environ` + `kit_env`), logs redacted DB/port variables (`[Pre-check env] effective:`), and fails closed when any required non-`C2`, non-`live` task `Verification` `Needs:` variable is unset.

2. **Cross-Family Nested `(provider, profile)` Candidate Exhaustion, 2-Round Merged Red-Team Funnel & Shared Context**:
   - **Cross-Family Provider & Profile Walk (`Claude -> Codex -> Kiro -> Argon`)**: Configured via layered `/d3nexus:dev-config review` and `/d3nexus:dev-config limits` (`CLI flags > .agents/config/personas.json > $REAL_HOME/.d3nexus/personas.json > .devtool/review_config.json` read-only fallback `> scripts/personas.default.json`; defaults: `provider_priority: ["claude", "codex", "kiro", "agy"]`, `max_cross_model_review_passes: 2`). Runtime `last_used_provider` is isolated in `.devtool/state/review_runtime.json` without mutating `.devtool/review_config.json`. Under `--auto-quota`, `run_external_review.py` partitions candidates cross-family first (providers outside `design_families` — and outside the `programmer` model family when distinct cross-family providers exist — run ahead of same-family providers; unknown-family models are never treated as cross-family) and walks nested `(provider, profile)` loops — resolved `provider_priority` outer (`--auto-quota`) or a single targeted provider (`--cli <provider>` or sticky default; `--model` requires single-provider mode and is rejected with `--auto-quota`), and provider profiles inner (`default` for `claude`/`codex`/`kiro`, or leased `agy` pool profiles from `agy_profile_pool.py` ordered by `max_headroom` in the model's exact quota bucket). Pre-launch checks enforce `review.quota_thresholds` (defaults: Claude/Codex `5H >= 15%` AND `7D > 2%`; Kiro `Monthly Credits >= 3%` AND `>= 15.0 credits`; `agy` model entitlement plus model-bucket matching across `argonWeekly` `>= 10%` [plus `gemini5h >= 15%` when `sharedPool`], `gemini5h` `>= 15%` AND `geminiWeekly > 2%`, or third-party `claude5h` `>= 15%` AND `claudeWeekly > 2%`). Reviewers of `claude` and `kiro` run in the macOS sandbox, so a caller that is in a sandbox itself skips them with `sandbox unavailable: <cause>`; runtime quota, auth, disabled-account, or unentitled-model failures advance to the next `(provider, profile)` pair without writing to `review_results.md`; an `agy` reviewer that is refused a tool is recorded as `permission_denied_plan_mode` and, under `--auto-quota`, the next candidate runs. If all cross-family candidates are exhausted, `--auto-quota` falls back to a same-family reviewer with a `stderr` warning, also on a load-bearing epic (touching `.agents/config/charter.json` `load_bearing_paths`), and records `- **Family**: <family> (same-family fallback)` and `- **Skipped**:`; only `--strict-cross-family` stops a load-bearing epic there with exit `3` (`EXIT_CANDIDATES_EXHAUSTED`) instead. Rounds are recorded **only** when a valid verdict is produced (capturing `- **CLI**: <provider>`, `- **Profile**: default|pool`, `- **Family**: <family>`, `- **Position**:`, and `- **Strongest-Objection**:`). If no reviewer that the run may use is left (every eligible `(provider, profile)` candidate is exhausted), `run_external_review.py` exits `3` (`EXIT_CANDIDATES_EXHAUSTED`) with a per-pair ledger (preflight runs before `collect_facts()` and appends `resets=<time> (<countdown>)` on `5H`/`7D` quota skips for wait guidance); checkpoint `quota_low` or `model_unavailable`, record `--pending-decision` (`decision-kind quota` or `blocker`), and stop without running `triage`.
   - **2-Round Merged Red-Team Convergence Funnel (Max 2 Rounds)**:
     - **Round 1 (`Scope: full`)**: Two-phase review placing **Phase A — Red-Team / Adversarial Critique** (`Position: approve | concerns | oppose`, `Strongest-Objection`, `Top-3-Risks`, attacking changed production and `load_bearing_paths` modules first) ahead of **Phase B — Contract, Dynamic Probing & Traceability Audit** of `base...HEAD` (Exhaustive Per-File Pass anti-drip-feed rule).
     - **Round 2 (`Scope: delta`)**: Verifies `fixed in <sha>` items (`Verify-Then-Close`), enforces **Rule 4 — Shared-State & Sibling-Reader/Writer Symmetry Rule** (inspecting sibling readers/writers/locks/callers of any shared state modified by Round 1 fixes even outside `Round1_SHA..Round2_SHA` diff hunks), and prohibits new `Minor` findings on untouched code. A Round 2 record without `Scope: delta` (such as `Scope: full (diff over the limit)`) does not confirm repair of prior findings. Unresolved `Critical` or `Important` blockers after Round 2 trigger `CIRCUIT_BREAKER_HALT` (`MAX_ROUNDS_CRITICAL_REMAINING` or `MAX_ROUNDS_BLOCKERS_REMAINING`) with no unforced Round 3.
     - **Where a round ends**: at the next level-two heading outside a code fence, so a finding that you add to a round by hand stands below a level-three heading. Review a merged epic without `--epic-dir` and write the result behind the last round of its `review_results.md` as `## Post-Merge Review <date>`; its findings do not count for the round.
   - **Shared Context & Anti-Fix-Loop Prompt Strategies**: `.devtool/epic/<epic_dir>/review_results.md` serves as the persistent Shared Context SSOT across rounds (`Earlier Rounds Shared Context Ledger`). `delta_round_context()` injects the **Universal Anti-Ping-Pong Guardrail** (both single-model and mixed-model), the **Previously Fixed Locations Registry (`Verify-Then-Close`)**, **Diff-Hunk Isolation**, and **Rule 4 Shared-State Symmetry**. See [review-triage.md](references/review-triage.md) for the complete triage specification.
   - CLI invocations run in read-only sandboxes inside an isolated detached `review_worktree` pinned to `HEAD` under isolated process groups (`--timeout` default 1800s); any working-tree mutation discards the attempt immediately (resetting and rotating under `--auto-quota`), and `--new-revision` archives superseded rounds under `## Superseded Rounds`.

## The Triage & Fix Loop (Orchestrator + Role 2.1 / Role 2.3 Subagents)

Follow [review-triage.md](references/review-triage.md) and the role matrix in [orchestration-roles.md](../dev-lifecycle/references/orchestration-roles.md). In AUTO MODE (both `lifecycle_runner.py` AND interactive sessions where Gate 2 chose **Triển khai (tự động)**), run the risk-routed loop with **zero confirmation pauses between rounds** (`_can_fast_track_code_findings` -> `_apply_code_fixes`, else `_draft_fix_plan` dispatching the Role 2.1 `fix-planner`; halt ONLY on `ESCALATE`, `CIRCUIT_BREAKER_HALT`, or model/quota stops). Before each fix round run `python3 scripts/dev_config.py quota-check`; exit `2` means write `--checkpoint quota_low`, record a `quota` pending decision, and stop.

1. **Run & Triage (Role 2.2 Orchestrator)**:
   - Run `run_external_review.py run` (stopping immediately with `--pending-decision` if exit `3` reports all `(provider, profile)` candidates exhausted or exit `2` reports a pre-verdict failure); once a completed verdict round is written (`exit 0` or `exit 1`), commit `review_results.md`, run `triage`, and inspect `## Auto-Triage Gate`:
     ```bash
     python3 skills/dev-implementation/resources/scripts/run_external_review.py check --epic-dir <epic_dir>
     python3 skills/dev-implementation/resources/scripts/run_external_review.py triage --epic-dir <epic_dir>
     ```
   - **Immutable Epic Doc `Minor` Deferral (§4.4)**: For `Minor` code-review findings targeting immutable `.devtool/epic/<epic_dir>/` artefacts, `run_external_review.py triage` pre-fills the sole machine-recordable non-action terminal decision `deferred: out-of-scope epic doc (§4.4)` and auto-defers them into `AUTO_PASS_CLEAN` (never valid for `Critical`/`Important` blockers or ordinary source-file findings).
   - **Boundary**: never read or edit `src/` / `tests/` and never run `pytest`/`ruff`/`mypy` in the main session.
   - **Route by risk** from the triage. **Low risk**: every open finding is `Valid` with severity `Important` or `Minor` (a `Critical` finding is always high risk) and the triage contains no escalation marker (`shared-contracts`, `CRITICAL_CONFLICT`, `SHARED_CONTRACT_CONFLICT`, `Debatable`, `ambiguous`, `architectural state transition`, `trade-off`, `Not shown`, `False positive`), or a Gate 4 failure is the first failure of that check: dispatch a `review-fixer` in `fast-track`. **High risk**: any `Critical` finding, any escalation marker, or the same Gate 4 check failing twice in a row: dispatch a `fix-planner`. The Orchestrator never rules on fix plans.

2. **`fix-planner` (Role 2.1, high risk only)** — `--mode read-only` on the `ai_architect_reviewer` binding (`python3 scripts/dev_config.py resolve ai_architect_reviewer --format argv --mode read-only`). It verifies the findings against code, the approved HLD, `bdd_scenarios.md` (legacy `bdd_scenarios.en.md`) and `Decisions Already Made`, is strictly read-only (edits no files), classifies each finding against the halt criteria (`CRITICAL_CONFLICT`, `Debatable`/`Not shown`, `SHARED_CONTRACT_CONFLICT`, `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING`, `MAX_ROUNDS_BLOCKERS_REMAINING`, `REVIEW_OPPOSE_CRITICAL`) and returns `PLANNED` or `ESCALATE` with `plan_markdown` (Orchestrator writes and commits `fix_plan_round<N>.md`). When the same underlying defect recurs (`[INCOMPLETE_FIX]` / second report), redesign the faulty mechanism instead of layering another narrow patch; before relaxing or removing any wait, lock, or security guard, enumerate every writer/caller of the guarded state and verify security/concurrency invariants independently. On `ESCALATE` the Orchestrator records `--pending-decision`, renders the Top 3 Highest-Risk Findings, and stops for Role 1.0. *(Armed exception: when `d3nexus:full-auto-on` is armed, Role 2.1 acts as Circuit-Breaker Arbiter on non-fatal `Debatable`/`Not shown`, compliant `SHARED_CONTRACT_CONFLICT` adapters, first-occurrence `FIX_LOOP` root-cause pivots, and one post-Round-2 convergence pass — evaluating 2–3 options and logging rulings via `d3nexus full-auto log-decision` instead of `ESCALATE`, halting before Gate 5 only on the Hard-Halt Safety Floor, including `REVIEW_OPPOSE_CRITICAL` when `Position: oppose` accompanies `>= 1` `Critical` finding while non-critical `oppose`/`concerns` logs `REVIEW_OPPOSE_NON_CRITICAL`/`REVIEW_CONCERNS_RECORDED` and continues.)*

3. **`review-fixer` (Role 2.3)** — dispatched for `AUTO_FIX_ELIGIBLE` or `AUTO_PASS_FINAL_MINOR_SWEEP` on the `programmer` binding through `python3 scripts/dev_config.py dispatch --persona programmer --mode write --prompt-file <file> --cwd <worktree> --log <log> --epic <slug> --allowed <glob> --require-json` (one `--allowed` for each file of the findings, or of the plan for `apply-plan`; never a lighter in-runtime substitute such as `invoke_subagent` `Model="flash"`; no automatic fallback, no retry on a model or quota failure: checkpoint `model_unavailable`, record a blocker, stop):
     1. **`fast-track` / `apply-plan`**: The fixer applies code/test fixes (emitting `--phase fixing`; `apply-plan` follows a `PLANNED` plan exactly), runs **Tier 1 scoped tests only** (`--phase verifying`: `uv run pytest <changed_test_files> -n auto --timeout=30 -q --tb=short` + fast static checks; repo-wide pytest and `tests/e2e/` forbidden), commits `[<EPIC_NAME>] Fix <what>`, records `fixed in <sha>` in `review_results.md` (which upserts `- **Post-Sweep-SHA**:` on minor-sweep rounds so `audit_epic.py` keeps the review current), commits `[<EPIC_NAME>] Record review decisions for round <n>`, and returns the `review-fixer` JSON summary. Write `--checkpoint subagent_returned` after each subagent return.
     2. **Scope check (Orchestrator)**: `git diff --name-only <pre_sha>..HEAD`; any path under `shared-contracts/` or epic design docs halts with `CRITICAL_CONFLICT` (never auto-revert); other unexpected files go into the Gate 5 executive report. Intermediate fix rounds remain Tier 1 scoped only; Gate 4 convergence verification runs once all rounds converge (step 4 below).
   - **Halt Triggers (`CIRCUIT_BREAKER_HALT`)**: Stop immediately and record `python3 scripts/resume_context.py --pending-decision "Resolve Cross-Model Review blocker (<reason>)" --decision-kind blocker --epic <epic_slug>` on `CRITICAL_CONFLICT`, `Debatable`/`Not shown`, `SHARED_CONTRACT_CONFLICT`, `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING`, `MAX_ROUNDS_BLOCKERS_REMAINING`, armed Full Auto `REVIEW_OPPOSE_CRITICAL`, or a `fix-planner` `ESCALATE` (when `d3nexus:full-auto-on` is armed, halt before Gate 5 only on the Hard-Halt Safety Floor):
     ```markdown
     Cross-Model Review Triage: Round <N> (<CLI>)

     • Candidate SHA: <commit_sha>
     • Reviewer: <CLI> ( <model> )
     • Profile: <profile>
     • Thinking Level: <Light | Low | Medium | High | Extra High | None>
     • Verdict: <VERDICT> (<count> <Severity> findings)
     ```

4. **Final Convergence Gate & Stage 4 Handoff**:
   - Once Cross-Model Review converges (`AUTO_PASS_CLEAN` or `AUTO_PASS_FINAL_MINOR_SWEEP`, with 0 Critical and 0 Important findings):
     - **Single SHA-bound review record (no post-convergence critic pass)**: under ADR 0002, standalone `--kind critic` is retired — Red-Team stance (`Position`, `Strongest-Objection`, `Top-3-Risks`) and cross-family routing already ran inside `review_results.md`, so zero post-convergence `critic_review.json` commits occur before Gate 4. `audit_epic.py` derives `review-concerns`, `same-family-review`, and `review-missing` directly from `review_results.md` (with read-only fallback to historical `critic_review.json` on archived epics; never fails Gate 4; [critic-review.md](../dev-implementation/references/critic-review.md)).
     - **Code-Tree Equivalence Fast-Path**: When only allowed review/ledger/docs metadata (`review_results.md`, ledgers, `docs/`) changed since `verified_code_sha` and `git status --porcelain -uall` is clean, run `python3 skills/quality_check/resources/scripts/verify_polyglot_registry.py --finalize-pre-review --epic-dir <epic_dir> --base-ref <base_branch>`: it checks the review record and the audit itself (at most 600 s each, so the finalization takes as long as these two checks) and completes the `pre_review_complete` receipt on `HEAD` without re-running full Gate 4. For a receipt that is already `gate4_complete`, verify `run_external_review.py check --epic-dir <epic_dir>` and `audit_epic.py`, then use `--rebind-if-code-unchanged --profile epic --base-ref <base_branch>` (`< 2s`).
     - **Full Gate 4 Acceptance**: Whenever any code, test, or epic BDD/task contract changed since `verified_code_sha` (or either command returns `REBIND_INELIGIBLE`), the Orchestrator dispatches a **fresh `gate4-verifier`** (not the round's fixer) to run **full Gate 4 machine acceptance** (full regression suite, `tests/e2e/`, `audit_epic.py`, `@quality_check --profile epic`, and `--mark-gate4-complete`) on the latest candidate SHA. It accepts `PASS` only when `candidate_sha == git rev-parse HEAD`, the tree is clean, and the `@quality_check` report is bound to that SHA.
   - Once Gate 4 is green on candidate SHA, the Orchestrator records Gate 4 once (`resume_context.py --gate 4`) and records `python3 scripts/resume_context.py --state --epic <epic_slug> --status "Stage 4: Awaiting Finish"` and `python3 scripts/resume_context.py --pending-decision "Review Gate 5 executive report and choose Finish strategy" --decision-kind gate_5 --epic <epic_slug>`, emits `python3 scripts/resume_context.py --emit-prompt finish --epic <epic_slug>`, renders `## Top 3 Highest-Risk Findings (Executive Report)`, and stops calling tools ONCE with the unified Gate 5 + `/finishing-a-development-branch` Finish menu (`1. Merge locally`, `2. Push & PR`, `3. Keep as-is`).

## ⚡ Remediation Loop & Test Execution Protocol (Hard Constraints)

1. **Scoped Tests Only During Intermediate Fix Rounds (Round 1, Round 2...)**:
   - While fixing findings in intermediate rounds, run **ONLY** fast static/architecture checks (`ruff`, `mypy`, `lint-imports`, AST invariants) and **explicitly targeted test files** that directly cover modified modules:
     `uv run pytest <explicit_test_file_1.py> <explicit_test_file_2.py>`
   - **STRICTLY FORBIDDEN IN INTERMEDIATE ROUNDS**: Do NOT run repo-wide `pytest` discoveries (even with `-m "not slow..."`), do NOT run `tests/e2e/` browser suites, and do NOT pipe unfiltered repo-wide test runs into `| tail` (which hides hanging browser/SSE sockets).
   - **FINAL GATE ONLY**: Reserve the full regression suite, Playwright E2E browser harness, and full `quality_check` artifact regeneration strictly for the **Final Convergence Gate** after all code findings are resolved.

2. **Zero-Tolerance Anti-Evasion Rules (No Shortcut Fixes)**:
   - **No Dependency/Artifact Deletion**: Never resolve an unlocked dependency finding by removing the required package from `pyproject.toml`, and never resolve a stale quality report finding by simply deleting the report without regenerating it. If `uv.lock` is blocked by task scope rules, explicitly add `uv.lock` to the task's `Allowed files` and run `uv lock`.
   - **No Synthesized Fallback Fixtures**: When a finding flags fake/generated test data, do not replace it with another runtime generator. Load genuine immutable fixtures from disk and fail hard when missing.
   - **Browser Binary Synchronization**: Whenever `playwright` is added or upgraded in `pyproject.toml` / `uv.lock`, immediately run `uv run playwright install chromium` before invoking any browser E2E check.
   - **No Unregistered Scenario Tags**: Never coin new `[PREFIX-XX-NN]` bracketed scenario IDs in added regression tests (`bdd_scenarios.md` is frozen and `check_bdd_traceability.py` rejects unregistered tags as stale references); use plain descriptive names or existing registered IDs.

## References

- [Review Triage Protocol](references/review-triage.md): Verification discipline and decision cell standards.
- [Local Review Setup](references/local-review-setup.md): Guidance on setting up Ollama, Modelfiles, context budgets, and live logs.

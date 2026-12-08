# Release Notes: d3nexus v1.43.0

- **Release Date:** December 8, 2026
- **Version:** `1.43.0`
- **Git Tag:** `v1.43.0`, `d3nexus--v1.43.0`

---

## Executive Summary

`v1.43.0` ships the **Full Auto Mode Skill Pair & Role 2.1 Circuit-Breaker Arbiter (`full_auto_mode_skills`, `c36273c0`)** across `d3nexus:full-auto-on`, `d3nexus:full-auto-off`, `bin/d3nexus`, `scripts/full_auto_mode.py`, `scripts/resume_context.py`, `sync_task_status.py`, and `lifecycle_runner.py`. When explicitly armed, agents execute continuously from any active stage (Stage 1, Stage 2, or Stage 3) through Gate 5 across single epics or multi-parent stacked epic queues, delegating non-fatal Circuit Breakers strictly to **Role 2.1 (`ai_architect_reviewer`)** with immutable JSONL Decision Ledger auditing while keeping disarmed `/dev-lifecycle` behavior 100% unchanged.

---

## 1. Opt-In Full Auto Mode Skill Pair (`d3nexus:full-auto-on` & `d3nexus:full-auto-off`)

- **Any-stage autonomous activation to Gate 5 (`skills/full-auto-on/SKILL.md`, `skills/full-auto-on/arbiter-and-queue-protocol.md`)**:
  - Arms TTL-bounded autonomous execution (`d3nexus full-auto on --epics <slug[,slug2,...]> --for 8h` or `--stage1-bootstrap`) from Stage 1 (`dev-brainstorming`), Stage 2 (`dev-designer` + `principal-review`), or Stage 3 (`dev-implementation` + `cross-model-review` + Gate 4) continuously to Gate 5 without intermediate human confirmation pauses.
  - Preserves 100% of mechanical verification gates (`check_document.py`, `check_epic_readiness.py`, `run_task_checks.py`, `audit_epic.py`, `check_bdd_traceability.py`, `@quality_check --profile epic`), four-persona boundaries, and the strict Gate 5 boundary (never auto-merges into `<base_branch>` and never runs `git push`).
- **Immediate kill-switch & audit summary (`skills/full-auto-off/SKILL.md`)**:
  - Disarms `.devtool/state/full_auto_mode.json`, stops any active armed `lifecycle_runner.py` execution cleanly at its next boundary (`FULL_AUTO_DISARMED`), and renders recorded Role 2.1 `FAD-<NN>` decisions (`d3nexus full-auto render-report`) while preserving completed epics and commits.

---

## 2. Shared-Flock State Engine, JSONL Decision Ledger & Structural Pivot Normalization (`scripts/full_auto_mode.py`, `bin/d3nexus`)

- **Unified `.full_auto.lock` concurrency & append-only Decision Ledger**:
  - `d3nexus full-auto on|bind-epic|off|status|log-decision|bind-sha|complete-epic|render-report` coordinates `.devtool/state/full_auto_mode.json` and `.devtool/state/full_auto_decisions.<epic_slug>.jsonl` under one `fcntl.flock` lockfile (`.devtool/state/.full_auto.lock`), enforcing `decided_by_persona == "ai_architect_reviewer"`, `2..3` evaluated options, monotonic `FAD-01..FAD-<NN>` IDs, atomic `bind-sha` updates, and fail-closed `complete-epic` refusal when disarmed.
- **Line-shift-resilient structural `compute_pivot_key` & TTL renewal preservation**:
  - `compute_pivot_key()` normalizes file paths, symbols, and categories structurally (`"<rel_path>::<symbol_or_category>"`, stripping `:142`, `:L142-L155`, `#L10-L45`, `(line 142)`, `, line 142`, and `lines 10-20` suffixes with zero filesystem reads) so line shifts across fix rounds cannot bypass the `+1` `FIX_LOOP` pivot cap.
  - `bind_stage1_epic()` eliminates Stage 1 wildcard leakage before `--gate 1 --by full-auto`, `enforce_ttl_or_halt()` executes before `is_full_auto_armed()` to record clean `TTL_EXPIRED` halts, and re-arming identical unfinished targets refreshes `expires_at` while preserving `completed_epics`, `stacked_bases`, `pivot_counts`, and `arbiter_extra_round_used`.

---

## 3. Lifecycle Gate Guards & Stacked Gate 4 Worktree Certification (`scripts/resume_context.py`, `sync_task_status.py`)

- **Autonomous Gate 1–2 validation & `[FULL-AUTO]` observability (`scripts/resume_context.py`)**:
  - `--by full-auto` rejects `--gate 5` (exit `2`), enforces active TTL, bound `target_epics` membership, `[FULL-AUTO]` rationale markers, and exact slug-bound Gate 1 spec resolution (rejecting Stage 2 HLD overviews and substring neighbor specs), prefixes `"[FULL-AUTO] "` onto armed heartbeats, and injects the Role 2.1 Arbiter JSON contract into armed `fix-planner` briefs.
- **Stacked prerequisite Gate 4 certification (`sync_task_status.py check-prereqs --allow-gate4-worktree`)**:
  - Allows stacked child epics in an armed queue to advance atop unmerged parent epic worktrees only when the parent worktree is checked out on `refs/heads/epic/<prereq>` with a clean tree, all tasks `done`, and `build/quality/gate4_receipt.json` certified (`status == "PASS"`, `profile == "epic"`, `gate4_complete is True`, `repository_sha == HEAD`).

---

## 4. Role 2.1 Circuit-Breaker Arbiter, Hard-Halt Safety Floor & Multi-Parent Queue Coordinator (`lifecycle_runner.py`, `rules/CRITICAL_RULES.md`)

- **Role 2.1 Arbiter & `+1` convergence caps**:
  - Armed `step_principal_review()` and `step_cross_model_review()` parse real `run_external_review.py triage` `- **Action**:` directives and open `Critical` rows without substring false positives, recheck TTL/armed state across subprocess boundaries, dispatch read-only Role 2.1 (`ai_architect_reviewer`) to arbitrate Soft Circuit Breakers, enforce at most `+1` root-cause pivot per structural key and `+1` post-Round-3 convergence round per epic/stage (with durable `.pipeline.json` / ledger resume), and normalize hard-halts onto the five-code Safety Floor (`TIER1_CRITICAL_CONFLICT`, `PIVOT_EXHAUSTED_FIX_LOOP`, `TTL_EXPIRED`, `INFRA_QUOTA_OR_MODEL_STOP`, `CYCLIC_OR_BROKEN_DAG`).
- **Multi-parent stacked queue (`lifecycle_runner.py --epics`) & Partial Queue Recovery**:
  - Topologically orders queued epics, validates full coverage of remaining armed `target_epics`, supports pure read-only `--dry-run` plans, synthesizes multi-parent integration bases (`epic/<child>-base`) verified via `git merge-base --is-ancestor`, suppresses intermediate Finish prompts, auto-disarms on `gate5_reached` with a unified Gate 5 Executive Report (`## Autonomous Circuit-Breaker Decisions`), and emits `## Ready-to-Land Completed Epics` whenever a downstream stacked child hard-halts after upstream parent epics passed Gate 4.
- **Zero-impact disarmed baseline & always-loaded rule budget (`rules/CRITICAL_RULES.md`)**:
  - Keeps disarmed `lifecycle_runner.py` fix-plan naming, triage parsing, and interactive gates 100% identical to `v1.42.0`, and preserves verbatim `main` wording across Rules 1–5 and Stage 3 `AUTO MODE` within `8189 / 8192` bytes (`980 / 1000` words).

---

## Verifications & Quality Gates Passed

- `bash scripts/verify.sh --full`: **194 active test suites PASS** (`PASS — safe to publish`), including Section 44 (`93` Full Auto Mode unit, contract, hook, arbiter, and multi-parent E2E acceptance tests covering `16/16` `FAM-*` BDD scenarios).
- `@quality_check` (`--profile epic`, `--mark-gate4-complete`): **GATE_VERDICT: PASS** (`gate4_complete: true` on `epic/full-auto-mode-skills` prior to Stage 4 archival and merge).

---
name: full-auto-on
description: Use when the user invokes /full-auto-on or requests uninterrupted end-to-end autonomous execution across lifecycle stages and review circuit breakers through Gate 5.
---

# Full Auto Mode (On)

## Overview

Arms opt-in **Full Auto Mode** so `d3nexus:dev-lifecycle` runs from Stage 1, 2, or 3 through Gate 4 to **Gate 5**, delegating Gate 1–2 stamping and resolvable Circuit Breakers to **Role 2.1 (`ai_architect_reviewer`)** while keeping mechanical gates and Gate 5 merge/push approval mandatory.

**MANDATORY: read [arbiter-and-queue-protocol.md](arbiter-and-queue-protocol.md) before resolving any Stage 1/2/3 trade-off, Circuit Breaker, or stacked queue transition.**

## Activation & CLI Reference

Target named epic(s) or active `.devtool/state/` (ask once ONLY if multiple unfinished epics exist and none was named). For raw Stage 1 briefs, arm with `--stage1-bootstrap` and call `bind-epic` before Gate 1.

- `d3nexus full-auto on [--epics S1,S2 | --stage1-bootstrap] [--base BRANCH] [--for 12]` — arm `.devtool/state/full_auto_mode.json`.
- `d3nexus full-auto bind-epic --epic SLUG` — lock Stage 1 wildcard onto `SLUG`.
- `d3nexus full-auto log-decision --epic SLUG [--stage STAGE] --from-json -` — log Role 2.1 ruling (`FAD-<NN>`; [JSON schema & example](arbiter-and-queue-protocol.md#2-role-21-circuit-breaker-arbiter-contract-and-ledger-persistence)).
- `d3nexus full-auto bind-sha --epic SLUG --decision-id ID --commit-sha SHA` — stamp commit SHA.
- `d3nexus full-auto complete-epic --epic SLUG` — mark Gate 4 done; auto-disarms (`gate5_reached`) at queue end.
- `d3nexus full-auto render-report [--epics S1,S2] [--include-partial-recovery]` — render Decisions and Partial Recovery.

## Autonomous Execution Directive

1. **Zero-Pause Progression (Stages 1–4)**: Never pause at Stage 1, Gate 1, Gate 2, `/principal-review`, Gate 3, or `/cross-model-review`. Run every mechanical check (`check_document.py`, `check_epic_readiness.py`, `check_task_contract.py`, `run_task_checks.py`, `audit_epic.py`, `check_bdd_traceability.py`, `@quality_check --profile epic`); stamp Gates 1–2 via `--gate <1|2> --by full-auto` only after mechanical PASS. Never auto-merge or `git push`.
2. **Role 2.1 Arbitration**: Route non-fatal Circuit Breakers (`Debatable`, `Not shown`, compliant `SHARED_CONTRACT_CONFLICT` + `GAP/RFC`, first `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING`, `MAX_ROUNDS_BLOCKERS_REMAINING`) to Role 2.1 (`ai_architect_reviewer`) to compare 2–3 options, choose the safest spec-preserving plan, and log via `log-decision` + `bind-sha`. Role 2.2 (`orchestrator`) never reads/edits `src/`/`tests/` or invents rulings.

## Hard-Halt Safety Floor

Disarm, checkpoint, record `--pending-decision`, append partial recovery for completed parent epics, and stop ONLY on:

- `TIER1_CRITICAL_CONFLICT`: contradicts frozen Tier-1 requirement or requires editing read-only `shared-contracts/` without workaround.
- `PIVOT_EXHAUSTED_FIX_LOOP`: repeat `FIX_LOOP` on the same `(file_path, symbol_or_category)` after 1 pivot, or `Critical` survives the post-Round-2 pass.
- `TTL_EXPIRED`: `expires_at` reached at a transition boundary (never drop to interactive mode).
- `INFRA_QUOTA_OR_MODEL_STOP`: `quota-check` exit `2`, `model_unavailable`/`no_profile`, `REVIEW_PROVIDERS_EXHAUSTED`, or `3x host_busy`.
- `CYCLIC_OR_BROKEN_DAG`: cyclic DAG, multi-parent merge conflict, dirty/diverged base, or disk floor breach.
- `REVIEW_OPPOSE_CRITICAL`: review reports `oppose` with a `Critical` finding.

## Red Flags

- Pausing for Gate 1/2 or soft `Debatable` confirmations while armed.
- Weakening validators, auto-merging, running `git push`, or editing `shared-contracts/`.
- Spoofing `decided_by_persona` as Role 2.2 instead of Role 2.1 (`ai_architect_reviewer`).

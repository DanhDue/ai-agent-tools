# Task-Observer Backlog Analysis and Remediation Plan for dev-lifecycle

- **Date**: 2026-12-07
- **Repository**: `ai-agent-tools` (`d3nexus`)
- **Scope**: Active and archived entries in [`skill-observations/observation-log/`](../../skill-observations/observation-log/) affecting [`skills/dev-lifecycle/`](../../skills/dev-lifecycle/SKILL.md) directly and across the `dev-lifecycle-core` pipeline
- **Policy**: Read-only triage and engineering roadmap per [`weekly-review.md`](../../skills/task-observer/references/weekly-review.md) (live `SKILL.md` files untouched pending Role 1.0 approval)

## Table of Contents

- [1. Executive Summary](#1-executive-summary)
- [2. Corpus Statistics and Distribution](#2-corpus-statistics-and-distribution)
- [3. HEAD Presence Audit and Unpark Candidates](#3-head-presence-audit-and-unpark-candidates)
- [4. Root-Cause Analysis by Decision Cluster](#4-root-cause-analysis-by-decision-cluster)
- [5. Prioritized Remediation Roadmap](#5-prioritized-remediation-roadmap)
- [6. Observation Log Hygiene and Process Fixes](#6-observation-log-hygiene-and-process-fixes)
- [7. Direct dev-lifecycle Ledger Index](#7-direct-dev-lifecycle-ledger-index)

## 1. Executive Summary

A full-body audit of all **346** observation files in [`skill-observations/observation-log/`](../../skill-observations/observation-log/) (**298 active** + **48 archived**) shows that **`dev-lifecycle` and its six stage-bound sibling skills (`dev-lifecycle-core`) account for 240 of the 298 active observations (80.5%)**.

Four high-leverage findings govern how this backlog should be cleared:

1. **Stale `open` backlog inflation (20 entries already resolved on `HEAD`)**: Major hardening epics landed between `2026-11-27` and `2026-12-04` (`polyglot_lifecycle_and_quality_architecture`, `gate4_fast_path_and_host_semaphore`, `gate4_throughput`, `lifecycle_token_economy`, `review-provider-profile-exhaustion`, and `gate4-host-contention`) without archiving the observations they implemented. Marking these **20** verified items `actioned` immediately trims noisy duplicates.
2. **Both `parked` items (`#2247`, `#2248`) are ready to unpark**: Both entries waited on `lyric_style_modes_and_settings` (landed in `nexus` on `2026-12-04`) and `contextual_flashcard_sharing_mobile` (landed on `2026-12-05`). Their `parked_until` gate is satisfied.
3. **High-frequency operational pain concentrates in two P0 runtime clusters**:
   - **External Review Candidate Walk and Triage (`C1`)**: Unmatched Antigravity `Eligibility check failed` errors (`#2289`, `#2291`, `#2299`, `#2308` — 4 recurrences in 72 hours), `triage` returning `AUTO_PASS_CLEAN` on `Status: no verdict` (`#2085`, `#2238`), nested `run_workflow` 6x quota burn (`#2287`), `Verdict: FAIL` / repeated-table misparsing (`#2279`, `#2300`), and unanchored `SHARED_CONTRACT_CONFLICT` path matching (`#2288`).
   - **Multi-Slot Worker Pool State Clobbering and Envelope Forking (`C2`)**: Finalizing or syncing one pool slot erases sibling slot `pass1_tree_sha` and review/fix counters in `.heartbeat.json` (`#0054`, `#2070`, `#2106`, `#2205`, `#2283`, `#2294` — 6 recurrences), `_canonical_envelope_slug` splits hyphenated vs underscored state files (`#2214`), and `.agents/config/personas.json.lock` dirties clean-tree review/Gate 4 prechecks (`#2301`).
4. **Stage 2 -> Stage 3 contract drift (`C3` and `C4`) drives avoidable human escalations**: Task contracts pass `check_task_contract.py --design` and `check_epic_readiness.py` at Gate 2 but fail `evaluate_done_gate` or `run_external_review.py` in Stage 3 due to asymmetric regexes (`INTEGRATION_RESULTS_RE`, `R5b` `/api/` routes, `(Gate 5)` checkboxes, `grep -c` under `pipefail`, DAG-ancestor `(new)` test doubles, and `package_epic.py --revise` dropping `--base-branch`).

```mermaid
flowchart LR
    Total["346 Total Observations"] --> Archived["48 Archived (actioned)"]
    Total --> Active["298 Active Backlog"]
    Active --> NonLC["58 Non-Lifecycle Skills (19.5%)"]
    Active --> Family["240 dev-lifecycle Family (80.5%)"]
    Family --> Direct["43 Direct dev-lifecycle (39 open, 2 parked, 2 body-linked)"]
    Family --> Siblings["197 Sibling Core Skills (dev-implementation, dev-designer, reviews)"]
    Family --> Resolved["20 Already Fixed on HEAD (Stale open)"]
    Family --> Unpark["2 Parked Ready to Unpark (#2247, #2248)"]
    Family --> Actionable["218 Net Open Engineering & Skill Items"]
```

## 2. Corpus Statistics and Distribution

### 2.1 Reconciliation Snapshot

| Scope Slice | Open | Parked | Active Subtotal | Archived (`actioned`) | Grand Total | Share of Active Backlog |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **All Kit Observations** | 296 | 2 | **298** | 48 | **346** | 100.0% |
| **Direct `dev-lifecycle` (`skill:` tag)** | 39 | 2 | **41** | 9 | **50** | 13.8% |
| **Direct + Body-Linked `dev-lifecycle`** (`+#0036`, `+#2059`) | 41 | 2 | **43** | 9 | **52** | 14.4% |
| **Sibling `dev-lifecycle-core` Only** | 197 | 0 | **197** | 31 | **228** | 66.1% |
| **Combined `dev-lifecycle` Ecosystem** | **238** | **2** | **240** | **40** | **280** | **80.5%** |

### 2.2 Skill Co-Tag Frequency Across Active Backlog

Because observations carry multi-skill YAML lists (`skill: [...]`) enforced by `siblings_checked`, counts below reflect total active mentions per skill across the 298 active files:

| Rank | Skill | Active Mentions | Role in `/dev-lifecycle` Pipeline |
| ---: | :--- | ---: | :--- |
| 1 | [`dev-implementation`](../../skills/dev-implementation/SKILL.md) | 144 | Stage 3 pool orchestration, `task_contract.py`, `run_task_checks.py`, `run_external_review.py` |
| 2 | [`dev-designer`](../../skills/dev-designer/SKILL.md) | 103 | Stage 2 HLD, BDD scenarios, `Allowed files`, `check_epic_readiness.py`, `package_epic.py` |
| 3 | [`principal-review`](../../skills/principal-review/SKILL.md) | 71 | Stage 2 Shift-Left external review & Auto-Triage revision loop |
| 4 | [`cross-model-review`](../../skills/cross-model-review/SKILL.md) | 54 | Stage 3 post-implementation convergence loop, `fix-planner`, `review-fixer` |
| 5 | [`dev-lifecycle`](../../skills/dev-lifecycle/SKILL.md) | 39 (+2 parked) | Top-level 5-gate state machine, `lifecycle_runner.py`, role boundaries |
| 6 | [`dev-brainstorming`](../../skills/dev-brainstorming/SKILL.md) | 35 | Stage 1 spec discovery, empirical grounding, Gate 1 sign-off |
| 7 | [`quality_check`](../../skills/quality_check/SKILL.md) | 29 | Pre-Review Gate (`pr`) and Gate 4 (`epic`) polyglot execution & receipts |
| 8 | [`dev-config`](../../skills/dev-config/SKILL.md) | 25 | Persona bindings, `agy` profile pool leases, `dispatch`, quota gate |
| 9 | [`save-context`](../../skills/save-context/SKILL.md) | 21 | `.devtool/state/` envelopes, `GATE_LEDGER.md`, `PROJECT_LEDGER.md` |
| 10 | [`sync-shared-contracts`](../../skills/sync-shared-contracts/SKILL.md) | 16 | Hub/Satellite RFC watermarks, `contract_map.json`, `contract_sync.json` |
| 11 | [`resume-context`](../../skills/resume-context/SKILL.md) | 14 | Session startup restoration, checkpoints, `--emit-prompt brief` |
| 12 | [`finishing-a-development-branch`](../../skills/finishing-a-development-branch/SKILL.md) | 13 | Stage 4 `integrate_branch.py`, archival commit, Gate 5 landing |

### 2.3 Temporal Velocity and Classification Breakdown

| Month (2026) | Family Active Entries | Primary Driver |
| :--- | ---: | :--- |
| `2026-09` | 3 | Early Gate 1 routing and headless `agy --mode plan` sandbox discovery (`#0023`, `#0025`) |
| `2026-10` | 5 | Polyglot Rust/Web expansion and multi-epic queue pressure (`#0035`–`#0039`) |
| `2026-11` | 24 | Worker pool rollout, 4-persona governance, and contract-sync stress tests |
| `2026-12` (Days 1–7) | **208** | Intensive multi-repo epic execution across `nexus`, `lyrics-sync`, and `ai-agent-tools` |

- **Classification (`type:`) across the 240 family entries**: `open-source`: **203** (`84.6%`), `internal`: **36** (`15.0%`), `unknown` (missing `type:`/`id:`): **1** (`2026-11-25-visual-companion-owner-pid-reap.md`).
- **Sibling-check compliance**: **239 / 240 (`99.6%`)** carry `siblings_checked` (`2026-11-25-visual-companion-owner-pid-reap.md` is the sole legacy exception).

## 3. HEAD Presence Audit and Unpark Candidates

Per [`weekly-review.md`](../../skills/task-observer/references/weekly-review.md) Step 2 (*"verify each item against the current skill text — not against memory"*), every candidate was cross-checked against `HEAD` of `ai-agent-tools` and [`PROJECT_LEDGER.md`](../../.devtool/PROJECT_LEDGER.md).

### 3.1 Stale `open` Observations Already Implemented on `HEAD` (20 Entries)

These **20** entries remain `status: open` on disk even though their core mechanisms are already shipped and tested on `main`:

| Observation IDs | Summary of Reported Gap | Evidence on `HEAD` (`ai-agent-tools`) | Recommended Disposition |
| :--- | :--- | :--- | :--- |
| `#0035`, `#0036` | Polyglot quality contract + `rust-quality-check` + Rust `dev-designer` guidance | Delivered in `polyglot_lifecycle_and_quality_architecture` (`2026-11-27`); [`skills/rust-quality-check/SKILL.md`](../../skills/rust-quality-check/SKILL.md) and Rust sections in [`skills/dev-designer/SKILL.md`](../../skills/dev-designer/SKILL.md) live | Mark `actioned` -> `archive/` |
| `#0038` | Parallel worker slots dirtying tracked `.vscode/settings.json` via `window.title` | Delivered in `gate4_fast_path_and_host_semaphore` (`2026-11-28`); worker-slot `window.title` skip and lossless `before_vscode_settings` restore active | Mark `actioned` -> `archive/` |
| `#0048` | `package_epic.py` failing R7 on `Queued` epics with non-pending tasks | `queued` status handling implemented in [`package_epic.py`](../../skills/dev-implementation/resources/scripts/package_epic.py) | Mark `actioned` -> `archive/` |
| `#2031` | `FIX_LOOP` halting on any second finding in the same file even for distinct bugs | Delivered in `gate4_throughput` (`2026-12-01`); `FIX_LOOP` restricted to `[INCOMPLETE_FIX]` / `[NEW_REGRESSION]` tagged repeats in [`run_external_review.py`](../../skills/dev-implementation/resources/scripts/run_external_review.py) | Mark `actioned` -> `archive/` |
| `#2078`, `#2080`, `#2082`, `#2087` | Serial duplicate pytest runs in `python-quality.json`; running full `epic` Gate 4 twice (before and after Cross-Model Review) | Delivered in `gate4_throughput` (`2026-12-01`, `8021a147`): [`python-quality.json`](../../.agents/quality/python-quality.json) uses `verify.sh --static-only` / `--suites-only`; Pre-Review Gate uses `--profile pr` and full `--profile epic` runs once post-convergence | Mark `actioned` -> `archive/` |
| `#2093`, `#2094`, `#2125` | Token reporting, compact `resume_context.py`, skill byte caps, and lean headless Claude flags (`D3NEXUS_HEADLESS`) | Delivered in `lifecycle_token_economy` (`2026-12-02`, `dbb2eacd`); `d3nexus token-report` and `headless_flags` live (note: Runner-first AUTO MODE `SE-12` remains open under Cluster `C6`) | Mark `#2094`, `#2125` `actioned`; keep `#2093` open for `SE-12` or split |
| `#2033`, `#2084`, `#2086`, `#2102`, `#2141`, `#2142`, `#2272` | External review bypassing `agy` pool leases, lacking `claude5h`/`gemini5h`/`argonWeekly` model bucket matching, and persisting quota/403 failures as rounds | Delivered in `review-provider-profile-exhaustion` (`2026-12-04`, `23ef0d16`): nested `(provider, profile)` walk, headroom-ordered pool leases, `_DISABLED_PATTERNS` quarantine, verdict-only persistence, and exit code `3` | Mark `actioned` -> `archive/` (new post-`23ef0d16` eligibility edge cases tracked in `#2289`/`#2291`/`#2299`/`#2308`) |
| `#2120` | Full-suite Gate 4 starting regardless of foreign host CPU load and failing browser timing budgets | Delivered in `gate4-host-contention` (`2026-12-04`, `16cb567b`): `BLOCKED (host_busy)` load gate and `D3NEXUS_WORKTREE_ID` isolation tokens | Mark `actioned` -> `archive/` |

### 3.2 Parked Observations Ready to Unpark (2 Entries)

| ID | Title | `parked_until` Condition | Verification in `nexus/.devtool/PROJECT_LEDGER.md` | Action |
| :--- | :--- | :--- | :--- | :--- |
| `#2247` | Audit and clear residual `lyric_style_modes_and_settings` code-review backlog | `contextual_flashcard_sharing_mobile` and `lyric_style_modes_and_settings` land on `develop` | `lyric_style_modes_and_settings` landed `2026-12-04` (`47912266`); `contextual_flashcard_sharing_mobile` landed `2026-12-05` | Unpark (`status: open`) and schedule in `nexus` |
| `#2248` | Run Stage 1-4 live validation matrix for `contextual_flashcard_sharing_mobile` and `lyric_style_modes_and_settings` | Same as `#2247` | Both epics merged to `develop` in `nexus` | Unpark (`status: open`) and execute live device matrix |

## 4. Root-Cause Analysis by Decision Cluster

After filtering the 20 resolved entries and 2 unparked project items, the remaining **218** open observations collapse into **7 cohesive engineering decision clusters**.

```mermaid
flowchart TD
    Root["218 Remaining Open Observations"] --> C1["C1: External Review Runner, Triage & Candidate Walk (P0)"]
    Root --> C2["C2: Worker Pool Slot Isolation & Envelope Canonicalization (P0)"]
    Root --> C3["C3: Shift-Left Stage 2 vs Stage 3/4 Gate Parity (P1)"]
    Root --> C4["C4: Satellite CLI Portability & Epic Re-Packaging (P1)"]
    Root --> C5["C5: Gate Ledger Routing, Stage 4 Land & Standalone Finish (P1)"]
    Root --> C6["C6: Lifecycle Runner Parity, Dispatch Streaming & SE-12 (P1/P2)"]
    Root --> C7["C7: Empirical Grounding & Multi-Repo Contract/DDL Discipline (P2)"]
```

### Cluster C1 — External Review Runner, Triage & Candidate Walk Edge Cases (P0)

- **Representative Observations**: `#0025`, `#0050`, `#2059`, `#2085`, `#2103`, `#2104`, `#2113`, `#2124`, `#2138`–`#2140`, `#2143`, `#2166`, `#2167`, `#2169`, `#2237`–`#2239`, `#2242`, `#2259`, `#2264`, `#2265`, `#2273`, `#2279`, `#2287`–`#2291`, `#2299`, `#2300`, `#2306`–`#2309` (**33 entries**).
- **Verified `HEAD` Root Causes**:
  1. **Unmatched Antigravity eligibility rejection (`#2289`, `#2291`, `#2299`, `#2308`)**: In [`run_external_review.py`](../../skills/dev-implementation/resources/scripts/run_external_review.py) (`L1775-L1805`), `_DISABLED_PATTERNS` and `_AUTH_PATTERNS` do not match `Eligibility check failed: Your current account is not eligible for Antigravity. Verify your account to continue.` Consequently `classify_review_attempt` returns `bad_review` (`exit 2`), aborting `--auto-quota` before trying healthy `agy` profiles or fallback providers (`codex`, `claude`, `kiro`). Meanwhile `agy_profile_pool.py` sorts `max_headroom` purely by `(-target_fraction, index)`, ranking unprobed (`quota: null`) or `priority=3` accounts ahead of `priority=1` accounts and offering no `--profile <name>` override (`#2309`).
  2. **`triage` emits `AUTO_PASS_CLEAN` on `Status: no verdict` (`#2085`, `#2238`)**: In [`run_external_review.py`](../../skills/dev-implementation/resources/scripts/run_external_review.py) (`L4367`), `if not blocking_rows:` emits `AUTO_PASS_CLEAN` whenever zero rows were parsed, without checking that the latest round achieved `Status: completed` and a valid `PASS` / `CHANGES REQUIRED` verdict.
  3. **Parser drops `Verdict: FAIL` + `Tag` column (`#2279`) and duplicates repeated verdict blocks (`#2300`)**: `VERDICT` only accepts `PASS` or `CHANGES REQUIRED`, turning `Verdict: FAIL` with a 6-column table into `no verdict (0 findings)`. Conversely, `record_round` slices `lines[marks[-1][0]:]` only for `local` (`ollama`), so `claude`/`codex` responses that repeat their summary table double blocker counts (`#1..#16` duplicated as `#17..#32`).
  4. **Quadratic quota burn via nested `run_workflow` (`#2287`) and false `binary_missing` / `SHARED_CONTRACT_CONFLICT` triggers (`#2288`, `#2307`)**: `agy` reviewers invoke `run-workflow` to spawn 6 sub-reviewers per attempt, exhausting 5 pool accounts and hanging 1800s on the 6th; `SHARED_CONTRACT_CONFLICT` matches `"shared-contracts"` as an unanchored filename substring (`shared-contracts-freeze.e2e.spec.ts`); `_BINARY_MISSING_PATTERNS` scans reviewer stdout (`zsh:1: command not found: -v`) rather than launcher exit code `127`.
  5. **Empty-diff Principal Review (`#2237`), live-checkout mutation risk (`#2239`), and LLM Markdown column collapse (`#2103`, `#2169`)**: Running Principal Review when `--base == HEAD` yields an empty diff and hollow `PASS`; running against a shared branch without a detached snapshot worktree risks concurrent commit interference; hand-editing `Decision` cells in Markdown collapses 5-column rows into 4.
- ** Proposed Engineering Fix**:
  - Add `Eligibility check failed`, `not eligible for Antigravity`, and `Verify your account.*to continue` to `_AUTH_PATTERNS` in [`run_external_review.py`](../../skills/dev-implementation/resources/scripts/run_external_review.py) and [`agy_profile_pool.py`](../../scripts/agy_profile_pool.py); rank `max_headroom` by `(priority, quota_is_none, -headroom, order)` and add `--profile <name>`.
  - Gate `AUTO_PASS_*` in `triage` on `round.status == "completed"` and `round.verdict in {"PASS", "CHANGES REQUIRED"}`; otherwise emit `REVIEW_INCOMPLETE_RERUN` (`exit 2`).
  - Normalize `Verdict: FAIL` -> `CHANGES REQUIRED`, parse tables by header names, deduplicate `(severity, location, problem)` across repeated verdict blocks, anchor `SHARED_CONTRACT_CONFLICT` to `(^|/)shared-contracts/`, restrict `binary_missing` to `exit_code == 127` with empty transcript, forbid `run_workflow`/`invoke_subagent` in the reviewer prompt, advance candidate rotation on single-candidate timeouts, and add `run_external_review.py record-decision --round N --finding K --decision "..."`.

### Cluster C2 — Multi-Slot Worker Pool State Isolation & Envelope Canonicalization (P0)

- **Representative Observations**: `#0054`, `#2070`, `#2106`, `#2109`–`#2112`, `#2205`, `#2214`, `#2283`, `#2294`, `#2301` (**13 entries**).
- **Verified `HEAD` Root Causes**:
  1. **Sibling slot state clobbering (`#0054`, `#2070`, `#2106`, `#2205`, `#2283`, `#2294`)**: When two pool slots run in parallel, `manage_worker_pool.py finalize-slot` / `merge`, `run_task_checks.py`, or `resume_context.py --state` reconstructs or copies `.heartbeat.json` across the main checkout and epic worktree without per-slot deep merging. The sibling slot loses `pass1_tree_sha`, `review_passes_used`, and `fix_passes_used`, and `triage-fix` prints the unsafe advice `run sync --status review first` (which would capture the post-fix tree as baseline and fake `ELIGIBLE_FOR_SHORT_CIRCUIT`).
  2. **Envelope slug split-brain (`#2214`)**: [`sync_task_status.py`](../../skills/dev-implementation/resources/scripts/sync_task_status.py) normalizes underscores to hyphens via `_canonical_envelope_slug`, whereas [`manage_worker_pool.py`](../../skills/dev-implementation/resources/scripts/manage_worker_pool.py) and [`resume_context.py`](../../scripts/resume_context.py) use raw frontmatter `epic:` slugs, creating divergent `<hyphen>.heartbeat.json` and `<underscore>.heartbeat.json` files.
  3. **Untracked `.agents/config/personas.json.lock` (`#2301`) and unbracketed slot merge commits (`#2110`)**: [`persona_config.py`](../../scripts/persona_config.py) creates `personas.json.lock` inside `.agents/config/` in the worktree, tripping `git status --porcelain -uall` in `run_external_review.py` and `--mark-gate4-complete`. `manage_worker_pool.py` writes `Merge slot 1 for <task_id>` without the mandatory `[EPIC_NAME]` prefix.
- **Proposed Engineering Fix**:
  - Persist durable per-task review state to `.devtool/epic/<epic_dir>/evidence/pool/<task_id>.review_state.json` (fallback source of truth for `pass1_tree_sha` and pass counters), enforce key-scoped slot merging inside `_state_envelope.py` with monotonic generation assertions, and replace the unsafe `triage-fix` hint.
  - Centralize slug normalization inside `_state_envelope.py` (single canonical key + one-time read fallback).
  - Move `persona_config.py` `fcntl` lockfiles to `$REAL_HOME/.d3nexus/locks/<sha256>.lock` (outside git working trees) and prefix pool merge commits with `[{epic_scope}] Merge slot {slot} for {task_id}`.

### Cluster C3 — Shift-Left Parity Between Stage 2 Validators and Stage 3/4 Gates (P1)

- **Representative Observations**: `#0039`, `#0045`, `#0046`, `#0052`, `#2048`, `#2051`, `#2054`, `#2057`, `#2067`, `#2076`, `#2097`–`#2100`, `#2108`, `#2115`, `#2116`, `#2134`, `#2137`, `#2149`–`#2151`, `#2153`, `#2156`, `#2159`, `#2162`–`#2164`, `#2168`, `#2181`, `#2190`, `#2191`, `#2194`, `#2196`, `#2199`, `#2201`, `#2208`, `#2213`, `#2232`, `#2235`, `#2243`, `#2249`, `#2261`, `#2278`, `#2280`–`#2282`, `#2284`, `#2286`, `#2292`, `#2296`, `#2298`, `#2304` (**53 entries**).
- **Verified `HEAD` Root Causes**:
  - **Parser / validator asymmetry**: [`task_contract.py`](../../skills/dev-implementation/resources/scripts/task_contract.py) `INTEGRATION_RESULTS_RE` (`L78`) accepts `(live, needs: ...)` but silently drops `Integration results (needs: ...)` (`#2286`, `#2298`); `check_epic_readiness.py` `R5b` `route_re` matches `/api/src/routes.rs` inside Rust crate paths (`#2280`); `sync_task_status.py render` parses `Covers:` inside fenced code blocks (`#2097`).
  - **Deadlocked per-task verification contracts**: `(Gate 5)` checkboxes in `Definition of Done` block `evaluate_done_gate` condition 9 before Gate 5 can happen (`#2108`); upstream-blocked live device `# tier: C2` rows in task tables fail condition 3 with `BLOCKED` (`#2292`); `grep -c ... | grep -qx 0` always fails under `bash -o pipefail` (`#2278`); `sync_contracts.py diff-check` in a task table fails when `.agents/contract_map.json` is in that task's own uncommitted `Allowed files` (`#2304`); workspace-wide tracked-file formatters (`git ls-files`) skip untracked `(new)` files during pre-commit `verify` (`#2116`).
  - **Cross-wave `(new)` file & lockfile blindness**: `check_task_contract.py --design` and `check_code_impact.py` ignore `(new)` test doubles created in Wave `N` when Wave `N+1` widens an interface or constructor (`#2162`, `#2281`), and allow `Cargo.toml` edits without `Cargo.lock` or exhaustive struct-literal test callers (`#2282`).
  - **Post-implementation scenario ID pollution (`#2296`)**: `review-fixer` invents `[PREFIX-XX-NN]` tags in new regression tests while `bdd_scenarios.md` is frozen, breaking `check_bdd_traceability.py` at Final Gate 4.
- **Proposed Engineering Fix**:
  - Extract a single shared grammar validator invoked identically by `check_task_contract.py --design`, `check_epic_readiness.py`, and `evaluate_done_gate`: reject unrecognized `Integration results` qualifiers while supporting `(needs: ...)`, anchor `R5b` with `(?<![\w./-])` + source-extension exclusions, reject `grep -c ... |` without `|| true`, reject `diff-check` when `contract_map.json` / `contract_sync.json` is in `Allowed files`, exempt `(Gate 5)` bullets from pre-Gate-5 checkbox lock (or forbid checkboxes on `(Gate 5)` lines at design time), require `Cargo.lock` alongside `Cargo.toml` when tracked, and run `git add -N` on `(new)` `Allowed files` before `verify`.
  - Make `check_task_contract.py --design` DAG-aware for ancestor `(new)` files, skip R5 symbol grounding on `status: done` tasks during `--revise` (`#2208`), strip fenced code blocks in `inject_bdd_scenarios`, and forbid minting new `[PREFIX-XX-NN]` IDs in `review-fixer` briefs.

### Cluster C4 — Kit Path Portability in Satellite Repos & Packaging / Handoff Lifecycle (P1)

- **Representative Observations**: `#2068`, `#2072`, `#2157`, `#2161`, `#2186`, `#2187`, `#2203`, `#2226`, `#2231`, `#2260`, `#2266`, `#2268`, `#2270`, `#2305` (**14 entries**).
- **Verified `HEAD` Root Causes**:
  - Skill instructions and `resume_context.py --emit-prompt brief` emit repo-relative `python3 scripts/dev_config.py ...` and `python3 skills/dev-implementation/...` paths that do not exist in satellite repositories (`nexus`, `lyrics-sync`), and [`bin/d3nexus`](../../bin/d3nexus) lacks a `dev-config` subcommand (`#2068`, `#2161`, `#2270`).
  - [`package_epic.py`](../../skills/dev-implementation/resources/scripts/package_epic.py) `--revise` silently ignores `--base-branch` and `--open-note` (`#2305`), defaults to `main` even in `develop`-based repositories without `git rev-parse --verify`, and offers no clean `--reground` path when an unstarted packaged epic drifts behind `develop` (`#2260`, `#2266`).
- **Proposed Engineering Fix**:
  - Add `dev-config`, `resume-context`, `package-epic`, `check-readiness`, and `external-review` subcommands to [`bin/d3nexus`](../../bin/d3nexus) (or resolve `$D3NEXUS_KIT` automatically in `--emit-prompt brief`).
  - Validate `base_branch` via `git rev-parse --verify` in `package_epic.py`, honor `--base-branch` and `--open-note` under `--revise`, and add `package_epic.py <epic> --reground` for unstarted epics.

### Cluster C5 — Gate Ledger Checkout Routing, Stage 4 Branch Integration & Standalone Plan Finish (P1)

- **Representative Observations**: `#2088`, `#2105`, `#2127`, `#2160`, `#2212`, `#2220`, `#2275`, `#2285`, `#2311` (**9 entries**).
- **Verified `HEAD` Root Causes**:
  - Invoking `resume_context.py --gate 4/5` or `--complete` from an epic worktree writes rows to the primary checkout's `.devtool/GATE_LEDGER.md` and `.devtool/PROJECT_LEDGER.md` stamped with the base branch SHA, leaving the primary checkout dirty so `integrate_branch.py land` exits `3` and its `git restore` guidance risks deleting the audit rows (`#2127`, `#2275`).
  - Standalone `docs/superpowers/plans/*.md` workflows bypass `resume_context.py --complete` in `finishing-a-development-branch` because Step 5 checks only `.devtool/features/done/task_*.md` (`#2285`), leaving stale dashboard epics.
  - Free-form prose reports saved directly in `.devtool/state/*.md` pollute state snapshot discovery (`#2311`).
- **Proposed Engineering Fix**:
  - Write Gate 4/5 and completion ledger rows into the active epic worktree (recording candidate `HEAD` SHA) so the Stage 4 archival commit carries them cleanly into `land`; add a `stage4-integrator` Role 2.3 brief (`#2160`) and allow Stage 4 archival commits in `--rebind-if-code-unchanged` (`#2088`).
  - Extend `finishing-a-development-branch` Step 5 to detect standalone `docs/superpowers/plans/*.md` branches, invoke `resume_context.py --complete`, and reject non-envelope `.md` files in `.devtool/state/`.

### Cluster C6 — Autonomous Runner (`lifecycle_runner.py`), Dispatch Streaming & Context Economy (`SE-12`) (P1/P2)

- **Representative Observations**: `#2081`, `#2093`, `#2119`, `#2122`, `#2123`, `#2221`, `#2271`, `#2290` (**8 entries**).
- **Verified `HEAD` Root Causes**:
  - `dev_config.py dispatch --log <path>` buffers child output until process exit instead of line-streaming to `--log` from launch (`#2290`), making 20-minute `fix-planner` runs indistinguishable from hung processes (directly motivating the unmerged `bg-task-watchdog-and-stall-detection` branch).
  - Interactive Stage 3 orchestrators accumulate 300–500K prompt tokens across waves (`#2093`), whereas `lifecycle_runner.py` (`SE-12`) keeps orchestration outside LLM context but still needs full parity on Role 2.3 contract briefs and `deviations_from_task` review triggers (`#2081`, `#2122`), plus ready-queue slot scheduling so fast slots do not idle behind slow wave peers (`#2119`).
- **Proposed Engineering Fix**:
  - Stream `subprocess.Popen` stdout/stderr line-by-line into `--log` with an immediate header and integrate bounded idle-stall watchdogs; complete `SE-12` (`Runner-first AUTO MODE`) with brief parity and DAG ready-queue slot dispatch.

### Cluster C7 — Empirical Stage 1–2 Grounding, Multi-Repo Shared Contracts & Governance Safety (P2)

- **Representative Observations**: Remaining **88 entries** spanning `dev-brainstorming`, `dev-designer`, `sync-shared-contracts`, and `dev-lifecycle` governance (`#0023`, `#0043`, `#0051`, `#2066`, `#2069`, `#2071`, `#2074`, `#2075`, `#2092`, `#2095`, `#2096`, `#2101`, `#2117`, `#2121`, `#2126`, `#2129`, `#2152`, `#2170`, `#2173`, `#2189`, `#2192`, `#2195`, `#2197`, `#2216`–`#2218`, `#2236`, `#2240`, `#2245`, `#2246`, `#2252`, `#2253`, `#2262`, `#2263`, `#2267`, `#2276`, `#2277`, `#2295`, `#2302`, `#2303`, etc.).
- **Key Themes & Remedies**:
  - **Empirical pre-design probes**: Require A/A harness runs before freezing stochastic `MEASURE` gates (`#2121`), curve/DB evaluations before numeric thresholds (`#2066`, `#2092`), real protocol adapters + parent `DefaultBodyLimit` checks (`#2277`), and `git check-ignore -v` before committing under `docs/superpowers/` (`#2173`).
  - **Cross-repo Hub/Satellite & Shared-DB grounding**: Inspect sibling repo code, draft RFC reports, and shared PostgreSQL `CREATE TABLE` / `CHECK` / `UNIQUE` migrations before freezing Hub/Satellite contracts or DDL (`#2195`, `#2218`, `#2276`, `#2303`); defer Hub ledger writes or scope watermark checks when a sibling satellite epic is mid-Stage-3 (`#2095`, `#2295`).
  - **Gate & Host Safety**: Require explicit Gate 1 confirmation on bare `continue` + add `--revoke-gate` (`#2152`, `#2253`), exclude `*.vi.md` inside `vscode_workspace_sync.py` per Rule 11 (`#2236`), and forbid killing `com.docker.*` / hypervisor processes during stale-test fencing (`#2267`).

## 5. Prioritized Remediation Roadmap

| Phase | Target Epic / Batch | Clusters Covered | Key Script & Skill Deliverables | Expected Impact |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 0 (Immediate Hygiene)** | Backlog Reconciliation | Stale `open` + `parked` + schema fix | Move 20 verified `HEAD` entries to `archive/` (`status: actioned`); unpark `#2247` & `#2248`; normalize date-named `2026-11-25-visual-companion-owner-pid-reap.md` frontmatter & ID | Eliminates 20 stale items; restores 100% frontmatter schema compliance |
| **Phase 1 (`P0` Hotfix Epic)** | `review_and_pool_reliability_hardening` | `C1` + `C2` | Fix `agy` `Eligibility check failed` rotation + priority tie-breaking + `--profile`; block `AUTO_PASS_CLEAN` on `no verdict`; normalize `Verdict: FAIL` & dedup repeated tables; forbid nested `run_workflow`; isolate sibling slot `pass1_tree_sha` + unify `_state_envelope` slug; relocate `personas.json.lock` outside repo | Stops the #1 and #2 recurring autonomous pipeline halts (`10+` recent incidents) |
| **Phase 2 (`P1` Shift-Left Epic)** | `stage2_stage3_contract_parity` | `C3` + `C4` + `C5` | Shared `INTEGRATION_RESULTS_RE` / `R5b` / `pipefail` / `(Gate 5)` / `Cargo.lock` / DAG `(new)` validators; `bin/d3nexus` subcommands (`dev-config`, `resume-context`); `package_epic.py --revise` base-branch fix; worktree-local `GATE_LEDGER` writes & standalone plan `--complete` hook | Cuts mid-Stage-3 `BLOCKED` escalations and Stage 4 `land` exit-3 collisions |
| **Phase 3 (`P2` Scale & Runner Epic)** | `runner_first_and_watchdog_se12` | `C6` + `C7` | Re-ground and land `bg-task-watchdog-and-stall-detection` + streaming `dispatch --log`; deliver `SE-12` Runner-first AUTO MODE with ready-queue slot scheduling; apply concise grounding checklists to `dev-brainstorming`, `dev-designer`, and `sync-shared-contracts` | Cuts orchestrator prompt token burn by 70%+ and prevents silent 30-min hangs |

## 6. Observation Log Hygiene and Process Fixes

Auditing [`skill-observations/observation-log/`](../../skill-observations/observation-log/) against [`how-to-log.md`](../../skills/task-observer/references/how-to-log.md) and [`weekly-review.md`](../../skills/task-observer/references/weekly-review.md) surfaced three systemic maintenance gaps:

1. **Duplicate ID minting instead of `Recurrence` appending**: In December 2026 alone, identical defects were logged as separate files across consecutive sessions — e.g., Antigravity `Eligibility check failed` (`#2289`, `#2291`, `#2299`, `#2308`), lost sibling slot `pass1_tree_sha` (`#0054`, `#2070`, `#2106`, `#2205`, `#2283`, `#2294`), and `Integration results (needs: ...)` (`#2286`, `#2298`). Adding a lightweight `d3nexus obs-search <keywords>` helper before allocating the next ID will fold recurrences into existing entries.
2. **Missing archival hook when kit epics land**: Epics in `ai-agent-tools` routinely cite observation IDs in their specs (e.g., `Observations #0008, #0009...`), yet `finishing-a-development-branch` does not transition cited observations to `status: actioned` in `archive/`. Adding an optional `--close-obs <id,...>` flag to the Pre-Finish Hook prevents stale `open` drift.
3. **Single filename and frontmatter schema violation**: [`2026-11-25-visual-companion-owner-pid-reap.md`](../../skill-observations/observation-log/2026-11-25-visual-companion-owner-pid-reap.md) uses a `YYYY-MM-DD-` filename prefix instead of a 4-digit `<id>-` prefix and omits `id`, `type`, `area`, and `siblings_checked`. Adding a filename + frontmatter schema check to `scripts/verify.sh` will keep the log 100% machine-readable.

## 7. Direct dev-lifecycle Ledger Index

For traceability, all **43** active observations directly tagged with `dev-lifecycle` (41 YAML-tagged + 2 body-linked `#0036`, `#2059`) map to dispositions as follows:

| Status / Disposition | Observation IDs | Count |
| :--- | :--- | ---: |
| **Already Resolved on `HEAD` (`actioned` candidates)** | `#0035`, `#0036`, `#0038`, `#0048`, `#2031`, `#2080`, `#2082` | 7 |
| **Parked — Condition Met (Unpark to `open`)** | `#2247`, `#2248` | 2 |
| **Cluster `C1` (External Review & Triage)** | `#0025`, `#0050`, `#2059`, `#2238`, `#2259`, `#2265`, `#2273` | 7 |
| **Cluster `C3` (Stage 2 vs Stage 3 Contract Parity)** | `#0039`, `#0052`, `#2153`, `#2261` | 4 |
| **Cluster `C4` (Satellite CLI Portability & Re-Packaging)** | `#2068`, `#2161`, `#2226`, `#2266`, `#2268`, `#2270` | 6 |
| **Cluster `C5` (Stage 4 Integration & State Namespace)** | `#2160`, `#2311` | 2 |
| **Cluster `C6` (Runner Parity, Streaming & Context `SE-12`)** | `#2081`, `#2093`, `#2271` | 3 |
| **Cluster `C7` (Gates, Concurrency, Host & Multi-Repo Safety)** | `#0023`, `#0043`, `#0051`, `#2030`, `#2058`, `#2152`, `#2229`, `#2236`, `#2240`, `#2252`, `#2253`, `#2267` | 12 |
| **Total Direct `dev-lifecycle` Active Set** | — | **43** |

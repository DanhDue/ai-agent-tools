# Full Auto Mode Skill Pair and Role 2.1 Circuit-Breaker Arbiter Design

- **Date**: 2026-12-08
- **Repository**: `ai-agent-tools`
- **PIC**: hoangcongtam690
- **Status**: Approved (Gate 1 Approved 2026-12-08)
- **Target release**: 1.43.0
- **Next step**: Stage 2 HLD, BDD scenarios, and Kanban task breakdown (`d3nexus:dev-designer`)

## Table of Contents

- [Overview](#overview)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Architecture and Four-Persona Arbiter Flow](#architecture-and-four-persona-arbiter-flow)
- [Component 1: Skill Pair and Generalized Autonomous Directive](#component-1-skill-pair-and-generalized-autonomous-directive)
- [Component 2: State Engine and Decision Ledger (`full_auto_mode.py`)](#component-2-state-engine-and-decision-ledger-full_auto_modepy)
- [Component 3: Role 2.1 Circuit-Breaker Arbiter and Lifecycle Hooks](#component-3-role-21-circuit-breaker-arbiter-and-lifecycle-hooks)
- [Component 4: Stacked Multi-Epic Queue and Unified Gate 5 Report](#component-4-stacked-multi-epic-queue-and-unified-gate-5-report)
- [Hard-Halt Safety Floor and Error Handling](#hard-halt-safety-floor-and-error-handling)
- [Skill Family Reconciliation Note](#skill-family-reconciliation-note)
- [Risks, Assumptions, and Dependencies](#risks-assumptions-and-dependencies)
- [Verification Plan](#verification-plan)

## Overview

`d3nexus:dev-lifecycle` enforces interactive human pauses at Gate 1 (Spec), Gate 2 Unified Confirmation (HLD and Task Breakdown), all five external-review escalation triggers (`CRITICAL_CONFLICT`, `Debatable` / `Not shown`, `SHARED_CONTRACT_CONFLICT`, `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING`), and Gate 5 (Finish and Merge Sign-Off). While safe for everyday interactive development, high-autonomy batch runs across one or more epics require an explicit opt-in mode where agents progress continuously from the point of invocation all the way to Gate 5 without stopping on intermediate confirmations or resolvable trade-offs.

This design introduces an explicit opt-in skill pair — `d3nexus:full-auto-on` and `d3nexus:full-auto-off` — backed by a lock-safe state and decision-ledger module (`scripts/full_auto_mode.py`, exposed via `d3nexus full-auto`). When Full Auto Mode is **off** (the default), `/dev-lifecycle` and `lifecycle_runner.py` retain 100% of their existing behavior. When Full Auto Mode is **armed**, human pauses between the entry stage (Stage 1, Stage 2, or Stage 3) and Gate 5 are delegated to **Role 2.1 (`ai_architect_reviewer`)** acting as the **Delegated Architectural Arbiter**, recording every trade-off evaluation and rationale into a persistent decision ledger audited by Role 1.0 at Gate 5, and automatically disarming once Gate 5 (or a Hard-Halt safety boundary) is reached.

## Goals and Non-Goals

### Goals

1. **Zero-impact default behavior**: Keep `/dev-lifecycle`, `/principal-review`, `/dev-implementation`, `/cross-model-review`, and `lifecycle_runner.py` byte-for-byte unchanged in behavior whenever Full Auto Mode is disarmed.
2. **Any-stage entry to Gate 5**: Allow invoking `/full-auto-on` from Stage 1 (raw brief or draft spec), Stage 2 (HLD, tasks, or Principal Review), or Stage 3 (implementation or Cross-Model Review) and drive execution continuously to Gate 5 without intermediate human prompts.
3. **Role 2.1 Circuit-Breaker Arbitration**: Route non-fatal Circuit Breakers (`DEBATABLE_TRADEOFF`, `Not shown`, compliant `SHARED_CONTRACT_CONFLICT` workarounds, first-occurrence `FIX_LOOP`, and `MAX_ROUNDS_CRITICAL_REMAINING`) to Role 2.1 (`ai_architect_reviewer`) to evaluate 2–3 concrete options, choose the safest spec-preserving solution, and persist the full rationale into the Decision Ledger while keeping Role 2.2 (`orchestrator`) free of `src/` and `tests/` reads.
4. **Stacked multi-epic execution**: Support targeting an ordered list of independent and dependent epics (`Depends on epic`) in one run, branching dependent epics as stacked worktrees off Gate-4-certified prerequisite epic branches without premature merges into `develop`.
5. **Deterministic auto-disarm and Gate 5 audit**: Automatically disarm Full Auto Mode upon reaching Gate 5 for all targeted epics (or upon hitting a Hard-Halt Escape Hatch or TTL expiry) and render a dedicated `## Autonomous Circuit-Breaker Decisions` audit section inside the final Gate 5 Executive Report.

### Non-Goals

- Auto-merging branches into `develop`/`main` or running `git push` without explicit Gate 5 human approval (`CRITICAL_RULES.md` Rules 3 and 5.3 remain unconditional).
- Weakening, skipping, or bypassing any mechanical validator (`check_document.py`, `check_epic_readiness.py`, `check_task_contract.py`, `run_task_checks.py`, `audit_epic.py`, `check_bdd_traceability.py`, or `@quality_check --profile epic`).
- Mutating read-only `shared-contracts/` symlinks in satellite repositories or silently committing in adjacent Hub repositories.
- Automatic persona model fallback when a configured persona CLI/model is unavailable or out of quota (`CRITICAL_RULES.md` Rule 8.3 remains a Hard-Halt).

## Shared Contract Warnings

`shared-contracts/` is absent in `ai-agent-tools` (verified on `main` at `ab763eda`), so no cross-repo contract drift exists for this repository. For consumer satellite repositories where `shared-contracts/` is a read-only symlink, this design strictly preserves `CRITICAL_RULES.md` Rule 7: Role 2.1 may resolve `SHARED_CONTRACT_CONFLICT` findings only via compliant client/adapter workarounds inside the active git tree plus a recorded `GAP-XX` / `RFC-XXX` proposal in the Decision Ledger, and must trigger `HARD_HALT` whenever a fix would require breaking or editing upstream `shared-contracts/`.

## Architecture and Four-Persona Arbiter Flow

```mermaid
flowchart TD
    ON["User invokes /full-auto-on"] --> ARM["full_auto_mode.py arms state<br>(.devtool/state/full_auto_mode.json)"]
    ARM --> STAGE{"Current Stage?"}
    STAGE -->|"Stage 1"| S1["dev-brainstorming (auto)<br>bind-epic -> check_document.py -> --gate 1 --by full-auto"]
    STAGE -->|"Stage 2"| S2["dev-designer + /principal-review<br>check_epic_readiness.py -> --gate 2 --by full-auto"]
    STAGE -->|"Stage 3"| S3["dev-implementation (2-slot pool)<br>+ Pre-Review Gate (profile pr)"]
    S1 --> S2
    S2 --> S3
    S3 --> CMR["/cross-model-review (auto-quota)"]
    CMR --> CB{"Circuit Breaker or<br>High-Risk Finding?"}
    CB -->|"No (Clean / Valid Low-Risk)"| G4["Fresh Role 2.3 gate4-verifier<br>(--profile epic)"]
    CB -->|"Yes"| R21["Role 2.1 AI Architect Arbiter<br>(evaluate 2-3 options + select safest)"]
    R21 -->|"PLANNED + decision record"| LEDGER["Persist to full_auto_decisions.jsonl<br>+ commit fix_plan_roundN.md"]
    LEDGER --> R23["Role 2.3 review-fixer (apply-plan)<br>+ Tier 1 scoped tests"]
    R23 --> CMR
    R21 -->|"HARD_HALT (Tier-1 conflict /<br>2nd FIX_LOOP / TTL_EXPIRED)"| HALT["Clean Hard-Halt: disarm + checkpoint<br>+ report Ready-to-Land parent epics"]
    G4 --> QUEUE{"More target_epics<br>in queue?"}
    QUEUE -->|"Yes (independent or stacked)"| STAGE
    QUEUE -->|"No (all Gate 4 PASS)"| G5["Auto-disarm + Unified Gate 5 Report<br>(with Autonomous Decisions Ledger)"]
```

Four-Persona boundaries remain strictly intact:

- **Role 1.0 (`Human Architect`)**: Opts in via `/full-auto-on`, may revoke anytime via `/full-auto-off`, and retains sole authority over Gate 5 merge sign-off and Hard-Halt escalations.
- **Role 2.1 (`ai_architect_reviewer`)**: Acts as the **Delegated Architectural Arbiter** across Stage 1 spec decisions, Stage 2 HLD/task readiness and Principal Review revisions, and Stage 3 `fix-planner` Circuit-Breaker trade-off rulings. Role 2.1 analyzes 2–3 options, makes the decision, and authors the verbatim rationale. Never edits `src/` or `tests/`.
- **Role 2.2 (`orchestrator`)**: Coordinates waves, external reviews, stacked worktree transitions, and state checkpoints; persists Role 2.1's verbatim `autonomous_decisions` JSON payload into the Decision Ledger and `fix_plan_round<N>.md`; never reads or edits `src/` / `tests/` and never invents or alters architectural rulings.
- **Role 2.3 (`programmer`)**: Implements tasks (`task-implementer`), applies low-risk fixes (`fast-track`) or Role 2.1 arbiter plans (`apply-plan`), and executes fresh `gate4-verifier` runs with full mechanical verification.

## Component 1: Skill Pair and Generalized Autonomous Directive

### 1.1 Skill Definitions (`skills/full-auto-on/SKILL.md` and `skills/full-auto-off/SKILL.md`)

Both skills comply with `AGENTS.md` and `writing-skills` Skill Discovery Optimization (YAML frontmatter containing strictly `name` and third-person trigger-only `description` under 500 characters):

- **`skills/full-auto-on/SKILL.md`**:
  - `name: full-auto-on`
  - `description: Use when the user invokes /full-auto-on or explicitly requests uninterrupted end-to-end autonomous execution across lifecycle stages and review circuit breakers all the way to Gate 5.`
  - Accepts target epic slug(s)/directory names, a new feature brief (Stage 1), or defaults to the active in-progress epic in `.devtool/state/` (prompting once only when multiple unfinished epics exist and none was named), plus optional `--for <hours>` (default `12`).
  - Runs `python3 "$D3NEXUS_KIT"/scripts/full_auto_mode.py on ...` and immediately enters the active lifecycle stage under the Generalized Autonomous Execution Directive below.

- **`skills/full-auto-off/SKILL.md`**:
  - `name: full-auto-off`
  - `description: Use when the user invokes /full-auto-off or asks to disable Full Auto Mode and restore standard interactive gate confirmations and circuit-breaker halts in dev-lifecycle.`
  - Runs `python3 "$D3NEXUS_KIT"/scripts/full_auto_mode.py off --reason "<user reason or manual disarm>"`, prints confirmation plus any recorded autonomous decisions so far, and restores standard `/dev-lifecycle` interactive gate pauses.

### 1.2 Generalized Autonomous Execution Directive

`skills/full-auto-on/SKILL.md` embeds the canonical reusable directive (also usable standalone across any epic or multi-epic queue):

```markdown
# Autonomous Execution Directive: [FULL AUTO MODE] -> Gate 5

Execute the target epic(s) (`<target_epics_or_brief>`) in **FULL AUTO MODE** from the current lifecycle stage all the way through **Gate 5**, stopping ONLY when ready to present the final **Gate 5 Executive Report** for merge approval (or on a Hard-Halt Safety Floor event).

### 1. Zero-Pause Stage Progression (Stages 1 -> 4)
- Do NOT pause for intermediate human confirmations at Stage 1 clarifying/design sections, Gate 1, Gate 2 Unified Confirmation, `/principal-review` rounds, Gate 3, or `/cross-model-review` rounds.
- If entering at Stage 1 before an epic slug exists, immediately lock the resolved slug via `d3nexus full-auto bind-epic --epic <topic_slug>` prior to Gate 1 so wildcard state never leaks across epics.
- Every mechanical quality gate remains mandatory (`check_document.py`, `check_epic_readiness.py`, `check_task_contract.py`, `run_task_checks.py`, `audit_epic.py`, `check_bdd_traceability.py`, and `@quality_check --profile epic`). Record automated Gate 1 and Gate 2 approvals via `resume_context.py --gate <1|2> --by full-auto` strictly AFTER their mechanical checks exit 0.
- For multi-epic queues: order epics topologically by `Depends on epic`. Branch independent epics from `<base_branch>`; branch dependent epics as stacked worktrees off `epic/<prereq_slug>` once the prerequisite passes Gate 4 (never auto-merge into `<base_branch>` or run `git push` before Gate 5).

### 2. Circuit Breaker Resolution Policy (Role 2.1 Autonomous Trade-Off Protocol)
If you encounter a **Circuit Breaker** (`DEBATABLE_TRADEOFF`, `Not shown`, `SHARED_CONTRACT_CONFLICT`, `FIX_LOOP`, `MAX_ROUNDS_CRITICAL_REMAINING`, or a non-fatal blocker), do **NOT** immediately halt for human input. Route arbitration strictly to **Role 2.1 (`ai_architect_reviewer`)**:
1. **Analyze 2–3 Concrete Options (Role 2.1):** Outline 2–3 viable technical solutions and compare their trade-offs (correctness, frozen Tier-1 Spec and contract compliance, blast radius, and maintainability).
2. **Select & Plan the Best Option (Role 2.1 -> Role 2.3):** Role 2.1 chooses the safest, cleanest option that preserves frozen Tier-1 invariants, read-only `shared-contracts/` boundaries, and full test/quality gates (never skip tests, weaken assertions, or bypass verification), emitting an executable plan for Role 2.3 (`apply-plan`) or Stage 2 doc revision (`principal-reviser`).
3. **Log the Decision to the Decision Ledger:** Persist the Circuit Breaker trigger, line-shift-resilient `(file_path, symbol_or_category)` pivot key, the 2–3 options evaluated, the chosen option, and Role 2.1's verbatim rationale via `d3nexus full-auto log-decision` (and inside `fix_plan_round<N>.md` in Stage 3) so Role 1.0 can audit all rulings in the **"Autonomous Circuit-Breaker Decisions"** section of the final **Gate 5 Executive Report**.
4. **Hard-Halt Escape Hatch (Safety Floor):** Hard-halt cleanly (disarming Full Auto Mode, writing a checkpoint + `--pending-decision`, and listing any `completed_epics` already Gate-4-ready to land independently onto `<base_branch>`) before Gate 5 ONLY if:
   - A genuine `CRITICAL_CONFLICT` directly contradicts a frozen Tier-1 business requirement or requires mutating a read-only upstream `shared-contracts/` wire contract with zero compliant workaround;
   - After 1 root-cause pivot on the same `(file_path, symbol_or_category)` key, a `FIX_LOOP` or post-Round-3 `Critical` blocker still fails to converge; or
   - TTL expiry (`TTL_EXPIRED`) or infrastructure/quota exhaustion occurs (`quota_low`, `model_unavailable`, `REVIEW_PROVIDERS_EXHAUSTED`, or 3 consecutive `host_busy` blocks).
```

## Component 2: State Engine and Decision Ledger (`full_auto_mode.py`)

`scripts/full_auto_mode.py` (registered in `bin/d3nexus` as `d3nexus full-auto`) manages state under the **primary repository root** resolved via `git rev-parse --git-common-dir`. Resolving through `--git-common-dir` guarantees that main checkouts, epic worktrees (`.worktrees/<epic_dir>`), and 2-slot worker pool checkouts read and update a single canonical state without mutating tracked files (satisfying Cross-Cutting Principle 2, *Linked-Worktree Clean-Parent Invariant*, and `_bookkeeping_paths.py` `.devtool/state` dirty-tree exemption).

### 2.1 State Schema (`.devtool/state/full_auto_mode.json`)

All state and ledger mutations (`full_auto_mode.json` and `full_auto_decisions.<epic_slug>.jsonl`) acquire the **same** exclusive `fcntl.flock` on `.devtool/state/.full_auto.lock`, `fsync` the staging file, and commit via atomic `os.replace`:

```json
{
  "schema_version": 1,
  "armed": true,
  "armed_at": "2026-12-08T00:20:00Z",
  "expires_at": "2026-12-08T12:20:00Z",
  "armed_by_profile": "hoangcongtam690",
  "base_branch": "develop",
  "bootstrap_stage1_wildcard": false,
  "target_epics": ["playlist-core", "album-playback"],
  "completed_epics": [],
  "stacked_bases": {
    "album-playback": "epic/playlist-core"
  },
  "pivot_counts": {
    "src/playlist/queue_reducer.py::reduce_shuffle_queue": 1
  },
  "arbiter_extra_round_used": {},
  "disarmed_at": null,
  "disarmed_reason": null
}
```

#### Wildcard Slug Binding and TTL Boundary Rules

1. **Stage 1 Wildcard Containment (`bind-epic`)**:
   - When `/full-auto-on` is invoked from a raw Stage 1 brief before an epic slug exists, `on --stage1-bootstrap` sets `target_epics: []` and `bootstrap_stage1_wildcard: true`.
   - Wildcard state is restricted strictly to Stage 1 spec drafting: `is_full_auto_armed(root, epic_slug, stage="stage1")` permits the unbound bootstrap session, whereas Stage 2, Stage 3, `complete-epic`, and `resume_context.py --gate 1 --by full-auto` **reject** an empty `target_epics` list.
   - Immediately upon locking `<topic_slug>` in Stage 1 (before `--gate 1 --by full-auto`), the agent runs `d3nexus full-auto bind-epic --epic <topic_slug>`, which atomically sets `target_epics = ["<topic_slug>"]` and `bootstrap_stage1_wildcard = false`. This eliminates cross-epic state leakage and prevents vacuous `completed_epics == target_epics` (`[] == []`) auto-disarm bugs.
2. **Clean `TTL_EXPIRED` Hard-Halt (`enforce_ttl_or_halt` Before Armed Branching)**:
   - Read-only `is_full_auto_armed(root, epic_slug)` checks `armed is True`, `now < expires_at`, and normalized `epic_slug in target_epics` without mutating files.
   - Because `is_full_auto_armed` returns `False` after expiry, every lifecycle transition boundary (before `--gate 1|2 --by full-auto`, Stage transitions, wave dispatches, and review rounds) MUST invoke `enforce_ttl_or_halt(root, epic_slug)` **before** branching on `is_full_auto_armed`: `enforce_ttl_or_halt` inspects raw `full_auto_mode.json` under `.full_auto.lock`, and when `raw["armed"] is True and now >= expires_at`, executes a clean Hard-Halt (`disarmed_reason: "TTL_EXPIRED"`), preserves `target_epics`, `completed_epics`, `stacked_bases`, and `pivot_counts`, writes a checkpoint via `_state_envelope.update_epic_checkpoint`, records `--pending-decision`, and returns `(True, halt_payload)` so callers halt immediately instead of silently skipping into disarmed behavior.

### 2.2 Decision Ledger Schema (`.devtool/state/full_auto_decisions.<epic_slug>.jsonl`)

Both `log-decision` and `bind-sha` execute under the shared exclusive `fcntl.flock` on `.devtool/state/.full_auto.lock`:
- `log-decision` scans existing records under the lock to allocate the next strictly monotonic `FAD-<NN>` identifier (preventing duplicate `FAD-XX` IDs across concurrent subcommands), validates the payload, appends, and `fsync`s.
- `bind-sha` performs locked read-modify-write via a sibling temporary file (`.full_auto_decisions.<epic_slug>.jsonl.tmp`), `fsync`s, and atomically replaces the ledger via `os.replace`.

Each Role 2.1 decision stores both human-readable `reported_location` and a line-shift-resilient `pivot_key`:

```json
{
  "decision_id": "FAD-01",
  "timestamp": "2026-12-08T01:15:42Z",
  "epic_slug": "playlist-core",
  "stage": "cross_model_review",
  "round": 2,
  "trigger": "FIX_LOOP",
  "reported_location": "src/playlist/queue_reducer.py:142",
  "pivot_key": "src/playlist/queue_reducer.py::reduce_shuffle_queue",
  "decided_by_persona": "ai_architect_reviewer",
  "decided_by_model": "gemini-4-argon-high",
  "options": [
    {
      "id": "A",
      "summary": "Patch index clamp inside reducer in-place",
      "tradeoffs": "Smallest diff, but repeats Round 1 cursor drift when shuffle toggles"
    },
    {
      "id": "B",
      "summary": "Derive playback cursor from immutable track-ID anchor before index projection",
      "tradeoffs": "Touches 2 functions in queue_reducer.py; eliminates index drift invariant class completely"
    }
  ],
  "selected_option": "B",
  "rationale": "Option A caused the Round 1 incomplete fix; Option B pivots to immutable ID anchoring while staying strictly within Allowed files and Tier-1 Spec.",
  "contract_gap_note": null,
  "applied_commit_sha": "a1b2c3d4"
}
```

#### Line-Shift-Resilient Structural `pivot_key` Normalization (Zero Role 2.2 Source Reads)

Line numbers shift after Round 1 code edits, and Role 2.2 (`orchestrator` / `lifecycle_runner.py`) is strictly forbidden from reading `src/` or `tests/` (`CRITICAL_RULES.md` Rule 8.2). Therefore, source-dependent symbol lookup is performed strictly by **Role 2.1 (`ai_architect_reviewer`)** during its read-only dispatch, and `compute_pivot_key(reported_location, *, symbol=None, category=None)` performs **purely structural string normalization** with zero filesystem reads:
1. Strip `:line`, `:start-end`, and `#L...` suffixes to obtain repo-relative `normalized_file_path`.
2. Resolve `<discriminator>` using strict structural precedence:
   - Explicit `symbol` returned by Role 2.1 or `#symbol` anchor embedded in `reported_location` (for example `reduce_shuffle_queue`);
   - Normalized `category` returned by Role 2.1 (for example `CONTRACT_SCHEMA_VIOLATION`, `RUNTIME_SAFETY`, or `FIX_LOOP`) for module top-level, config, or Markdown design docs (`log-decision` rejects `FIX_LOOP` records when both `symbol` and `category` are empty), falling back to `<file-scope>` only for non-`FIX_LOOP` entries lacking both.

### 2.3 CLI Subcommands (`d3nexus full-auto`)

| Subcommand | Purpose |
|---|---|
| `on [--epics SLUG1,SLUG2 \| --stage1-bootstrap] [--base BRANCH] [--for HOURS]` | Arm Full Auto Mode (default `--for 12`, `--base develop`), clear stale `disarmed_reason`, and print JSON/human status banner |
| `bind-epic --epic SLUG` | Lock a Stage 1 wildcard session onto concrete `target_epics = [SLUG]` and clear `bootstrap_stage1_wildcard` before Gate 1 stamping |
| `off [--reason TEXT]` | Immediately disarm (`armed: false`), record `disarmed_at` and `disarmed_reason`, preserving `.jsonl` decision ledgers for audit |
| `status [--epic SLUG] [--json]` | Report armed state, remaining TTL, target vs completed epics, pivot counts, and decision count |
| `log-decision --epic SLUG --from-json FILE_OR_STDIN [--commit-sha SHA]` | Under `.full_auto.lock`, allocate monotonic `FAD-<NN>`, validate (`2 <= len(options) <= 3`, non-empty `rationale`, `decided_by_persona == "ai_architect_reviewer"`), and append |
| `bind-sha --epic SLUG --decision-id ID --commit-sha SHA` | Under `.full_auto.lock`, atomically stamp `applied_commit_sha` onto a logged decision via temp-file `os.replace` |
| `complete-epic --epic SLUG [--stacked-child CHILD --stacked-base REF]` | Require non-empty `target_epics`, mark `SLUG` Gate-4-complete in `completed_epics`, and auto-disarm with `disarmed_reason: "gate5_reached"` once `set(completed_epics) == set(target_epics)` |
| `render-report [--epics SLUG1,SLUG2] [--include-partial-recovery]` | Render `## Autonomous Circuit-Breaker Decisions` (and `## Ready-to-Land Completed Epics` when halted mid-queue) |

## Component 3: Role 2.1 Circuit-Breaker Arbiter and Lifecycle Hooks

To obey Cross-Cutting Principle 1 (*Producer–Validator Invariant Symmetry*), every producer and validator checks `full_auto_mode.is_full_auto_armed`:

1. **Stage 1 Persona Alignment, `bind-epic`, and Automated Gate 1/2 Stamping (`scripts/resume_context.py`)**:
   - **Stage 1 (`dev-brainstorming`) Role 2.1 Alignment**: Per `orchestration-roles.md` (`Session map`), an interactive Stage 1–2 session runs natively as Role 2.1 (`ai_architect_reviewer`). When resolving a Stage 1 trade-off (such as a `shared-contracts/` drift warning or competing architectural designs), the active Role 2.1 session evaluates 2–3 options and logs directly to `full_auto_mode.py log-decision` with `decided_by_persona: "ai_architect_reviewer"` after locking the slug via `d3nexus full-auto bind-epic --epic <topic_slug>`. If Stage 1 is ever entered from a non-Role-2.1 orchestrator/runner context, it must dispatch a read-only `ai_architect_reviewer` subagent (`dev_config.py dispatch --persona ai_architect_reviewer --mode read-only`) to author the ruling rather than spoofing `decided_by_persona`.
   - `--gate 1` and `--gate 2` accept `--by full-auto` **only** when `enforce_ttl_or_halt` passes and `is_full_auto_armed(root, epic_slug)` is `True` with `<epic_slug>` explicitly bound in non-empty `target_epics` (rejecting `--by full-auto` with exit `2` when disarmed or still in unbound wildcard state).
   - When `--by full-auto` is used on `--gate 1`, `validate_gate1_confirmation` requires `--approved` to carry the `[FULL-AUTO]` prefix and verifies the spec file exists on disk; `dev-brainstorming` must run `check_document.py --check-git-ignore --require-toc` (exit `0`) before calling `--gate 1 --by full-auto`.
   - `check-tasks` heartbeat status surfaces a `[FULL-AUTO]` prefix while armed so the Tasks UI displays active autonomous execution clearly.

2. **Stage 2 `/principal-review` Arbiter (`skills/principal-review/SKILL.md` & `lifecycle_runner.py`)**:
   - When armed, `principal-reviser` (Role 2.1) does not return `ESCALATE` on `Debatable`, `Not shown`, or resolvable contract/design trade-offs. Instead, Role 2.1 evaluates 2–3 options, logs the ruling via `full_auto_mode.py log-decision`, updates the HLD/BDD/tasks consistently, runs `check_epic_readiness.py`, and continues convergence. It returns `HARD_HALT` only on a genuine unresolvable Tier-1 contradiction or exhausted pivot loop.

3. **Stage 3 `/cross-model-review` and `lifecycle_runner.py` Role 2.1 `fix-planner` Arbiter**:
   - When `is_full_auto_armed(self.root, self.epic_slug)` is `False`: `_draft_fix_plan` and `step_cross_model_review` behave identically to `v1.42.0`.
   - When `is_full_auto_armed(self.root, self.epic_slug)` is `True`:
     - `_draft_fix_plan` injects the **Role 2.1 Circuit-Breaker Arbiter Prompt** instructing `ai_architect_reviewer` (`--mode read-only`) to arbitrate high-risk findings and soft halt criteria (`Debatable`, `Not shown`, `SHARED_CONTRACT_CONFLICT` via internal adapter/tolerance + `GAP/RFC` note, first-pivot `FIX_LOOP`, or Round-3 `MAX_ROUNDS_CRITICAL_REMAINING`) by returning:
       ```json
       {
         "round": 2,
         "status": "PLANNED",
         "halt_criteria": [],
         "autonomous_decisions": [
           {
             "trigger": "FIX_LOOP",
             "reported_location": "src/module.py:88",
             "symbol": "normalize_payload",
             "category": "RUNTIME_SAFETY",
             "options": [
               {"id": "A", "summary": "Guard null state inline", "tradeoffs": "Minimal diff, repeats prior incomplete fix"},
               {"id": "B", "summary": "Normalize state at boundary constructor", "tradeoffs": "Eliminates invalid state representation across callers"}
             ],
             "selected_option": "B",
             "rationale": "Pivots from symptom patching to constructor invariant enforcement within Allowed files.",
             "contract_gap_note": null
           }
         ],
         "plan_markdown": "# Fix Plan Round 2\n\n## Autonomous Circuit-Breaker Decisions\n- Selected Option B (constructor normalization) over Option A."
       }
       ```
     - **Pivot Cap Enforcement (`pivot_counts` via structural `pivot_key`)**: Before allowing a `FIX_LOOP` arbitration, `full_auto_mode.py` computes `pivot_key = compute_pivot_key(reported_location, symbol=symbol, category=category)` (zero source reads inside Role 2.2; for example `"src/module.py::normalize_payload"`) and checks `pivot_counts.get(pivot_key, 0)`. The first occurrence increments `pivot_counts[pivot_key]` to `1` and requires Role 2.1 to pivot to a distinct root-cause approach. If `pivot_counts[pivot_key] >= 1` (the pivoted fix still triggered `FIX_LOOP` on the same `(file_path, symbol/category)` regardless of line-number shifts), the runner overrides to `HARD_HALT` (`PIVOT_EXHAUSTED_FIX_LOOP`), disarms Full Auto Mode, records `--pending-decision`, and stops.
     - **Post-Round-3 Arbiter Convergence Cap (`arbiter_extra_round_used`)**: If Round 3 finishes with unresolved `Critical` findings (`MAX_ROUNDS_CRITICAL_REMAINING`) and `arbiter_extra_round_used.get(epic_slug)` is `False`, the runner marks `arbiter_extra_round_used[epic_slug] = True`, runs one Role 2.1 Arbiter plan + Role 2.3 `apply-plan` fix pass + one delta verification round (`--force` for Round 4 convergence verification only) followed by a fresh `gate4-verifier` (`--profile epic`). If any `Critical` finding remains after Round 4, the runner triggers `HARD_HALT`.

## Component 4: Stacked Multi-Epic Queue and Unified Gate 5 Report

When `target_epics` contains two or more epics (for example, `["playlist-core", "album-playback"]`):

1. **Topological Queue Ordering**: Epics are ordered by `- **Depends on epic**:` metadata in their HLDs (cyclic dependencies trigger an immediate Hard-Halt).
2. **Independent vs Stacked Worktree Branching**:
   - An epic with no unfinished prerequisites in `target_epics` branches from `<base_branch>` (`develop`) as usual (`git worktree add .worktrees/<epic_dir> -b epic/<epic_slug> develop`) and runs reviews and Gate 4 against `--base-ref develop`.
   - An epic declaring `Depends on epic: <prereq_1>[, <prereq_2>, ...]` passes `sync_task_status.py check-prereqs <epic_dir> --allow-gate4-worktree`. Whenever `--allow-gate4-worktree` is supplied, every prerequisite whose HLD `Status:` is not `Done` (even if inherited task files already carry `status: "done"`) MUST pass all four stacked certification checks:
     1. `is_full_auto_armed(root, epic_slug)` is `True` (after `enforce_ttl_or_halt` confirms non-expiry);
     2. `.worktrees/<prereq_dir>` exists on branch `epic/<prereq_slug>` with all tasks `status: "done"`;
     3. `.worktrees/<prereq_dir>/build/quality/gate4_receipt.json` carries `gate4_complete == True`, `status == "PASS"`, `profile == "epic"`, and `repository_sha == HEAD` of `epic/<prereq_slug>`; and
     4. `.worktrees/<prereq_dir>` has no dirty non-bookkeeping files.
   - **Deterministic Single- and Multi-Parent Base Resolution (`resolve_stacked_base_for_epic` & `--epics` Queue Coordinator)**:
     - `lifecycle_runner.py --epics <slug1,slug2,...>` coordinates multi-epic queues in one invocation, suppressing intermediate per-epic Finish prompts until all `target_epics` complete.
     - For a dependent epic with one or more unlanded certified prerequisite tips `[epic/<p1>, epic/<p2>, ...]`: if one tip `epic/<pj>` already contains every other required prerequisite tip as an ancestor (`git merge-base --is-ancestor`), `resolve_stacked_base_for_epic` selects `epic/<pj>`. If two or more certified prerequisite branches are incomparable (diamond prerequisites), the coordinator deterministically creates/updates an integration base branch `epic/<epic_slug>-base` from the first prerequisite tip and merges each remaining prerequisite tip (`git merge --no-edit --no-ff`), halting cleanly with `CYCLIC_OR_BROKEN_DAG` (`INCOMPARABLE_PREREQ_CONFLICT`) on any merge conflict, and verifies `git merge-base --is-ancestor` for every prerequisite tip before creating `.worktrees/<epic_dir>` (`git worktree add .worktrees/<epic_dir> -b epic/<epic_slug> <resolved_base_ref>`) and recording `stacked_bases[epic_slug] = "<resolved_base_ref>"`.
3. **Unified Gate 5 Executive Report and Sequential Landing Plan**:
   - When the final epic in `target_epics` passes Gate 4 🟢, `full_auto_mode.py complete-epic` automatically disarms `full_auto_mode.json` (`disarmed_reason: "gate5_reached"`).
   - The session records `--pending-decision "Review Unified Gate 5 Executive Report and approve landing order" --decision-kind gate_5` and presents:
     1. Per-epic Gate 4 receipt summary (`candidate_sha`, `base_ref`, test & BDD counts, token report);
     2. Explicit topological landing order for Stage 4 (`integrate_branch.py land` on `epic/<prereq_slug>` -> `develop` first, then rebase/land `epic/<child_slug>` -> `develop`);
     3. Top 3 Highest-Risk Findings per epic; and
     4. **`## Autonomous Circuit-Breaker Decisions`** rendered verbatim from `full_auto_decisions.<epic_slug>.jsonl` (listing every trigger, 2–3 evaluated options, Role 2.1's chosen option, rationale, `GAP/RFC` notes, and commit SHA).
4. **Partial Queue Recovery When a Stacked Child Epic Hard-Halts**:
   - If parent epic `A` (`playlist-core`) has already passed Gate 4 🟢 and been recorded in `completed_epics`, and dependent stacked child epic `B` (`album-playback`, branched off `epic/playlist-core`) subsequently triggers any Hard-Halt before Gate 5, `render-report --include-partial-recovery` appends a dedicated **`## Ready-to-Land Completed Epics (Partial Queue Recovery)`** section to the halt report.
   - That section lists every epic in `completed_epics` with its certified Gate 4 `candidate_sha`, `base_ref` (`develop`), worktree path, and its own `Autonomous Circuit-Breaker Decisions`, stating explicitly that Role 1.0 may approve Gate 5 and land `epic/playlist-core` onto `<base_branch>` independently immediately (or resolve `album-playback`'s blocker and land the full chain together).

## Hard-Halt Safety Floor and Error Handling

Even while armed, Full Auto Mode enforces an unbreakable safety floor. Any of the conditions below immediately disarms `full_auto_mode.json` (`disarmed_reason: "<code_name>"`), preserves `completed_epics` and checkpoints, writes `--pending-decision` (including `## Ready-to-Land Completed Epics` whenever `completed_epics` is non-empty), and halts cleanly for Role 1.0:

| Halt Code | Trigger Condition | Action Taken |
|---|---|---|
| `TIER1_CRITICAL_CONFLICT` | Role 2.1 determines a finding contradicts a frozen Tier-1 business requirement or requires editing a read-only `shared-contracts/` symlink with no compliant internal workaround | Disarm, record `--pending-decision --decision-kind blocker`, render Role 2.1's conflict proof + any ready-to-land parent epics, stop |
| `PIVOT_EXHAUSTED_FIX_LOOP` | A normalized `(file_path, symbol_or_category)` key already granted 1 Root-Cause Pivot (`pivot_counts[pivot_key] >= 1`) fails again with `FIX_LOOP`, or `Critical` findings survive the single post-Round-3 Arbiter Convergence Pass | Disarm, record `--pending-decision --decision-kind blocker`, render Top 3 Highest-Risk Findings + prior pivot history + ready-to-land parent epics, stop |
| `TTL_EXPIRED` | `enforce_ttl_or_halt` detects `now >= expires_at` at a stage, wave, gate, or review transition boundary | Disarm (`disarmed_reason: "TTL_EXPIRED"`), write checkpoint, record `--pending-decision --decision-kind blocker` with `/full-auto-on --for <hours>` renewal command and ready-to-land parent epics, stop without falling back mid-flight to unannounced interactive prompts |
| `INFRA_QUOTA_OR_MODEL_STOP` | `dev_config.py quota-check` exits `2`, startup `dispatcher.probe_model` fails (`INITIALIZED`), persona dispatch hits `model_unavailable` / `no_profile`, `run_external_review.py` exits `3` (`REVIEW_PROVIDERS_EXHAUSTED`), Gate 4 hits `3x host_busy`, or `run()` exits non-zero while armed | Disarm via `_halt_with_decision` and top-level `run()` post-exit armed cleanup guard (preserving `completed_epics`, checkpoint event, and `pending_decision.json`), append ready-to-land parent epics, stop |
| `CYCLIC_OR_BROKEN_DAG` | Cyclic task/epic dependency DAG, incomparable multi-parent prerequisite merge conflict (`INCOMPARABLE_PREREQ_CONFLICT`), dirty/diverged base branch (`sync-base` exit `3`), or disk space floor breach (`bootstrap-seed` exit `3`) | Disarm, report exact mechanical blocker + ready-to-land parent epics, stop |

## Skill Family Reconciliation Note

Per `task-observer/references/skill-authoring.md`, `full-auto-on` and `full-auto-off` join `skill-observations/skill-families.md` as opt-in execution-policy companions to `dev-lifecycle-core`:

- **(a) Inherited from `dev-lifecycle-core` siblings**: Five-gate `GATE_LEDGER.md` recording, Four-Persona boundaries (`orchestration-roles.md`), English-only SSOT and `*.vi.md` isolation, 3-round scope-narrowing review funnel, mechanical `check_document.py` / `check_epic_readiness.py` / `audit_epic.py` / `check_bdd_traceability.py` / `@quality_check --profile epic` gates, and Stage 4 human merge/push gate.
- **(b) Added by `full-auto-on` / `full-auto-off`**: Lock-safe `.devtool/state/full_auto_mode.json` state with TTL and auto-disarm; Role 2.1 (`ai_architect_reviewer`) Circuit-Breaker Arbiter protocol with 2–3 option evaluation and `+1` pivot/convergence caps; verbatim `.devtool/state/full_auto_decisions.<epic_slug>.jsonl` Decision Ledger; `--gate 1|2 --by full-auto` ledger stamping; and `--allow-gate4-worktree` stacked multi-epic branching.
- **(c) Deliberately preserved / omitted**: Stage 4 (`finishing-a-development-branch`) is deliberately excluded from autonomous execution so human review at Gate 5 always precedes branch landing onto `develop` and any `git push`.

## Risks, Assumptions, and Dependencies

- **Risk — Over-permissive Role 2.1 arbitration masking real spec drift**: Mitigated by requiring Role 2.1 to cite exact Spec/HLD sections, enforcing `2 <= len(options) <= 3` in `log-decision`, keeping all mechanical test/traceability/Gate 4 checks unbypassable, and surfacing every decision in the Gate 5 Executive Report before merge.
- **Risk — Forgotten armed state leaking into future epics**: Mitigated by binding `target_epics`, enforcing a default `12h` `expires_at` TTL, auto-disarming on Gate 5 or Hard-Halt, and showing `[FULL-AUTO]` in `check-tasks` heartbeats.
- **Risk — Stacked child epic invalidated if Role 1.0 requests adjustments to parent epic at Gate 5**: Explicitly documented in the Unified Gate 5 Report landing order — if parent `epic/A` receives post-Gate-5 fix commits, `integrate_branch.py` lands `epic/A` first and rebases `epic/B` onto updated `develop` with tiered re-verification before landing `epic/B`.
- **Internal Dependencies**: `rules/CRITICAL_RULES.md` (narrow armed exception within `8192`-byte cap), `skills/principal-review/SKILL.md`, `skills/cross-model-review/SKILL.md`, `scripts/resume_context.py`, `scripts/_state_envelope.py` (`update_epic_checkpoint`), `skills/dev-implementation/resources/scripts/sync_task_status.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `bin/d3nexus`, and `skill-observations/skill-families.md`.

## Verification Plan

1. **State & Ledger Unit Suite (`tests/test_full_auto_mode.py`)**:
   - Verify `on`, `bind-epic`, `off`, `status`, shared `.full_auto.lock` `fcntl.flock` atomic persistence across both `full_auto_mode.json` and `full_auto_decisions.<epic_slug>.jsonl`, and `--git-common-dir` resolution from linked epic and pool-slot worktrees.
   - Verify Stage 1 wildcard containment: empty `target_epics` is rejected outside Stage 1 bootstrap (`--gate 1|2 --by full-auto` and `complete-epic` fail until `bind-epic --epic <slug>` binds the concrete slug).
   - Verify `compute_pivot_key` line-shift resilience (`file.py:142` in Round 1 and `file.py:168` inside the same function/symbol or category fallback in Round 2 produce the identical `pivot_key`).
   - Verify concurrent `log-decision` monotonic `FAD-<NN>` allocation (zero duplicate IDs) and atomic temp-file `bind-sha` under `.full_auto.lock`, `complete-epic` auto-disarm when `set(completed_epics) == set(target_epics)`, and `render-report --include-partial-recovery` output when a stacked child epic hard-halts after a parent epic passed Gate 4.
   - Verify `enforce_ttl_or_halt` triggers a clean `TTL_EXPIRED` Hard-Halt (writing checkpoint + `--pending-decision` and preserving `completed_epics`) rather than silently dropping to interactive mode.
   - Verify schema rejection when `decided_by_persona != "ai_architect_reviewer"` or fewer than 2 options are supplied.
2. **Lifecycle Hook & Stacked Prereq Suite (`tests/test_full_auto_lifecycle_hooks.py`)**:
   - Verify Stage 1 Role 2.1 decision logging alignment (direct Role 2.1 session vs dispatched read-only `ai_architect_reviewer` subagent from non-Role-2.1 orchestrator contexts) and `resume_context.py --gate 1|2 --by full-auto` rejection when disarmed or unbound.
   - Verify `sync_task_status.py check-prereqs --allow-gate4-worktree` rejects uncertified or disarmed prerequisites and passes when the prerequisite worktree holds a valid SHA-bound `epic` Gate 4 PASS receipt.
   - Verify `lifecycle_runner.py` dispatches Role 2.1 Arbiter instead of halting on soft Circuit Breakers when armed, persists decisions, enforces `PIVOT_EXHAUSTED_FIX_LOOP` on a line-shifted repeat of the same `(file_path, symbol_or_category)`, surfaces ready-to-land completed parent epics on mid-queue Hard-Halts, and remains 100% unchanged when disarmed.
3. **Skill Quality & Kit Release Gate (`scripts/verify.sh`)**:
   - Run `check_document.py --check-git-ignore --require-toc` on the spec and new skill docs.
   - Run pressure-scenario subagent verification (`writing-skills` RED-GREEN-REFACTOR) on `skills/full-auto-on/SKILL.md` and `skills/full-auto-off/SKILL.md`.
   - Execute `bash scripts/verify.sh` and confirm all static and test sections pass with zero regressions.

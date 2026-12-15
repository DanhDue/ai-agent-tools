# Full Auto Mode: Role 2.1 Arbiter, Stacked Queue & Family Protocol

On-demand protocol companion for [d3nexus:full-auto-on](SKILL.md). Load before resolving any Stage 1/2/3 trade-off, Circuit Breaker, or multi-epic stacked queue transition.

## Table of Contents

- [1. Stage 1 Persona Alignment and Wildcard Slug Containment](#1-stage-1-persona-alignment-and-wildcard-slug-containment)
- [2. Role 2.1 Circuit-Breaker Arbiter Contract and Ledger Persistence](#2-role-21-circuit-breaker-arbiter-contract-and-ledger-persistence)
- [3. Structural pivot_key, +1 Pivot Cap and Post-Round-3 Convergence](#3-structural-pivot_key-1-pivot-cap-and-post-round-3-convergence)
- [4. Stacked Multi-Epic Worktree Recipe and Multi-Parent Base Resolution](#4-stacked-multi-epic-worktree-recipe-and-multi-parent-base-resolution)
- [5. Partial Queue Recovery on Mid-Queue Hard-Halt](#5-partial-queue-recovery-on-mid-queue-hard-halt)
- [6. dev-lifecycle-core Skill Family Reconciliation](#6-dev-lifecycle-core-skill-family-reconciliation)
- [7. Design Critic Outcome and the Gate 2 Stamp](#7-design-critic-outcome-and-the-gate-2-stamp)

## 1. Stage 1 Persona Alignment and Wildcard Slug Containment

1. **Wildcard Bootstrap Containment (`bind-epic`)**:
   - When `/full-auto-on` starts on a raw Stage 1 brief before an epic slug exists, arm with `d3nexus full-auto on --stage1-bootstrap --base <base_branch> --for 12` (`target_epics: []`, `bootstrap_stage1_wildcard: true`).
   - Wildcard state applies strictly inside Stage 1 spec drafting. Stage 2, Stage 3, `complete-epic`, and `resume_context.py --gate 1 --by full-auto` reject an unbound empty `target_epics` list with exit `2`.
   - Immediately upon locking `<topic_slug>`, bind the concrete slug and verify the spec mechanically before stamping Gate 1:
     ```bash
     d3nexus full-auto bind-epic --epic <topic_slug>
     python3 skills/doc_quality_check/resources/scripts/check_document.py --check-git-ignore <spec_path>
     python3 skills/doc_quality_check/resources/scripts/check_document.py --require-toc --require-spec-sections <spec_path>
     python3 scripts/resume_context.py --gate 1 --epic <topic_slug> --by full-auto --approved "[FULL-AUTO] Spec verified"
     ```
2. **Role 2.1 Decision Alignment**:
   - Interactive Stage 1–2 sessions run natively as Role 2.1 (`ai_architect_reviewer`) per [orchestration-roles.md](../dev-lifecycle/references/orchestration-roles.md). Role 2.1 evaluates 2–3 options on Stage 1 architectural or `shared-contracts/` drift trade-offs and logs directly via `d3nexus full-auto log-decision` after `bind-epic`.
   - If Stage 1 is ever entered from a non-Role-2.1 orchestrator or runner context, dispatch a read-only `ai_architect_reviewer` subagent (`python3 scripts/dev_config.py dispatch --persona ai_architect_reviewer --mode read-only ...`) to author the ruling rather than spoofing `decided_by_persona`.
3. **TTL Boundary Enforcement**:
   - Every stage, gate, wave, and review transition MUST invoke `enforce_ttl_or_halt(root, epic_slug)` before branching on `is_full_auto_armed`. Expiry triggers a clean `TTL_EXPIRED` Hard-Halt preserving `completed_epics` and checkpoints rather than silently falling back to interactive prompts.

## 2. Role 2.1 Circuit-Breaker Arbiter Contract and Ledger Persistence

When `d3nexus:full-auto-on` is armed, non-fatal Circuit Breakers (`Debatable`, `Not shown`, compliant `SHARED_CONTRACT_CONFLICT` workarounds + `GAP/RFC` notes, first-occurrence `FIX_LOOP`, and Round-3 `MAX_ROUNDS_CRITICAL_REMAINING`) route strictly to **Role 2.1 (`ai_architect_reviewer`)**:

- **Stage 2 (`/principal-review`)**: `principal-reviser` (Role 2.1) compares 2–3 concrete options against source code and Tier-1 Spec/HLD, logs via `d3nexus full-auto log-decision`, updates HLD/BDD/tasks consistently, runs `check_epic_readiness.py`, and continues convergence unless a Hard-Halt Safety Floor trigger applies.
- **Stage 3 (`/cross-model-review`)**: Role 2.2 Orchestrator dispatches read-only Role 2.1 `fix-planner` (`--mode read-only`). Role 2.1 returns `status: "PLANNED"` (or `"HARD_HALT"` on a Safety Floor conflict) with `autonomous_decisions` (`2 <= len(options) <= 3`, non-empty verbatim `rationale`, `symbol` and/or `category` for structural `pivot_key` normalization) and `plan_markdown`:

```json
{
  "round": 2,
  "status": "PLANNED",
  "halt_criteria": [],
  "autonomous_decisions": [
    {
      "trigger": "FIX_LOOP",
      "reported_location": "src/playlist/queue_reducer.py:142",
      "symbol": "reduce_shuffle_queue",
      "category": "RUNTIME_SAFETY",
      "options": [
        {
          "id": "A",
          "summary": "Clamp cursor index inline inside reducer",
          "tradeoffs": "Smallest diff, repeats Round 1 cursor drift on shuffle toggle"
        },
        {
          "id": "B",
          "summary": "Derive playback cursor from immutable track-ID anchor before index projection",
          "tradeoffs": "Touches 2 functions in queue_reducer.py; eliminates index-drift invariant class"
        }
      ],
      "selected_option": "B",
      "rationale": "Option A repeats Round 1 drift; Option B pivots to immutable track-ID anchoring within Allowed files and frozen Tier-1 Spec.",
      "contract_gap_note": null
    }
  ],
  "plan_markdown": "# Fix Plan Round 2\n\n## Autonomous Circuit-Breaker Decisions\n- Selected Option B (immutable track-ID anchor) over Option A."
}
```

- **Verbatim Ledger Persistence (Role 2.2 -> `.full_auto.lock`)**:
  - Role 2.2 never alters Role 2.1's rationale and never reads `src/`/`tests/`.
  - Persist under the shared exclusive `fcntl.flock` at `<primary_root>/.devtool/state/.full_auto.lock` (resolved via `git rev-parse --git-common-dir`):
    ```bash
    d3nexus full-auto log-decision --epic <epic_slug> --from-json <decision_json>
    ```
  - Write and commit `.devtool/epic/<epic_dir>/fix_plan_round<N>.md` from `plan_markdown`, dispatch Role 2.3 `review-fixer` (`apply-plan`), then stamp the resulting commit SHA:
    ```bash
    d3nexus full-auto bind-sha --epic <epic_slug> --decision-id FAD-01 --commit-sha <fix_sha>
    ```
  - `log-decision` fails closed if `decided_by_persona != "ai_architect_reviewer"`, `len(options)` is not `2` or `3`, `rationale` is empty, or a `FIX_LOOP` record omits both `symbol` and `category`.
- **Back-pressure stop (not Role 2.1's to decide)**: a `BACK_PRESSURE: status=stop` is Role 1.0's to release; Role 2.1 never runs `--release`. To recover from a runner halt `BACK_PRESSURE_STOP`: Role 1.0 finishes an epic of the queue or records the release (`d3nexus back-pressure --epic <epic_slug> --release --confirm-text "<words>"`), re-arms Full Auto Mode, and starts the runner again; the halt has disarmed Full Auto Mode, and no `--reset-stage` is needed because the gate leaves the stage at `implementation` ([project-charter.md](../dev-lifecycle/references/project-charter.md#the-queue-check)).

## 3. Structural pivot_key, +1 Pivot Cap and Post-Round-3 Convergence

1. **Line-Shift-Resilient `pivot_key` (Zero Role 2.2 Source Reads)**:
   - `compute_pivot_key(reported_location, *, symbol=None, category=None)` strips `:line`, `:start-end`, and `#L...` spans purely from strings without touching `src/` or `tests/`.
   - Resolution order for `(file_path, symbol_or_category)`: explicit Role 2.1 `symbol` (or `#symbol` anchor) -> normalized Role 2.1 `category` -> `"<file-scope>"` (non-`FIX_LOOP` only). Example: `src/playlist/queue_reducer.py:142` and shifted `:168` both normalize to `src/playlist/queue_reducer.py::reduce_shuffle_queue`.
2. **`+1` Root-Cause Pivot Cap (`pivot_counts`)**:
   - First `FIX_LOOP` on a `pivot_key` records `pivot_counts[pivot_key] = 1` and instructs Role 2.1 to pivot to a distinct root-cause fix.
   - Any subsequent `FIX_LOOP` on the same `pivot_key` (regardless of line shifts) immediately overrides to `HARD_HALT` (`PIVOT_EXHAUSTED_FIX_LOOP`).
3. **`+1` Post-Round-3 Convergence Pass (`arbiter_extra_round_used`)**:
   - When Round 3 ends with unresolved `Critical` findings (`MAX_ROUNDS_CRITICAL_REMAINING`) and `arbiter_extra_round_used[epic_slug]` is false, consume one extra pass: Role 2.1 Arbiter plan -> Role 2.3 `apply-plan` -> single `--force` Round 4 delta verification -> fresh `gate4-verifier` (`--profile epic`).
   - If any `Critical` finding survives Round 4, immediately trigger `HARD_HALT` (`PIVOT_EXHAUSTED_FIX_LOOP`) with zero Round 5 attempts.

## 4. Stacked Multi-Epic Worktree Recipe and Multi-Parent Base Resolution

For ordered multi-epic queues (`d3nexus full-auto on --epics <slug1>,<slug2>,... --base <base_branch>`):

1. **Topological Order**: Order `target_epics` by `- **Depends on epic**:` metadata in HLDs. Cyclic dependencies halt immediately with `CYCLIC_OR_BROKEN_DAG`.
2. **Stacked Prerequisite Certification (`--allow-gate4-worktree`)**:
   - Independent epics branch from `<base_branch>`.
   - Dependent epics validate unlanded prerequisites before worktree creation:
     ```bash
     python3 skills/dev-implementation/resources/scripts/sync_task_status.py check-prereqs <child_epic_dir> --allow-gate4-worktree
     ```
   - Every prerequisite whose HLD `Status:` is not `Done` must satisfy all four checks: armed state for child epic (non-expired TTL), `.worktrees/<prereq_dir>` on branch `epic/<prereq_slug>` with all tasks `status: "done"` and clean non-bookkeeping tree, and `.worktrees/<prereq_dir>/build/quality/gate4_receipt.json` with `gate4_complete == true`, `status == "PASS"`, `profile == "epic"`, and `repository_sha == HEAD`.
3. **Single- and Multi-Parent Worktree Branching**:
   - Single parent: branch `.worktrees/<child_dir>` off `--base-ref epic/<prereq_slug>` and record the stacked link:
     ```bash
     git worktree add .worktrees/<child_dir> -b epic/<child_slug> epic/<prereq_slug>
     d3nexus full-auto complete-epic --epic <prereq_slug> --stacked-child <child_slug> --stacked-base epic/<prereq_slug>
     ```
   - Diamond / multi-parent prerequisites: `resolve_stacked_base_for_epic` checks pairwise `git merge-base --is-ancestor`. If one certified tip contains all others, select it; otherwise create/update `epic/<child_slug>-base` merging each remaining tip (`git merge --no-edit --no-ff`), halting with `CYCLIC_OR_BROKEN_DAG` (`INCOMPARABLE_PREREQ_CONFLICT`) on any merge conflict.
4. **Unified Gate 5 Report & Auto-Disarm**:
   - Single-invocation `lifecycle_runner.py --epics <slug1,slug2,...> --base <base_branch>` suppresses intermediate per-epic Finish stops.
   - When the final epic passes Gate 4, `complete-epic` auto-disarms (`disarmed_reason: "gate5_reached"`), emitting one Unified Gate 5 Report with per-epic Gate 4 receipts, topological landing order (`epic/<prereq_slug>` -> `<base_branch>`, then rebase/land child), Top 3 findings, and `## Autonomous Circuit-Breaker Decisions`.

## 5. Partial Queue Recovery on Mid-Queue Hard-Halt

If one or more parent epics passed Gate 4 (`completed_epics` non-empty) and a subsequent stacked child epic triggers any Hard-Halt (`TIER1_CRITICAL_CONFLICT`, `PIVOT_EXHAUSTED_FIX_LOOP`, `TTL_EXPIRED`, `INFRA_QUOTA_OR_MODEL_STOP`, `CYCLIC_OR_BROKEN_DAG`, or `DESIGN_CRITIC_OPPOSE`), disarm via shared cleanup and run:

```bash
d3nexus full-auto render-report --include-partial-recovery
```

The halt report MUST include the section below so Role 1.0 can approve Gate 5 and land already-certified parent epics onto `<base_branch>` independently without waiting for the blocked child epic:

```markdown
## Ready-to-Land Completed Epics (Partial Queue Recovery)

- `<parent_slug>`: `candidate_sha=<sha>`, `base_ref=<base_branch>`, worktree `.worktrees/<parent_dir>` — Gate 4 PASS; eligible for immediate independent Gate 5 landing via `d3nexus:finishing-a-development-branch`.
```

## 6. dev-lifecycle-core Skill Family Reconciliation

`d3nexus:full-auto-on` and `d3nexus:full-auto-off` act as opt-in execution-policy companions to the `dev-lifecycle-core` skill family:

- **Inherited from `dev-lifecycle-core`**: Five-gate `GATE_LEDGER.md` recording, Four-Persona boundaries (`orchestration-roles.md`), English SSOT and never reading/listing `*.vi.md` mirrors, 3-round review convergence funnel, mandatory mechanical quality gates (`check_document.py`, `check_epic_readiness.py`, `audit_epic.py`, `check_bdd_traceability.py`, `@quality_check --profile epic`), and human-gated Stage 4 branch landing.
- **Added by `full-auto-on` / `full-auto-off`**: Lock-safe `<primary_root>/.devtool/state/full_auto_mode.json` state with TTL + auto-disarm, Role 2.1 (`ai_architect_reviewer`) Circuit-Breaker Arbiter with 2–3 option evaluation and `+1` pivot/convergence caps, append-only `.devtool/state/full_auto_decisions.<epic_slug>.jsonl` Decision Ledger, `--gate 1|2 --by full-auto` stamping, and `--allow-gate4-worktree` stacked multi-epic branching.
- **Deliberately preserved / omitted**: Stage 4 (`d3nexus:finishing-a-development-branch`) remains strictly human-approved at Gate 5; Full Auto Mode never auto-merges into `<base_branch>` or executes `git push`, and never changes default behavior when disarmed.

## 7. Design Critic Outcome and the Gate 2 Stamp

`lifecycle_runner.py` starts at the Principal Review and never runs Stage 2, so no runner step can start the design pass. The first `--gate 2 --by full-auto` stamp is the enforcement point: it is refused unless an outcome is on record for the design being stamped, that is a `critic_design.json` bound to the current design (the HLD without its Kanban section, plus the BDD suite) or a `DESIGN_CRITIC_MISSING` entry for it. A design edited after its pass needs the pass again; a rewrite of the Kanban section alone does not. A re-stamp of an approved Gate 2 and any `--by developer` stamp are not checked.

| Outcome | Effect |
| :--- | :--- |
| `no-objection` | Continue, no entry. |
| `concerns` | Rule entry `DESIGN_CRITIC_CONCERNS`, continue. |
| No outcome (no eligible provider) | Rule entry `DESIGN_CRITIC_MISSING`, continue. |
| `oppose` with an overrule | Continue, no entry. |
| `oppose` without an overrule | Hard-Halt `DESIGN_CRITIC_OPPOSE`: disarm, checkpoint, `blocker` pending decision; the stamp is refused. |

- **Rule entries** (`full_auto_mode.log_rule_entry`) carry `decided_by_persona: "rule"` and `reported_location` `design@<first 12 characters of the design fingerprint>`; the same trigger and location is logged once.
- **Overrule**: Role 1.0 records it with `run_external_review.py critic-decision --epic-dir <epic_dir> --decision "<words>"`, commits the record and re-arms with `/full-auto-on`.

On tier `client-production`, a `--by full-auto` stamp of Gate 2 is refused when a task of the epic may edit a load-bearing path of `.agents/config/charter.json`, and an invalid charter refuses the stamp on every tier; Role 1.0 stamps Gate 2 for such an epic ([project-charter.md](../dev-lifecycle/references/project-charter.md#tiers)).

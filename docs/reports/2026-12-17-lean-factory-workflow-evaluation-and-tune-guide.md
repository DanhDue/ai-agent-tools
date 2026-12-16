# Lean Factory Workflow Post-Rollout Evaluation and `d3nexus tune` Operator Guide

- **Date**: 2026-12-17
- **Repository**: `ai-agent-tools` (`d3nexus` `v1.46.0` at `main` `405def2e`)
- **Author**: Role 2.1 AI Architect and Reviewer
- **Artefact kind**: Post-Rollout Evaluation Report and Operator Reference (`d3nexus:decision-records`)
- **Audience**: Role 1.0 Human Architect, repository maintainers, and operators across `ai-agent-tools`, `D3Nexus`, `lyrics-sync`, and `nexus`
- **Acceptance**: Role 1.0 can evaluate the quantitative throughput, quota, and verification-integrity gains of the Factory adoption wave (`v1.46.0`) and operate `./bin/d3nexus tune` alongside `d3nexus doctor`, `.devtool/GATE_LEDGER.md`, and `epic_audit.json` to audit ongoing workflow health across all repositories

## Table of Contents

- [1. Question](#1-question)
- [2. Method](#2-method)
- [3. Findings](#3-findings)
  - [3.1 Before vs After Empirical Throughput and Quota Scorecard](#31-before-vs-after-empirical-throughput-and-quota-scorecard)
  - [3.2 Initial Multi-Repository Rollout Baseline Across Four Workspaces](#32-initial-multi-repository-rollout-baseline-across-four-workspaces)
  - [3.3 Role of Project Charter in Selective Velocity and Fail-Closed Safety](#33-role-of-project-charter-in-selective-velocity-and-fail-closed-safety)
- [4. Recommendation and Highlighted `d3nexus tune` Operator Guide](#4-recommendation-and-highlighted-d3nexus-tune-operator-guide)
  - [4.1 Quick-Start CLI Reference for `d3nexus tune`](#41-quick-start-cli-reference-for-d3nexus-tune)
  - [4.2 Decision Flow and Stance Engine](#42-decision-flow-and-stance-engine)
  - [4.3 Field-by-Field Signal Interpretation](#43-field-by-field-signal-interpretation)
  - [4.4 Action Playbook for `TIGHTEN`, `LOOSEN`, and `HOLD`](#44-action-playbook-for-tighten-loosen-and-hold)
  - [4.5 Complementary Measurement Channels](#45-complementary-measurement-channels)
- [5. Confidence](#5-confidence)
- [6. What Would Change This Conclusion](#6-what-would-change-this-conclusion)

## 1. Question

How much measurable improvement in external review quota consumption, stage convergence latency, end-to-end epic lead time, and verification integrity did the Factory workflow hardening wave (`ADR 0002` + `d3nexus v1.46.0`) achieve, and how should Role 1.0 continuously measure and tune this workflow in production using `./bin/d3nexus tune` and its companion diagnostics?

## 2. Method

1. **Ledger lead-time and review-pass extraction (read-only)** from [`.devtool/GATE_LEDGER.md`](../../.devtool/GATE_LEDGER.md) and [`.devtool/PROJECT_LEDGER.md`](../../.devtool/PROJECT_LEDGER.md), comparing two pre-consolidation baseline epics (`design_time_risk_prompts` landed at `34bb796c` and `project_charter_backpressure` landed at `5f2e52ae`) against the two post-consolidation epics (`merged_red_team_review_consolidation` landed at `b125de6d` and `lean_factory_workflow_hardening` landed at `a4b658c6`).
2. **Automated post-merge telemetry runs** via [`scripts/tune_lifecycle.py`](../../scripts/tune_lifecycle.py) (`./bin/d3nexus tune --epics 6 --json` on `ai-agent-tools`, and `./bin/d3nexus tune --repo <path> --epics 5` across `D3Nexus`, `lyrics-sync`, and `nexus`).
3. **Pre-flight operational diagnostics** via [`scripts/doctor.py`](../../scripts/doctor.py) (`./bin/d3nexus doctor`) and [`skills/check-tasks/resources/scripts/check_tasks.py`](../../skills/check-tasks/resources/scripts/check_tasks.py) after scaffolding stack-aware `.agents/config/charter.json` manifests via [`scripts/project_charter.py`](../../scripts/project_charter.py).
4. **Source contract verification** against [`scripts/_task_review_policy.py`](../../scripts/_task_review_policy.py), [`skills/dev-lifecycle/references/project-charter.md`](../../skills/dev-lifecycle/references/project-charter.md), [`ADR 0002`](../adr/0002-fold-critic-into-cross-family-reviews.md), and the [Critic Consolidation and Merged Red-Team Review Spike and A/B Report](2026-12-16-critic-consolidation-and-merged-review-ab-report.md).

## 3. Findings

### 3.1 Before vs After Empirical Throughput and Quota Scorecard

#### Observed Measurements

| Metric | Pre-Consolidation Baseline (`design_time_risk_prompts`, `project_charter_backpressure`) | Post-Factory Workflow (`merged_red_team_review_consolidation`, `lean_factory_workflow_hardening` on `v1.46.0`) | Measured Delta |
|---|---|---|---|
| **External Frontier Review Calls per Epic** | `8 – 10` calls (`3` Design Critic + `3` Principal Review + `2 – 4` Cross-Model Review + `1 – 2` Code Critic) | **`4` calls** (`2` Merged Red-Team Principal Review + `2` Merged Red-Team Cross-Model Review) | **`-50%` to `-60%` external review quota** |
| **Stage 2 Design Convergence (`Gate 2 -> Packaged`)** | `68 – 90+ min` (3 unguided Design Critic `oppose` passes without round memory + `FIX_LOOP` halt requiring manual Role 1.0 override) | **`31 – 37 min`** (`03:56 -> 04:27` on Epic B; `13:04 -> 13:41` on Epic C; 100% autonomous convergence) | **`~2.2x` faster Stage 2 convergence**, `0` manual overrides |
| **Stage 3 Implementation to Full Gate 4 (`Gate 3 -> Gate 4`)** | `9h 13m` (`project_charter_backpressure`) to `12h 50m` (`design_time_risk_prompts`, including duplicate `verify.sh` run under host load) | **`3h 58m`** (`lean_factory_workflow_hardening`) to **`4h 03m`** (`merged_red_team_review_consolidation`) | **`-57%` to `-69%` Stage 3/4 wall-clock duration** |
| **Total Epic Lead Time (`Gate 1 -> Gate 5`)** | `13h – 15h 17m` | **`5h 46m – 7h 20m`** (including Stage 1/2 interactive specification) | **`~2.3x` end-to-end throughput** |
| **Stage 4 Post-Convergence Re-Test Overhead** | `~28 min` redundant Gate 4 re-runs triggered by post-convergence `critic_review.json` / `critic_measurement.md` SHA drift | **`0 s`** (`integrate_branch.py verify-tier --base main` -> `tier: noop`, reusing SHA-bound `gate4_receipt.json`) | **100% elimination of post-Gate-4 re-test waste** |
| **Unbacked `Position: oppose` Rate** | `3/3` (`100%`) locked `oppose` passes during `project_charter_backpressure` Design Critic | **`0.0%`** (`unbacked_oppose_count = 0` across all sampled `ADR 0002` rounds) | **Zero false-`oppose` pipeline halts** |
| **Negative Test Proof (`d3nexus prove-tests`)** | Partial or unmeasured prior to [Verification Integrity](2026-12-13-verification-integrity-rust-proof-measurement.md) | **`100% PROVEN`** (`7/7` tasks on [Epic B](../../.devtool/epic/merged_red_team_review_consolidation/merged_red_team_review_consolidation.md), `6/6` tasks on [Epic C](../../.devtool/epic/lean_factory_workflow_hardening/lean_factory_workflow_hardening.md)) | **Zero tautological tests passing on reverted code** |

#### Implications

- Folding standalone Critic into stateful two-round cross-family Principal and Cross-Model Reviews preserved 100% of cross-module adversarial detection (validated by `round2_new_regressions: 1` catching a real Round 1 fix regression before Gate 4) while cutting external frontier review calls in half and removing post-Gate-4 SHA invalidation completely.
- Isolating `<cwd>/bin` on `PATH` + `D3NEXUS_KIT` (`Obs 2423`), enforcing a `>= 1800 s` external review idle-timeout floor (`Obs 2422`), serializing `TIMING_SENSITIVE_SUITES` at the tail of [`scripts/verify.sh`](../../scripts/verify.sh), and unifying the `.memory.lock -> .envelope.lock` reentrant lock hierarchy (`Obs 2424`) eliminated the mid-run operational halts that previously inflated Stage 3/4 wall-clock times.

### 3.2 Initial Multi-Repository Rollout Baseline Across Four Workspaces

Running `./bin/d3nexus doctor` and `./bin/d3nexus tune --epics 5` across `ai-agent-tools` and the three `client-production` consumer repositories immediately surfaced actionable baseline telemetry in under 2 seconds per repository:

| Repository & Charter Tier | `d3nexus doctor` Verdict | `d3nexus tune --epics 5` Verdict | Live Operational Signal Surfaced Immediately |
|---|---|---|---|
| **`ai-agent-tools`** (`tier=oss`, `main`) | `status=ok` (`5/5` checks passed, `Back-Pressure: ok (0/3)`) | `status=attention`, `stance=TIGHTEN` (`drift_hotspots=0`, `recommendations=1`) | `avg_code_rounds=2.0`, `avg_principal_rounds=2.0`, `unbacked_oppose_rate=0.0`, `1` Round 2 `[NEW_REGRESSION]` caught and resolved prior to Gate 4. |
| **`D3Nexus`** (`tier=client-production`, `develop`) | `status=warn` (`passed=3, warned=2, failed=0`) | `status=ok`, `stance=HOLD` (`drift_hotspots=0`, `27/27` full task reviews) | `7` quality manifests valid; flagged `8` stale `Done` `.devtool/state/*.md` ghost files and dirty `.devtool/GATE_LEDGER.md`. |
| **`lyrics-sync`** (`tier=client-production`, `develop`) | `status=fail` (`passed=3, warned=1, failed=1`) | `status=ok`, `stance=HOLD` (`drift_hotspots=0`, `41/41` full task reviews) | **Caught genuine WIP back-pressure saturation (`3/3` Gate-4-approved epics awaiting Stage 4 finish)** before another Stage 3 wave could open, plus `4` stale `Done` state files. |
| **`nexus`** (`tier=client-production`, `develop`) | `status=warn` (`passed=4, warned=1, failed=0`) | `status=attention`, `stance=TIGHTEN` (**`drift_hotspots=7`**, `25/25` full task reviews) | **Caught 7 Comprehension Drift hotspots** (`features/practice/lib/practice_session_*.dart` and `packages/learning_client/lib/**` modified across `3` consecutive epics with `0` `docs/` or `README.md` updates). |

### 3.3 Role of Project Charter in Selective Velocity and Fail-Closed Safety

The repository charter ([`.agents/config/charter.json`](../../.agents/config/charter.json), governed by [`project-charter.md`](../../skills/dev-lifecycle/references/project-charter.md)) acts as the risk-routing backbone of the Lean Factory workflow:

1. **Selective `task-reviewer` Acceleration (`load_bearing_paths` + `R10`)**: Low-risk leaf tasks (`<= 2` non-test production modules, no `security`/`architecture`/`concurrency`/`contract` labels, no deviations) skip cold-diff subagent review under `review_tier: "standard"` or `"skip"`, whereas any task touching `load_bearing_paths` is mechanically forced to `review_tier: "full"` by readiness rule `R10`.
2. **Fail-Closed Cross-Family Review Independence (`ADR 0002`)**: Epics modifying `load_bearing_paths` must be reviewed by a model family distinct from the author/programmer family; if all cross-family candidates are out of quota, `run_external_review.py` halts fail-closed (`exit 3`) rather than silently falling back to a same-family confirmation pass.
3. **WIP Queue Back-Pressure (`max_epics_awaiting_finish`)**: Prevents unmerged Gate-4-approved branches from piling up; on `tier: "client-production"`, reaching `3/3` awaiting epics triggers a hard `BACK_PRESSURE: status=stop` (`exit 2`) until Role 1.0 lands an awaiting epic or records an explicit `--release`.
4. **Human Gate 2 Guard on Production Core Paths**: On `tier: "client-production"`, `--gate 2 --by full-auto` is refused whenever an epic touches `load_bearing_paths`, guaranteeing human architectural sign-off before core schemas, migrations, or build gates are modified.
5. **Behaviour-Bearing Docs & Gate 5 Focus**: Files matching `behaviour_doc_paths` (`AGENTS.md`, `skills/**/*.md`, `rules/**/*.md`) are treated as executable production surface, and `audit_epic.py` isolates modified `load_bearing_paths` under `HUMAN_READ_REQUIRED` at Gate 5 for line-by-line human inspection.

---

## 4. Recommendation and Highlighted `d3nexus tune` Operator Guide

Adopt a lightweight **two-command operational cadence** across `ai-agent-tools`, `D3Nexus`, `lyrics-sync`, and `nexus`: run **`d3nexus doctor`** (`< 2 s`) before opening a new epic, and run **`d3nexus tune --epics 5`** (`< 1 s`) after every **3 to 5 merged epics** to verify workflow efficiency, catch documentation drift early, and calibrate `review_tier` usage with zero daemon overhead.

> [!IMPORTANT]
> **Highlighted Operator Guide — `d3nexus tune` ([`scripts/tune_lifecycle.py`](../../scripts/tune_lifecycle.py))**
> `d3nexus tune` is a **100% read-only, zero-API-cost** post-merge advisor. It reads `.devtool/PROJECT_LEDGER.md`, `git log`, archived/active task frontmatter, and `ADR 0002` review records (`principal_review.md`, `review_results.md`), skips `*.vi.md` mirrors unconditionally, never acquires exclusive locks or mutates repository state, and always exits `0` on valid invocations (`status=ok` or `status=attention`) or `2` on invalid CLI arguments.

### 4.1 Quick-Start CLI Reference for `d3nexus tune`

```bash
# 1. Standard post-merge check on the current repository (analyzes up to 10 recent epics by default)
./bin/d3nexus tune

# 2. Recommended sprint cadence check across the 5 most recent epics of a consumer repository
./bin/d3nexus tune --repo /Users/danhdueexoictif/AllProjects/D3Nexus --epics 5
./bin/d3nexus tune --repo /Users/danhdueexoictif/AllProjects/lyrics-sync --epics 5
./bin/d3nexus tune --repo /Users/danhdueexoictif/AllProjects/nexus --epics 5

# 3. Tighten Comprehension Drift sensitivity (flag production files changed in >= 2 epics without doc updates)
./bin/d3nexus tune --repo /Users/danhdueexoictif/AllProjects/nexus --epics 5 --drift-threshold 2

# 4. Emit machine-readable JSON for monthly trend snapshots or CI dashboards
./bin/d3nexus tune --repo /Users/danhdueexoictif/AllProjects/ai-agent-tools --epics 6 --json
```

| CLI Flag | Default | Validation Rule | Purpose |
|---|---|---|---|
| `--repo <path>` | `.` (current directory) | Must be an existing directory (`exit 2` otherwise) | Target git repository root to inspect |
| `--epics <int>` | `10` | Integer `>= 1` (`exit 2` otherwise) | Sliding window of recent completed epics from `.devtool/PROJECT_LEDGER.md` (with merge-commit fallback `Merge epic/<slug>`) |
| `--drift-threshold <int>` | `3` | Integer `>= 1` (`exit 2` otherwise) | Minimum distinct epics modifying a production file with `0` documentation updates required to flag a Comprehension Drift hotspot |
| `--json` | `false` (Markdown report) | Boolean switch | Output structured JSON (`status`, `stance`, `drift_hotspots`, `review_telemetry`, `task_reviewer`, `recommendations`, `summary`) |

### 4.2 Decision Flow and Stance Engine

```mermaid
flowchart TD
    START["Run d3nexus tune --epics 5"] --> DISCOVER["Discover recent epics from PROJECT_LEDGER.md or Merge epic/ commits"]
    DISCOVER --> SCAN["Scan 3 signals in parallel (read-only, skip *.vi.md)"]
    SCAN --> S1["1. Comprehension Drift (production files vs README.md and docs/**)"]
    SCAN --> S2["2. ADR 0002 Review Telemetry (principal_review.md and review_results.md)"]
    SCAN --> S3["3. Task-Reviewer Signal (task_*.md review_tier and observations)"]
    S1 --> EVAL{"Any drift_hotspots >= threshold OR unbacked_oppose_rate > 20% OR round2_new_regressions > 0?"}
    S2 --> EVAL
    S3 --> EVAL
    EVAL -->|"Yes"| TIGHTEN["Stance: TIGHTEN (status=attention)"]
    EVAL -->|"No"| LOOSEN_CHK{"epics >= 3, sampled >= 2, avg_code_rounds <= 2.0, 0 regressions, 0 unbacked opposes, tasks >= 4, full_review_ratio >= 75%?"}
    LOOSEN_CHK -->|"Yes"| LOOSEN["Stance: LOOSEN (status=ok) — use standard/skip tier on low-risk leaf tasks"]
    LOOSEN_CHK -->|"No"| HOLD["Stance: HOLD (status=ok) — all thresholds within target bounds"]
```

### 4.3 Field-by-Field Signal Interpretation

#### 1. Comprehension Drift (`drift_hotspots`)
- **What it measures**: Counts how many distinct recent epics modified each non-test production file (`project_charter.is_production_path`, respecting the repository's `.agents/config/charter.json`) versus how many of those epics updated canonical documentation (`README.md` or `docs/**`, excluding ephemeral `docs/superpowers/**` specs/plans and `.devtool/**`).
- **When it triggers**: `epics_touched >= --drift-threshold` (default `3`) **and** `doc_updates == 0`.
- **Why it matters**: Catches "silent architecture drift" where core modules (such as `practice_session_bloc.dart` and `d3n_rust_bindings.dart` in `nexus`) evolve rapidly across multiple epics while onboarding/architecture docs remain frozen, causing future AI sessions and developers to plan against outdated mental models.

#### 2. ADR 0002 Review Telemetry (`review_telemetry`)
- **`epics_sampled` & `principal_epics_sampled`**: Number of analyzed epics carrying post-`ADR 0002` `review_results.md` / `principal_review.md` artefacts with explicit `- **Position**:` metadata.
- **`avg_code_rounds` & `avg_principal_rounds`**: Mean completed rounds per epic. **Target**: **`<= 2.0`** under the hard 2-round convergence cap.
- **`unbacked_oppose_count` & `unbacked_oppose_rate`**: Rounds emitting `Position: oppose` with **`0` `[Critical]` findings**. **Target**: **`<= 0.20` (`20%`)**. Values above `20%` indicate adversarial prompt over-triggering (alert fatigue).
- **`round2_new_regressions`**: Count of `[NEW_REGRESSION]` markers detected in Round 2+ of Cross-Model Review. Non-zero values prove Round 2's Shared-State Symmetry check caught a defect introduced by a Round 1 fix, while signaling that Round 1 fixers need tighter blast-radius discipline.

#### 3. Task-Reviewer Signal (`task_reviewer`)
- **`total_tasks` & `full_review_tasks` (`full_review_ratio`)**: Ratio of Kanban tasks configured with `review_tier: "full"` across analyzed epics.
- **`non_blocking_observations`**: Total advisory observation bullets logged inside `## Review Observations (Non-Blocking)` across task files. High observation counts paired with `100%` `full_review_ratio` and clean 2-round convergence indicate over-reviewing of low-risk leaf tasks.

> [!TIP]
> **How `review_tier` interacts with `d3nexus tune` ([`scripts/_task_review_policy.py`](../../scripts/_task_review_policy.py))**
> Kanban task YAML frontmatter accepts three tiers:
> - `review_tier: "full"` — Always dispatches Role 2.1 `task-reviewer` (mandatory via `R10` whenever `Allowed files` touches `charter.json` `load_bearing_paths`).
> - `review_tier: "standard"` *(default)* — Dynamically dispatches `task-reviewer` **only** if the task carries a high-risk label (`security`, `architecture`, `concurrency`, `contract`), reports any `deviations_from_task`, or modifies **`> 2` non-test production modules**; otherwise skips `task-reviewer` automatically.
> - `review_tier: "skip"` — Explicitly skips `task-reviewer` on isolated leaf tasks (unless the implementer reports a non-empty `deviations_from_task`, which always escalates back to review).

### 4.4 Action Playbook for `TIGHTEN`, `LOOSEN`, and `HOLD`

| `d3nexus tune` Output Line | Meaning | Concrete Operator / Architect Action |
|---|---|---|
| `[HOLD] All monitored thresholds are within target bounds` (`status=ok`) | Drift, review rounds, oppose calibration, and task-review ratio are balanced. | Keep current `.agents/config/charter.json` and review settings unchanged. |
| `[TIGHTEN] comprehension_drift: <path> changed in <N> epics with 0 docs/README updates` (`status=attention`) | Production code has outpaced canonical documentation across `>= N` epics. | Update `docs/` or `README.md` for the flagged module in the next epic (or run a brief doc sync), and consider adding critical contracts to `load_bearing_paths` if changes are architectural. |
| `[TIGHTEN] round2_new_regressions: <N> Round 2+ [NEW_REGRESSION] finding(s) detected` (`status=attention`) | Round 1 fixes introduced cross-file/sibling regressions that Round 2 had to catch. | Require `review-fixer` (`apply-plan` via Role 2.1 `fix-planner`) on multi-module Round 1 fixes, and inspect whether the affected module belongs in `charter.json` `load_bearing_paths`. |
| `[TIGHTEN] unbacked_oppose_rate: unbacked_oppose_rate is <X%> ... exceeding 20% threshold` (`status=attention`) | External reviewers are emitting `Position: oppose` without `[Critical]` evidence (`Refutation Trigger #2`). | Inspect `review_results.md` / `principal_review.md` for the offending provider/model in `dev_config.py review` and recalibrate Phase A wording or provider priority. |
| `[LOOSEN] task_review_tier: <M>/<N> tasks (<X%>) used full review across <K> clean sampled epics ... consider standard tier for low-risk tasks` (`status=ok`) | `>= 75%` of tasks ran `review_tier: "full"` despite `<= 2.0` code rounds, `0` regressions, and `0` unbacked opposes. | In Stage 2 (`dev-designer`), assign `review_tier: "standard"` (or `"skip"`) to non-load-bearing leaf tasks touching `<= 2` production files to reclaim 30–50% of Stage 3 subagent review quota. |

### 4.5 Complementary Measurement Channels

Pair `d3nexus tune` with three zero-cost built-in artefacts for full 360-degree visibility:

1. **Pre-Flight Readiness & WIP Queue Health (`./bin/d3nexus doctor --repo <path>`)**: Run before every epic to verify `charter`, `quality_manifests`, `workspace_hygiene` (orphan worktrees and stale `Done` state ghosts), `base_branch` (`Back-Pressure: ok|warn|stop`), and cached SQLite `5H`/`7D` quota (`--live-quota` optional).
2. **Stage-by-Stage Lead Time (`.devtool/GATE_LEDGER.md`)**: Compare UTC timestamps across `Gate 2 -> Gate 3` (Stage 2 review & packaging speed), `Gate 3 -> Gate 4` (Stage 3 autonomous execution + Cross-Model Review speed), and `Gate 4 -> Gate 5` (Stage 4 sign-off & `verify-tier: noop` landing speed).
3. **Verification Integrity (`build/quality/epic_audit.json` & `gate4_receipt.json`)**: Confirm `NEGATIVE_PROOF: status=PASS` (`100%` of production-modifying tasks `PROVEN` by `d3nexus prove-tests`), `BDD` scenario traceability (`100%`), and `load_bearing` audit isolation under `HUMAN_READ_REQUIRED`.

## 5. Confidence

**High** for `ai-agent-tools` workflow latency, external review quota reduction (`-50%` to `-60%`), post-Gate-4 SHA stability (`0 s` `verify-tier: noop` reuse), and deterministic detection by `d3nexus doctor` and `d3nexus tune`, backed by end-to-end production telemetry across six epics (`258/258` verification suites green on `v1.46.0`) and immediate live defect/drift discovery on `lyrics-sync` (`3/3` back-pressure stop) and `nexus` (`7` Comprehension Drift hotspots).

**Medium-High** for exact `task-reviewer` quota savings on `D3Nexus`, `lyrics-sync`, and `nexus`: all three consumer repositories currently have `full_review_ratio = 1.0` (`27/27`, `41/41`, and `25/25` historical tasks) and `epics_sampled = 0` under `ADR 0002` because their `.agents/config/charter.json` manifests and `v1.46.0` plugin sync were rolled out today (`2026-12-17`). Their post-rollout `ADR 0002` and selective `review_tier: "standard"` savings will populate automatically over their next 2 to 5 landed epics.

## 6. What Would Change This Conclusion

Following the empirical falsifiability contract in [Section 6 of the Spike and A/B Report](2026-12-16-critic-consolidation-and-merged-review-ab-report.md#6-what-would-change-this-conclusion), any of the following observations across the **next 5 epics** on `client-production` repositories (`D3Nexus`, `lyrics-sync`, `nexus`) would trigger a targeted adjustment:

1. **Post-Round-2 cross-module defect escape on load-bearing changes**: If `>= 1` `Critical` or data-corrupting `Important` cross-module regression introduced by a Round 1 fix escapes Round 2's Shared-State Symmetry Rule and ships past Gate 5, re-enable a single automatic post-convergence read-only full-diff sweep (appending directly into `review_results.md` without creating a separate `critic_review.json` commit) exclusively for `client-production` and `load-bearing-path` epics.
2. **Sustained false-`oppose` alert fatigue (`unbacked_oppose_rate > 20%` in `d3nexus tune`)**: If `d3nexus tune --epics 5` emits `[TIGHTEN] unbacked_oppose_rate` across `>= 2` repositories, tighten Phase A Red-Team prompt calibration in `principal-review-prompt.md` and `external-review-prompt.md` so `Position: oppose` is reserved strictly for defects backed by at least one `[Critical]` finding row.
3. **Cross-family quota starvation blocking load-bearing delivery (`> 30%` `EXIT_CANDIDATES_EXHAUSTED` rate)**: If `exit 3` halts on `load_bearing_paths` occur on `> 30%` of review runs due to simultaneous cross-family quota depletion, add a secondary non-design-family CLI/profile slot to `review.provider_priority` before considering any relaxation of the fail-closed cross-family rule.
4. **Selective `task-reviewer` escape on `review_tier: "standard"`**: If tasks skipped under `review_tier: "standard"` (`<= 2` production files) account for `> 25%` of Round 1 `[Critical]` or `[Important]` Cross-Model Review findings across 5 consecutive consumer epics, lower `_task_review_policy.py`'s `standard` auto-skip threshold from `<= 2` production modules to `<= 1` production module.

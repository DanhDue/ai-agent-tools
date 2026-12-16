# Lean Factory Workflow Hardening and Operational Tooling Design Specification

- **Date**: 2026-12-16
- **Epic**: `lean_factory_workflow_hardening`
- **Repository**: `ai-agent-tools` (`d3nexus`)
- **PIC**: trananh
- **Status**: Approved (Gate 1)
- **Depends on epic**: `merged_red_team_review_consolidation` (Done, merged at `c3e1a1b8`)
- **Related Observations**: `2391`, `2392`, `2402`, `2418`, `2422`, `2423`, `2424`
- **Architecture Context**: [ADR 0002](../../../docs/adr/0002-fold-critic-into-cross-family-reviews.md) and [Critic Consolidation Spike Report](../../../docs/reports/2026-12-16-critic-consolidation-and-merged-review-ab-report.md)

## Table of Contents

- [1. Problem Statement and Goals](#1-problem-statement-and-goals)
- [2. Architecture and Component Contracts](#2-architecture-and-component-contracts)
  - [2.1 Unified Task-Reviewer Trigger Policy](#21-unified-task-reviewer-trigger-policy)
  - [2.2 Runner Supervision, Worktree PATH Isolation, and Local Release Sync](#22-runner-supervision-worktree-path-isolation-and-local-release-sync)
  - [2.3 Quota Reset Telemetry, Charter Scaffolder, and Check-Tasks Badge](#23-quota-reset-telemetry-charter-scaffolder-and-check-tasks-badge)
  - [2.4 Pre-Flight Health Command (d3nexus doctor)](#24-pre-flight-health-command-d3nexus-doctor)
  - [2.5 Post-Merge Drift and Threshold Advisor (d3nexus tune)](#25-post-merge-drift-and-threshold-advisor-d3nexus-tune)
  - [2.6 Documentation Synchronization and Section 51 Suite Registration](#26-documentation-synchronization-and-section-51-suite-registration)
- [3. Data Flow and Error-Handling Invariants](#3-data-flow-and-error-handling-invariants)
- [4. Testing Strategy and Acceptance Criteria](#4-testing-strategy-and-acceptance-criteria)
- [5. Risks, Dependencies, and Rollout Sequence](#5-risks-dependencies-and-rollout-sequence)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## 1. Problem Statement and Goals

Following the completion of the three core Factory-adoption epics (`verification_integrity`, `design_time_risk_prompts`, `project_charter_backpressure`) and the two consolidation epics (`verification_and_ledger_hardening` and `merged_red_team_review_consolidation`), seven operational gaps remain between the implemented kit and a lean, high-throughput workflow across consumer repositories:

1. **Redundant `task-reviewer` dispatches and trigger drift (`Obs 2392`)**: The selective `task-reviewer` rule is stated differently across `dev-designer` (six labels), [`lifecycle_runner.py`](../../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py) (four labels), and [`resume_context.py`](../../../scripts/resume_context.py) (`review_tier` summary enum). In addition, [`check_task_contract.py`](../../../skills/dev-implementation/resources/scripts/check_task_contract.py) does not validate `review_tier` frontmatter values, and the `> 2` non-test module counter treats ordinary `.md` documentation files outside `behaviour_doc_paths` as production modules, triggering unnecessary LLM review passes.
2. **Buffered external-review watchdog kills (`Obs 2422`)**: [`lifecycle_runner.py`](../../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py) defaults `--idle-timeout` to `600 s` while `run_external_review.py` buffers external CLI stdout under an `1800 s` wall-clock timeout, causing false `REVIEW_EXECUTION_FAILED` interruptions at 10 minutes; invoking `--epics` without caller-supplied `PYTHONPATH` can also miss `skills/dev-implementation/resources/scripts`.
3. **Installed-plugin `PATH` skew inside kit worktrees (`Obs 2423`)**: Dispatched workers and `gate4-verifier` sessions inside `.worktrees/<epic>` of `ai-agent-tools` resolve `d3nexus prove-tests` via global `PATH` to an older installed plugin instead of `<worktree>/bin/d3nexus`, causing `code_tree_sha` skew when metadata classification changes.
4. **Parent-checkout ledger dirtiness on `--complete --workspace-root` (`Obs 2424`)**: In [`resume_context.py`](../../../scripts/resume_context.py), passing `--workspace-root <linked_worktree>` alongside `--complete` sets `wt_for_complete = None`, writing tracked `.devtool/PROJECT_LEDGER.md` and `docs/superpowers/*` mutations to the primary parent checkout instead of the linked worktree.
5. **Local release safety (`scripts/release.sh`)**: [`scripts/release.sh`](../../../scripts/release.sh) runs `git add -A` (risking unintended commits of local IDE bookkeeping edits) and unconditionally executes `git push origin main` before refreshing local plugin clones from `origin/main`, preventing safe local-only machine synchronization.
6. **Missing quota-reset planning data (`Obs 2418`) and consumer charter onboarding**: [`dev_config.py`](../../../scripts/dev_config.py) `quota-check` omits 5-hour and weekly reset timestamps already parsed by `agy_quota.py`, [`project_charter.py`](../../../scripts/project_charter.py) has no stack-aware scaffolder (`d3nexus charter init`), and [`check_tasks.py`](../../../skills/check-tasks/resources/scripts/check_tasks.py) does not surface repository charter `tier` or `back-pressure` status.
7. **Missing fast pre-flight (`d3nexus doctor`, `Obs 2402`) and post-merge feedback loop (`d3nexus tune`)**: Developers lack a sub-2-second pre-flight command to detect broken quality manifests, stale `.devtool/state/*.md` ghosts, or dirty/broken base branches before Stage 3, as well as a read-only post-merge analyzer for Comprehension Drift and [ADR 0002](../../../docs/adr/0002-fold-critic-into-cross-family-reviews.md) Round-2 / `oppose` telemetry.

**Goal**: Deliver a zero-ceremony-overhead hardening and Factory P2 CLI suite for `d3nexus` `v1.46.0` — speeding up Stage 3 execution, eliminating runner/worktree friction, enabling `--local-only` plugin synchronization, and adding on-demand `d3nexus charter`, `d3nexus doctor`, and `d3nexus tune` commands so `D3Nexus`, `lyrics-sync`, and `nexus` can adopt validated project charters immediately.

## 2. Architecture and Component Contracts

```mermaid
flowchart TD
    subgraph Stage3["Zero-Overhead Stage 3 & Stage 4 Hardening"]
        TRP["_task_review_policy.py: needs_task_review + review_tier validation"]
        RUN["lifecycle_runner.py & dev_config.py: >=1800s review idle floor + worktree bin PATH"]
        RC["resume_context.py & release.sh: linked-worktree --complete + --local-only sync"]
    end

    subgraph OnDemandCLI["On-Demand Factory Operational CLIs (< 2s, 0 Extra Gates)"]
        CH["d3nexus charter init: stack-aware charter.json scaffolder + check-tasks badge"]
        DOC["d3nexus doctor: charter, quality JSON, state ghosts, base branch, quota resets"]
        TUN["d3nexus tune: read-only comprehension drift + ADR 0002 & task-reviewer telemetry"]
    end

    TRP --> RUN
    RUN --> RC
    CH --> DOC
    DOC --> TUN
```

### 2.1 Unified Task-Reviewer Trigger Policy

- **Targets**: `skills/dev-implementation/resources/scripts/_task_review_policy.py` (new shared stdlib module), [`skills/dev-implementation/resources/scripts/check_task_contract.py`](../../../skills/dev-implementation/resources/scripts/check_task_contract.py), [`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`](../../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py), [`scripts/resume_context.py`](../../../scripts/resume_context.py), `skills/dev-designer/SKILL.md`, and `skills/dev-lifecycle/references/orchestration-roles.md`.
- **Contract**:
  - Define canonical constants and helper in `_task_review_policy.py`:
    - `ALLOWED_REVIEW_TIERS: tuple[str, ...] = ("full", "standard", "skip")` (default `"standard"` when omitted in frontmatter).
    - `HIGH_RISK_LABELS: frozenset[str] = frozenset({"security", "architecture", "concurrency", "contract"})`.
    - `count_non_test_production_modules(changed_paths, *, charter, is_test) -> list[str]`: delegates to `project_charter.is_production_path` so `.devtool/**`, `*.vi.md`, test files, and ordinary `.md`/`.rst`/`.txt` documentation outside `charter.behaviour_doc_paths` never inflate the module count.
    - `needs_task_review(*, review_tier, labels, changed_paths, deviations_from_task=(), charter=None, is_test=...) -> bool`: returns `True` iff `review_tier == "full"`, `bool(set(labels) & HIGH_RISK_LABELS)`, `bool(deviations_from_task)`, or `len(count_non_test_production_modules(...)) > 2` (note: explicit `review_tier == "skip"` skips routine count/label triggers unless `deviations_from_task` is non-empty, while `R10` continues requiring `review_tier: "full"` on load-bearing tasks).
  - `check_task_contract.py` validates `review_tier` when present in task frontmatter, reporting a deterministic contract problem if its value is outside `ALLOWED_REVIEW_TIERS`.
  - Synchronize `dev-designer/SKILL.md`, `resume_context.py` (`task-implementer` brief JSON contract), `orchestration-roles.md`, and `lifecycle_runner.py` to import or cite this single definition.

### 2.2 Runner Supervision, Worktree PATH Isolation, and Local Release Sync

- **Targets**: [`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`](../../../skills/dev-lifecycle/resources/scripts/lifecycle_runner.py), [`scripts/dev_config.py`](../../../scripts/dev_config.py), [`scripts/agy_dispatch.py`](../../../scripts/agy_dispatch.py), [`scripts/resume_context.py`](../../../scripts/resume_context.py), and [`scripts/release.sh`](../../../scripts/release.sh).
- **Contract**:
  - **External review idle-timeout & `sys.path` (`Obs 2422`)**:
    - At module import in `lifecycle_runner.py`, ensure `skills/dev-implementation/resources/scripts` and `scripts` are prepended to `sys.path` if absent so `--epics` queue initialization never raises `ModuleNotFoundError: No module named 'sync_task_status'`.
    - When `lifecycle_runner.py` executes `run_external_review.py run`, compute `effective_idle_timeout = max(configured_idle_timeout, review_timeout_seconds)` (defaulting `review_timeout_seconds` to `1800.0` when `configured_idle_timeout` is not `None`), preventing 600-second idle kills while an external reviewer CLI buffers output.
  - **Worktree `bin/d3nexus` `PATH` isolation (`Obs 2423`)**:
    - Whenever `dev_config.py dispatch` (or `agy_dispatch.py`) and `lifecycle_runner.py` spawn a child command with `cwd` set to a directory containing `<cwd>/bin/d3nexus`, automatically prepend `<cwd>/bin` to `PATH` and set `D3NEXUS_KIT=<cwd>` in the child environment.
    - Update `resume_context.py` (`gate4-verifier` and `stage4-integrator` briefs) to invoke `./bin/d3nexus` when present in the active worktree (falling back to `d3nexus` on `PATH` for external consumer repositories).
  - **Linked-worktree `--complete` targeting (`Obs 2424`)**:
    - In `resume_context.py`, resolve `wt_for_complete` to the target linked non-slot worktree whenever either `Path.cwd()` OR `--workspace-root` points inside a linked git worktree (`_is_linked_non_slot_worktree(candidate_wt, primary_root)`), ensuring tracked `.devtool/PROJECT_LEDGER.md` and `docs/superpowers/{plans,specs}/*` mutations write to the active linked worktree rather than dirtying the parent checkout.
  - **Safe `--local-only` release sync (`scripts/release.sh`)**:
    - Add `--local-only` flag support (`scripts/release.sh [VERSION] [--local-only]`).
    - Replace `git add -A` with explicit path staging of release artefacts only (`plugin.json`, `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `.codex-plugin/plugin.json`, `CHANGELOG.md`, and `RELEASE_NOTES.md` when modified), refusing to clobber or stage unrelated dirty files (such as `.vscode/settings.json` or dashboard HTML).
    - Under `--local-only`, skip `git push` entirely and synchronize local Antigravity (`~/.gemini/config/plugins/d3nexus` and `antigravity_homes/*/.gemini/config/plugins/d3nexus`), Codex marketplace clones, and Kiro CLI installations directly from the local repository checkout (`git -C <target> fetch <local_repo_root> main && git -C <target> reset --hard FETCH_HEAD`).

### 2.3 Quota Reset Telemetry, Charter Scaffolder, and Check-Tasks Badge

- **Targets**: [`scripts/dev_config.py`](../../../scripts/dev_config.py), [`scripts/resume_context.py`](../../../scripts/resume_context.py), [`scripts/project_charter.py`](../../../scripts/project_charter.py), [`bin/d3nexus`](../../../bin/d3nexus), and [`skills/check-tasks/resources/scripts/check_tasks.py`](../../../skills/check-tasks/resources/scripts/check_tasks.py).
- **Contract**:
  - **Quota reset countdowns & gate snapshots (`Obs 2418`)**:
    - Extend `dev_config.py quota-check` to extract `reset_5h` and `reset_weekly` timestamps/countdowns when present in provider/pool payloads (formatting compact human-readable `resets: 5H=<countdown>, 7D=<ISO-or-countdown>` suffixes in text mode and adding `"resets": {"5h": ..., "7d": ...}` per persona entry in `--json` mode while keeping all existing JSON keys intact).
    - When `resume_context.py` records `--gate <1..5>` or `--checkpoint`, capture a best-effort non-blocking cached quota summary (`quota_snapshot`, read from local SQLite/cache without network blocking, `< 50 ms`) into `.devtool/state/<epic>.heartbeat.json` so per-stage quota burn is observable across gates.
  - **Charter CLI & stack-aware scaffolder (`d3nexus charter`)**:
    - Register `"charter": "scripts/project_charter.py"` in [`bin/d3nexus`](../../../bin/d3nexus) and add a `main()` CLI to `scripts/project_charter.py` supporting:
      - `d3nexus charter show [--repo <path>] [--json]`
      - `d3nexus charter validate [--repo <path>]`
      - `d3nexus charter init [--repo <path>] [--tier <tier>] [--max-awaiting <int>] [--force] [--dry-run]`
    - `charter init` inspects tracked/existing top-level paths in `--repo` (defaulting `--tier` to `"client-production"` for application repos and `"oss"` when `plugin.json` is present) and emits candidate `load_bearing_paths` and `behaviour_doc_paths` filtered strictly to patterns matching at least one existing file in `--repo` (preventing `R10` unmatched-glob warnings out of the box), covering:
      - Shared governance/contracts: `shared-contracts/**`, `.agents/quality/**`, `migrations/**`, `alembic/**`, `infra/**`.
      - Rust/Web (`D3Nexus` shape): `Cargo.toml`, `crates/*/Cargo.toml`, `apps/*/package.json`.
      - Python (`lyrics-sync` shape): `pyproject.toml`, `alembic.ini`, `docker-compose*.yml`.
      - Flutter/Mobile (`nexus` shape): `pubspec.yaml`, `packages/native_security/**`, `android/app/build.gradle*`, `ios/Runner/Info.plist`.
      - Kit/Skills (`ai-agent-tools` shape): `rules/**`, `skills/**/*.md`, `scripts/verify.sh`, `plugin.json`.
    - Refuses to overwrite an existing `.agents/config/charter.json` unless `--force` is passed (exit `2`), and validates generated JSON through `parse_charter()` before writing.
  - **`check-tasks` Charter & Back-Pressure display**:
    - In `skills/check-tasks/resources/scripts/check_tasks.py`, enrich the single-repo detail card and `/api/tasks` JSON payload with `charter_tier` (`tier` or `"none"`) and `back_pressure` (`status`, `awaiting`, `limit`) computed via `project_charter.load_charter` and `back_pressure.evaluate_back_pressure`.

### 2.4 Pre-Flight Health Command (d3nexus doctor)

- **Targets**: `scripts/doctor.py` (new stdlib CLI), [`bin/d3nexus`](../../../bin/d3nexus) (`"doctor": "scripts/doctor.py"`).
- **Contract**:
  - `d3nexus doctor [--repo <path>] [--base <ref>] [--json]` runs five deterministic local checks in `< 2 s` (zero full test-suite or network-heavy LLM invocations):
    1. `charter`: validates `.agents/config/charter.json` via `project_charter.load_charter` (`ok` when valid, `warn` when absent, `fail` on `CharterError`), plus reports any glob matching zero tracked files (`warn`).
    2. `quality_manifests`: inspects `.agents/quality/*.json` when present — verifies valid JSON objects, required provider schema keys, and scans command strings for unresolved template placeholders (`TODO`, `TBD`, `<YOUR_`, `CHANGEME`) (`fail` on invalid JSON/placeholder, `warn` when `.agents/quality/` is absent).
    3. `workspace_hygiene`: detects unregistered/orphan directories under `.worktrees/` and stale `.devtool/state/<slug>.md` active state files whose corresponding `.devtool/epic/<slug>/<slug>.md` HLD already carries `- **Status**: Done` (`warn` with exact cleanup command).
    4. `base_branch` (`Obs 2402` + back-pressure): resolves `--base` (auto-detecting `develop` then `main` when omitted), verifies the ref resolves cleanly, checks `back_pressure` (`warn` or `fail` on `stop`), and flags non-exempt dirty tracked files on the base checkout (`warn`).
    5. `review_and_quota`: checks `Cross-family review eligible` provider count via `persona_config` (`fail` when `0` cross-family providers are configured on a repository with non-empty `load_bearing_paths`, `warn` otherwise) and summarizes cached persona quota + reset windows (`warn` when cached quota is below floor; `--live-quota` opt-in runs live `cmd_quota_check`).
  - Prints human-readable check lines followed by one canonical machine verdict line:
    `DOCTOR: status=<ok|warn|fail> passed=<n> warned=<n> failed=<n> tier=<tier|none> base=<ref>`
  - Exit codes: `0` when `failed == 0` (`ok` or `warn`), `1` when `failed >= 1`, `2` on CLI usage error.

### 2.5 Post-Merge Drift and Threshold Advisor (d3nexus tune)

- **Targets**: `scripts/tune_lifecycle.py` (new read-only stdlib CLI), [`bin/d3nexus`](../../../bin/d3nexus) (`"tune": "scripts/tune_lifecycle.py"`).
- **Contract**:
  - `d3nexus tune [--repo <path>] [--epics <N>] [--drift-threshold <M>] [--json]` (defaults: `--epics 10`, `--drift-threshold 3`) performs a 100% read-only retrospective audit over recent landed work:
    1. **Comprehension Drift (Factory Monitor)**: inspects the last `N` merge/epic ranges (from `.devtool/PROJECT_LEDGER.md` / `git log --merges` fallback) and identifies non-test production files modified in `>= M` distinct epics where neither `docs/**` nor the touching epics' HLD Maintenance Maps / `README.md` were updated alongside the module.
    2. **Merged Red-Team Telemetry ([ADR 0002](../../../docs/adr/0002-fold-critic-into-cross-family-reviews.md) Section 6 Refutation Monitor)**: parses `.devtool/epic/*/review_results.md` and `principal_review.md` across up to `N` completed epics with `- **Position**:` metadata, reporting:
       - `avg_rounds` (`<= 2.0` target),
       - `unbacked_oppose_rate` (`Position: oppose` with `0` `[Critical]` findings; warns if `> 20%`),
       - `round2_new_regressions` (count of `[NEW_REGRESSION]` findings in Round 2, flagging any `Critical`/`Important` escape on load-bearing epics).
    3. **Selective `task-reviewer` Signal-to-Noise**: summarizes total archived `task_*.md` count, `review_tier: "full"` ratio, and `NON_BLOCKING_OBSERVATION` density from `.devtool/epic/*/review_audit_notes.jsonl`.
    4. **Evidence-Backed Threshold Proposals (`TIGHTEN | LOOSEN | HOLD`)**: emits deterministic recommendations (never mutating `.agents/config/` or `rules/`), ending with one machine-readable summary line:
       `TUNE: status=<ok|attention> epics_analyzed=<n> drift_hotspots=<k> recommendations=<r>`
  - Exit codes: `0` on valid analysis (`ok` or `attention`), `2` on CLI usage error.

### 2.6 Documentation Synchronization and Section 51 Suite Registration

- **Targets**: `skills/dev-lifecycle/SKILL.md`, `skills/dev-lifecycle/references/project-charter.md`, `skills/dev-config/SKILL.md`, `skills/check-tasks/SKILL.md`, `README.md`, `CHANGELOG.md`, and `scripts/verify.sh`.
- **Contract**:
  - Document `d3nexus charter`, `d3nexus doctor`, `d3nexus tune`, `--local-only` release sync, and the unified 4-label `task-reviewer` policy concisely within existing word/byte budgets (`CRITICAL_RULES.md` untouched or `<= 8192` bytes).
  - Update `CHANGELOG.md` under `## [Unreleased]` with the new capabilities and hardening fixes ready to be stamped as `## 1.46.0 — 2026-12-16` at post-Gate-5 release time.
  - Register all new Epic integration suites (`tests/test_lfwh_*.py`) under Section `"51"` in `scripts/verify.sh`.

## 3. Data Flow and Error-Handling Invariants

1. **Zero Added Epic-Loop Latency**: Neither `d3nexus doctor` nor `d3nexus tune` is injected as a blocking subprocess inside task TDD waves; Stage 3 gets strictly faster by avoiding redundant `task-reviewer` runs on non-behaviour `.md` files and eliminating 600-second external review kills.
2. **Read-Only Guarantee for `doctor` and `tune`**: Both commands never mutate git state, ledgers, charters, or configuration files; `charter init` mutates `.agents/config/charter.json` only when explicitly invoked without `--dry-run` and fails closed (`exit 2`) if the file already exists without `--force`.
3. **Hermetic Local Release Boundary**: `scripts/release.sh --local-only` never stages untracked/unrelated modified files in the working tree and never invokes `git push`; if any of the 6 release target files has unexpected merge conflict markers or `scripts/verify.sh` fails, `release.sh` aborts non-zero before committing or tagging.
4. **Vietnamese Mirror Isolation (Rule 11)**: All scanners in `_task_review_policy.py`, `project_charter.py`, `doctor.py`, and `tune_lifecycle.py` skip `*.vi.md` paths unconditionally.

## 4. Testing Strategy and Acceptance Criteria

1. **Unit & Tier C BDD Integration Suites (`tests/test_lfwh_*.py`)**:
   - `_task_review_policy.py` & `check_task_contract.py`: invalid `review_tier` rejection, 4-label `HIGH_RISK_LABELS` parity across `dev-designer` / `lifecycle_runner.py` / `resume_context.py`, and exclusion of ordinary `.md` files outside `behaviour_doc_paths` from `> 2` module count (`Obs 2392`).
   - `lifecycle_runner.py`, `dev_config.py`, `resume_context.py`, & `release.sh`: `>= 1800 s` idle-timeout floor on external review steps + `sys.path` bootstrap (`Obs 2422`), `<worktree>/bin` `PATH` precedence + `D3NEXUS_KIT` injection (`Obs 2423`), `--complete --workspace-root <linked_wt>` writing `PROJECT_LEDGER.md` into the linked worktree while leaving parent clean (`Obs 2424`), and `release.sh --local-only` preserving dirty `.vscode/settings.json` with zero `git push` in a hermetic temp git topology.
   - `dev_config.py quota-check`, `project_charter.py`, & `check_tasks.py`: reset timestamps in text/`--json` + heartbeat quota snapshot (`Obs 2418`), `d3nexus charter init` stack detection across Rust/Web, Python, and Flutter fixtures with zero unmatched globs, and `check-tasks` `charter_tier` + `back_pressure` rendering.
   - `scripts/doctor.py` & `scripts/tune_lifecycle.py`: `DOCTOR:` verdict codes across valid/invalid charter, placeholder-tainted quality JSON, stale `Done` `.devtool/state/*.md` ghost detection, dirty base branch (`Obs 2402`), and `TUNE:` Comprehension Drift + `ADR 0002` telemetry calculation.
2. **Verification Gates**:
   - All new suites registered in Section `"51"` of `scripts/verify.sh`.
   - Full `d3nexus prove-tests`, `audit_epic.py --require-proof`, `check_bdd_traceability.py tests --results`, and `@quality_check --profile epic` PASS on candidate `HEAD`.

## 5. Risks, Dependencies, and Rollout Sequence

- **Risk 1 — Existing tests asserting `dev_config.py quota-check --json` or `check_task_contract.py` output**:
  - *Mitigation*: `quota-check --json` adds `"resets"` additively without renaming existing keys; `check_task_contract.py` treats omitted `review_tier` as valid `"standard"` so all historical task fixtures remain 100% valid.
- **Risk 2 — `doctor` runtime exceeding 2 seconds if live network quota probes block offline/sandboxed shells**:
  - *Mitigation*: `d3nexus doctor` reads local cached SQLite/session quota records by default (`< 50 ms`) and only performs live network/CLI quota probes when `--live-quota` is explicitly passed.
- **Post-Epic Rollout Sequence (Steps 1 -> 2 -> 3 Completion)**:
  1. Land `lean_factory_workflow_hardening` onto local `main` via Stage 4 (`finishing-a-development-branch`), closing Observations `2391, 2392, 2402, 2418, 2422, 2423, 2424` and cleaning `.devtool/state/full-auto-mode-skills.md`.
  2. Prepare `1.46.0` dated section in `CHANGELOG.md` + `RELEASE_NOTES.md` and run `bash scripts/release.sh 1.46.0 --local-only` (zero `git push`, preserving `.vscode/settings.json` and `quota_dashboard.html`, syncing all local plugin installations to `1.46.0`).
  3. Run `./bin/d3nexus charter init --repo <repo> --tier client-production` and `./bin/d3nexus doctor --repo <repo>` against `/Users/danhdueexoictif/AllProjects/D3Nexus`, `/Users/danhdueexoictif/AllProjects/lyrics-sync`, and `/Users/danhdueexoictif/AllProjects/nexus`, leaving validated `.agents/config/charter.json` files unstaged for Role 1.0 inspection.

## Shared Contract Warnings

- No `shared-contracts/` directory or satellite symlink topology exists in `ai-agent-tools` (verified clean on `main` at `c3e1a1b8`). Post-release consumer `charter.json` generation in `D3Nexus`, `lyrics-sync`, and `nexus` writes only `.agents/config/charter.json` unstaged and does not modify any `shared-contracts/` file.

## Non-Goals

- **No automatic blocking hooks injected into task TDD waves**: `d3nexus doctor` and `d3nexus tune` remain fast on-demand commands so Stage 3 wave latency does not increase.
- **No automatic policy mutation**: `d3nexus tune` proposes threshold adjustments from empirical git and review history; it never edits `.agents/config/charter.json`, `personas.json`, or `rules/CRITICAL_RULES.md`.
- **No GitHub Issue auto-triage daemon or remote Git CAS claim branches**: Factory items #4 (`factory-triage` GitHub label daemon) and #12 (`claude/fq-<n>` cloud claim branches) remain out of scope for local multi-repo orchestration.
- **No unauthorized `git push` or external-repo commits**: `1.46.0` synchronizes locally on this machine via `--local-only`, and consumer `charter.json` files are generated unstaged for Role 1.0 review.

## Shipped Announcement

Routine implementation tasks that touch documentation alongside code now skip unnecessary reviewer passes, and long external reviews no longer get cut off mid-flight or trip over stale globally installed binaries inside a worktree. Before starting an epic, one instant health check tells you whether your charter, quality manifests, base branch, worktrees, and model quotas with reset countdowns are ready to go. New repositories can generate a tailored project charter in one command and see their risk tier and review queue status right on the task dashboard. After epics land, an on-demand advisor highlights hot files drifting away from their documentation and tracks two-round review health so you can tune workflow thresholds with real numbers instead of guesswork.

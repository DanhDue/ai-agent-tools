# Lean Factory Workflow Hardening and Operational Tooling High-Level Design

## Table of Contents

- [Meta Data](#meta-data)
- [Background](#background)
- [Goals and Non-Goals](#goals-and-non-goals)
- [Architecture and Technical Design](#architecture-and-technical-design)
- [Feature Maintenance Map](#feature-maintenance-map)
- [Module Contracts and Interfaces](#module-contracts-and-interfaces)
- [Least-Confident Decisions](#least-confident-decisions)
- [Impact Analysis](#impact-analysis)
- [Shared Contract Impact](#shared-contract-impact)
- [Integration Test Plan and Boundary Matrix](#integration-test-plan-and-boundary-matrix)
- [Verification Environment](#verification-environment)
- [Comprehensive BDD Scenario Coverage](#comprehensive-bdd-scenario-coverage)
- [Rollout Strategy and Mitigation](#rollout-strategy-and-mitigation)
- [Kanban Tasks Breakdown](#kanban-tasks-breakdown)
- [Spec Errata](#spec-errata)

## Meta Data

- **Epic name**: `lean_factory_workflow_hardening`
- **Status**: Draft (Stage 2 Design)
- **PIC**: `trananh`
- **Target release**: `d3nexus` `v1.46.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: `merged_red_team_review_consolidation`
- **Source Spec**: [Lean Factory Workflow Hardening and Operational Tooling Design Specification](2026-12-16-lean-factory-workflow-hardening-design.md)
- **Decision Record**: [ADR 0002](../../../docs/adr/0002-fold-critic-into-cross-family-reviews.md)
- **Change kind**: feature
- **Design model**: `gemini-4-carbon-high`

## Background

With the core Factory-adoption epics (`verification_integrity`, `design_time_risk_prompts`, `project_charter_backpressure`) and consolidation epics (`verification_and_ledger_hardening`, `merged_red_team_review_consolidation`) merged on `main` (`c3e1a1b8`), seven concrete operational gaps remain before cutting `v1.46.0` and rolling `.agents/config/charter.json` out to consumer repositories (`D3Nexus`, `lyrics-sync`, `nexus`):

1. **Drift and over-triggering in selective `task-reviewer` gating (`Obs 2392`)**: `dev-designer/SKILL.md` lists six high-risk labels while `lifecycle_runner.py` (`L63-L65`) enforces four (`security`, `architecture`, `concurrency`, `contract`), `check_task_contract.py` does not validate `review_tier` frontmatter values, and `> 2 non-test modules` counts ordinary `.md` documentation outside `charter.behaviour_doc_paths`, triggering redundant LLM task reviews.
2. **External review `600 s` idle-watchdog kills and missing `sys.path` bootstrap (`Obs 2422`)**: `lifecycle_runner.py` (`L3661-L3662`, `L6437-L6438`) forwards `--idle-timeout 600.0` to `run_external_review.py run`, interrupting buffered `1800 s` external review sessions at 10 minutes, and running `--epics` without caller-supplied `PYTHONPATH` can miss `skills/dev-implementation/resources/scripts`.
3. **Global-plugin `PATH` skew inside kit worktrees (`Obs 2423`)**: Workers and `gate4-verifier` sessions dispatched inside `.worktrees/<epic>` of `ai-agent-tools` resolve `d3nexus` to an older globally installed plugin on `PATH` instead of `<worktree>/bin/d3nexus`.
4. **Parent-checkout ledger dirtiness under `--complete --workspace-root` (`Obs 2424`)**: `resume_context.py` (`L4473-L4477`) sets `wt_for_complete = None` whenever `--workspace-root` is supplied, writing tracked `PROJECT_LEDGER.md` and `docs/superpowers/*` updates to the parent checkout instead of the linked worktree.
5. **Unsafe `git add -A` and mandatory `git push` in `scripts/release.sh`**: `scripts/release.sh` (`L60-L71`) stages all working-tree changes and pushes unconditionally before syncing local plugin clones from `origin/main`, preventing safe local-only `1.46.0` machine synchronization when `.vscode/settings.json` or dashboard files are dirty.
6. **Missing quota reset windows (`Obs 2418`), charter scaffolder, and `check-tasks` visibility**: `dev_config.py quota-check` omits `5H` and `7D` reset countdowns already collected by `agy_quota.py`, `project_charter.py` lacks a stack-aware `charter init` CLI, and `check_tasks.py` omits repository `charter_tier` and `back_pressure` status.
7. **Missing fast pre-flight (`d3nexus doctor`, `Obs 2402`) and post-merge advisor (`d3nexus tune`)**: Developers lack a `< 2 s` pre-flight check for charters, quality manifests, stale `.devtool/state/*.md` ghosts, dirty base branches, and cross-family quota health, as well as a read-only post-merge Comprehension Drift and `ADR 0002` threshold advisor.

## Goals and Non-Goals

### Goals

1. **Unified Selective `task-reviewer` Policy (`Obs 2392`)**: Centralize `ALLOWED_REVIEW_TIERS = ("full", "standard", "skip")`, `HIGH_RISK_LABELS = frozenset({"security", "architecture", "concurrency", "contract"})`, `count_non_test_production_modules()`, and `needs_task_review()` in `scripts/_task_review_policy.py`; enforce `review_tier` validation in `check_task_contract.py`; exclude ordinary `.md` docs outside `behaviour_doc_paths` from `> 2` module counting.
2. **Runner Watchdog Clamp, Worktree `bin` Precedence, Linked-Worktree Completion & `--local-only` Release (`Obs 2422, 2423, 2424`)**: Prepend `skills/dev-implementation/resources/scripts` and `scripts` to `sys.path` in `lifecycle_runner.py`, clamp `--idle-timeout` passed to `run_external_review.py run` to `>= 1800.0 s`, auto-prepend `<cwd>/bin` to `PATH` and set `D3NEXUS_KIT=<cwd>` when `<cwd>/bin/d3nexus` exists in `agy_dispatch.py` and `lifecycle_runner.py`, honor `--workspace-root` linked worktrees in `resume_context.py --complete`, and add `--local-only` explicit-file staging & local-git plugin sync to `scripts/release.sh`.
3. **Quota Reset Telemetry (`Obs 2418`), `d3nexus charter` Scaffolder & `check-tasks` Badge**: Expose `5h` and `7d` reset timestamps in `dev_config.py quota-check` (`resets` in `--json` and `; resets: ...` suffix in text output without breaking `quota_line`), add non-blocking cached `quota_snapshot` to gate/checkpoint heartbeats, add `show`, `validate`, and stack-aware `init` subcommands to `scripts/project_charter.py`, and surface `charter_tier` + `back_pressure` in `skills/check-tasks/resources/scripts/check_tasks.py`.
4. **Sub-2-Second Pre-Flight Health Check (`d3nexus doctor`, `Obs 2402`)**: Ship `scripts/doctor.py` checking charter validity/unmatched globs, `.agents/quality/*.json` syntax/placeholders, orphan worktrees & stale `Done` `.devtool/state/*.md` ghosts, base-branch resolution/cleanliness/back-pressure, and cross-family review + cached quota health, emitting `DOCTOR: status=<ok|warn|fail> ...`.
5. **Read-Only Post-Merge Drift & Threshold Advisor (`d3nexus tune`)**: Ship `scripts/tune_lifecycle.py` analyzing recent landed epics for Comprehension Drift (`>= M` epic edits to a production file without doc/HLD updates), `ADR 0002` Round-2 / unbacked-`oppose` telemetry, and `task-reviewer` observation density, emitting `TIGHTEN | LOOSEN | HOLD` recommendations and `TUNE: status=<ok|attention> ...`.
6. **Portable CLI Wiring, Documentation Sync & Section 51 Verification**: Register `charter`, `doctor`, and `tune` alphabetically in `bin/d3nexus`, synchronize skill/reference documentation and `CHANGELOG.md` within byte/word budgets, and register all six `tests/test_lfwh_*.py` suites in Section `"51"` of `scripts/verify.sh`.

### Non-Goals

- Injecting `d3nexus doctor` or `d3nexus tune` as blocking automatic subprocesses inside Stage 3 TDD waves (zero added latency in active epic loops).
- Mutating `.agents/config/charter.json`, `personas.json`, or `rules/CRITICAL_RULES.md` automatically from `d3nexus tune`.
- Implementing GitHub Issues `factory-triage` webhook daemons or remote Git CAS claim branches (`claude/fq-<n>`).
- Executing `git push` or committing directly inside external consumer repositories (`D3Nexus`, `lyrics-sync`, `nexus`).

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph Hardening["1. Stage 3 & Stage 4 Throughput Hardening"]
        TRP["scripts/_task_review_policy.py: ALLOWED_REVIEW_TIERS, HIGH_RISK_LABELS, needs_task_review"]
        CTC["check_task_contract.py: frontmatter review_tier validation"]
        AGY["agy_dispatch.py & lifecycle_runner.py: <cwd>/bin PATH + D3NEXUS_KIT + >=1800s review idle floor"]
        RSC["resume_context.py & release.sh: linked-worktree --complete + cached quota_snapshot + --local-only sync"]
    end

    subgraph FactoryCLIs["2. On-Demand Factory Operational CLIs (bin/d3nexus)"]
        CHR["scripts/project_charter.py: show | validate | stack-aware init + check_tasks.py badge"]
        DOC["scripts/doctor.py: <2s pre-flight (charter, quality JSON, state ghosts, base branch, quota resets)"]
        TUN["scripts/tune_lifecycle.py: read-only comprehension drift + ADR 0002 & task-reviewer advisor"]
    end

    TRP --> CTC
    TRP --> AGY
    TRP --> RSC
    CHR --> DOC
    DOC --> TUN
```

## Feature Maintenance Map

| To change this | Edit here | Then run |
|---|---|---|
| Selective `task-reviewer` tiers, 4 high-risk labels, or non-behaviour `.md` exclusion | `scripts/_task_review_policy.py`, `skills/dev-implementation/resources/scripts/check_task_contract.py` | `tests/test_lfwh_task_review_policy_integration.py`, `skills/dev-implementation/resources/scripts/test_check_task_contract.py` |
| External review `1800 s` idle floor, worktree `bin/d3nexus` `PATH` injection, `--complete --workspace-root` targeting, or `release.sh --local-only` | `scripts/agy_dispatch.py`, `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py`, `scripts/resume_context.py`, `scripts/release.sh` | `tests/test_lfwh_runner_worktree_and_release_integration.py`, `tests/test_fpg_agy_dispatch.py`, `scripts/test_resume_context.py` |
| `quota-check` reset timestamps, `d3nexus charter show\|validate\|init`, or `check-tasks` `Tier` / `Back-Pressure` fields | `scripts/dev_config.py`, `scripts/project_charter.py`, `skills/check-tasks/resources/scripts/check_tasks.py` | `tests/test_lfwh_charter_init_and_quota_integration.py`, `tests/test_fpg_dispatch_and_quota.py`, `tests/test_pcb_charter_unit.py`, `tests/test_check_tasks_fsm.py` |
| `d3nexus doctor` pre-flight checks and `DOCTOR:` verdict line | `scripts/doctor.py` | `tests/test_lfwh_doctor_integration.py` |
| `d3nexus tune` Comprehension Drift, `ADR 0002` telemetry, and `TUNE:` verdict line | `scripts/tune_lifecycle.py` | `tests/test_lfwh_tune_integration.py` |
| `bin/d3nexus` subcommand table, skill docs, `CHANGELOG.md`, and Section `"51"` suite registration | `bin/d3nexus`, `skills/dev-designer/SKILL.md`, `skills/dev-lifecycle/references/**`, `skills/dev-config/SKILL.md`, `skills/check-tasks/SKILL.md`, `README.md`, `CHANGELOG.md`, `scripts/verify.sh` | `tests/test_lfwh_e2e_acceptance.py`, `bash scripts/verify.sh --static-only --quiet` |

## Module Contracts and Interfaces

### 1. Unified Selective `task-reviewer` Policy (`scripts/_task_review_policy.py`, `check_task_contract.py`)

- **`scripts/_task_review_policy.py` (new stdlib module)**:
  - `ALLOWED_REVIEW_TIERS: tuple[str, ...] = ("full", "standard", "skip")`.
  - `HIGH_RISK_LABELS: frozenset[str] = frozenset({"security", "architecture", "concurrency", "contract"})`.
  - `normalize_review_tier(raw: str | None) -> str`: strips quotes/whitespace; returns `"standard"` when `raw is None` or empty; raises `ValueError` when normalized lower-case token is not in `ALLOWED_REVIEW_TIERS`.
  - `count_non_test_production_modules(changed_paths: Iterable[str], *, charter: Charter | None = None, is_test: Callable[[str], bool] | None = None) -> list[str]`: normalizes repository-relative POSIX paths and filters via `project_charter.is_production_path(path, charter, is_test_fn)` so `.devtool/**`, `*.vi.md`, test files, and ordinary `.md`/`.mdx`/`.rst`/`.txt`/`.adoc` files outside `charter.behaviour_doc_paths` are excluded.
  - `needs_task_review(*, review_tier: str | None, labels: Iterable[str], changed_paths: Iterable[str], deviations_from_task: Iterable[str] = (), charter: Charter | None = None, is_test: Callable[[str], bool] | None = None) -> bool` (`LCD-1`):
    - Normalized `tier = normalize_review_tier(review_tier)`.
    - Returns `True` immediately when `tier == "full"` or any non-empty item exists in `deviations_from_task`.
    - Returns `False` when `tier == "skip"` (explicit mechanical opt-out when `deviations_from_task` is empty; `R10` still rejects `review_tier != "full"` on load-bearing tasks at design time).
    - For `tier == "standard"`: returns `True` iff `bool({lbl.strip().lower() for lbl in labels} & HIGH_RISK_LABELS)` or `len(count_non_test_production_modules(changed_paths, charter=charter, is_test=is_test)) > 2`.
- **`skills/dev-implementation/resources/scripts/check_task_contract.py` (`L70`, `L3432-L3500`)**:
  - Extract optional `review_tier:` key from the YAML frontmatter block (`text.split("\n---", 1)[0]`); if present and not in `ALLOWED_REVIEW_TIERS` (or empty), record `check.problem(f"{stem}:frontmatter", f"review_tier {raw!r} must be one of: full, standard, skip")`.

### 2. Runner Supervision, Worktree `PATH` Isolation, Linked-Worktree `--complete`, and `release.sh --local-only`

- **`scripts/agy_dispatch.py` (`L350-L380`, `L750-L870`)**:
  - Add helper `inject_worktree_kit_env(env: Mapping[str, str], cwd: Path) -> dict[str, str]` (`LCD-2`): when `(cwd / "bin" / "d3nexus").is_file()` and `(cwd / "scripts" / "resume_context.py").is_file()`, returns a copy of `env` with `str((cwd / "bin").resolve())` prepended ahead of existing `PATH` entries (deduplicated) and `D3NEXUS_KIT = str(cwd.resolve())`; otherwise leaves `env` unchanged so consumer repositories continue using the installed kit cleanly. Apply inside `agy_dispatch` child environment construction.
- **`skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`L35-L70`, `L2565-L2590`, `L3655-L3670`, `L4080-L4090`, `L6430-L6445`)**:
  - Prepend `str(KIT_ROOT / "scripts")` and `str(KIT_ROOT / "skills" / "dev-implementation" / "resources" / "scripts")` to `sys.path` if absent (`Obs 2422`).
  - Import `HIGH_RISK_LABELS` and `needs_task_review` from `_task_review_policy` (`_HIGH_RISK_LABELS = HIGH_RISK_LABELS`), loading the active repo charter (`project_charter.load_charter`, degrading gracefully on `None`) inside `_should_run_task_reviewer` so non-behaviour `.md` files no longer inflate `non_test` module counts (`Obs 2392`).
  - Add `REVIEW_MIN_IDLE_TIMEOUT_SECONDS: float = 1800.0`; when building `run_external_review.py run` commands in `step_principal_review` (`L3661`) and `step_cross_model_review` (`L6437`), pass `str(max(float(self.config.idle_timeout_seconds), REVIEW_MIN_IDLE_TIMEOUT_SECONDS))` whenever `self.config.idle_timeout_seconds is not None and self.config.idle_timeout_seconds > 0` (`Obs 2422`).
  - Apply `inject_worktree_kit_env` when running subprocesses inside `self.root` / `exec_root` (`Obs 2423`).
- **`scripts/resume_context.py` (`L1560-L1685`, `L3305-L3359`, `L4465-L4512`)**:
  - Update `task-implementer` brief JSON contract (`L3308`) to `"review_tier": "standard|full|skip"`, and update `gate4-verifier` brief (`L3341`) to mention `./bin/d3nexus prove-tests` (or `d3nexus prove-tests` on `PATH`).
  - Fix `wt_for_complete` (`L4473-L4477`, `Obs 2424`): when `args.repo is None`, set `candidate_wt = Path(args.workspace_root).resolve() if args.workspace_root is not None else current_worktree` and pass `wt_for_complete = candidate_wt if (candidate_wt is not None and _is_linked_non_slot_worktree(candidate_wt, resolve_primary_repo_root(candidate_wt))) else None`.
  - Best-effort cached `quota_snapshot` (`Obs 2418`): add `_read_cached_quota_snapshot(real_home: Path | None = None) -> dict[str, Any] | None` reading `~/.d3nexus` / `agy_quota` SQLite `session_store` (`< 50 ms`, zero subprocess or network calls, returning `None` if absent/unreadable) and attach `"quota_snapshot"` to gate ledger JSONL / checkpoint heartbeat envelopes when available.
- **`scripts/release.sh` (`L15-L148`)**:
  - Parse `--local-only` anywhere in `$@` (alongside optional positional `[VERSION]`).
  - Replace `git add -A` (`L60`) with explicit `RELEASE_PATHS=(plugin.json .claude-plugin/plugin.json .claude-plugin/marketplace.json .codex-plugin/plugin.json CHANGELOG.md)` plus `RELEASE_NOTES.md` if modified (`git add -- "${RELEASE_PATHS[@]}"`), leaving unrelated dirty working-tree files untouched (`[SE-01]`).
  - When `--local-only` is active: skip `git push` (`L70`), print `"  skipped git push (--local-only)"`, and sync local Antigravity plugin clones and Codex marketplace clones directly from `"$PWD"` (`git -C "$real" fetch -q "$REPO_DIR" main && git -C "$real" reset -q --hard FETCH_HEAD`).

### 3. Quota Reset Telemetry, `d3nexus charter`, and `check-tasks` Badge (`dev_config.py`, `project_charter.py`, `check_tasks.py`)

- **`scripts/dev_config.py` (`L1610-L1765`)**:
  - Add `_extract_quota_resets(binding: PersonaBinding, quota_data: Mapping[str, Any]) -> dict[str, str]` extracting ISO or relative reset strings (`"5h"` and `"7d"`) from provider/pool quota payloads (`resetTime`, `reset_time`, `resets_at`, `reset_after_seconds`, `reset_5h`, `reset_weekly`).
  - Keep `entry["quota_line"]` unchanged (`[SE-02]`, preserving exact compatibility with `tests/test_fpg_dispatch_and_quota.py:735`); add `entry["resets"] = resets` in `cmd_quota_check` JSON output (always a dict, `{}` when unavailable), and when `resets` is non-empty append `; resets: 5H=<val>, 7D=<val>` inside the bracketed text summary printed by `cmd_quota_check`.
- **`scripts/project_charter.py` (`L230-L241` + new CLI section)**:
  - Add `scaffold_charter(root: Path, *, tier: str | None = None, max_awaiting: int = DEFAULT_MAX_AWAITING) -> dict[str, Any]`:
    - Auto-detects `tier` when `None`: `"oss"` if `(root / "plugin.json").is_file()` or `(root / ".claude-plugin" / "plugin.json").is_file()`, else `"client-production"`.
    - Collects existing repository-relative files (`git ls-files` unioned with non-ignored top-level scan fallback for non-git fixtures, excluding `*.vi.md` and `.devtool/**`).
    - Evaluates ordered candidate `load_bearing_paths` (`rules/**`, `.agents/quality/**`, `hooks/**`, `plugin.json`, `.claude-plugin/**`, `.codex-plugin/**`, `scripts/verify.sh`, `shared-contracts/**`, `migrations/**`, `alembic/**`, `alembic.ini`, `infra/**`, `Cargo.toml`, `crates/*/Cargo.toml`, `apps/*/package.json`, `pyproject.toml`, `docker-compose*.yml`, `pubspec.yaml`, `packages/native_security/**`, `android/app/build.gradle*`, `ios/Runner/Info.plist`) and candidate `behaviour_doc_paths` (`skills/**/*.md`, `rules/**/*.md`, `AGENTS.md`), retaining **only** globs matching `>= 1` discovered file so `check-readiness` `R10` emits zero unmatched-glob warnings.
    - Validates the resulting JSON through `parse_charter()` before returning.
  - Add `main(argv: Sequence[str] | None = None) -> int` supporting `show [--repo <path>] [--json]`, `validate [--repo <path>]`, and `init [--repo <path>] [--tier <tier>] [--max-awaiting <int>] [--force] [--dry-run]` (exiting `2` if `.agents/config/charter.json` exists without `--force`, `1` on `CharterError`, `0` on success).
- **`skills/check-tasks/resources/scripts/check_tasks.py`**:
  - Add `charter_tier: str = "none"` and `back_pressure_summary: str = "ok (0/3)"` (plus structured `back_pressure` dict in JSON serialization) on `RepoMetadata`, populated safely via `project_charter.load_charter` and `back_pressure.evaluate_back_pressure` (catching `CharterError` -> `charter_tier = "invalid"`), and render `Charter: tier=<tier> | Back-Pressure: <status> (<awaiting>/<limit>)` in `render_single_repo`.

### 4. Sub-2-Second Pre-Flight Health Check (`scripts/doctor.py`)

- **`scripts/doctor.py` (new stdlib CLI, `LCD-3`)**:
  - `run_doctor(root: Path, *, base_ref: str | None = None, live_quota: bool = False, real_home: Path | None = None) -> tuple[int, dict[str, Any]]`:
    1. `charter`: calls `project_charter.load_charter(root)` (`fail` on `CharterError`, `warn` when `None`, `warn` if any glob matches `0` tracked files, else `ok`).
    2. `quality_manifests`: checks `.agents/quality/*.json` (`warn` when directory/files absent; `fail` on invalid JSON, non-object root, or command strings containing `TODO`, `TBD`, `CHANGEME`, `<YOUR_`).
    3. `workspace_hygiene`: scans `.worktrees/` against `git worktree list --porcelain` for unregistered orphan directories (`warn`) and scans `.devtool/state/*.md` for active state files whose `.devtool/epic/<slug>/<slug>.md` HLD already has `- **Status**: Done` (`warn` naming the stale file).
    4. `base_branch`: resolves `base_ref` (explicit `--base`, else `develop` if `refs/heads/develop` exists, else `main` / `HEAD`); reports `fail` if ref does not resolve or `back_pressure` returns `status == "stop"`, `warn` if `back_pressure` returns `"warn"` or non-bookkeeping tracked files are dirty on the base checkout, else `ok`.
    5. `review_and_quota`: checks `persona_config.cross_family_review_candidates` for `ai_architect_reviewer` (`fail` when `0` cross-family providers exist and charter has non-empty `load_bearing_paths`, `warn` when `0` without load-bearing paths, else `ok`), and summarizes cached SQLite/session quota + resets (`--live-quota` opt-in invokes `dev_config.cmd_quota_check`).
  - Prints per-check lines (`[OK|WARN|FAIL] <check>: <detail>`) and final machine verdict:
    `DOCTOR: status=<ok|warn|fail> passed=<n> warned=<n> failed=<n> tier=<tier|none> base=<ref>`
  - Exit code: `0` when `failed == 0`, `1` when `failed >= 1`, `2` on invalid CLI args.

### 5. Post-Merge Drift and Threshold Advisor (`scripts/tune_lifecycle.py`)

- **`scripts/tune_lifecycle.py` (new read-only stdlib CLI)**:
  - `run_tune(root: Path, *, max_epics: int = 10, drift_threshold: int = 3) -> tuple[int, dict[str, Any]]`:
    1. **Comprehension Drift**: parses up to `max_epics` recent epic merge commits (or commit ranges per epic slug from `.devtool/PROJECT_LEDGER.md` / `git log --merges -n <max_epics>`), counts distinct epics modifying each production path (via `project_charter.is_production_path`, excluding `*.vi.md`), and flags paths touched in `>= drift_threshold` epics whose commits never touched `docs/**`, `README.md`, or an HLD `Feature Maintenance Map`.
    2. **`ADR 0002` Merged Red-Team Telemetry**: scans `.devtool/epic/*/review_results.md` and `principal_review.md` (excluding `*.vi.md`) for rounds carrying `- **Position**:`, computing `epics_sampled`, `avg_code_rounds`, `unbacked_oppose_count`, `unbacked_oppose_rate`, and `round2_new_regressions` (counting `[NEW_REGRESSION]` lines and flagging any `[Critical]`/`[Important]` escape).
    3. **Task-Reviewer Efficiency**: counts archived `.devtool/epic/*/task_*.md` tasks (`review_tier: "full"` vs `"standard"`/`"skip"`) and `NON_BLOCKING_OBSERVATION` entries across `.devtool/epic/*/review_audit_notes.jsonl`.
    4. **Recommendations (`TIGHTEN | LOOSEN | HOLD`)**: generates deterministic read-only recommendations (e.g., `TIGHTEN` docs/contract coverage on comprehension-drift hotspots or if `round2_new_regressions` has a load-bearing blocker; `TIGHTEN` anti-false-oppose prompt if `unbacked_oppose_rate > 0.20`; `LOOSEN` / `HOLD` when `avg_code_rounds <= 2.0` and `0` escapes).
  - Emits `--json` or markdown summary ending with:
    `TUNE: status=<ok|attention> epics_analyzed=<n> drift_hotspots=<k> recommendations=<r>`
  - Always read-only; exits `0` (`2` on invalid CLI flags such as `--epics 0` or `--drift-threshold 0`).

### 6. CLI Wiring, Documentation Sync, and Section 51 Registration

- **`bin/d3nexus`**: add `"charter": "scripts/project_charter.py"`, `"doctor": "scripts/doctor.py"`, and `"tune": "scripts/tune_lifecycle.py"` in strict alphabetical key order (`test_vint_prove_reuse_and_faults_integration.py:831`).
- **Docs & `CHANGELOG.md`**: update `skills/dev-designer/SKILL.md` (`L49` 4 high-risk labels, reducing byte count below `22528`), `skills/dev-lifecycle/references/orchestration-roles.md`, `skills/dev-lifecycle/references/project-charter.md`, `skills/dev-config/SKILL.md`, `skills/check-tasks/SKILL.md`, `README.md`, and `CHANGELOG.md` (`## [Unreleased]`). Leave `rules/CRITICAL_RULES.md` (`8190/8192` bytes) and `skills/dev-lifecycle/SKILL.md` (`2489/2500` words) untouched so tight caps are preserved with zero risk (`[SE-03]`).
- **`scripts/verify.sh`**: register all six `tests/test_lfwh_*.py` suites under Section `"51"`.

## Least-Confident Decisions

### LCD-1: Excluding ordinary `.md` files outside `charter.behaviour_doc_paths` from `> 2 non-test modules` and honoring `review_tier: "skip"`

- **Assumption**: Using `project_charter.is_production_path` inside `_task_review_policy.count_non_test_production_modules` accurately skips `task-reviewer` on routine code tasks that also update `README.md` or `CHANGELOG.md`, while still counting `skills/**/*.md` and `rules/**/*.md` as production modules whenever a repository's `charter.json` declares them in `behaviour_doc_paths`, and `R10` still prevents `review_tier: "skip"` on any task touching `load_bearing_paths`.
- **If wrong**: Either a skill-editing task in `ai-agent-tools` unexpectedly skips `task-reviewer` (if `charter` is not passed to `needs_task_review`) or a consumer repo without a charter counts `.md` files inconsistently. It shows first in `task_01` and `task_02` integration suites (`test_lfwh_task_review_policy_integration.py`, `test_lfwh_runner_worktree_and_release_integration.py`).
- **Tasks**: `task_01_unified_task_review_policy_and_contract_validation.md`

### LCD-2: Automatic `<cwd>/bin` `PATH` injection and `release.sh --local-only` explicit path staging

- **Assumption**: Prepending `<cwd>/bin` to `PATH` and setting `D3NEXUS_KIT=<cwd>` in `agy_dispatch.inject_worktree_kit_env` only when both `<cwd>/bin/d3nexus` and `<cwd>/scripts/resume_context.py` exist isolates `ai-agent-tools` worktrees (`Obs 2423`) without hijacking `PATH` in consumer repositories, and staging the explicit 6-file release whitelist in `scripts/release.sh` covers 100% of files mutated by a release bump while protecting dirty `.vscode/settings.json` and `quota_dashboard.html`.
- **If wrong**: A consumer repo with an unrelated `bin/d3nexus` wrapper could get misidentified as a kit checkout, or `release.sh` could leave a modified manifest unstaged. It shows first in `task_02`'s hermetic worktree and temp-repo `release.sh --local-only` tests (`test_lfwh_runner_worktree_and_release_integration.py`).
- **Tasks**: `task_02_runner_worktree_isolation_and_local_release_sync.md`

### LCD-3: Offline-default cached quota evaluation inside `d3nexus doctor`

- **Assumption**: Reading cached SQLite/session quota records by default in `scripts/doctor.py` (with `--live-quota` opt-in for live CLI/network probes) keeps `d3nexus doctor` deterministic and under `2 s` inside offline sandboxes and CI while still surfacing cross-family configuration errors (`fail` on `0` cross-family providers when `load_bearing_paths` is non-empty) and low cached quota warnings.
- **If wrong**: On a fresh machine with an empty quota cache, `doctor` could misclassify missing cache data as `fail` instead of an informational `ok`/`note` (`quota cache empty; pass --live-quota to probe`). `doctor.py` therefore treats absent cached quota as non-failing (`ok` with note) and fails `review_and_quota` only on broken config or `0` cross-family providers for load-bearing charters. It shows first in `task_04` (`test_lfwh_doctor_integration.py`).
- **Tasks**: `task_04_pre_flight_doctor_command.md`

## Impact Analysis

| File | Change | Existing callers and tests to keep green |
|---|---|---|
| `scripts/_task_review_policy.py` (new) & `skills/dev-implementation/resources/scripts/check_task_contract.py` (`3861` lines) | Shared `ALLOWED_REVIEW_TIERS`, `HIGH_RISK_LABELS`, `needs_task_review`; frontmatter `review_tier` check (`L285-L315`, `L3432-L3480`) | `skills/dev-implementation/resources/scripts/test_check_task_contract.py` |
| `scripts/agy_dispatch.py` (`1285` lines) & `skills/dev-lifecycle/resources/scripts/lifecycle_runner.py` (`8086` lines) | `inject_worktree_kit_env` (`L350-L385`, `L755`, `L857`), `sys.path` bootstrap (`L38-L45`), `_task_review_policy` import (`L63`, `L2575-L2584`), `>= 1800 s` review `--idle-timeout` clamp (`L3661`, `L6437`) | `tests/test_fpg_agy_dispatch.py`, `tests/test_lifecycle_runner.py`, `tests/test_gfhs_fast_path_and_runner.py` |
| `scripts/resume_context.py` (`4797` lines) & `scripts/release.sh` (`156` lines) | `wt_for_complete` `--workspace-root` fix (`L4473-L4478`), cached `quota_snapshot`, brief updates (`L3308`, `L3341`), `--local-only` explicit staging & local-git sync | `scripts/test_resume_context.py`, `tests/test_trc_reviewer_briefs_and_governance.py` |
| `scripts/dev_config.py` (`3221` lines), `scripts/project_charter.py` (`241` lines), & `skills/check-tasks/resources/scripts/check_tasks.py` (`7300+` lines) | `quota-check` `resets` field & text suffix (`L1638-L1765`), `project_charter.py` `show\|validate\|init` CLI, `check_tasks.py` `charter_tier` + `back_pressure` card line (`L6983-L7035`) | `tests/test_fpg_dispatch_and_quota.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_pcb_charter_unit.py`, `tests/test_check_tasks_fsm.py`, `tests/test_check_tasks_server.py` |
| `scripts/doctor.py` (new) | 5-check `< 2 s` pre-flight CLI and `DOCTOR:` verdict line | `tests/test_lfwh_doctor_integration.py` |
| `scripts/tune_lifecycle.py` (new) | Read-only Comprehension Drift, `ADR 0002` telemetry, and `TUNE:` verdict line | `tests/test_lfwh_tune_integration.py` |
| `bin/d3nexus` (`84` lines), skill docs, `CHANGELOG.md`, & `scripts/verify.sh` (`789` lines) | Alphabetical `charter`, `doctor`, `tune` subcommands; doc sync; Section `"51"` suite registration | `tests/test_vint_prove_reuse_and_faults_integration.py`, `tests/test_tto_docs_and_slimming.py`, `scripts/test_lifecycle_document_contract.py`, `bash scripts/verify.sh --static-only --quiet` |

Charter note: `scripts/verify.sh` (`task_06`) matches `.agents/config/charter.json` `load_bearing_paths`, and `skills/**/*.md` (`task_06`) matches `behaviour_doc_paths`. All six tasks (`task_01`..`task_06`) carry `review_tier: "full"`, satisfying `R9` and `R10` with zero pre-existing test amendments required (`0` `(amend)` entries). `R9` will report `unpinned: scripts/release.sh` as an expected informational `WARN` on `main` because `scripts/release.sh` currently has no paired test prior to `task_02`.

## Shared Contract Impact

None — self-contained feature. `ai-agent-tools` has no `shared-contracts/` directory. All JSON CLI additions (`quota-check --json` `"resets"`, `check-tasks` `/api/tasks` `"charter_tier"` and `"back_pressure"`) are strictly additive, preserving 100% backward compatibility with existing callers and tests.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/lean_factory_workflow_hardening/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/lean-factory-workflow-hardening.xml tests/test_lfwh_task_review_policy_integration.py tests/test_lfwh_runner_worktree_and_release_integration.py tests/test_lfwh_charter_init_and_quota_integration.py tests/test_lfwh_doctor_integration.py tests/test_lfwh_tune_integration.py tests/test_lfwh_e2e_acceptance.py -> build/test-results/lean-factory-workflow-hardening.xml

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Selective review trigger & `review_tier` contract | `scripts/_task_review_policy.py` | `check_task_contract.py`, `lifecycle_runner._should_run_task_reviewer`, `resume_context.py` | Tier A Unit + Tier C1 git/charter task-contract fixtures |
| Child worktree `PATH` / `D3NEXUS_KIT`, review idle floor & local release sync | `agy_dispatch.inject_worktree_kit_env`, `lifecycle_runner.py`, `resume_context.py`, `scripts/release.sh` | Dispatched workers, `run_external_review.py` subprocesses, linked worktree `--complete`, local plugin clones | Tier C1 hermetic git worktree + bare-origin / local-plugin bash fixtures |
| Quota reset extraction, stack-aware charter init & repo card | `dev_config.cmd_quota_check`, `project_charter.scaffold_charter`, `back_pressure` | `check_tasks.py` CLI & API, consumer repo onboarding | Tier C1 Rust/Python/Flutter repo fixtures + isolated `REAL_HOME` SQLite quota store |
| Pre-flight repository & environment health | `scripts/doctor.py` | `bin/d3nexus doctor`, developer pre-Stage-3 checks | Tier C1 temp git repos across valid, placeholder-broken, ghost-state, and dirty-base states |
| Post-merge Comprehension Drift & `ADR 0002` health | `scripts/tune_lifecycle.py` | `bin/d3nexus tune`, post-release threshold calibration | Tier C1 multi-epic git history & `review_results.md` / `review_audit_notes.jsonl` fixtures |

## Verification Environment

- **Data Isolation**: Every test constructs isolated git repositories, linked worktrees, simulated plugin directories, and temporary `HOME` / `REAL_HOME` directories under pytest `tmp_path` with `GIT_CONFIG_GLOBAL=/dev/null` and ambient `GIT_DIR` / `GIT_WORK_TREE` / `GIT_INDEX_FILE` stripped.
- **Zero External Network or Live LLM Calls**: Quota checks and `release.sh --local-only` tests run entirely against local `tmp_path` SQLite fixtures and local `tmp_path` git repositories; no remote network or external CLI binary is invoked.
- **Forbidden Live Stores**: The live `.devtool/state/` directory of this checkout, `~/.d3nexus`, `~/.gemini`, `~/.claude`, `~/.codex`, and any remote git origin. Read-only assertions over tracked kit files (`bin/d3nexus`, `skills/**/*.md`, `CHANGELOG.md`, `scripts/verify.sh`) are permitted. No task declares any `Needs` variable.
- **Live-store sentinel**: Task `01` (`tests/test_lfwh_task_review_policy_integration.py`) includes `test_lfwh_ar_01_isolated_tmp_path_sentinel_and_behaviour_doc_counting`, verifying all temporary paths and charter lookups remain strictly inside `tmp_path`.

## Comprehensive BDD Scenario Coverage

All 24 scenarios (`LFWH-HP-01`..`LFWH-HP-06`, `LFWH-EC-01`..`LFWH-EC-06`, `LFWH-ST-01`..`LFWH-ST-04`, `LFWH-AR-01`..`LFWH-AR-04`, `LFWH-FR-01`..`LFWH-FR-04`) across Happy Path, Edge Cases, State Transitions, Architecture and Isolation, and Fault Resilience are defined in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Three-Wave Conflict-Free Parallel Execution DAG (`0` Overlapping `Allowed files`)**:
  - **Wave 1 (Parallel)**: `task_01` (`scripts/_task_review_policy.py`, `check_task_contract.py`) and `task_03` (`dev_config.py`, `project_charter.py`, `check_tasks.py`).
  - **Wave 2 (Parallel)**: `task_02` (`agy_dispatch.py`, `lifecycle_runner.py`, `resume_context.py`, `release.sh` — blocked by `task_01`) and `task_04` (`scripts/doctor.py` — blocked by `task_03`), followed by `task_05` (`scripts/tune_lifecycle.py` — completely disjoint files, eligible as soon as a slot opens).
  - **Final Wave**: `task_06` (`bin/d3nexus`, skill/reference docs, `CHANGELOG.md`, `scripts/verify.sh` Section 51, `tests/test_lfwh_e2e_acceptance.py` — blocked by `task_01`..`task_05`).
- **Post-Merge `v1.46.0` Sync & Consumer Charter Rollout**:
  1. Complete Stage 4 local merge into `main`, closing Observations `2391, 2392, 2402, 2418, 2422, 2423, 2424` and archiving stale `.devtool/state/full-auto-mode-skills.md`.
  2. Update `CHANGELOG.md` and `RELEASE_NOTES.md` for `1.46.0` and execute `bash scripts/release.sh 1.46.0 --local-only` to sync all local plugin directories without `git push`.
  3. Execute `./bin/d3nexus charter init --repo <path> --tier client-production` and `./bin/d3nexus doctor --repo <path>` across `D3Nexus`, `lyrics-sync`, and `nexus` (unstaged `.agents/config/charter.json` files ready for Role 1.0 review).

## Kanban Tasks Breakdown

1. [Task 01](task_01_unified_task_review_policy_and_contract_validation.md) — Create `scripts/_task_review_policy.py` (`ALLOWED_REVIEW_TIERS`, `HIGH_RISK_LABELS`, `count_non_test_production_modules`, `needs_task_review`) and enforce frontmatter `review_tier` validation in `check_task_contract.py` (`Obs 2392`) (`LFWH-HP-01`, `LFWH-EC-01`, `LFWH-AR-01`, `LFWH-FR-01`; `LCD-1`; `review_tier: "full"`).
2. [Task 02](task_02_runner_worktree_isolation_and_local_release_sync.md) — Clamp `lifecycle_runner.py` external review `--idle-timeout` to `>= 1800 s` + bootstrap `sys.path` (`Obs 2422`), wire `_task_review_policy`, auto-inject `<cwd>/bin` `PATH` + `D3NEXUS_KIT` (`Obs 2423`), fix `resume_context.py --complete --workspace-root` linked-worktree targeting (`Obs 2424`) + cached `quota_snapshot`, and add `scripts/release.sh --local-only` (`LFWH-HP-02`, `LFWH-EC-02`, `LFWH-ST-01`, `LFWH-AR-02`; `LCD-2`; `review_tier: "full"`).
3. [Task 03](task_03_quota_resets_charter_init_and_check_tasks_badge.md) — Add `resets` countdowns to `dev_config.py quota-check` (`Obs 2418`), add `show`, `validate`, and stack-aware `init` CLI subcommands to `scripts/project_charter.py`, and display `charter_tier` + `back_pressure` in `check_tasks.py` (`LFWH-HP-03`, `LFWH-EC-03`, `LFWH-ST-02`, `LFWH-FR-02`; `review_tier: "full"`).
4. [Task 04](task_04_pre_flight_doctor_command.md) — Implement `scripts/doctor.py` (`< 2 s` pre-flight checking charter, quality JSON syntax/placeholders, orphan worktrees & stale `Done` state ghosts, base branch cleanliness/back-pressure `Obs 2402`, and cross-family quota health) emitting `DOCTOR:` verdicts (`LFWH-HP-04`, `LFWH-EC-04`, `LFWH-ST-03`, `LFWH-FR-03`; `LCD-3`; `review_tier: "full"`).
5. [Task 05](task_05_post_merge_tune_advisor.md) — Implement read-only `scripts/tune_lifecycle.py` analyzing Comprehension Drift hotspots, `ADR 0002` Round-2 / unbacked-`oppose` telemetry, and `task-reviewer` observation density, emitting `TIGHTEN | LOOSEN | HOLD` proposals and `TUNE:` verdicts (`LFWH-HP-05`, `LFWH-EC-05`, `LFWH-ST-04`, `LFWH-AR-03`; `review_tier: "full"`).
6. [Task 06](task_06_cli_wiring_docs_sync_and_section51_acceptance.md) — Register `charter`, `doctor`, and `tune` alphabetically in `bin/d3nexus`, synchronize skill/reference docs and `CHANGELOG.md` within byte/word caps, register Section `"51"` suites in `scripts/verify.sh`, and validate full end-to-end CLI flow (`LFWH-HP-06`, `LFWH-EC-06`, `LFWH-AR-04`, `LFWH-FR-04`; `R10` load-bearing path; `review_tier: "full"`).

## Spec Errata

- **[SE-01] Centralizing `bin/d3nexus` subcommand registration in `task_06` and worktree `PATH` injection in `agy_dispatch.py` (Ref: Source Spec, Sections 2.2–2.6)**: While Spec §2.2–§2.5 listed `dev_config.py` alongside `agy_dispatch.py` for worktree `PATH` injection and mentioned `bin/d3nexus` registration per CLI module, `dev_config.py dispatch` delegates child environment setup through `agy_dispatch.py`, and `bin/d3nexus` (`84` lines) requires strict alphabetical `SUBCOMMANDS` ordering (`tests/test_vint_prove_reuse_and_faults_integration.py:831`). Placing `inject_worktree_kit_env` in `scripts/agy_dispatch.py` (`task_02`) and registering `"charter"`, `"doctor"`, and `"tune"` together in `bin/d3nexus` (`task_06`) eliminates all cross-task file overlaps across Waves 1–3.
- **[SE-02] Preserving `entry["quota_line"]` verbatim in `dev_config.py quota-check --json` (Ref: Source Spec, Section 2.3 and Section 5 Risk 1)**: `tests/test_fpg_dispatch_and_quota.py:735` asserts `out["personas"][0]["quota_line"] == "5H=80.0%"`. `cmd_quota_check` therefore keeps `entry["quota_line"]` unchanged, adds `entry["resets"]` (`{"5h": ..., "7d": ...}` or `{}`) as a sibling JSON key, and appends `; resets: ...` only to the human-readable stdout line when `resets` is non-empty.
- **[SE-03] Preserving tight word/byte caps by scoping documentation edits to high-headroom files (Ref: Source Spec, Section 2.6)**: Inspection of `main` showed `rules/CRITICAL_RULES.md` is at `8190 / 8192` bytes and `skills/dev-lifecycle/SKILL.md` is at `2489 / 2500` words (`tests/test_tto_docs_and_slimming.py:94`). Neither file requires edits for on-demand `charter` / `doctor` / `tune` CLIs; `task_06` updates `skills/dev-designer/SKILL.md` (trimming the 2 extra labels to reduce bytes), `skills/dev-lifecycle/references/orchestration-roles.md`, `skills/dev-lifecycle/references/project-charter.md`, `skills/dev-config/SKILL.md`, `skills/check-tasks/SKILL.md`, `README.md`, and `CHANGELOG.md`.

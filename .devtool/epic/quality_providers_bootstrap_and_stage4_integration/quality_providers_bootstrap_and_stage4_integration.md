# Quality Providers, Worktree Bootstrap, and Stage 4 Integration High-Level Design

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

- **Epic name**: `quality_providers_bootstrap_and_stage4_integration`
- **Status**: Packaged (2026-12-21)
- **PIC**: `lixitet`
- **Target release**: `d3nexus` `v1.48.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Batch 2B: Quality Providers, Worktree Bootstrap & Stage 4 Integration](2026-12-21-quality-providers-bootstrap-and-stage4-integration-design.md)
- **Change kind**: feature
- **Design model**: `gemini-4-carbon-high`

## Background

Batch 2B (`C-B3-10` + `C-B3-11` + `#2444, #2445`) addresses `14` open field observations (`13` fully resolved + `#2338` partially resolved with a tracked post-Batch-2C follow-up to wire `run_preflight()` into `verify_polyglot_registry.py`): `#2055`, `#0053`, `#2371`, `#2337`, `#2338`, `#2393`, `#2444`, `#2445`, `#2212`, `#2345`, `#2132`, `#2187`, `#2188`, `#2178`, across strictly isolated kit modules with zero file overlap against sibling batches (`Sub-Epic C1b` Section `"54"`, `Batch 2A-1` Section `"57"`, and `Batch 2C` Section `"59"`):

1. **Web quality harness & UI auditor gaps (`#2055`, `#0053`, `#2371`)**: `run_playwright_harness.py` defines `--test-cmd` with `nargs="+"`, aborting with exit `2` when child commands contain dashed flags like `npx --no-install playwright test`. `audit_ui_state_and_styles.py` omits `.next`, `.svelte-kit`, and `.nuxt` from `EXCLUDED_DIRS`, flags legitimate Vietnamese reduplicative prose (`song song`, `từ từ`, `luôn luôn`, `mãi mãi`, `nhanh nhanh`) as `duplicate_text`, misses spaced `className = '...'` DOM assignments, and reports `"not defined in any loaded stylesheet"` while scanning every stylesheet in the repository.
2. **Unsafe worker-slot symlink mounts & mobile quality provider parity (`#2337`, `#2338`)**: `_provider_manifest_common.py:validate_pool_mounts` allows `"mode": "symlink"` on mutable compiler/lock/coverage trees (`.gradle`, `.build`, `build`, `.dart_tool`, `target`), causing parallel-slot lock contention and coverage overwrites. Mobile validators (`validate_{android,ios,flutter}_quality.py`) and `scaffold_quality_manifest.py` lack `< 12 GiB` free-disk preflight guards, safe `*.profraw` cleanup, `heavy_capabilities` defaults, and `capability_cache.test.closure` doc/ledger exclusion checks.
3. **Unbounded Rust non-`debug` target growth, cold Flutter FFI dylibs & `--rfc` CLI drift (`#2393`, `#2444`, `#2445`)**: `scripts/_worktree_storage.py` only sweeps `target/debug` on SHA-lagging warm runs, skips sweeps on optional step failures, and hides `WARM_SWEEP_STATUS=skipped` in detached logs. `bootstrap_worktree.sh` and `validate_flutter_quality.py` do not invoke `scripts/ensure_bindings_flutter.sh` when present. `sync_contracts.py` registers `--rfc` with `action="append"` despite `SKILL.md` documenting multi-value `--rfc <ID> ...`.
4. **Stage 4 rebase SHA breakage & uncollected post-rebase test paths (`#2212`, `#2345`)**: `integrate_branch.py` rejects hyphenated `[SCOPE]` titles in `TITLE_RE`, does not warn when `GATE_LEDGER.md` or `handoff.md` pins commit SHAs about to be rewritten by rebase, offers no merge-base-into-branch strategy, and does not emit `changed_test_files` in `verify-tier`.
5. **Narrow conflict detection & split SDD worktree ledgers (`#2132`, `#2187`, `#2188`, `#2178`)**: `sync_task_status.py check-conflicts` reads only active `.devtool/features/` tasks, missing off-board plans (`docs/superpowers/plans/`), `.devtool/state/` snapshots, sibling HLD queue reorders / skipped `backlog` epics, and shared runtime-surface interactions. `sdd-workspace` resolves from `--show-toplevel`, splitting a single plan's ledger and briefs across main checkout and linked worktrees.

## Goals and Non-Goals

### Goals

1. **Web Harness & UI Audit Hardening (`#2055`, `#0053`, `#2371`)**: Switch `--test-cmd` to `argparse.REMAINDER` (stripping optional leading `"--"` and rejecting empty argv); exclude `.next`, `.svelte-kit`, `.nuxt`; allowlist common Vietnamese reduplicative words consistently in both audit and base-ref filtering; match spaced `className = '...'`; scope orphaned-class checks to page-linked local stylesheets when resolvable and reword repo-wide fallback messages accurately.
2. **Pool Mount Safety & Mobile Quality Provider Parity (`#2337`, `#2338`)**: Reject `"mode": "symlink"` on `.gradle`, `.build`, `build`, `.dart_tool`, and `target` in `validate_pool_mounts` (`forbidden_symlink_pool_mount`, documented in `provider-registry-contract.md`); add shared `< 12 GiB` disk headroom and safe `*.profraw` sweep helpers; expose `--preflight` / `run_preflight()` and `docs`/`.devtool` test-closure guards in Android, iOS, and Flutter validators (automatic Gate-4 invocation inside `verify_polyglot_registry.py` is deferred until after Batch 2C lands); emit `heavy_capabilities` defaults and iOS `ArchTests/.build` `cow_copy` mounts in `scaffold_quality_manifest.py`.
3. **Rust Non-Debug Sweep, Flutter FFI Bootstrap & `--rfc` Alignment (`#2393`, `#2444`, `#2445`)**: Add age-based non-`debug` Cargo profile eviction, size/age re-warm triggers in `maybe_trigger_warm_base`, partial-step sweep on optional failures, and `WARM_SWEEP_WARNING` propagation into `bootstrap-seed`/`bootstrap_worktree.sh`; invoke `scripts/ensure_bindings_flutter.sh` idempotently in `bootstrap_worktree.sh` and `validate_flutter_quality.py`; switch `sync_contracts.py --rfc` to `action="extend", nargs="+"` and align `SKILL.md`.
4. **Stage 4 Integration Safety, Multi-Surface Conflict Audit & SDD Anchoring (`#2212`, `#2345`, `#2132`, `#2187`, `#2188`, `#2178`)**: Allow hyphens in `TITLE_RE`, warn on SHA-pinned handoff/ledger refs in `preflight`, add `rebase --strategy merge`, and emit `changed_test_files` in `verify-tier`; preserve `check_epic_file_conflicts()` while adding `analyze_epic_conflicts()` across off-board plans, `.devtool/state/` (excluding `quality_active.json`, `review_runtime.json`, `*.lock`), sibling HLD Status/ordering notes + skipped `backlog` epics, and shared runtime surfaces; anchor `sdd-workspace` via `SDD_WORKSPACE` / `--git-common-dir` and document Finish cleanup in `SKILL.md`.
5. **Section `"58"` Verification Registration**: Register all five `tests/test_qpbs_*_integration.py` suites under Section `"58"` of `scripts/verify.sh` and validate end-to-end acceptance.

### Non-Goals

- Touching `verify_polyglot_registry.py` (owned by Batch 2C), `package_epic.py`, `check_epic_readiness.py`, `check_task_contract.py`, `task_contract.py`, `manage_worker_pool.py`, `scripts/dev_config.py`, or `scripts/resume_context.py`.
- Modifying external target mobile repositories (`android_digital_wallet`, `ios_digital_wallet`, `nexus`); this epic codifies the reusable guards, preflight hooks, and scaffolder templates inside `ai-agent-tools`.
- Changing the `dict[str, list[str]]` return type of `check_epic_file_conflicts()`.
- Adding a headless browser runner inside `audit_ui_state_and_styles.py`.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1A["Wave 1A: Web Harness and UI Audit (task_01)"]
        PW["run_playwright_harness.py: argparse.REMAINDER"]
        UIA["audit_ui_state_and_styles.py: excludes, reduplicatives, spaced className, sheet scope"]
    end

    subgraph W1B["Wave 1B: Pool Mounts and Mobile Providers (task_02)"]
        PMC["_provider_manifest_common.py: forbidden symlink mounts, disk and profraw helpers"]
        MOB["validate_{android,ios,flutter}_quality.py + scaffold_quality_manifest.py"]
    end

    subgraph W2A["Wave 2A: Storage Sweep, FFI Bootstrap, and RFC CLI (task_03)"]
        WS["scripts/_worktree_storage.py: non-debug profiles, size/age trigger, sweep warnings"]
        BW["bootstrap_worktree.sh + validate_flutter_quality.py FFI preflight"]
        SC["sync_contracts.py --rfc extend+ + SKILL.md"]
    end

    subgraph W2B["Wave 2B: Stage 4 Integration, Conflicts, and SDD (task_04)"]
        IB["integrate_branch.py: hyphen TITLE_RE, SHA preflight, --strategy merge, changed_test_files"]
        STS["sync_task_status.py: analyze_epic_conflicts (off-board, ordering, runtime surfaces)"]
        SDD["sdd-workspace + SKILL.md: SDD_WORKSPACE and --git-common-dir"]
    end

    subgraph W3["Wave 3: Section 58 Verification and Acceptance (task_05)"]
        V58["scripts/verify.sh Section 58 + test_qpbs_e2e_acceptance_integration.py"]
    end

    PW --> V58
    UIA --> V58
    PMC --> WS
    MOB --> BW
    WS --> V58
    BW --> V58
    SC --> V58
    IB --> V58
    STS --> V58
    SDD --> V58
```

## Feature Maintenance Map

| To change this | Edit here | Then run |
|---|---|---|
| Playwright harness `--test-cmd` CLI forwarding | `skills/web-quality-check/resources/scripts/run_playwright_harness.py` | `tests/test_qpbs_web_harness_and_ui_audit_integration.py`, `tests/test_v142_quality_providers.py` |
| UI audit directory exclusions, Vietnamese reduplicative allowlist, `CLASS_REF_PATTERN`, or per-page stylesheet scoping | `skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py` | `tests/test_qpbs_web_harness_and_ui_audit_integration.py`, `tests/test_ohk_web_ui_audit.py` |
| Mutable build-dir symlink rejection or shared `< 12 GiB` disk / `*.profraw` helpers | `skills/quality_check/resources/scripts/_provider_manifest_common.py` | `tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py`, `tests/test_awso_pool_mounts_and_bootstrap.py` |
| Mobile provider disk/profraw preflight, doc-closure guards, or `heavy_capabilities` scaffolding | `skills/{android,ios,flutter}-quality-check/resources/scripts/validate_*_quality.py`, `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py` | `tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py`, `tests/test_plq_quality_contracts_and_scaffolder.py` |
| Rust non-`debug` profile sweep, size/age warm triggers, partial sweep, or `WARM_SWEEP_WARNING` | `scripts/_worktree_storage.py` | `tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py`, `tests/test_rwc_rust_warm_sweep.py`, `tests/test_rwc_rust_warm_cache.py` |
| Flutter host FFI dylib preflight (`scripts/ensure_bindings_flutter.sh`) | `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`, `skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py` | `tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py`, `tests/test_v142_quality_providers.py` |
| Multi-value `--rfc` parsing on `check` and `ack` | `skills/sync-shared-contracts/resources/scripts/sync_contracts.py`, `skills/sync-shared-contracts/SKILL.md` | `tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py`, `tests/test_asdl_sync_contracts_integration.py` |
| Hyphenated `TITLE_RE`, SHA-pinned preflight warnings, `--strategy merge`, or `changed_test_files` | `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py` | `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py`, `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py` |
| Off-board plan/state scan, sibling ordering notes, `backlog` skips, or runtime-surface warnings | `skills/dev-implementation/resources/scripts/sync_task_status.py` | `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py`, `tests/test_phase3_watchdog_se12_and_c7.py` |
| `SDD_WORKSPACE` and `--git-common-dir` workspace anchoring | `skills/subagent-driven-development/scripts/sdd-workspace`, `skills/subagent-driven-development/SKILL.md` | `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py` |
| Section `"58"` registration and cross-subsystem acceptance | `scripts/verify.sh`, `tests/test_qpbs_e2e_acceptance_integration.py` | `tests/test_qpbs_e2e_acceptance_integration.py`, `env VERIFY_SH_ACTIVE=1 bash scripts/verify.sh --static-only --quiet` |

## Module Contracts and Interfaces

### 1. Web Quality Harness & UI Audit (`task_01`, `LCD-1`)

- **`skills/web-quality-check/resources/scripts/run_playwright_harness.py` (`L320-L355`)**:
  - Change `--test-cmd` from `nargs="+"` to `nargs=argparse.REMAINDER, required=True`.
  - Normalize `test_cmd = list(args.test_cmd)`: if `test_cmd and test_cmd[0] == "--"`, pop the leading `"--"`; if `not test_cmd`, call `parser.error("--test-cmd requires at least one command token")`.
- **`skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py` (`L32-L60`, `L520-L538`, `L745-L915`)**:
  - Add only `".next"`, `".svelte-kit"`, `".nuxt"` to `EXCLUDED_DIRS` (leaving `public/` and `vendor/` stylesheets and HTML pages audited). Apply `vendor`/`public`/`*.min.js` filtering **only** to the newly added `*.js`/`*.ts` DOM-builder candidate discovery.
  - Add `REDUPLICATIVE_ALLOWLIST = frozenset({"song", "từ", "luôn", "mãi", "nhanh", "chậm", "nhẹ", "nhỏ", "dần", "lần", "ngày", "mỗi"})` and iterate via `DUPLICATE_PHRASE_PATTERN.finditer(line)` (skipping allowlisted phrases and reporting the first non-allowlisted match) in both `_duplicate_phrase_counts()` and `audit_text_truncation_and_overflow()`.
  - Update `CLASS_REF_PATTERN` (`L56`) to `re.compile(r"""\b(?:class|className)\s*=\s*['"]([^'"]+)['"]""")` and include non-minified `*.js`/`*.ts` DOM-builder scripts (excluding `vendor/`, `public/`, `*.min.js`) in `audit_orphaned_classes_and_styles()`.
  - Add `_resolve_page_stylesheets(cf: Path, content: str, repo_root: Path) -> set[str] | None` (`LCD-1`): apply page-scoped lookup **only** on full standalone documents (containing `<!doctype` or `<html` case-insensitively, and absent `{% extends`, `{% include`, `{% import`, `<slot`, `<Layout`, and ESM `.css` imports) that declare `>= 1` local `<link ... rel="stylesheet" ... href="...">` tag where **no** stylesheet `<link>` href is interpolated or unresolvable (every local href resolves inside `repo_root`). When page-scoped, emit `"Referenced CSS class '{cls}' in '{rel_path}' is not defined in any stylesheet linked by this page."` and evaluate base-ref suppression in `_filter_preexisting_base_findings()` against the page's linked-sheet scope at `base_ref`; otherwise fall back to repo-wide `defined_classes` and emit `"Referenced CSS class '{cls}' in '{rel_path}' is not defined in any stylesheet of the repository."`

### 2. Pool Mount Safety & Mobile Quality Providers (`task_02`)

- **`skills/quality_check/resources/scripts/_provider_manifest_common.py` (`L130-L195`) & `skills/quality_check/references/provider-registry-contract.md`**:
  - Add `FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS = frozenset({".gradle", ".build", "build", ".dart_tool", "target"})` and document `forbidden_symlink_pool_mount` in `provider-registry-contract.md`.
  - In `validate_pool_mounts()`, when `mount_mode == "symlink"` and `is_safe_relative_path(mount_path)`, reject any path containing a segment in `FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS` with `code="forbidden_symlink_pool_mount"`, `field=f"pool_mounts[{idx}].mode"`.
  - Export `DEFAULT_MIN_FREE_DISK_GB = 12.0`, `DEFAULT_PROFRAW_MIN_AGE_SECONDS = 30.0`, `check_free_disk_headroom(path: Path, *, min_free_gb: float = DEFAULT_MIN_FREE_DISK_GB) -> dict[str, Any] | None`, `sweep_stale_profraw(root: Path, *, min_age_seconds: float = DEFAULT_PROFRAW_MIN_AGE_SECONDS, search_dirs: Sequence[Path] | None = None) -> list[Path]` (pruning `.git`, `.worktrees`, `node_modules`, `target`, `build`, `.dart_tool`, `Pods`, `DerivedData` so concurrent Rust `target/llvm-cov-target/*.profraw` files are never touched), and `validate_mobile_test_closure_hygiene(config: dict[str, Any]) -> list[dict[str, Any]]` (flagging `docs` or `.devtool` path prefixes inside `capability_cache.test.closure` with `code="non_hermetic_test_closure"`).
- **`skills/{android,ios,flutter}-quality-check/resources/scripts/validate_*_quality.py`**:
  - Call `validate_mobile_test_closure_hygiene(config)` inside `validate_android_config`, `validate_ios_config`, and `validate_flutter_config`.
  - Expose `run_preflight(repo_root: Path | str, *, min_free_gb: float = 12.0, sweep_profraw: bool = True) -> dict[str, Any]` and `--preflight [--repo-root <path>]` CLI flags (defaulting `--repo-root` to the config file's repository root) returning `{"status": "PASS" | "BLOCKED", "findings": [...], "swept_profraw": [...]}`. (Automatic invocation from `verify_polyglot_registry.py` is tracked as a post-Batch-2C follow-up card.)
  - Add optional `min_free_gb: float | None = None` to `validate_flutter_quality.run_capabilities()` (reading `D3NEXUS_DISK_MIN_GB` from `child_env` if `min_free_gb is None`, leaving pinned host-disk tests deterministic) and sweep profraw with `DEFAULT_PROFRAW_MIN_AGE_SECONDS`.
- **`skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py` (`L73`, `L1011-L1075`)**:
  - Widen `_STACK_POOL_MOUNTS` and `build_pool_mounts()` annotations to `dict[str, list[dict[str, Any]]]` / `list[dict[str, Any]]`.
  - Add `heavy_capabilities` to `PLATFORM_CONFIGS["android"]`, `PLATFORM_CONFIGS["ios"]`, and `PLATFORM_CONFIGS["flutter"]`.
  - In `build_pool_mounts()` (invoked by `build_registry_data()` and `scaffold_quality_manifests()`), append `{"path": "ArchTests/.build", "mode": "cow_copy", "optional": True}` when `"ios"` is detected and `(repo_root / "ArchTests").is_dir()`.

### 3. Rust Base Target Sweep, Flutter FFI Bootstrap & `--rfc` CLI (`task_03`, `LCD-2`)

- **`scripts/_worktree_storage.py` (`L2053-L2125`, `L2400-L2560`, `LCD-2`)**:
  - Add `DEFAULT_RUST_PROFILE_MAX_AGE_DAYS = 14.0`, `DEFAULT_WARM_TARGET_MAX_GB = 25.0`, `DEFAULT_WARM_MAX_AGE_DAYS = 7.0`, and `sweep_stale_rust_profiles(target_dir: Path, *, max_age_days: float = DEFAULT_RUST_PROFILE_MAX_AGE_DAYS, dry_run: bool = False, list_processes=None) -> SweepResult` (flocking every `.cargo-lock` up to depth 2 under each candidate, skipping `criterion` and directories lacking both `.cargo-lock` and `.fingerprint`, and honoring `D3NEXUS_WARM_SWEEP=0` / `dry-run`).
  - In `_warm_locked()`: collect `artifact_logs` for every Cargo step that exited `0`; when all required steps pass (even if an optional step like `clippy` failed) and `sweep_mode != "0"`, run `sweep_stale_rust_units` on the succeeded step logs plus `sweep_stale_rust_profiles`, and persist `"sweep_status"`, `"sweep_detail"`, `"size_triggered_sha"`, and `"target_bytes"` inside `target/.d3nexus-warm.json`.
  - In `maybe_trigger_warm_base()`: read `D3NEXUS_WARM_TARGET_MAX_GB` (default `25.0`) and `D3NEXUS_WARM_MAX_AGE_DAYS` (default `7.0`); when `stack == "rust"` and `stamp["sha"] == head_sha`, also treat as lagging if (a) numeric `stamp.get("finished_at")` is older than `max_age_days * 86400` seconds (missing `finished_at` stays `"fresh"`), or (b) `stamp.get("size_triggered_sha") != head_sha` and non-symlink apparent size of `repo_root / "target"` exceeds `max_target_gb * (1024 ** 3)` bytes (firing the size trigger at most once per stamp SHA).
  - In `bootstrap-seed` CLI output: if `read_warm_stamp(repo_root, "rust")` records `sweep_status == "skipped"`, print `WARM_SWEEP_WARNING=<detail>`.
- **`skills/dev-implementation/resources/scripts/bootstrap_worktree.sh` (`L255-L290`, `L530-L561`) & `validate_flutter_quality.py` (`L420-L450`)**:
  - Surface `WARM_SWEEP_WARNING` to `stderr` in `bootstrap_worktree.sh`.
  - After the entire Dart/Melos `if/elif/else/fi` bootstrap block (covering CoW-seeded `.dart_tool` as well), if `$WORKTREE_PATH/scripts/ensure_bindings_flutter.sh` is a regular file, run `(cd "$WORKTREE_PATH" && bash ./scripts/ensure_bindings_flutter.sh)` and call `_restore_ide_title_before_exit` before exiting non-zero on failure.
  - In `validate_flutter_quality.run_capabilities()`, before the first test/coverage capability, if `(root_path / "scripts" / "ensure_bindings_flutter.sh").is_file()`, execute `["bash", str(script)]` once in `root_path`; on non-zero exit, emit a `BLOCKED` check/blocker (`code="ffi_bindings_preflight_failed"`) without running the broken test suite.
- **`skills/sync-shared-contracts/resources/scripts/sync_contracts.py` (`L3185-L3225`) & `skills/sync-shared-contracts/SKILL.md` (`L68-L100`)**:
  - Change `--rfc` on `p_check` and `p_ack` to `action="extend", nargs="+"` and update `SKILL.md` synopsis/examples to show both multi-value and repeatable forms.

### 4. Stage 4 Integration, Conflict Checker & SDD Anchoring (`task_04`, `LCD-3`)

- **`skills/finishing-a-development-branch/resources/scripts/integrate_branch.py` (`L55`, `L315-L490`, `L655-L680`, `LCD-3`) & `skills/finishing-a-development-branch/SKILL.md`**:
  - Update `TITLE_RE = re.compile(r"^\[[A-Z0-9_-]+\] \S(.*[^.\s])?$")`.
  - Add `_find_sha_pinned_refs(since: str, head: str) -> list[dict[str, str]]` scanning `.devtool/GATE_LEDGER.md` and `.devtool/epic/*/handoff.md` (excluding `*.vi.md`) for 7–40 char hex SHAs of commits in `since..head`; include `"sha_pinned_refs"` in `cmd_preflight` and append a warning recommending `--strategy merge`.
  - Add `--strategy` (`choices=("rebase", "merge")`, default `"rebase"`) to `rebase` subcommand (documented in `finishing-a-development-branch/SKILL.md`): `--strategy merge` creates `backup/<branch>` and runs `git merge --no-ff --no-edit <base>` preserving commit SHAs, with `--continue` / `--abort` supporting `merge_in_progress()`; guard `cmd_verify_tier` and `cmd_land` with `merge_in_progress()` refusals and report `"merge-in-progress"` in `cmd_preflight`.
  - Add `_changed_test_files(since: str, head: str) -> list[str]` (`git diff --name-only --no-renames --diff-filter=ACMR`) and emit `"changed_test_files"` in `cmd_verify_tier`.
- **`skills/dev-implementation/resources/scripts/sync_task_status.py` (`L1921-L1995`, `L2170-L2180`, `L2310-L2325`, `LCD-3`)**:
  - Keep `check_epic_file_conflicts(root: Path, epic_dir: str) -> dict[str, list[str]]` unchanged.
  - Add `analyze_epic_conflicts(root: Path, epic_dir: str) -> dict[str, Any]` returning `active_conflicts`, `off_board_overlaps` (scanning `docs/superpowers/plans/*.md` and direct text files under `.devtool/state/` excluding `*.vi.md`, `quality_active.json`, `review_runtime.json`, `pending_decision.json`, `full_auto_mode.json`, `*.jsonl`, `*.heartbeat.json`, `*.pipeline.json`, `*.lock`, `*.tmp`, `.tmp-*`, and `<epic_dir>.md` / on-board epic state files), `skipped_backlog_epics`, `sibling_ordering_notes` (scanning sibling `.devtool/epic/*/<sibling>.md` Status & ordering lines naming `epic_dir`/`target_slug`), and `runtime_surface_warnings` (same-screen/shared-surface + singular-ownership contract heuristic).
  - Add `--json` flag to `check-conflicts` CLI while keeping exit `1` on `active_conflicts` and exit `0` with structured diagnostic summary otherwise.
- **`skills/subagent-driven-development/scripts/sdd-workspace` & `skills/subagent-driven-development/SKILL.md`**:
  - Treat non-empty `SDD_WORKSPACE` as the **base directory** and append `/$slug` (`dir="$SDD_WORKSPACE/$slug"`) so per-plan isolation is preserved; otherwise resolve `root` via `dirname "$(git rev-parse --path-format=absolute --git-common-dir)"` with fallback to `git rev-parse --show-toplevel`. Document `SDD_WORKSPACE` anchoring (noting that main-checkout writes sit outside a linked worktree's cwd) and multi-worktree Finish cleanup in `SKILL.md`.

### 5. Section `"58"` Verification Registration & E2E Acceptance (`task_05`)

- **`scripts/verify.sh` & `tests/test_qpbs_e2e_acceptance_integration.py`**:
  - Register all five `tests/test_qpbs_*_integration.py` suites under Section `"58"` of `scripts/verify.sh`, marking `tests/test_qpbs_e2e_acceptance_integration.py` smoke-eligible (`True`), and run cross-subsystem acceptance plus `verify.sh --static-only --quiet`.

## Least-Confident Decisions

### LCD-1: Per-page `<link rel="stylesheet">` local-sheet scoping vs repo-wide fallback in `audit_ui_state_and_styles.py`

- **Assumption**: Full standalone documents (containing `<!doctype` or `<html`, and absent `{% extends`, `{% include`, `{% import`, `<slot`, `<Layout`, and ESM `.css` imports) whose stylesheet `<link>` tags have zero template-interpolated or unresolvable hrefs expect every referenced class to live in those linked sheets (or inline `<style>`), while any template with composition directives or interpolated/unresolvable stylesheet links falls back safely to repo-wide `defined_classes`.
- **If wrong**: A server-side template using an unlisted custom include syntax that injects extra stylesheets at runtime could trigger false-positive `orphaned_class` findings; stop condition is any false positive in `QPBS-ST-01` or `test_ohk_web_ui_audit.py`, which triggers broadening the fallback guard.
- **Tasks**: `task_01_web_harness_and_ui_audit.md`

### LCD-2: Rust non-`debug` profile age eviction and `maybe_trigger_warm_base` size/age thresholds under existing warm-cache tests

- **Assumption**: Defaulting `D3NEXUS_WARM_TARGET_MAX_GB = 25.0`, `D3NEXUS_WARM_MAX_AGE_DAYS = 7.0`, and treating warm stamps without a numeric `finished_at` field as non-expired keeps all existing synthetic warm-cache tests returning `"fresh"` while triggering timely eviction on real multi-gigabyte Cargo `target/` directories.
- **If wrong**: Either an existing test fixture with an old `finished_at` flips from `"fresh"` to `"spawned"`, or a non-`debug` profile directory holding an active nested lock is evicted prematurely.
- **Tasks**: `task_03_rust_sweep_ffi_bootstrap_and_rfc_cli.md`

### LCD-3: `integrate_branch.py rebase --strategy merge` compatibility with `verify-tier` / `land` and `check-conflicts` off-board/runtime-surface heuristics

- **Assumption**: Merging `base` into the epic branch (`--strategy merge`) satisfies `is_ancestor(old_base, sha)` for `cmd_land` and `normalised_diff(since, backup) == normalised_diff(onto, head)` for `cmd_verify_tier`, and keeping `analyze_epic_conflicts()` off-board/ordering/runtime-surface findings informational preserves all existing `check-conflicts` exit-code contracts.
- **If wrong**: `cmd_verify_tier` could misclassify a clean merge-base-into-branch as `"conflicts"` (or `"noop"`), or `check-conflicts` heuristics could emit noisy false positives on unrelated `.devtool/state/` files.
- **Tasks**: `task_04_stage4_integration_conflicts_and_sdd.md`

## Impact Analysis

- **Check 1 Upstream Conflict Status**: 🟢 Clean against `main` (`7ee84150`), zero overlap with sibling batches (`Sub-Epic C1b`, `Batch 2A-1`, `Batch 2C`).
- **Paired & Regression Suites Audited**: `tests/test_ohk_web_ui_audit.py`, `tests/test_v142_quality_providers.py`, `tests/test_awso_pool_mounts_and_bootstrap.py`, `tests/test_plq_quality_contracts_and_scaffolder.py`, `tests/test_rwc_rust_warm_sweep.py`, `tests/test_rwc_rust_warm_cache.py`, `tests/test_dwpc_dart_storage_and_bootstrap.py`, `tests/test_asdl_sync_contracts_integration.py`, `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, and `tests/test_multi_epic_governance_acceptance.py`.
- **Unprotected File Addressed**: `skills/subagent-driven-development/scripts/sdd-workspace` currently has zero paired tests; `task_04` establishes full integration coverage in `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py`.

## Shared Contract Impact

None — self-contained feature inside `ai-agent-tools` (`shared-contracts/` is absent). `#2445` updates only the `--rfc` argparse definition in `sync_contracts.py` and its CLI synopsis in `SKILL.md`.

## Integration Test Plan and Boundary Matrix

| Subsystem | Boundary / Fault Surface | Integration Suite |
|---|---|---|
| Web Harness & UI Audit | Dashed `--test-cmd` flags, empty `--test-cmd`, `.next`/`.svelte-kit`/`.nuxt` excludes, Vietnamese reduplicatives, spaced `className =`, per-page vs repo-wide stylesheet scope | `tests/test_qpbs_web_harness_and_ui_audit_integration.py` |
| Pool Mounts & Mobile Providers | Symlink mounts on `.gradle`/`.build`/`build`/`.dart_tool`/`target`, `< 12 GiB` disk block, symlink-safe `*.profraw` sweep, `docs`/`.devtool` test-closure guard, `heavy_capabilities` + `ArchTests/.build` scaffolding | `tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py` |
| Rust Sweep, FFI Bootstrap & `--rfc` CLI | Non-`debug` profile age eviction, locked-profile skip, size/age warm triggers, partial sweep on optional failure, `WARM_SWEEP_WARNING`, `ensure_bindings_flutter.sh` bootstrap & preflight, multi-value + repeatable `--rfc` | `tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py` |
| Stage 4 Integration, Conflicts & SDD | Hyphenated `TITLE_RE`, SHA-pinned `GATE_LEDGER.md`/`handoff.md` preflight warning, `--strategy merge` + `verify-tier` + `land`, `changed_test_files`, off-board plans/`.devtool/state/` (excluding sentinels), sibling HLD ordering + `backlog` skips, runtime-surface warnings, `SDD_WORKSPACE` / `--git-common-dir` | `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py` |
| End-to-End Acceptance | Cross-subsystem acceptance, Section `"58"` registration in `scripts/verify.sh`, `verify.sh --static-only --quiet`, `check_document.py` on modified docs | `tests/test_qpbs_e2e_acceptance_integration.py` |

## Verification Environment

- **Data Isolation**: Every test runs exclusively against `tmp_path` directories and isolated temporary git repositories; live checkout `.devtool/state/` is never mutated (sentinel snapshots exclude `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*`).
- **Forbidden Live Stores**: `$HOME/.d3nexus/`, live `$REAL_HOME/antigravity_homes/`, and tracked `.devtool/state/` files.
- **Needs Vars**: none (all Tier C1 suites are hermetic host tests `< 5s`).
Integration test roots: tests/
Protected paths: .agents/quality/**, .devtool/epic/quality_providers_bootstrap_and_stage4_integration/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/qpbs-integration.xml tests/test_qpbs_web_harness_and_ui_audit_integration.py tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py tests/test_qpbs_stage4_conflicts_and_sdd_integration.py tests/test_qpbs_e2e_acceptance_integration.py -> build/test-results/qpbs-integration.xml

## Comprehensive BDD Scenario Coverage

All `25` scenarios in [bdd_scenarios.md](bdd_scenarios.md) (`QPBS-HP-01..05`, `QPBS-EC-01..05`, `QPBS-ST-01..05`, `QPBS-AR-01..05`, `QPBS-FR-01..05`) are assigned `1:1` across the five tasks (`5` scenarios per task) and verified by Tier C1 integration suites under `tests/`.

## Rollout Strategy and Mitigation

- **Wave Ordering**: Wave 1 (`task_01` || `task_02`) -> Wave 2 (`task_03` || `task_04`) -> Wave 3 (`task_05`). `validate_flutter_quality.py` is edited strictly sequentially (`task_02` then `task_03`), guaranteeing zero parallel write overlap.
- **Rollback**: Each task is a self-contained commit on the epic branch; reverting any task restores prior behavior cleanly without schema migrations.
- **Observation Archival**: Close the `14` observations via `./bin/d3nexus obs-close` only after Stage 4 lands on `main`.

## Kanban Tasks Breakdown

- [Task 01: Web Playwright Harness & UI Audit Hardening](task_01_web_harness_and_ui_audit.md) — Wave 1 (`#2055`, `#0053`, `#2371`; `Covers: QPBS-HP-01, QPBS-EC-01, QPBS-ST-01, QPBS-AR-01, QPBS-FR-01`; `review_tier: "full"`)
- [Task 02: Pool Mount Symlink Guard & Mobile Quality Provider Parity](task_02_pool_mounts_and_mobile_providers.md) — Wave 1 (`#2337`, `#2338`; `Covers: QPBS-HP-02, QPBS-EC-02, QPBS-ST-02, QPBS-AR-02, QPBS-FR-02`; `review_tier: "full"`)
- [Task 03: Rust Non-Debug Sweep, Flutter FFI Bootstrap & `--rfc` CLI Alignment](task_03_rust_sweep_ffi_bootstrap_and_rfc_cli.md) — Wave 2 (`#2393`, `#2444`, `#2445`; `Covers: QPBS-HP-03, QPBS-EC-03, QPBS-ST-03, QPBS-AR-03, QPBS-FR-03`; `review_tier: "full"`)
- [Task 04: Stage 4 Integration Safety, Multi-Surface Conflict Audit & SDD Anchoring](task_04_stage4_integration_conflicts_and_sdd.md) — Wave 2 (`#2212`, `#2345`, `#2132`, `#2187`, `#2188`, `#2178`; `Covers: QPBS-HP-04, QPBS-EC-04, QPBS-ST-04, QPBS-AR-04, QPBS-FR-04`; `review_tier: "full"`)
- [Task 05: Section 58 Verification Registration & End-to-End Acceptance](task_05_verify_section58_and_e2e_acceptance.md) — Wave 3 (All `14` observations; `Covers: QPBS-HP-05, QPBS-EC-05, QPBS-ST-05, QPBS-AR-05, QPBS-FR-05`; `review_tier: "full"`)

## Spec Errata

- **[SE-01] Web UI Audit**: `#0053` partial grounding correction — `EXCLUDED_DIRS` in `audit_ui_state_and_styles.py:29-42` already includes `"dist"`, `".astro"`, and `"target"` on `main`; only `".next"`, `".svelte-kit"`, and `".nuxt"` are newly added alongside `REDUPLICATIVE_ALLOWLIST`.
- **[SE-02] Pinned Test Paths**: Existing `integrate_branch.py` unit tests live at `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py` (not `tests/test_integrate_branch.py`), and `tests/test_sdd_*.py` does not exist prior to this epic.

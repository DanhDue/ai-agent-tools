# Batch 2B: Quality Providers, Worktree Bootstrap & Stage 4 Integration

- **Status**: Approved (Gate 1)
- **Date**: 2026-12-21
- **PIC**: lixitet
- **Epic Slug**: `quality_providers_bootstrap_and_stage4_integration`
- **Source Observations**: `#2055`, `#0053`, `#2371`, `#2337`, `#2338`, `#2393`, `#2444`, `#2445`, `#2212`, `#2345`, `#2132`, `#2187`, `#2188`, `#2178` (`14` open observations)
- **Base Commit Audited**: `4bf740a478f3da9691175f8ab578a136c17ce35b` (`main`)
- **Reserved Verify Section**: Section `"58"` in `scripts/verify.sh`

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [1. Problem Statement & Scope Boundaries](#1-problem-statement--scope-boundaries)
- [2. Architecture & Component Design](#2-architecture--component-design)
  - [2.1 Web Quality Harness & UI Audit (`#2055`, `#0053`, `#2371`)](#21-web-quality-harness--ui-audit-2055-0053-2371)
  - [2.2 Pool Mount Safety & Mobile Quality Provider Parity (`#2337`, `#2338`)](#22-pool-mount-safety--mobile-quality-provider-parity-2337-2338)
  - [2.3 Rust Base Target Sweep, FFI Worktree Bootstrap & `--rfc` CLI Alignment (`#2393`, `#2444`, `#2445`)](#23-rust-base-target-sweep-ffi-worktree-bootstrap----rfc-cli-alignment-2393-2444-2445)
  - [2.4 Stage 4 Branch Integration & Post-Rebase Collection Proof (`#2212`, `#2345`)](#24-stage-4-branch-integration--post-rebase-collection-proof-2212-2345)
  - [2.5 Multi-Surface Conflict Checker & SDD Worktree Anchoring (`#2132`, `#2187`, `#2188`, `#2178`)](#25-multi-surface-conflict-checker--sdd-worktree-anchoring-2132-2187-2188-2178)
- [3. Pinned Existing-Test Audit](#3-pinned-existing-test-audit)
- [4. Concurrency, Bounds & Error Handling](#4-concurrency-bounds--error-handling)
- [5. Wave & Task Decomposition Plan](#5-wave--task-decomposition-plan)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

---

## Premises Checked Against the Repository

| Premise | Repository Shows | Consequence |
|---|---|---|
| `#2055`: `run_playwright_harness.py` uses `nargs="+"` on `--test-cmd` | Confirmed at `skills/web-quality-check/resources/scripts/run_playwright_harness.py:323-325`. | Switch to `nargs=argparse.REMAINDER`, strip optional leading `"--"`, and reject empty argv. |
| `#0053`: `audit_ui_state_and_styles.py` lacks `dist`, `.astro`, `.next`, `.svelte-kit`, `.nuxt`, `target` in `EXCLUDED_DIRS` and flags Vietnamese reduplicatives | **Partially refuted**: `EXCLUDED_DIRS` (`audit_ui_state_and_styles.py:29-42`) already contains `"dist"`, `".astro"`, and `"target"`, but is missing `".next"`, `".svelte-kit"`, `".nuxt"`. No reduplicative allowlist exists in `_duplicate_phrase_counts` (`L495-505`) or `audit_text_truncation_and_overflow` (`L888-908`). | Add the three missing framework cache dirs and a shared `REDUPLICATIVE_ALLOWLIST` applied in both functions (including base-ref diff filtering). |
| `#2371`: `CLASS_REF_PATTERN` misses spaced `className =` and finding claims `"loaded stylesheet"` | Confirmed at `audit_ui_state_and_styles.py:53` (`(?:class|className)=['"]...`) and `L824` (`"not defined in any loaded stylesheet."`). | Allow optional whitespace around `=`, add per-page `<link rel="stylesheet">` local-sheet scoping when a page declares resolvable local sheets, and reword repo-wide fallback findings to `"not defined in any stylesheet of the repository."` |
| `#2337`: `validate_pool_mounts` allows `"symlink"` on mutable build dirs | Confirmed at `skills/quality_check/resources/scripts/_provider_manifest_common.py:121-193`. `scaffold_quality_manifest.py:72-97` already uses `cow_copy` for `.gradle`, `.build`, `.dart_tool`, `target`. | Reject `"mode": "symlink"` on mutable build/lock/coverage segments (`.gradle`, `.build`, `build`, `.dart_tool`, `target`) inside `validate_pool_mounts` with code `"forbidden_symlink_pool_mount"`. Do not touch `verify_polyglot_registry.py` (owned by sibling Batch 2C). |
| `#2338`: Mobile quality providers lack `< 12 GiB` disk / `*.profraw` guards and `heavy_capabilities` templates | Confirmed: `validate_android_quality.py:1-262`, `validate_ios_quality.py:1-260`, and `validate_flutter_quality.py:1-588` have no `< 12 GiB` disk preflight or `*.profraw` sweep; `scaffold_quality_manifest.py` omits `heavy_capabilities` on `android`, `ios`, `flutter`. | Add shared `< 12 GiB` disk-headroom & safe `*.profraw` sweep helpers, add `heavy_capabilities` + iOS `ArchTests/.build` `cow_copy` guidance in `scaffold_quality_manifest.py`, and warn/flag doc/ledger paths (`docs`, `.devtool`) inside `capability_cache.test.closure`. |
| `#2393`: Rust base target sweep covers only `target/debug`, triggers only on SHA lag, skips on any failed optional step, and hides `WARM_SWEEP_STATUS=skipped` | Confirmed at `scripts/_worktree_storage.py:2053-2120` (`sweep_stale_rust_units`), `L2410-2445` (`_warm_locked`), and `L2501-2556` (`maybe_trigger_warm_base`). | Add age-based eviction for stale non-`debug` Cargo profile dirs, optional size/age re-warm triggers in `maybe_trigger_warm_base` (preserving `"fresh"` for stamps without `finished_at`), partial-step sweep on optional failures, and surface skipped sweep warnings via the warm stamp into `bootstrap-seed`. |
| `#2444`: `bootstrap_worktree.sh` and `validate_flutter_quality.py` do not invoke `scripts/ensure_bindings_flutter.sh` | Confirmed at `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh:532-558` and `skills/flutter-quality-check/resources/scripts/validate_flutter_quality.py:424-441`. | Invoke `./scripts/ensure_bindings_flutter.sh` idempotently when present during Flutter worktree bootstrap and before Flutter test/coverage capabilities. |
| `#2445`: `sync_contracts.py --rfc` uses `action="append"` while `SKILL.md` shows `--rfc <ID> ...` | Confirmed at `skills/sync-shared-contracts/resources/scripts/sync_contracts.py:3189, 3218` and `skills/sync-shared-contracts/SKILL.md:69, 77, 92, 98`. | Switch `--rfc` on `check` and `ack` to `action="extend", nargs="+"` and align `SKILL.md` synopsis. |
| `#2212`: `integrate_branch.py` `TITLE_RE` rejects hyphens; preflight does not warn on SHA-pinned handoff/ledger refs; no merge-base-into-branch mode | Confirmed at `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py:55`, `L319-349`, `L366-393`. Note: existing tests live at `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py`, not `tests/test_integrate_branch.py`. | Allow `-` in `TITLE_RE`, scan `.devtool/GATE_LEDGER.md` and `.devtool/epic/*/handoff.md` in `cmd_preflight` for commit SHAs in `merge_base..HEAD`, and add `--strategy merge` on `rebase` to merge base into branch without rewriting history. |
| `#2345`: `integrate_branch.py verify-tier` does not emit changed test file paths | Confirmed at `integrate_branch.py:456-480`. | Emit `changed_test_files` (`--diff-filter=ACMR` over `onto..head`) in `cmd_verify_tier` JSON and Markdown output. |
| `#2132`, `#2187`, `#2188`: `sync_task_status.py check-conflicts` scans only active `.devtool/features/` `Allowed files` | Confirmed at `skills/dev-implementation/resources/scripts/sync_task_status.py:1921-1990, 2311-2324`. | Preserve `check_epic_file_conflicts()` return contract; add `analyze_epic_conflicts()` covering off-board `docs/superpowers/plans/` + `.devtool/state/` (excluding `quality_active.json` and `*.lock`), sibling HLD Status/ordering notes + skipped `backlog` epics, and shared runtime-surface warnings. |
| `#2178`: `sdd-workspace` uses `git rev-parse --show-toplevel`, splitting ledgers across main checkout and worktrees | Confirmed at `skills/subagent-driven-development/scripts/sdd-workspace:35` and `SKILL.md` / `references/setup.md`. No existing `tests/test_sdd_*.py` files exist yet. | Honor `SDD_WORKSPACE` env override, default `root` to `dirname "$(git rev-parse --path-format=absolute --git-common-dir)"`, and document single-workspace ownership and Finish cleanup in `SKILL.md`. |

---

## 1. Problem Statement & Scope Boundaries

Batch 2B hardens three adjacent operational surfaces across the `d3nexus` kit:
1. **Stack Quality Providers & Worktree Bootstrap** (`#2055`, `#0053`, `#2371`, `#2337`, `#2338`, `#2393`, `#2444`, `#2445`): eliminate CLI parsing failures, false-positive UI audits, concurrent worker-slot symlink lock corruption, mobile disk/profraw/cache-closure gaps, unbounded Cargo non-debug growth, cold Flutter FFI dylib failures, and `--rfc` CLI/doc drift.
2. **Stage 4 Integration & Post-Rebase Verification** (`#2212`, `#2345`): protect SHA-pinned handoff/ledger references before rebasing, support hyphenated `[SCOPE]` titles and merge-base-into-branch landing, and surface `changed_test_files` in `verify-tier` to catch uncollected post-rebase tests.
3. **Concurrent Work Detection & SDD Workspace Anchoring** (`#2132`, `#2187`, `#2188`, `#2178`): expand `check-conflicts` beyond active Kanban tasks to off-board plans/state, sibling queue reorders, and shared runtime surfaces, and anchor `sdd-workspace` so worktree runs never split their ledger.

### Parallel Sibling Epic Isolation (Zero File Overlap)

Sibling epics are running concurrently on `Sub-Epic C1b` (Section `"54"`), `Batch 2A-1` (Section `"57"`), and `Batch 2C` (Section `"59"`). Batch 2B strictly owns only:
- `skills/web-quality-check/resources/scripts/run_playwright_harness.py`
- `skills/web-quality-check/resources/scripts/audit_ui_state_and_styles.py`
- `skills/quality_check/resources/scripts/_provider_manifest_common.py` (`validate_pool_mounts` and shared disk/profraw helpers only; **never** `verify_polyglot_registry.py`)
- `skills/{android,ios,flutter}-quality-check/resources/scripts/validate_*_quality.py`
- `skills/setup_quality_check/resources/scripts/scaffold_quality_manifest.py`
- `scripts/_worktree_storage.py`
- `skills/dev-implementation/resources/scripts/bootstrap_worktree.sh`
- `skills/finishing-a-development-branch/resources/scripts/integrate_branch.py`
- `skills/dev-implementation/resources/scripts/sync_task_status.py` (`check-conflicts` functions and CLI handler only)
- `skills/subagent-driven-development/scripts/sdd-workspace` and `skills/subagent-driven-development/SKILL.md`
- `skills/sync-shared-contracts/resources/scripts/sync_contracts.py` (`--rfc` argparse only) and `skills/sync-shared-contracts/SKILL.md`
- Section `"58"` of `scripts/verify.sh` and new `tests/test_qpbs_*.py` suites.

---

## 2. Architecture & Component Design

```mermaid
flowchart LR
    W1["Wave 1A: Web Quality<br/>run_playwright_harness.py<br/>audit_ui_state_and_styles.py"]
    W2["Wave 1B: Providers & Mounts<br/>_provider_manifest_common.py<br/>validate_*_quality.py<br/>scaffold_quality_manifest.py"]
    W3["Wave 2A: Storage & CLI<br/>_worktree_storage.py<br/>bootstrap_worktree.sh<br/>sync_contracts.py"]
    W4["Wave 2B: Stage 4 & SDD<br/>integrate_branch.py<br/>sync_task_status.py<br/>sdd-workspace"]
    W5["Wave 3: Verification<br/>scripts/verify.sh Section 58<br/>End-to-End Acceptance"]

    W1 --> W5
    W2 --> W3
    W3 --> W5
    W4 --> W5
```

### 2.1 Web Quality Harness & UI Audit (`#2055`, `#0053`, `#2371`)

- **`run_playwright_harness.py`**:
  - Change `--test-cmd` to `nargs=argparse.REMAINDER, required=True`.
  - Normalize `args.test_cmd`: if the first token is `"--"`, strip it; if the resulting token list is empty, call `parser.error("--test-cmd requires at least one command token")` (exit `2`).
- **`audit_ui_state_and_styles.py`**:
  - Extend `EXCLUDED_DIRS` with `".next"`, `".svelte-kit"`, `".nuxt"`.
  - Add `REDUPLICATIVE_ALLOWLIST = frozenset({"song", "từ", "luôn", "mãi", "nhanh", "chậm", "nhẹ", "nhỏ", "dần", "lần", "ngày", "mỗi"})`. Exempt matched consecutive duplicates where `phrase.lower() in REDUPLICATIVE_ALLOWLIST` in both `_duplicate_phrase_counts()` and `audit_text_truncation_and_overflow()`.
  - Update `CLASS_REF_PATTERN` to `re.compile(r"""(?:class|className)\s*=\s*['"]([^'"]+)['"]""")` so spaced DOM assignments (`el.className = 'card'`) are audited.
  - Per-page stylesheet scoping & accurate wording:
    - Add `_resolve_page_stylesheets(cf: Path, content: str, repo_root: Path) -> set[str] | None`: apply page-scoped lookup **only** on full standalone documents (containing `<!doctype` or `<html` case-insensitively, and absent `{% extends`, `{% include`, `{% import`, `<slot`, `<Layout`, and ESM `.css` imports) that declare `>= 1` local `<link ... rel="stylesheet" ... href="...">` tag where **no** stylesheet `<link>` href is template-interpolated (`{`, `$`, `%`) or unresolvable (all local hrefs resolve to readable files inside `repo_root`). If any stylesheet `<link>` is interpolated or unresolvable, fall back to repo-wide `defined_classes`.
    - When page-scoped classes are returned, validate class references against that set and emit `"Referenced CSS class '{cls}' in '{rel_path}' is not defined in any stylesheet linked by this page."`
    - When no local `<link rel="stylesheet">` scope applies (e.g. fragments, `.jsx`/`.tsx`, layout children), validate against repo-wide `defined_classes` and emit `"Referenced CSS class '{cls}' in '{rel_path}' is not defined in any stylesheet of the repository."`

### 2.2 Pool Mount Safety & Mobile Quality Provider Parity (`#2337`, `#2338`)

- **`_provider_manifest_common.py`**:
  - Define `FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS = frozenset({".gradle", ".build", "build", ".dart_tool", "target"})`.
  - In `validate_pool_mounts()`, when `mount_mode == "symlink"` and `is_safe_relative_path(mount_path)` is true, split `mount_path` on `/` and `\`; if any segment is in `FORBIDDEN_SYMLINK_POOL_MOUNT_SEGMENTS`, append finding `code="forbidden_symlink_pool_mount"` recommending `"mode": "cow_copy"`.
  - Add two stdlib-only shared helpers exported for mobile validators:
    - `check_free_disk_headroom(path: Path, *, min_free_gb: float = 12.0) -> dict[str, Any] | None`: uses `shutil.disk_usage(path)` and returns a `"low_disk_space"` finding dict when `free < min_free_gb * (1024 ** 3)` (or `None` when healthy).
    - `sweep_stale_profraw(root: Path, *, min_age_seconds: float = 30.0) -> list[Path]`: removes non-symlink `*.profraw` regular files under `root` (skipping `.git`, `.worktrees`, `node_modules`, and symlinked directories) older than `min_age_seconds`.
  - In `validate_{android,ios,flutter}_quality.py`, flag doc/ledger paths (`docs`, `.devtool`) inside `capability_cache.test.closure` with `code="non_hermetic_test_closure"` so mobile manifests reject non-hermetic cache invalidation.
- **`validate_android_quality.py`, `validate_ios_quality.py`, `validate_flutter_quality.py`**:
  - Add `run_preflight(repo_root: Path, *, min_free_gb: float = 12.0, sweep_profraw: bool = True)` and a `--preflight` CLI option (Android/iOS/Flutter) calling `check_free_disk_headroom()` and `sweep_stale_profraw()`.
  - Wire optional `min_free_gb: float | None = None` (or `D3NEXUS_DISK_MIN_GB` env override) into `validate_flutter_quality.run_capabilities()` before running heavy test/coverage capabilities so pinned host-disk tests remain deterministic while explicit callers enforce the `12.0 GiB` floor.
  - Note: automatic Gate-4 invocation inside `verify_polyglot_registry.py` is intentionally out of scope for Batch 2B (file owned by sibling Batch 2C) and is exposed via `--preflight` / `run_preflight()` for follow-up wiring.
  - Reject `docs` / `.devtool` entries inside `capability_cache.test.closure` in `validate_android_quality`, `validate_ios_quality`, and `validate_flutter_quality`.
- **`scaffold_quality_manifest.py`**:
  - Add `heavy_capabilities` defaults to `PLATFORM_CONFIGS["android"]`, `PLATFORM_CONFIGS["ios"]`, and `PLATFORM_CONFIGS["flutter"]`.
  - When scaffolding an iOS repo that contains an `ArchTests/` directory, include `{"path": "ArchTests/.build", "mode": "cow_copy", "optional": True}` in generated `pool_mounts`.

### 2.3 Rust Base Target Sweep, FFI Worktree Bootstrap & `--rfc` CLI Alignment (`#2393`, `#2444`, `#2445`)

- **`scripts/_worktree_storage.py` (`#2393`)**:
  - Add `sweep_stale_rust_profiles(target_dir: Path, *, max_age_days: float = 14.0, dry_run: bool = False, list_processes=None) -> SweepResult`:
    - Scans direct subdirectories of `target_dir` excluding `debug`, symlinks, and hidden metadata files.
    - For each non-`debug` profile dir (e.g., `release`, `llvm-cov-target`, `nextest`, `<triple>`), skips if a `.cargo-lock` inside it is held or a Rust build tool references `target_dir`; otherwise computes newest file mtime under the dir and removes it (or reports in `dry_run`) when age exceeds `max_age_days * 86400`.
  - Partial-step sweep on optional failures in `_warm_locked()`: collect `(argv, required, rc, stdout)` per captured Cargo step; if all required steps succeeded (even when an optional step such as `clippy` failed), pass the `stdout` logs of the succeeded steps to `sweep_stale_rust_units()`, recording `sweep.status` and `sweep.detail` in the warm stamp (`target/.d3nexus-warm.json`).
  - Size and age triggers in `maybe_trigger_warm_base()`:
    - Read optional `D3NEXUS_WARM_TARGET_MAX_GB` (float, default `25.0` GiB) and `D3NEXUS_WARM_MAX_AGE_DAYS` (float, default `7.0` days).
    - Record `size_triggered_sha` / `target_bytes` hysteresis in the warm stamp so a size trigger fires at most once per stamp SHA.
    - When `stamp` matches `head_sha`, still treat `"rust"` as lagging if: (a) `stamp.get("finished_at")` is a numeric timestamp older than `max_age_days * 86400` seconds (missing `finished_at` is treated as non-expired for backwards compatibility), OR (b) `target/` apparent size exceeds `max_target_gb * (1024 ** 3)` bytes.
  - Surface skipped sweep visibility: in `bootstrap-seed` output, when `read_warm_stamp(repo_root, "rust")` has `sweep_status == "skipped"`, print `WARM_SWEEP_WARNING=<detail>` so `bootstrap_worktree.sh` echoes an actionable warning to `stderr`.
- **`bootstrap_worktree.sh` & `validate_flutter_quality.py` (`#2444`)**:
  - In `bootstrap_worktree.sh`: after Dart/Melos pub/bootstrap completes, if `$WORKTREE_PATH/scripts/ensure_bindings_flutter.sh` is a regular file, invoke `(cd "$WORKTREE_PATH" && bash ./scripts/ensure_bindings_flutter.sh)` and fail loudly if it exits non-zero.
  - In `validate_flutter_quality.py:run_capabilities()`: before executing the first Flutter test/coverage capability, if `(root_path / "scripts" / "ensure_bindings_flutter.sh").is_file()`, execute `["bash", str(script_path)]` once in `root_path`; on non-zero exit, record a `BLOCKED` finding (`code="ffi_bindings_preflight_failed"`) and abort the test capability cleanly instead of letting FFI tests crash with `FfiLibraryLoadException`.
- **`sync_contracts.py` & `skills/sync-shared-contracts/SKILL.md` (`#2445`)**:
  - Change `--rfc` on `p_check` (`L3189`) and `p_ack` (`L3218`) to `action="extend", nargs="+"` so both `--rfc RFC-001 RFC-002` and `--rfc RFC-001 --rfc RFC-002` produce `["RFC-001", "RFC-002"]`.
  - Update `skills/sync-shared-contracts/SKILL.md` lines 69, 77, 92, 98 to document `--rfc <ID1> [<ID2> ...]` / repeatable `--rfc <ID>`.

### 2.4 Stage 4 Branch Integration & Post-Rebase Collection Proof (`#2212`, `#2345`)

- **`integrate_branch.py` (`#2212`)**:
  - Update `TITLE_RE = re.compile(r"^\[[A-Z0-9_-]+\] \S(.*[^.\s])?$")` so hyphenated scopes like `[BATCH-2B]` pass validation while trailing periods and missing brackets still fail.
  - Add `_find_sha_pinned_refs(since: str, head: str) -> list[dict[str, str]]`:
    - Lists all commit SHAs in `since..head` (full 40-char and 7–12 char prefixes).
    - Scans `.devtool/GATE_LEDGER.md` and `.devtool/epic/*/handoff.md` (strictly excluding `*.vi.md`) in the current worktree for hex tokens matching any commit SHA about to be rebased.
    - Returns structured entries `{"file": rel_path, "sha": matched_sha}` in `cmd_preflight` under `"sha_pinned_refs"` and appends a warning recommending `integrate_branch.py rebase --strategy merge` when non-empty.
  - Add `--strategy` (`choices=("rebase", "merge")`, default `"rebase"`) to `rebase` subcommand:
    - When `--strategy merge` is selected: validates clean tree, syncs base, records `backup/<branch>`, returns `"noop"` if `is_ancestor(args.base, head)`, otherwise runs `git merge --no-ff --no-edit <base>` preserving all branch commit SHAs. On conflict, stops with `EXIT_CONFLICT` (`2`) and reports unmerged paths; `--continue` / `--abort` handle active merge state (`merge_in_progress()`) symmetrically with rebase state.
    - `cmd_verify_tier` and `cmd_land` already operate on `merge_base(head, base)` and `is_ancestor(old_base, sha)`, so a merge-integrated branch verifies and lands with zero history rewrite.
- **`integrate_branch.py` (`#2345`)**:
  - Add `_changed_test_files(since: str, head: str) -> list[str]` using `git diff --name-only --no-renames --diff-filter=ACMR <since> <head>`, filtering paths matching canonical test patterns (`tests/**`, `**/test_*.py`, `**/*_test.py`, `**/*_test.dart`, `**/*.test.{js,jsx,ts,tsx}`, `**/*.spec.{js,jsx,ts,tsx}`, `**/*Test.kt`, `**/*Tests.swift`).
  - Include `"changed_test_files"` in `cmd_verify_tier` output (both JSON and Markdown) so post-rebase `clean` and `conflicts` verification can confirm every changed test file was actually collected.

### 2.5 Multi-Surface Conflict Checker & SDD Worktree Anchoring (`#2132`, `#2187`, `#2188`, `#2178`)

- **`sync_task_status.py` (`#2132`, `#2187`, `#2188`)**:
  - Keep `check_epic_file_conflicts(root: Path, epic_dir: str) -> dict[str, list[str]]` unchanged in signature and return type.
  - Add `analyze_epic_conflicts(root: Path, epic_dir: str) -> dict[str, Any]` returning:
    - `"active_conflicts"`: result of `check_epic_file_conflicts(root, epic_dir)`.
    - `"off_board_overlaps"` (`#2132`): scans `docs/superpowers/plans/*.md` (excluding `*.vi.md`) and `.devtool/state/*.md` / non-sentinel state files (explicitly excluding `quality_active.json`, `review_runtime.json`, and `*.lock`) for backticked or bulleted file paths matching `target_patterns` via `tc.path_matches`.
    - `"skipped_backlog_epics"` & `"sibling_ordering_notes"` (`#2187`): scans `.devtool/epic/*/<sibling>.md` (excluding `*.vi.md` and `epic_dir`) to list sibling epics skipped from active conflict checks because their tasks are `backlog`, plus each sibling's `- **Status**:` and any line referencing `epic_dir` or `target_slug` with ordering keywords (`queued`, `rebase`, `ahead`, `behind`, `blocked`, `after`, `before`).
    - `"runtime_surface_warnings"` (`#2188`): inspects sibling epics touching the same UI directory/screen prefix or sharing runtime surface keywords (`navigator`, `modal`, `sheet`, `bottomsheet`, `dialog`, `overlay`, `drawer`, `event_channel`, `routes`, `router`) alongside singular-ownership contract phrases (`the open`, `the current`, `the first`, `top-of-stack`).
  - Update `check-conflicts` CLI subcommand to support optional `--json`, preserve exit `1` on `active_conflicts` (and exit `0` when `active_conflicts` is empty while printing informational sections for `off_board_overlaps`, `skipped_backlog_epics`, `sibling_ordering_notes`, and `runtime_surface_warnings` so existing callers expecting exit `0` on `0 conflicts` stay unbroken).
- **`sdd-workspace` & `skills/subagent-driven-development/SKILL.md` (`#2178`)**:
  - In `sdd-workspace`:
    - If `${SDD_WORKSPACE:-}` is non-empty, `mkdir -p "$SDD_WORKSPACE"`, ensure `.gitignore` in its parent if inside `.superpowers/sdd/`, and print `(cd "$SDD_WORKSPACE" && pwd)`.
    - Otherwise resolve `git_common=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)`: if non-empty, `root=$(dirname "$git_common")`; else fallback to `root=$(git rev-parse --show-toplevel)`.
  - In `skills/subagent-driven-development/SKILL.md`: document exporting `SDD_WORKSPACE` at skill start and checking across `.worktrees/*/.superpowers/sdd/<plan>` during Finish cleanup.

---

## 3. Pinned Existing-Test Audit

All existing test suites touching owned modules were audited against live `main` (`4bf740a478f3da9691175f8ab578a136c17ce35b`):

| Existing Test Suite | Audited Assertions | Impact & Compatibility |
|---|---|---|
| `tests/test_ohk_web_ui_audit.py` | `test_is_excluded_covers_all_required_directories` (`L487-505`) checks membership of 10 dirs (`_is_excluded(...) is True`), not exact set equality. `orphaned_class` tests (`L250-282, L409-413`) assert category & class name, never `"loaded stylesheet"`. `duplicate_text` (`L480`) uses non-reduplicative phrases. | **Zero breakage**; adding `.next`/`.svelte-kit`/`.nuxt` and Vietnamese reduplicatives keeps all existing assertions green. |
| `tests/test_v142_quality_providers.py` | `L317` passes `--test-cmd` as the final flag in `main([...])`; `L648-760` tests `validate_flutter_quality.run_capabilities` against the real host disk with `tmp_path` repos (no `scripts/ensure_bindings_flutter.sh`). | **Zero breakage**; `run_capabilities()` keeps `min_free_gb=None` by default (opt-in or via `D3NEXUS_DISK_MIN_GB`), avoiding host-disk flakiness in pinned suites. |
| `tests/test_awso_pool_mounts_and_bootstrap.py`, `tests/test_plq_quality_contracts_and_scaffolder.py`, `tests/test_stack_lifecycle_registry.py` | Symlink `pool_mounts` fixtures use `node_modules`, `.venv`, `x`, `y`, `../outside_secret` — none use `.gradle`, `.build`, `build`, `.dart_tool`, or `target` with `mode="symlink"`. | **Zero breakage**; new `forbidden_symlink_pool_mount` rule does not collide with any existing fixture. |
| `tests/test_rwc_rust_warm_sweep.py`, `tests/test_rwc_rust_warm_cache.py`, `tests/test_dwpc_dart_storage_and_bootstrap.py` | `maybe_trigger_warm_base` tests assert `"fresh"` on tiny `tmp_path` repos with recent/minimal stamps; `sweep_stale_rust_units` tests assert `"skipped"` when safety cannot be shown. | **Zero breakage** by treating missing `finished_at` as non-expired and defaulting size threshold to `25.0` GiB. |
| `skills/finishing-a-development-branch/resources/scripts/test_integrate_branch.py` | `L358-360` rejects `"Merge epic/demo"` and `"[DEMO] Merge epic/demo."` (no test asserts hyphens are forbidden). `verify-tier` and `preflight` tests read specific keys from JSON dict. | **Zero breakage**; new JSON keys (`sha_pinned_refs`, `changed_test_files`) are strictly additive. |
| `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_multi_epic_governance_acceptance.py` | `L1043, 1057` assert exact dict return from `check_epic_file_conflicts(repo, "epic_b")`. `test_multi_epic_governance_acceptance.py:295` runs `check-conflicts disjoint_epic` expecting exit `0`. | **Zero breakage** by keeping `check_epic_file_conflicts()` return type unchanged and making off-board/ordering/runtime-surface diagnostics additive in `analyze_epic_conflicts()`. |
| `tests/test_asdl_sync_contracts_integration.py` | Passes repeated `--rfc RFC-001` flags on `check` and `ack`. | **Zero breakage**; `action="extend", nargs="+"` accepts both repeated and multi-value `--rfc`. |
| `tests/test_sdd_*.py` | None exist yet on `main`. | New `tests/test_qpbs_sdd_and_conflicts_integration.py` will establish regression coverage. |

---

## 4. Concurrency, Bounds & Error Handling

1. **Locking & Symlink Safety**:
   - `sweep_stale_rust_profiles()` in `_worktree_storage.py` never follows symlinks (`is_symlink()` check before descent/removal), checks `fcntl.flock(LOCK_EX | LOCK_NB)` on `.cargo-lock` when present, and checks active Rust build processes before deleting any profile directory.
   - `sweep_stale_profraw()` in `_provider_manifest_common.py` skips symlinked directories and symlinked `.profraw` files, and enforces `min_age_seconds >= 30.0` to avoid racing an active test process.
2. **State Sentinel Exclusions**:
   - `.devtool/state/` scanning in `sync_task_status.py` explicitly excludes `quality_active.json`, `review_runtime.json`, and `*.lock` so live concurrency sentinels are never misread as off-board plan files.
3. **Worst-Case Numeric Bounds**:
   - `check_free_disk_headroom` defaults to `min_free_gb = 12.0` (`12 * 1024^3 = 12,884,901,888` bytes); non-positive `min_free_gb <= 0` disables the check cleanly.
   - `maybe_trigger_warm_base` size walk caps directory traversal strictly within `repo_root / "target"` (non-symlink entries) and short-circuits immediately once accumulated bytes exceed `max_target_gb * 1024^3` (bounding worst-case scan time on huge `target/` trees).
   - `sdd-workspace` validates `SDD_WORKSPACE` is non-empty and never mutates tracked files outside `.superpowers/sdd/.gitignore`.

---

## 5. Wave & Task Decomposition Plan

Planned for `5` conflict-free tasks across `3` waves, wired into **Section `"58"`** of `scripts/verify.sh`:

| Wave | Task | Owned Production Files | Observations | Integration Suite (Section `"58"`) |
|---|---|---|---|---|
| Wave 1 | `task_01_web_harness_and_ui_audit` | `run_playwright_harness.py`, `audit_ui_state_and_styles.py` | `#2055`, `#0053`, `#2371` | `tests/test_qpbs_web_harness_and_ui_audit_integration.py` |
| Wave 1 | `task_02_pool_mounts_and_mobile_providers` | `_provider_manifest_common.py`, `validate_{android,ios,flutter}_quality.py`, `scaffold_quality_manifest.py` | `#2337`, `#2338` | `tests/test_qpbs_pool_mounts_and_mobile_providers_integration.py` |
| Wave 2 | `task_03_rust_sweep_ffi_bootstrap_and_rfc_cli` | `scripts/_worktree_storage.py`, `bootstrap_worktree.sh`, `validate_flutter_quality.py` (FFI hook), `sync_contracts.py`, `skills/sync-shared-contracts/SKILL.md` | `#2393`, `#2444`, `#2445` | `tests/test_qpbs_storage_bootstrap_and_rfc_cli_integration.py` |
| Wave 2 | `task_04_stage4_integration_conflicts_and_sdd` | `integrate_branch.py`, `sync_task_status.py` (`check-conflicts`), `sdd-workspace`, `skills/subagent-driven-development/SKILL.md` | `#2212`, `#2345`, `#2132`, `#2187`, `#2188`, `#2178` | `tests/test_qpbs_stage4_conflicts_and_sdd_integration.py` |
| Wave 3 | `task_05_verify_section58_and_e2e_acceptance` | `scripts/verify.sh` (Section `"58"` only) | All `14` observations | `tests/test_qpbs_e2e_acceptance_integration.py` |

*(Note: `validate_flutter_quality.py` is edited in Wave 1 `task_02` and then Wave 2 `task_03` sequentially, so there is zero parallel write overlap within any wave.)*

---

## Shared Contract Warnings

No `shared-contracts/` directory exists in `ai-agent-tools` (standalone kit repository). No cross-repo wire contracts are modified by this epic; `#2445` only aligns CLI argument parsing (`--rfc`) in `sync_contracts.py` with its documented synopsis.

---

## Non-Goals

- Modifying `verify_polyglot_registry.py` (owned by sibling `Batch 2C`), `package_epic.py`, `check_epic_readiness.py`, `check_task_contract.py`, `task_contract.py`, `manage_worker_pool.py`, `scripts/dev_config.py`, or `scripts/resume_context.py`.
- Executing target-repository optimization epics inside external mobile repos (`android_digital_wallet`, `ios_digital_wallet`, `nexus`); this epic codifies the reusable validator guards, preflight hooks, and scaffolder templates inside `ai-agent-tools`.
- Rewriting `check_epic_file_conflicts()`'s existing `dict[str, list[str]]` return contract or changing `promote` exit behavior for non-active informational warnings.
- Adding a headless browser computed-style runner inside `audit_ui_state_and_styles.py` (static source + linked-stylesheet scope only).

---

## Shipped Announcement

Quality providers, worktree bootstrap, and Stage 4 branch integration have been hardened across fourteen reliability gaps. Web quality checks now forward dashed Playwright flags cleanly, skip modern framework build caches, ignore legitimate Vietnamese reduplicative prose, catch spaced class assignments, and scope orphaned class audits to page-linked stylesheets on full documents. Parallel worker slots now reject unsafe symlink mounts on mutable build directories, mobile quality providers expose free-disk and profile-artifact preflight checks alongside heavy-capability scaffolding (ready for registry wiring in a follow-up after sibling Batch 2C), Rust base warm caches sweep stale non-debug profiles and trigger on size or age with hysteresis, Flutter worktree bootstrap prepares native FFI bindings automatically, and contract sync commands accept both repeated and multi-value RFC flags. Finally, Stage 4 branch integration accepts hyphenated commit scopes, warns before rebasing commits referenced by handoff or ledger documents with an optional merge strategy, reports changed test files for post-rebase collection checks, broadens conflict detection to off-board plans, sibling queue orderings, and shared runtime surfaces, and anchors subagent workspaces per plan slug to the primary repository checkout so worktree runs keep a single ledger.

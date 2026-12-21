# Readiness, Packaging, and Contract Parser Hardening — Design Spec

- **Status**: Draft (Awaiting Gate 1 Approval)
- **Date**: 2026-12-21
- **PIC**: lixitet
- **Epic Slug**: `readiness_packaging_and_contract_parser_hardening`
- **Batch**: Batch 2A-1 (`C-B3-01` + `#2297`, `#2364`, `#2460`, `#2468`, `#2472`; `scripts/verify.sh` Section `"57"`)

## Table of Contents

- [Premises Checked Against the Repository](#premises-checked-against-the-repository)
- [Problem Statement and Scope](#problem-statement-and-scope)
- [Architecture and Design](#architecture-and-design)
- [Pinned Existing-Test Audit](#pinned-existing-test-audit)
- [Wave and Task Plan](#wave-and-task-plan)
- [Shared Contract Warnings](#shared-contract-warnings)
- [Verification and Acceptance Criteria](#verification-and-acceptance-criteria)
- [Non-Goals](#non-goals)
- [Shipped Announcement](#shipped-announcement)

## Premises Checked Against the Repository

| Premise | Repository Shows | Consequence |
|---|---|---|
| Prerequisite `Sub-Epic C1b` (`dispatch_supervision_pool_and_full_auto_safety`) is merged into `main` | `git worktree list` shows only `main` at `3f636f58`; `resume_context.py` records `C1b` landed as `e410deee`; `Batch 2B` (`3f636f58`) and `Batch 2C` (`8f57f538`) are also merged | Ready to start Stage 1; keep strict module isolation and reserve Section `"57"` in `scripts/verify.sh` |
| Brief cites 23 observations (22 open + `#2364`) | 24 distinct observation IDs are named across the two groups: 23 open files plus 1 archived file (`archive/2364-...`, `status: actioned` from `92089ebd`) | Cover all 24 IDs; `#2364` still needs `check_epic_readiness.py` R1 wiring to pass `--check-tracked-links` |
| `check_document.py --check-tracked-links` is shipped and needs wiring into R1 (`#2364`) | `check_document.py:L708` defines `--check-tracked-links`, while `check_epic_readiness.py:L199-L236` sets `doc_flags = ["--require-toc"]` without `--check-tracked-links` | Wire `--check-tracked-links` into R1 `check_document.py` invocations in `check_epic_readiness.py` |
| `check_epic_readiness.py` duplicates `parse_integration_test_roots` without stripping backticks (`#2163`) | `check_epic_readiness.py:L69-L74` keeps backticks; `task_contract.py:L279-L302` already strips backticks and ignores fenced blocks | Delete duplicate in `check_epic_readiness.py` and call `tc.parse_integration_test_roots` |
| `program_of` treats shell builtin `test` as a tracked executable path (`#2164`) | `task_contract.py:L1083-L1135` checks only `git ls-files --error-unmatch` without excluding shell builtins or verifying `(root / candidate).is_file()` | Exclude POSIX shell builtins/keywords and require `(root / candidate).is_file()` |
| `package_epic.py` leaves `Queued` HLD status unchanged and omits `promote` (`#2072`, `#2107`) | `package_epic.py:L454-L470` skips updating status whenever it starts with `"queued"`; `check_epic_readiness.py:L750` requires `Packaged`/`In Progress`/`Done` once `handoff.md` exists; `resume_context.py:L3995-L4013` never mentions `promote` | Flip `Queued...` to `Packaged (<date>) — queued behind <epic>`, run post-write R7 check, and emit `promote` guidance in `handoff.md` and `--emit-prompt implement` when tasks are `backlog` |
| `validate_gate1_confirmation` misses compound bare filler replies (`#2252`) | `resume_context.py:L2096-L2133` matches whole string against single-token `_AMBIGUOUS_GATE1_BARE_REPLIES`, so `"okay, continue"` passes | Reject replies whose normalized words are exclusively bare filler tokens while preserving explicit approval phrases |
| `_matches_python_cap` rejects equivalent non-`uv` Python tool invocations (`#2181`) | `check_task_contract.py:L1570-L1626` compares raw `sub[:len(prefix)] == prefix` without stripping `uv run`, interpreter paths, or `python -m` | Normalize runner wrappers on both `cap` and `sub` before comparing tool, subcommand, flags, and scoped targets |
| `command_paths`, `check_allowed`, `check_grounding`, and `task_*` evidence have parser gaps (`#2261`, `#2354`) | `check_task_contract.py:L868-L934` scans `-c`/`-e` inline code as paths; `L837` & `L3909` silently drop `task_*` evidence; `L489` omits same-task `(new)` dirs from `planned_dirs_pool`; `L975` checks exact membership `path not in created`; `task_contract.py:L246-L250` breaks silently on unparseable `Allowed files:` bullets | Fix all five parser behaviours with explicit diagnostics |
| `check_bdd_traceability.py` flag validation is partial and prose kit commands are unchecked (`#2057`, `#2351`) | `task_contract.py:L774-L814` validates `plan` (`--scenarios`, `--tasks`) only, not `tests` (`--scenarios`, `--roots`/`--results`), and `check_task_contract.py` does not validate kit-script options in `Decisions Already Made` | Extend to `tests` subcommand and add kit-script `argparse` option validation across Verification rows and Decisions prose |
| `dev_config.py dispatch --role` lacks `choices` and `help`; `stage4-integrator` brief exists (`#2297`) | `resume_context.py:L3718` already defines `stage4-integrator`; `dev_config.py:L3095` & `L3140` register `--role` with no `choices` and no `help` | Add `choices=("orchestrator", "runner")` and `help=` to both `dispatch` and `dispatch-wave` |
| Worker environment is already centralized in `agy_dispatch._isolate_launch_env` (`#2100`) | `scripts/agy_dispatch.py:L140-L154` calls `ws.build_command_python_env`, `ws.build_toolchain_env` (`CARGO_BUILD_JOBS=6` in `_worktree_storage.py:L3139`), `apply_worktree_tokens`, `_apply_headless_cli_env_defaults`, and `inject_worktree_kit_env` | Expose `dev_config.py dispatch --print-env` backed by `_dispatch._isolate_launch_env` and reuse it in `check_epic_readiness.py --baseline` |
| Existing test paths for `check_task_contract` and `check_epic_readiness` live under `skills/` | `tests/test_check_task_contract.py` and `tests/test_check_epic_readiness.py` do not exist; live files are `skills/dev-implementation/resources/scripts/test_check_task_contract.py` and `test_check_epic_readiness.py` | Audit those real files plus `tests/test_phase2a_validator_parity.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_urc_dev_config_cli.py`, and `scripts/test_resume_context.py` |

## Problem Statement and Scope

Stage 2 design checks (`check_task_contract.py --design`, `check_epic_readiness.py`) and packaging/dispatch helpers (`package_epic.py`, `resume_context.py`, `dev_config.py`) currently suffer from two classes of defects documented across 24 logged observations:

1. **Parser and Readiness/Packaging Asymmetries (12 items: `#2163`, `#2164`, `#2072`, `#2107`, `#2252`, `#2181`, `#2261`, `#2354`, `#2057`, `#2351`, `#2297`, `#2364`)**:
   - Duplicate parsers diverge (backticked `Integration test roots:` silently bypasses R6).
   - Over-broad token resolution locks `test/` when shell builtin `test` is used, or flags inline `-c`/`-e` code as missing paths.
   - Silent drops hide `task_*` evidence files and unparseable `Allowed files:` bullets.
   - Packaging a queued epic leaves `Status: Queued...`, immediately failing R7, and omits `promote` from handoff/resume prompts.
   - Compound filler replies (`"okay, continue"`) bypass `validate_gate1_confirmation`.
   - `check_document.py --check-tracked-links` is implemented but not wired into R1.
   - `dev_config.py dispatch --role` has no `choices` or `help` text.

2. **Design Gates, Multi-Stack Grammar, and Baseline Parity (12 items: `#2048`, `#2051`, `#2098`, `#2460`, `#2168`, `#2412`, `#2100`, `#2365`, `#2413`, `#2468`, `#2400`, `#2472`)**:
   - Monorepo member manifests can be edited without tracked root lockfiles (`pubspec.lock`, `pnpm-lock.yaml`, etc.) or sibling cross-package manifests, causing mid-wave worker halts.
   - Rust downstream caller matching misses `cargo test -p <crate> --test <stem>`, and `cargo test` `RED` rows expecting `exit 1` (instead of `exit 101`) pass all design gates.
   - `check_task_contract.py --design` does not surface R6 `Integration results:` coverage per task even when `--hld` is passed.
   - `--baseline` aborts whenever `.devtool/` has uncommitted design docs, uses raw substring checks for `(new)` paths, and runs in the designer shell instead of the dispatched worker environment (`CARGO_BUILD_JOBS`, etc.).
   - Spec clauses can be lost between Stage 1 spec and Stage 2 tasks, early-wave tasks can own scenarios calling later-wave commands/changes, return-shape changes can omit pinned test callers, and Verification rows can expect stdout from quiet-on-success scripts.

### Strictly Owned Module Boundary

To preserve zero overlap with sibling epics (`Batch 2B` Section `"58"` and `Batch 2C` Section `"59"`), production edits are restricted exclusively to:
- `skills/dev-implementation/resources/scripts/task_contract.py`
- `skills/dev-implementation/resources/scripts/check_task_contract.py`
- `skills/dev-implementation/resources/scripts/check_epic_readiness.py`
- `skills/dev-implementation/resources/scripts/package_epic.py`
- `scripts/resume_context.py`
- `scripts/dev_config.py`
- `skills/dev-designer/references/verification-rows.md`
- `scripts/verify.sh` (Section `"57"` entries only)

Explicitly untouched: `sync_task_status.py`, `bootstrap_worktree.sh`, `verify_polyglot_registry.py`, `.vscode/settings.json`, and `skills/check-quota/resources/dashboard/quota_dashboard.html`.

## Architecture and Design

```mermaid
flowchart TD
    TC["task_contract.py (Shared Parsers & Guards)"] --> CTC["check_task_contract.py (--design & --check-plan)"]
    TC --> CER["check_epic_readiness.py (R1..R10 + Traceability + Baseline)"]
    DC["dev_config.py (dispatch --role & --print-env)"] --> CER
    CER --> PKG["package_epic.py (Queued Status & Promote Guidance)"]
    PKG --> RC["resume_context.py (Gate 1 Guard & Implement Prompt)"]
    VR["verification-rows.md (Rust 101 & Grammar Docs)"] -.-> CTC
```

### 1. Core Parser and Kit-CLI Validation (`task_contract.py`, `check_task_contract.py`)

- **Builtin-Safe `program_of` (`#2164`)**: Add `SHELL_BUILTINS` (`test`, `[`, `true`, `false`, `cd`, `set`, `echo`, `printf`, `export`, `unset`, `command`, `builtin`, `exec`) in `task_contract.py`. Return `None` when `candidate` (or its basename when bare) is in `SHELL_BUILTINS` or when `not (root / candidate).is_file()`.
- **Wrapper-Agnostic Python Capability Matching (`#2181`)**: Add `_strip_command_wrappers(tokens)` in `check_task_contract.py` stripping `uv run`, `poetry run`, `env VAR=val`, leading Python interpreter paths (`.../python`, `.../python3`, `.../.venv/bin/<tool>`), and `-m` so `_matches_python_cap` compares canonical `(tool, subcommand, flags)` and scoped targets regardless of launcher.
- **Inline Code, `task_*` Evidence, Same-Task `(new)` Dirs, and Strict Allowed Bullets (`#2261`, `#2354`)**:
  - In `command_paths()`, when `prog` is in `tc.INTERPRETERS`, skip the token immediately following `-c` or `-e` (and `-c=...`/`-e=...`).
  - Remove the silent `not Path(entry.pattern).name.startswith("task_")` filter at `check_task_contract.py:L837` and `L3909` so `task_*` evidence files are tracked identically to other evidence files.
  - In `check_allowed()`, include the current task's own `(new)` patterns in `planned_dirs_pool`.
  - In `check_grounding()`, match command path tokens against `created` using `any(tc.path_matches(p, path) or tc.path_matches(path, p) for p in created)` instead of exact `path not in created`.
  - Add `parse_allowed_files_with_errors()` (or validate unparseable `- ` bullets under `Allowed files:` in `check_allowed`) so malformed trailing text like `(new): only these` emits a clear `FAIL` problem instead of silently truncating the list.
- **Kit-Script CLI Flag Validation (`#2057`, `#2351`)**:
  - Extend `check_bdd_traceability_plan_flags` in `task_contract.py` (keeping the function name as an alias for backward compatibility) to validate both `plan` (`--scenarios`, `--tasks`) and `tests` (`--scenarios`, `--roots` or `--results`).
  - Add `check_kit_script_cli_flags` in `check_task_contract.py --design`: extract kit script invocations (`$D3NEXUS_KIT/.../*.py`, `scripts/*.py`, `skills/.../scripts/*.py`) from Verification rows and inline/fenced code in `## Decisions Already Made`, resolve the script inside the kit root, collect its valid `--flag` options via AST inspection of `add_argument(...)` calls (fast, zero subprocess risk, deterministic), and fail on any unknown `--flag` option.

### 2. Packaging Symmetry, Gate 1 Guard, and Dispatch Env Parity (`package_epic.py`, `resume_context.py`, `dev_config.py`)

- **Queued Epic Packaging and Promote Guidance (`#2072`, `#2107`)**:
  - In `package_epic.py:update_epic_status_to_packaged`, when `cur_status.lower().startswith("queued")`, extract any trailing `behind <epic>` suffix and rewrite status to `Packaged (<today_iso>) — queued behind <epic>` (or `Packaged (<today_iso>) — queued` if no suffix). Run a lightweight post-write R7 check before returning so packaging cannot emit an R7-failing state.
  - Detect when any epic task has `status: "backlog"`. In `render_initial_handoff` / `revise_handoff_text`, include a `Queued: run promote first` instruction (`sync_task_status.py check-prereqs`, `check-conflicts`, `promote`) in Open Notes / Resume guidance when tasks are `backlog`, and strip it on `--revise` once tasks are `todo`.
  - In `scripts/resume_context.py` (`--emit-prompt implement`), inspect the epic's tasks and emit a numbered precondition step naming `sync_task_status.py check-prereqs`, `check-conflicts`, and `promote` whenever any task is `backlog`.
- **Compound Bare Filler Guard (`#2252`)**:
  - In `scripts/resume_context.py:validate_gate1_confirmation`, split the cleaned reply into words and reject whenever every token (or adjacent bigram like `"go ahead"`, `"tiếp tục"`, `"tiep tuc"`) belongs to `_AMBIGUOUS_GATE1_BARE_REPLIES` (plus polite fillers `"please"`, `"pls"`, `"vâng"`, `"vang"`, `"được"`, `"duoc"`, `"rồi"`, `"roi"`). Explicit approvals like `"Spec approved"` or `"Approve Gate 1"` continue to pass.
- **Dispatch `--role` Help/Choices and `--print-env` (`#2297`, `#2100`)**:
  - In `scripts/dev_config.py`, add `choices=("orchestrator", "runner")` and `help="Caller governance role (default: orchestrator)"` to `--role` on both `dispatch` and `dispatch-wave`.
  - Add `--print-env` and `--env-format` (`choices=("json", "shell")`, default `"json"`) to `dev_config.py dispatch`. When `--print-env` is passed, `--persona`, `--prompt-file`, and `--log` are optional (`--cwd` defaults to `Path.cwd()`), and `cmd_dispatch` prints the exact environment dict returned by `_dispatch._isolate_launch_env(cwd, dict(os.environ))` and exits `0`.

### 3. Design Gates and Rust/Multi-Stack Grammar (`check_task_contract.py`, `verification-rows.md`)

- **Monorepo Lockfile and Cross-Package Manifest Warnings (`#2048`, `#2051`)**:
  - Emit a non-blocking `warning:` in `--design` when `Allowed files` touches a workspace member manifest (`packages/*/pubspec.yaml`, `packages/*/package.json`, `crates/*/Cargo.toml`) while a tracked root lockfile (`pubspec.lock`, `pnpm-lock.yaml`, `package-lock.json`, `yarn.lock`) exists and is absent from `Allowed files` (keeping the existing hard error for `Cargo.lock`). Also warn when two parallel (non-ancestor) tasks both claim the same shared root lockfile.
  - Emit a non-blocking `warning:` when `Allowed files` under subpackage `P` (`packages/<P>/...` or `crates/<P>/...`) pairs with `Allowed files` or `Read-only context` in sibling subpackage `Q` while `P`'s manifest (`pubspec.yaml`, `Cargo.toml`, or `package.json`) exists, does not mention `Q`, and is absent from `Allowed files`.
- **Rust `--test <stem>` Caller Matching and Cargo RED `exit 101` (`#2098`, `#2460`)**:
  - In `_extract_command_target_tokens` / `_token_covers_caller_test`, recognize `cargo test` / `cargo nextest run` `--test <stem>` (with optional `-p <crate>`) as covering `tests/<stem>.rs` and `<crate>/tests/<stem>.rs` (or `**/tests/<stem>.rs`).
  - In `check_task_contract.py --design`, fail any `RED` row whose unwrapped command runs `cargo test` (or `cargo nextest run`) with `row.expect.exit_code == 1`, advising `exit 101; contains "test result: FAILED"`.
  - Update `skills/dev-designer/references/verification-rows.md` Rust `RED` example to `exit 101; contains "test result: FAILED"` and document `--test <stem>` caller matching, per-symbol `new` prefix grammar (`#2098`), and `check_bdd_traceability.py` required flags (`#2057`).
- **Per-Task R6 `Integration results:` Check in `--design` (`#2168`)**:
  - When `--hld` is passed to `check_task_contract.py --design`, parse `tc.parse_integration_test_roots(hld_text)` and `tc.parse_integration_results(hld_text)` and report any `TIER-C` test file under those roots missing from all `Integration results:` commands.
- **Return-Shape / Output-Change Caller Warning (`#2400`)**:
  - In `--design`, when a task's `Target Files & Symbols` names an existing symbol (length `>= 5`) and the task's contract text contains return-shape/output-change cues (`return shape`, `returns`, `signature`, `emits warning`, `output format`), scan tracked test files for `\b<symbol>\b`; if `1..25` test files match and any are absent from `Allowed files`, `Read-only context`, and `Downstream Callers`, emit a non-blocking `warning:` listing them.

### 4. Readiness Hardening (`check_epic_readiness.py`)

- **Shared `parse_integration_test_roots` (`#2163`)**: Remove `check_epic_readiness.py:L69-L74` and call `tc.parse_integration_test_roots(hld_text)`.
- **Wire `--check-tracked-links` into R1 (`#2364`)**: Add `--check-tracked-links` to `doc_flags` and `handoff.md` / `task_*.md` `check_document.py` calls in `check_preflight()`.
- **Baseline Dry-Run `.devtool/` Tolerance, `(new)` Glob Skip, and Worker Env Parity (`#2412`, `#2100`)**:
  - In `check_baseline()`, parse `git status --porcelain` paths; skip with `R8 WARN baseline skipped: dirty tree` only when any dirty path lies outside `.devtool/`.
  - Skip any row whose `command_paths()` or tokens match any `(new)` entry via `tc.path_matches`.
  - Run baseline commands with worker env built via `agy_dispatch._isolate_launch_env(ctx.root, dict(os.environ))` (falling back to `rtc.kit_env()` if unavailable) so worker defaults (`CARGO_BUILD_JOBS`, etc.) apply identically at design time.
- **Spec-Clause Traceability and Wave-Order Inversion (`#2365`, `#2413`, `#2468`)**:
  - Add a readiness check inspecting the epic's design spec for explicit requirement/acceptance IDs (`REQ-\d+`, `AC-\d+`) and any HLD `## Spec Requirements` table; emit `WARN` when an explicit spec ID is referenced by no task, and `FAIL` when an HLD `## Spec Requirements` table row names no scenario/task.
  - Compute the task dependency DAG; emit `FAIL` when a task's `Verification` row or covered BDD scenario invokes a `(new)` script/CLI command created by a later (non-ancestor) task, and emit `WARN` when a covered scenario references a symbol owned by a downstream dependent task.
- **Quiet-on-Success Script Stdout Mismatch (`#2472`)**:
  - When a task's `Verification` row invokes a script created `(new)` by another task whose contract states it prints nothing on success (`prints nothing`, `silent on success`, `no stdout on success`) and the row's `Expect` has `exit 0` with non-empty `contains`, emit a `WARN` identifying the producer task and stdout mismatch.

## Pinned Existing-Test Audit

All seven existing suites covering the owned modules were audited before Gate 1:

| Test File | Pinned Assertion(s) | Impact of This Epic | Planned Action |
|---|---|---|---|
| `skills/dev-implementation/resources/scripts/test_check_task_contract.py` | `L150`, `L163`, `L786`, `L822` (`program_of` / implicit protected paths); `L458-L461`, `L1310-L1355` (`uv run` caps); `L712` (`command_paths`) | All existing assertions remain valid; `test` builtin exclusion only removes false positives on directories, and wrapper stripping strictly expands accepted Python invocations | Keep untouched; add new regression cases in Section `"57"` |
| `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py` | `L513` (`Result: 0 FAIL, 0 WARN — PASS`); `L658-L683` (R1 `check_document.py`); `L879-L919` (`--baseline` dirty `README.md` -> `R8 WARN baseline skipped: dirty tree`); `L1190` (`Queued` initial status before handoff) | `L513` stays `0 WARN` because new warnings fire only on explicit triggers; `L903` dirties `README.md` (outside `.devtool/`) so it still skips with `dirty tree`; `L1190` tests unpackaged `Queued` status (unchanged) | Keep untouched; verify R1 `--check-tracked-links` does not flag committed fixture docs |
| `tests/test_phase2a_validator_parity.py` | `L617`, `L651`: `cargo test -p api` / `cargo test --locked -p api` `RED` rows expecting `exit 1` | `#2460` fails `cargo test` `RED` rows with `Expect: exit 1` | Authorized `(amend)` in Task 3: update `L617` and `L651` to `exit 101` |
| `tests/test_v142_task_contract_and_dispatch.py` | `L461`, `L502`: `cargo test -p cart --test api_flow` / `cargo test -p plain --test plain_flow` `RED` rows expecting `exit 1` | `#2460` fails `cargo test` `RED` rows with `Expect: exit 1` | Authorized `(amend)` in Task 3: update `L461` and `L502` to `exit 101` |
| `tests/test_phase3_watchdog_se12_and_c7.py` | `L843-L865`: `--gate 1` rejects bare `"continue"`, `"tiếp"`, `"tiếp tục"`, `"ok"`, `"next"` with exit 2 | `#2252` strictly extends rejection to compound filler replies (`"okay, continue"`) | Keep untouched; add compound filler tests in Section `"57"` |
| `scripts/test_resume_context.py` | `L239-L249`: `--emit-prompt implement` output checks | `#2107` adds promote guidance only when epic tasks have `status: "backlog"` | Keep untouched; existing `todo` fixtures are unaffected |
| `tests/test_urc_dev_config_cli.py` | `L30`, `L172`, `L258`, `L760-L857`: `dev_config.py dispatch` tests | `#2297` adds `choices=("orchestrator", "runner")` + `help=` to `--role`; `#2100` adds optional `--print-env` | Keep untouched; all valid callers pass `"orchestrator"` or `"runner"` |

## Wave and Task Plan

Five conflict-free tasks across three waves, strictly inside owned modules and registered in `scripts/verify.sh` Section `"57"`:

| Wave | Task | Owned Production / Doc Files | Observations Covered | New Tier C Suite (Section `"57"`) |
|---|---|---|---|---|
| **Wave 1** | **Task 01**: Core Parser Hardening, Builtin Guard, and Kit-CLI Flag Validator | `skills/dev-implementation/resources/scripts/task_contract.py`, `skills/dev-implementation/resources/scripts/check_task_contract.py` | `#2164`, `#2181`, `#2261`, `#2354`, `#2057`, `#2351` | `tests/test_rpcph_parser_and_cli_flags_integration.py` |
| **Wave 1** | **Task 02**: Queued Packaging Symmetry, Gate 1 Filler Guard, and Dispatch Env/Role CLI | `skills/dev-implementation/resources/scripts/package_epic.py`, `scripts/resume_context.py`, `scripts/dev_config.py` | `#2072`, `#2107`, `#2252`, `#2297`, `#2100` | `tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py` |
| **Wave 2** | **Task 03**: Design Gates, Multi-Stack Manifest/Lockfile Rules, Rust Grammar, and Verification Reference | `skills/dev-implementation/resources/scripts/check_task_contract.py`, `skills/dev-designer/references/verification-rows.md`, `tests/test_phase2a_validator_parity.py` `(amend)`, `tests/test_v142_task_contract_and_dispatch.py` `(amend)` | `#2048`, `#2051`, `#2098`, `#2460`, `#2168`, `#2400` | `tests/test_rpcph_design_gates_and_rust_grammar_integration.py` |
| **Wave 2** | **Task 04**: Readiness Hardening — R1 Tracked Links, Shared R6 Roots, Baseline Worker Env, Spec Traceability, Wave Order, and Quiet Scripts | `skills/dev-implementation/resources/scripts/check_epic_readiness.py` | `#2163`, `#2364`, `#2412`, `#2100`, `#2365`, `#2413`, `#2468`, `#2472` | `tests/test_rpcph_readiness_traceability_and_baseline_integration.py` |
| **Wave 3** | **Task 05**: Section `"57"` Registration and End-to-End Integration Acceptance Suite | `scripts/verify.sh` (Section `"57"` only) | All 24 observations (E2E acceptance) | `tests/test_rpcph_e2e_acceptance_integration.py` |

## Shared Contract Warnings

`shared-contracts/` does not exist in `/Users/danhdueexoictif/AllProjects/ai-agent-tools` (standalone kit repository). No shared contract drift or RFC/GAP warnings apply.

## Verification and Acceptance Criteria

- **AC-01 (`#2164`)**: `program_of("test -z \"$(git status --porcelain)\"", root)` returns `None` even when a tracked `test/` directory exists; tracked executable files still resolve.
- **AC-02 (`#2181`)**: `_matches_python_cap` accepts `$VENV/bin/ruff check <files>` and `python3 -m mypy --strict <files>` against registered `uv run ruff check` / `uv run mypy --strict` capabilities.
- **AC-03 (`#2261`, `#2354`)**: `command_paths` ignores `-c`/`-e` inline interpreter payloads; `task_*` evidence files are accepted; same-task `(new)` directories satisfy `planned_dirs_pool`; row paths match `(new)` globs; unparseable `Allowed files:` bullets fail explicitly.
- **AC-04 (`#2057`, `#2351`)**: `check_task_contract.py --design` rejects missing required flags on `check_bdd_traceability.py plan|tests` and unknown `--flag` options on kit scripts in both Verification tables and `Decisions Already Made`.
- **AC-05 (`#2072`, `#2107`, `#2252`)**: Packaging a `Queued` epic transitions HLD status to `Packaged (<date>) — queued ...` and passes R7; `handoff.md` and `--emit-prompt implement` include `promote` when tasks are `backlog`; `validate_gate1_confirmation` rejects `"okay, continue"`.
- **AC-06 (`#2297`, `#2100`)**: `dev_config.py dispatch --help` and `dispatch-wave --help` display `choices=("orchestrator", "runner")` and help text; `dev_config.py dispatch --print-env` outputs the isolated worker environment including `CARGO_BUILD_JOBS`.
- **AC-07 (`#2048`, `#2051`, `#2098`, `#2460`, `#2168`, `#2400`)**: `--design` warns on missing monorepo root lockfiles, parallel lockfile collisions, missing cross-package manifests, and unlisted test callers of return-shape changes; matches Rust `--test <stem>` downstream callers; fails `cargo test` `RED` rows expecting `exit 1`; checks R6 `Integration results:` coverage per task when `--hld` is passed.
- **AC-08 (`#2163`, `#2364`, `#2412`, `#2100`)**: `check_epic_readiness.py` strips backticks in R6 roots, passes `--check-tracked-links` in R1, runs `--baseline` under worker env when only `.devtool/` is dirty, and skips `(new)` glob targets cleanly.
- **AC-09 (`#2365`, `#2413`, `#2468`, `#2472`)**: `check_epic_readiness.py` detects untraced spec requirement IDs, wave-order inversions where an early-wave task invokes a later-wave command/symbol, and Verification rows expecting stdout from quiet-on-success scripts.
- **AC-10**: All 5 new suites are registered under Section `"57"` of `scripts/verify.sh` and pass alongside existing suites with zero regressions.

## Non-Goals

- Modifying `sync_task_status.py`, `bootstrap_worktree.sh`, or `verify_polyglot_registry.py` (owned by sibling batches `2B` and `2C`).
- Executing arbitrary third-party CLIs during `--design` to probe `--help` (flag validation is scoped strictly to kit-owned Python scripts via safe AST inspection).
- Adding a hard Gate 2 failure for legacy epics that have no `REQ-`/`AC-` IDs or `## Spec Requirements` table (untraced criteria warn only when explicit IDs exist; `FAIL` applies only to incomplete explicit HLD requirement tables).
- Rewriting `check_document.py` itself (`--check-tracked-links` is already implemented in Section `"56"`).

## Shipped Announcement

This release hardens design-time verification, epic packaging, and worker environment parity across the agent toolkit. Readiness checks now share a single integration root parser, enforce tracked document links before worktree creation, run baseline verification checks under the same environment dispatched workers receive, and catch dropped specification clauses, wave-order inversions, and mismatched script output expectations before implementation begins. Task contract validation now ignores shell builtins and inline interpreter programs, accepts equivalent Python tool launchers, validates toolkit script options across both verification tables and decision prose, enforces accurate Rust failure codes and test caller matching, and warns on missing monorepo lockfiles, cross-package manifests, and affected test callers. Packaging queued epics now transitions status cleanly for readiness, surfaces promotion instructions when tasks remain in backlog, rejects ambiguous compound approval replies at Gate 1, and documents dispatcher role options alongside an environment inspection mode.

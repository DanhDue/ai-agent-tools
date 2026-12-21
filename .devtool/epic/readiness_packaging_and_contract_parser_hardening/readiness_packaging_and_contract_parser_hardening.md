# Readiness, Packaging, and Contract Parser Hardening High-Level Design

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

- **Epic name**: `readiness_packaging_and_contract_parser_hardening`
- **Status**: Packaged (2026-12-21)
- **PIC**: `lixitet`
- **Target release**: `d3nexus` `v1.49.0`
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Readiness, Packaging, and Contract Parser Hardening — Design Spec](2026-12-21-readiness-packaging-and-contract-parser-hardening-design.md)
- **Change kind**: feature
- **Design model**: `gemini-4-neon-xhigh`

## Background

Batch 2A-1 (`C-B3-01` + `#2297`, `#2364`, `#2460`, `#2468`, `#2472`) resolves `24` field observations (`23` open files plus wiring archived `#2364`'s `check_document.py --check-tracked-links` into `check_epic_readiness.py` R1) across strictly owned kit modules with zero file overlap against sibling batches (`Batch 2B` Section `"58"` and `Batch 2C` Section `"59"`):

1. **Core parser and kit-CLI flag validation (`#2164`, `#2181`, `#2261`, `#2354`, `#2057`, `#2351`)**: `task_contract.py:program_of` resolves shell builtin `test` against a tracked `test/` directory, locking every test file as an implicit protected path. `check_task_contract.py:_matches_python_cap` rejects equivalent non-`uv` Python invocations (`$VENV/bin/ruff`, `python3 -m mypy`). `command_paths` treats `-c`/`-e` inline code payloads with `/` as missing paths; `task_*` evidence files are silently dropped; `check_allowed` omits same-task `(new)` directories from `planned_dirs_pool`; `check_grounding` uses exact membership instead of glob matching against `created`; unparseable `Allowed files:` bullets silently truncate the list; and kit-script CLI flags are only partially checked (`check_bdd_traceability.py plan` only, never `tests` or `Decisions Already Made` prose).
2. **Packaging symmetry, Gate 1 filler guard, and dispatch CLI/env parity (`#2072`, `#2107`, `#2252`, `#2297`, `#2100`)**: `package_epic.py` leaves `Queued` HLD status unchanged so R7 fails immediately after packaging, and neither `handoff.md` nor `resume_context.py --emit-prompt implement` includes the `promote` step for `backlog` epics. `resume_context.py:validate_gate1_confirmation` accepts compound filler replies like `"okay, continue"`. `dev_config.py dispatch --role` lacks `choices` and `help`, and no `--print-env` flag exposes the isolated worker environment (`CARGO_BUILD_JOBS=6`, etc.) at design time.
3. **Design gates, monorepo manifests, and Rust grammar (`#2048`, `#2051`, `#2098`, `#2460`, `#2168`, `#2400`)**: `--design` does not warn when a workspace member manifest omits a tracked root lockfile (`pubspec.lock`, `pnpm-lock.yaml`, etc.), when parallel tasks collide on a shared lockfile, when cross-package ports omit the consumer's manifest, or when return-shape changes omit pinned test callers. Rust downstream caller matching misses `cargo test -p <crate> --test <stem>`, `cargo test` `RED` rows expecting `exit 1` (instead of `exit 101`) pass design gates, and `check_task_contract.py --design` does not report R6 `Integration results:` coverage per task when `--hld` is supplied.
4. **Readiness hardening (`#2163`, `#2364`, `#2412`, `#2100`, `#2365`, `#2413`, `#2468`, `#2472`)**: `check_epic_readiness.py` duplicates `parse_integration_test_roots` without stripping backticks (silently disabling R6), omits `--check-tracked-links` in R1, aborts `--baseline` whenever `.devtool/` is dirty, uses raw substring matching for `(new)` targets, runs baseline commands outside the worker env, and lacks checks for untraced spec requirement IDs, wave-order inversions, and quiet-on-success script stdout mismatches.

## Goals and Non-Goals

### Goals

1. **Harden shared task-contract parsers and kit-CLI flag checks** (`task_contract.py`, `check_task_contract.py`).
2. **Guarantee queued-epic packaging symmetry, strict Gate 1 confirmation, and worker env/role parity** (`package_epic.py`, `scripts/resume_context.py`, `scripts/dev_config.py`).
3. **Enforce monorepo manifest/lockfile warnings, Rust `--test <stem>` & `exit 101` RED rules, per-task R6 checks, and return-shape caller warnings** (`check_task_contract.py`, `verification-rows.md`).
4. **Unify R6 roots parsing, wire R1 `--check-tracked-links`, harden `--baseline` with `.devtool/` tolerance and worker env parity, and add spec traceability, wave-order inversion, and quiet-script stdout checks** (`check_epic_readiness.py`).
5. **Register all five new integration suites under Section `"57"` of `scripts/verify.sh`**.

### Non-Goals

- Editing `sync_task_status.py`, `bootstrap_worktree.sh`, `verify_polyglot_registry.py`, `.vscode/settings.json`, or `quota_dashboard.html`.
- Running external third-party CLIs during `--design` (flag validation uses safe static AST inspection on kit-owned Python scripts).
- Failing legacy epics that lack explicit `REQ-`/`AC-` IDs or `## Spec Requirements` tables.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph W1A["Wave 1A: Core Parsers & Kit-CLI Flags (task_01)"]
        TC["task_contract.py: SHELL_BUILTINS + is_file, bdd tests flags, strict Allowed bullets"]
        CTC1["check_task_contract.py: wrapper strip, -c/-e skip, task_* evidence, AST kit flags"]
    end

    subgraph W1B["Wave 1B: Packaging, Gate 1 & Dispatch CLI (task_02)"]
        PKG["package_epic.py: Queued->Packaged, post-write R7 check, promote guidance"]
        RC["resume_context.py: compound filler Gate 1 guard, backlog promote prompt"]
        DC["dev_config.py: --role choices/help, dispatch --print-env"]
    end

    subgraph W2A["Wave 2A: Design Gates & Rust Grammar (task_03)"]
        CTC2["check_task_contract.py: lockfile/manifest warns, --test stem, cargo RED 101, R6, caller warns"]
        VR["verification-rows.md: Rust exit 101, --test stem, new symbol grammar"]
    end

    subgraph W2B["Wave 2B: Readiness Hardening (task_04)"]
        CER["check_epic_readiness.py: shared R6 roots, R1 --check-tracked-links, R8 worker env, traceability, wave order, quiet stdout"]
    end

    subgraph W3["Wave 3: Section 57 & E2E Acceptance (task_05)"]
        V57["scripts/verify.sh Section 57 + test_rpcph_e2e_acceptance_integration.py"]
    end

    TC --> CTC1
    CTC1 --> CTC2
    TC --> CER
    DC --> CER
    PKG --> V57
    RC --> V57
    CTC2 --> V57
    CER --> V57
```

## Feature Maintenance Map

| Subsystem | Canonical Entry Point | Key Functions / Rules |
|---|---|---|
| Shared contract parsing | `skills/dev-implementation/resources/scripts/task_contract.py` | `program_of`, `parse_integration_test_roots`, `parse_allowed_files`, `check_bdd_traceability_plan_flags` |
| Design-time contract validation | `skills/dev-implementation/resources/scripts/check_task_contract.py` | `_matches_python_cap`, `command_paths`, `check_allowed`, `check_grounding`, `check_kit_script_cli_flags`, `check_cargo_red_exit_code`, `check_monorepo_manifest_and_lockfile`, `check_hld_r6_coverage`, `check_return_shape_callers` |
| Epic readiness gate | `skills/dev-implementation/resources/scripts/check_epic_readiness.py` | `load_context`, `check_preflight`, `check_baseline`, `check_spec_traceability_and_wave_order`, `check_quiet_script_stdout` |
| Epic packaging | `skills/dev-implementation/resources/scripts/package_epic.py` | `update_epic_status_to_packaged`, `render_initial_handoff`, `revise_handoff_text`, `package_epic` |
| Context & Gate 1 ledger | `scripts/resume_context.py` | `validate_gate1_confirmation`, `emit_prompt` (`--emit-prompt implement`) |
| Persona dispatch CLI | `scripts/dev_config.py` | `cmd_dispatch` (`--print-env`, `--env-format`), `main` (`--role` `choices` + `help`) |
| Verification reference | `skills/dev-designer/references/verification-rows.md` | Rust `RED` `exit 101`, `--test <stem>`, `new` prefix grammar, `check_bdd_traceability.py` flags |
| CI verification registry | `scripts/verify.sh` | Section `"57"` entries in `SUITES` |

## Module Contracts and Interfaces

1. **`task_contract.py`**:
   - `SHELL_BUILTINS: frozenset[str]` excludes `test`, `[`, `true`, `false`, `cd`, `set`, `echo`, `printf`, `export`, `unset`, `command`, `builtin`, `exec` in `program_of()`. `program_of()` also verifies `(root / candidate).is_file()`.
   - `find_unparseable_allowed_bullets(task_text: str) -> list[str]` returns raw `- ` bullets under `Allowed files:` that fail `ALLOWED_BULLET` before stopping.
   - `check_bdd_traceability_plan_flags(command: str) -> str | None` validates both `plan` (`--scenarios`, `--tasks`) and `tests` (`--scenarios`, `--roots`).
2. **`check_task_contract.py`**:
   - `_strip_command_wrappers(tokens: Sequence[str]) -> list[str]` normalizes `uv run`, `poetry run`, `env VAR=val`, interpreter paths, and `-m` for `_matches_python_cap`.
   - `command_paths()` skips `-c`/`-e` inline code arguments of interpreters in `tc.INTERPRETERS`.
   - `check_kit_script_cli_flags(check, stem, text, rows)` extracts kit script invocations from Verification rows and `## Decisions Already Made` and validates `--flag` options against AST-parsed `add_argument(...)` definitions.
   - `check_cargo_red_exit_code(check, stem, rows)` fails `RED` rows running `cargo test` (suggesting `exit 101`) or `cargo nextest run` (suggesting `exit 100`) with `Expect` `exit 1`.
   - `check_monorepo_manifest_and_lockfile`, `check_hld_r6_coverage`, and `check_return_shape_callers` emit targeted warnings/problems in `--design`.
3. **`package_epic.py` & `scripts/resume_context.py` & `scripts/dev_config.py`**:
   - `update_epic_status_to_packaged` transitions `Queued ...` to `Packaged (<date>) — queued ...`; `package_epic` verifies R7 post-write and includes `promote` guidance when any task is `backlog` (dropping it on `--revise` when tasks are `todo`).
   - `validate_gate1_confirmation` rejects multi-word replies made solely of bare filler tokens (`"okay, continue"`, `"ok tiếp"`, `"yes, proceed"`).
   - `dev_config.py dispatch --print-env [--cwd <dir>] [--env-format json|shell]` prints `_dispatch._isolate_launch_env(cwd, dict(os.environ))`; `--role` declares `choices=("orchestrator", "runner")` and explicit `help=`.
4. **`check_epic_readiness.py`**:
   - Delegates `parse_integration_test_roots` to `tc.parse_integration_test_roots`.
   - Passes `--check-tracked-links` to `check_document.py` in `check_preflight()`.
   - Allows `--baseline` when dirty files are exclusively under `.devtool/`, skips `(new)` glob matches via `tc.path_matches`, and executes commands under worker env (`agy_dispatch._isolate_launch_env`).
   - Adds spec-clause traceability, wave-order inversion, and quiet-on-success script stdout checks.

## Least-Confident Decisions

### LCD-1: AST-based kit-script CLI flag extraction

- **Assumption**: Kit-owned Python scripts register their CLI flags via literal string arguments to `add_argument(...)` calls (including subparsers) so static AST inspection validates `--flag` options accurately without spawning subprocesses.
- **If wrong**: A kit script that builds option names dynamically from variables or loops would produce false-positive unknown-flag errors on valid task commands; shows first in `task_01` tests or `check_task_contract.py --design`.
- **Tasks**: `task_01_parser_builtin_and_kit_cli_flags.md`

### LCD-2: Cargo RED exit 1 rejection and Rust test-stem caller matching

- **Assumption**: Only `tests/test_phase2a_validator_parity.py` (`L617`, `L651`) and `tests/test_v142_task_contract_and_dispatch.py` (`L461`, `L502`) pin `cargo test` `RED` rows expecting `exit 1`, and `--test <stem>` maps cleanly to `**/tests/<stem>.rs`.
- **If wrong**: Another un-audited Rust test fixture could fail regression or a crate with custom `[[test]] path` could miss caller matching; shows first in `task_03` regression.
- **Tasks**: `task_03_design_gates_manifests_and_rust_grammar.md`

### LCD-3: Readiness traceability, wave-order, and quiet-stdout warning thresholds

- **Assumption**: Emitting `WARN` for untraced explicit spec IDs (`REQ-`/`AC-`) and quiet-script stdout mismatches (while restricting `FAIL` to empty HLD `## Spec Requirements` rows and concrete `(new)` script wave-order inversions) catches real defects while preserving `0 FAIL, 0 WARN` on existing fixtures.
- **If wrong**: Legacy readiness fixtures in `test_check_epic_readiness.py` (`L513`) could emit unexpected warnings; shows first in `task_04` regression.
- **Tasks**: `task_04_readiness_links_baseline_and_traceability.md`

## Impact Analysis

- **Upstream Git Conflict Analysis**: `CLEAN` against `main` (`3f636f58`); zero file overlap with `Batch 2B` (Section `"58"`) or `Batch 2C` (Section `"59"`).
- **Downstream Callers**: `skills/dev-implementation/resources/scripts/test_check_task_contract.py`, `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`, `skills/dev-implementation/resources/scripts/test_run_task_checks.py`, `tests/test_phase2a_validator_parity.py`, `tests/test_v142_task_contract_and_dispatch.py`, `tests/test_phase3_watchdog_se12_and_c7.py`, `scripts/test_resume_context.py`, `tests/test_urc_dev_config_cli.py`, `tests/test_fpg_acceptance.py`.

## Shared Contract Impact

None — self-contained feature (`shared-contracts/` does not exist in `ai-agent-tools`).

## Integration Test Plan and Boundary Matrix

Integration test roots: tests/
Protected paths: .agents/quality/**, .devtool/epic/readiness_packaging_and_contract_parser_hardening/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/rpcph-epic.xml tests/test_rpcph_parser_and_cli_flags_integration.py tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py tests/test_rpcph_design_gates_and_rust_grammar_integration.py tests/test_rpcph_readiness_traceability_and_baseline_integration.py tests/test_rpcph_e2e_acceptance_integration.py -> build/test-results/rpcph-epic.xml

| Boundary | Task | Tier C1 Suite (`Needs: —`) |
|---|---|---|
| Core parsers, builtins, wrappers, evidence, kit-CLI AST flags | Task 01 | `tests/test_rpcph_parser_and_cli_flags_integration.py` |
| Queued packaging, promote prompt, Gate 1 filler guard, dispatch `--role`/`--print-env` | Task 02 | `tests/test_rpcph_packaging_gate1_and_dispatch_env_integration.py` |
| Monorepo lockfiles/manifests, Rust `--test <stem>` & `exit 101`, R6 in `--design`, return-shape callers | Task 03 | `tests/test_rpcph_design_gates_and_rust_grammar_integration.py` |
| Readiness R1 tracked links, shared R6 roots, R8 `.devtool/` + worker env, traceability, wave order, quiet stdout | Task 04 | `tests/test_rpcph_readiness_traceability_and_baseline_integration.py` |
| Section `"57"` registration and end-to-end readiness → packaging → dispatch pipeline | Task 05 | `tests/test_rpcph_e2e_acceptance_integration.py` |

## Verification Environment

- **Data Isolation**: Every Tier C test creates an isolated `tmp_path` git repository and never mutates the host checkout's `.devtool/state/` or `.devtool/features/`.
- **Live-Store Sentinel**: `RPCPH-HP-01` snapshots checkout `.devtool/state/` before and after execution (excluding transient `quality_active.json`, `.quality_active.lock`, `*.lock`, `*.tmp`, and `.tmp-*`) and asserts byte-for-byte equality.
- **Required `Needs` Variables**: None (all 25 scenarios are fast `< 5s` host Tier C1 suites).

## Comprehensive BDD Scenario Coverage

All 25 adversarial scenarios live in [bdd_scenarios.md](bdd_scenarios.md) with unique prefix `RPCPH-` across all five dimensions (`HP`, `EC`, `ST`, `AR`, `FR`), assigned 1-to-1 across Tasks 01–05.

## Rollout Strategy and Mitigation

1. **Wave 1 (Parallel)**: Execute Task 01 (`task_contract.py` + `check_task_contract.py` core) and Task 02 (`package_epic.py` + `resume_context.py` + `dev_config.py`) concurrently in isolated 2-slot worktrees.
2. **Wave 2 (Parallel)**: Execute Task 03 (`check_task_contract.py` design gates + `verification-rows.md` + 2 `(amend)` test fixtures) and Task 04 (`check_epic_readiness.py`) concurrently after Wave 1 merges.
3. **Wave 3**: Execute Task 05 (`scripts/verify.sh` Section `"57"` + E2E acceptance suite).
4. **Rollback**: Each task lands as an atomic commit on the epic branch; reverting any wave restores prior validator behaviour with zero schema or ledger migration.

## Kanban Tasks Breakdown

| Task | Wave | Scope | `Covers:` | `review_tier` |
|---|---|---|---|---|
| [Task 01: Core Parser Hardening, Builtin Guard, and Kit-CLI Flag Validator](task_01_parser_builtin_and_kit_cli_flags.md) | Wave 1 | `#2164`, `#2181`, `#2261`, `#2354`, `#2057`, `#2351` | `RPCPH-HP-01`, `RPCPH-EC-01`, `RPCPH-ST-01`, `RPCPH-AR-01`, `RPCPH-FR-01` | `full` |
| [Task 02: Queued Packaging Symmetry, Gate 1 Filler Guard, and Dispatch Env/Role CLI](task_02_packaging_gate1_and_dispatch_env.md) | Wave 1 | `#2072`, `#2107`, `#2252`, `#2297`, `#2100` | `RPCPH-HP-02`, `RPCPH-EC-02`, `RPCPH-ST-02`, `RPCPH-AR-02`, `RPCPH-FR-02` | `full` |
| [Task 03: Design Gates, Multi-Stack Manifests, Rust Grammar, and Verification Reference](task_03_design_gates_manifests_and_rust_grammar.md) | Wave 2 | `#2048`, `#2051`, `#2098`, `#2460`, `#2168`, `#2400` | `RPCPH-HP-03`, `RPCPH-EC-03`, `RPCPH-ST-03`, `RPCPH-AR-03`, `RPCPH-FR-03` | `full` |
| [Task 04: Readiness Hardening — Tracked Links, Baseline Parity, Traceability, and Wave Order](task_04_readiness_links_baseline_and_traceability.md) | Wave 2 | `#2163`, `#2364`, `#2412`, `#2100`, `#2365`, `#2413`, `#2468`, `#2472` | `RPCPH-HP-04`, `RPCPH-EC-04`, `RPCPH-ST-04`, `RPCPH-AR-04`, `RPCPH-FR-04` | `full` |
| [Task 05: Section 57 Registration and End-to-End Integration Acceptance Suite](task_05_verify_section57_and_e2e_acceptance.md) | Wave 3 | Section `"57"` + E2E acceptance | `RPCPH-HP-05`, `RPCPH-EC-05`, `RPCPH-ST-05`, `RPCPH-AR-05`, `RPCPH-FR-05` | `full` |

## Spec Errata

None.

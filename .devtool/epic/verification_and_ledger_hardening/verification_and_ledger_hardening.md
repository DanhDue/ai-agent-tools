# Verification and Gate Ledger Hardening High-Level Design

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

- **Epic name**: `verification_and_ledger_hardening`
- **Status**: Packaged (2026-12-15)
- **PIC**: `trananh`
- **Target release**: Next `d3nexus` plugin release
- **Platform**: Python 3.9+ stdlib CLI and Bash (`ai-agent-tools`)
- **Depends on epic**: none
- **Source Spec**: [Verification and Gate Ledger Hardening Design Specification](2026-12-16-verification-and-ledger-hardening-design.md)
- **Change kind**: feature
- **Design model**: `gemini-4-carbon-high`

## Background

Six follow-up items deferred at Gate 5 of [`verification_integrity`](../verification_integrity/verification_integrity.md) and [`project_charter_backpressure`](../project_charter_backpressure/project_charter_backpressure.md), plus one read-only `--sandbox` crash uncovered during Case C2 of the [Critic Consolidation A/B Report](../../../docs/reports/2026-12-16-critic-consolidation-and-merged-review-ab-report.md), currently degrade negative-proof soundness, review admission, gate-ledger determinism, and Gate 4 execution reliability:

1. **Nested built-in `proof_keep_globs` (`task_01`)**: Built-in slash-containing globs in `_stack_lifecycle_registry.py` (`".cargo/config.toml"`, `"gradle/**"`, `"*.xcodeproj/**"`) only match from the repository root. Reverting nested build files (`crate/.cargo/config.toml`, `android/gradle/libs.versions.toml`, `ios/Runner.xcodeproj/project.pbxproj`) breaks the revert build and produces false `PROVEN` verdicts.
2. **Wholly untracked `build/` directories in external review dirty checks (`task_02`)**: `run_external_review.py:status_lines()` invokes `git status --porcelain` without `--untracked-files=all`. When a repository has no tracked file under `build/` and does not git-ignore `build/`, git collapses `build/quality/` and `build/reviews/` receipts into `?? build/`, blocking review admission.
3. **Rust proof measurement report wording and repository anonymization (`task_03`)**: Two sentences in `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` overstate withheld input disclosures and `null` semantics (`revert_compiling` is `[]`, and timed-out `*_exit` fields are `null`), and both Rust proof measurement files name a private workspace.
4. **Gate-ledger UTC sort drift and read-only sandbox crash (`task_05` + Case C2 bug)**: `scripts/back_pressure.py:224` and `skills/check-tasks/resources/scripts/check_tasks.py:3009` sort timestamps lexicographically (`'Z' > '.' > '+'`) while `scripts/resume_context.py:541` sorts parsed UTC datetimes; simultaneously, `scripts/resume_context.py:1822-1828` (`scan_gate_ledger`) opens `.devtool/state/gate_ledger.jsonl` with `"a+"` and `fcntl.LOCK_EX`, raising `PermissionError` inside read-only `--sandbox` processes.
5. **Host-gate signal cross-activation, orphan test children, and recursive `verify.sh` task rows (`task_06`, Observations `2419` and `2421`)**: Setting `D3NEXUS_HOST_MEMORY_GATE=4` alone disables the `VERIFY_SH_ACTIVE=1` exemption for *both* host-gate signals and re-enables `D3NEXUS_HOST_LOAD_MAX=1.0` inside `scripts/verify.sh`; `tests/test_gfhs_fast_path_and_runner.py` pops `PYTEST_CURRENT_TEST` without zeroing `D3NEXUS_HOST_*` and can leave orphan subprocesses on timeout; `tests/test_ohk_docs_and_acceptance.py` truncates failing suite names; and task `Verification` rows can invoke full `scripts/verify.sh` without a design-time warning.
6. **Critic metadata rejection in fast-path Gate 4 rebinding (`task_07`, Observation `2421`)**: `verify_polyglot_registry.py` omits `critic_measurement.md`, `critic_review.json`, and `critic_design.json` from `_is_rebind_allowed_metadata_path`, causing `--rebind-if-code-unchanged` to fail with `REBIND_INELIGIBLE` when post-review critic artifacts or Gate 5 dispositions are committed.

Landing this epic first stabilizes the verification, review, and ledger plumbing before Epic B (`merged_red_team_review_consolidation`) executes its lifecycle gates.

## Goals and Non-Goals

### Goals

1. Update the three slash-containing built-in `proof_keep_globs` in `_stack_lifecycle_registry.py` (`BUILTIN_STACKS`) to `**/.cargo/config.toml`, `**/gradle/**`, and `**/*.xcodeproj/**` while keeping `is_proof_kept_path` root-anchored for explicit slash-containing project manifest overrides.
2. Upgrade `run_external_review.py:status_lines()` to parse NUL-delimited `git status --porcelain -z --untracked-files=all` entries and re-emit canonical `f"{status} {path}"` strings for non-exempt paths.
3. Correct the two inaccurate prose statements in `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` and anonymize `- **Measured repository**: a private Rust workspace` in both Rust proof measurement Markdown documents without touching `evidence/rust_proof_measure.json`.
4. Make `resume_context.scan_gate_ledger` a pure read-only in-memory merge (`open("r")` + best-effort `LOCK_SH` under `contextlib.suppress(OSError)`, merging `GATE_LEDGER.md` without disk hydration) and unify chronological UTC timestamp sorting across `resume_context.py`, `back_pressure.py` (failing closed on invalid timestamps), and `check_tasks.py`.
5. Evaluate `VERIFY_SH_ACTIVE=1` / `PYTEST_CURRENT_TEST` host-gate exemptions independently per signal in `_host_heavy_semaphore.py`, harden subprocess isolation and child reaping in `tests/test_gfhs_fast_path_and_runner.py`, prepend failing suite lines in `tests/test_ohk_docs_and_acceptance.py`, and surface a non-blocking design-time `WARN` in `check_task_contract.py` and `check_epic_readiness.py` (`R1 WARN`) when `RED`/`GREEN`/`REGRESSION` rows run full `scripts/verify.sh` without `VERIFY_SH_ACTIVE=1`.
6. Allow `.devtool/epic/<slug>/critic_measurement.md`, `.devtool/epic/<slug>/critic_review.json`, and `.devtool/epic/<slug>/critic_design.json` in `verify_polyglot_registry.py` (`REBIND_ALLOWED_METADATA_PATTERNS` and `_is_rebind_allowed_metadata_path`).

### Non-Goals

- Consolidating standalone `--kind critic` into Principal Review and Cross-Model Review or authoring `ADR 0002` (queued immediately behind this epic as `merged_red_team_review_consolidation`, tracked by `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md`).
- Adding weekly quota reset timestamps or per-gate quota telemetry to `dev_config.py quota-check` (`Observation 2418`).
- Extracting gate-ledger storage into a brand-new standalone Python module outside `scripts/resume_context.py`, `scripts/back_pressure.py`, and `skills/check-tasks/resources/scripts/check_tasks.py`.

## Architecture and Technical Design

```mermaid
flowchart TD
    subgraph ProofAndReview["Negative Proof and Review Admission"]
        SLR["_stack_lifecycle_registry.py - nested **/* built-in proof_keep_globs"] --> PRV["proof_revert.compute_revert_set"]
        RER["run_external_review.py - status_lines with -z --untracked-files=all"] --> BC["blocking_changes and tree_changes"]
        RPT["Rust proof measurement Markdown docs - accurate []/null prose and anonymization"]
    end

    subgraph GateLedger["Gate Ledger Read-Only Scan and UTC Ordering"]
        SE["scripts/_state_envelope.py - _parse_iso_datetime"] --> RC["scripts/resume_context.py - pure read-only scan_gate_ledger and parse_gate_timestamp_utc"]
        RC --> BP["scripts/back_pressure.py - UTC sort and fail-closed invalid timestamp"]
        SE --> CT["check_tasks.py - parse_gate_ledger_entries UTC sort"]
    end

    subgraph QualityInfra["Host Gate, Contract Guard, and Receipt Rebind"]
        HHS["_host_heavy_semaphore.py - independent per-signal hermetic exemption"] --> VPR["verify_polyglot_registry.py - critic metadata rebind allowlist"]
        CTC["check_task_contract.py - full verify.sh row warning"] --> CER["check_epic_readiness.py - R1 WARN propagation"]
        GFHS["test_gfhs_fast_path_and_runner.py and test_ohk_docs_and_acceptance.py - env zeroing, reaping, FAIL lines"]
    end
```

All six functional areas touch disjoint production files, allowing Tasks `01`, `02`, `03`, `05`, `06`, and `07` to execute in parallel in Wave 1 before Task `08` runs end-to-end acceptance checks and registers every new test suite in `scripts/verify.sh`.

## Feature Maintenance Map

| To change this | Edit here | Then run |
|---|---|---|
| Built-in stack `proof_keep_globs` or glob matching semantics | `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (`BUILTIN_STACKS`, `is_proof_kept_path`) | `tests/test_vint_registry_signals.py`, `tests/test_vlh_proof_keep_globs_integration.py` |
| External review working-tree dirty check and exempt prefixes | `skills/dev-implementation/resources/scripts/run_external_review.py` (`status_lines`, `blocking_changes`) | `tests/test_vlh_review_dirty_check_integration.py`, `tests/test_bookkeeping_paths.py`, `tests/test_gfhs_vscode_settings_guard.py` |
| Rust negative-proof measurement prose and anonymization | `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`, `.devtool/epic/verification_integrity/rust_proof_measurement.md` | `tests/test_vlh_rust_report_docs_integration.py` |
| Read-only gate-ledger merge or UTC timestamp parser/sort key | `scripts/resume_context.py` (`parse_gate_timestamp_utc`, `gate_entry_utc_sort_key`, `scan_gate_ledger`) | `tests/test_vlh_gate_ledger_utc_integration.py`, `tests/test_gate_approval_ledger.py` |
| Back-pressure timestamp validation and UTC ordering | `scripts/back_pressure.py` (`_read_jsonl_ledger`, `_read_markdown_ledger`, `awaiting_epics`) | `tests/test_vlh_gate_ledger_utc_integration.py`, `tests/test_pcb_back_pressure_integration.py` |
| Dashboard gate-ledger UTC ordering | `skills/check-tasks/resources/scripts/check_tasks.py` (`parse_gate_ledger_entries`) | `tests/test_vlh_gate_ledger_utc_integration.py`, `tests/test_check_tasks_fsm.py` |
| Per-signal `VERIFY_SH_ACTIVE` / pytest host-gate exemption | `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` (`resolve_host_load_gate`), `skills/quality_check/references/gate4-speed-guide.md` | `tests/test_ghc_load_gate.py`, `tests/test_vlh_host_gate_and_contract_warn_integration.py` |
| Design-time warning on task `Verification` rows running full `scripts/verify.sh` | `skills/dev-implementation/resources/scripts/check_task_contract.py`, `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (`check_preflight`) | `tests/test_vlh_host_gate_and_contract_warn_integration.py`, `skills/dev-implementation/resources/scripts/test_check_task_contract.py` |
| Fast-path `--rebind-if-code-unchanged` metadata allowlist | `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`REBIND_ALLOWED_METADATA_PATTERNS`, `_is_rebind_allowed_metadata_path`) | `tests/test_vlh_rebind_critic_metadata_integration.py`, `tests/test_gfhs_fast_path_and_runner.py` |

## Module Contracts and Interfaces

### 1. Nested Built-In Proof Keep Globs (`_stack_lifecycle_registry.py`)

In `BUILTIN_STACKS` (`L433-L603`):

- `BUILTIN_STACKS["rust"].proof_keep_globs`: replace `".cargo/config.toml"` with `"**/.cargo/config.toml"`.
- `BUILTIN_STACKS["android"].proof_keep_globs`: replace `"gradle/**"` with `"**/gradle/**"`.
- `BUILTIN_STACKS["ios"].proof_keep_globs`: replace `"*.xcodeproj/**"` with `"**/*.xcodeproj/**"`.
- `is_proof_kept_path(rel_path: str, globs: Sequence[str]) -> bool` (`L2511-L2519`) is unchanged: `_glob_to_regex` (`L646-L674`) compiles `**/` to `(?:.*/)?`, matching both zero-directory root paths (`gradle/libs.versions.toml`, `Runner.xcodeproj/project.pbxproj`, `.cargo/config.toml`) and nested workspace paths (`android/gradle/libs.versions.toml`, `ios/Runner.xcodeproj/project.pbxproj`, `crate/.cargo/config.toml`), while custom project manifest globs containing `/` without `**/` remain root-anchored.

### 2. NUL-Delimited Untracked Build Directory Dirty Check (`run_external_review.py`)

In `status_lines(root: Path, active_epic: str | None = None) -> list[str]` (`L933-L948`):

```python
_EXEMPT_BUILD_AND_LOG_PREFIXES: tuple[str, ...] = (
    "build/reviews",
    "build/quality",
    ".devtool/logs",
)
```

- Run `git_run(root, "status", "--porcelain", "-z", "--untracked-files=all").decode("utf-8", "replace")`.
- Parse NUL-delimited records sequentially:
  - Split on `"\0"` and iterate with an explicit index `idx`. Ignore trailing empty tokens after the final `"\0"`.
  - Each record starts with `entry = tokens[idx]`, where `status = entry[:2]` and `path = entry[3:]`; advance `idx += 1`.
  - When `"R" in status or "C" in status` and `idx < len(tokens)`, consume `orig_path = tokens[idx]` and advance `idx += 1`; the record's candidate paths are `(path, orig_path)` and its canonical display line is `f"{status} {orig_path} -> {path}"`. Otherwise candidate paths are `(path,)` and its canonical display line is `f"{status} {path}"`.
  - Helper `_is_exempt_review_status_path(rel_path: str, active_epic: str | None, bookkeeping: Any) -> bool`: normalize `clean = rel_path.strip().rstrip("/")`; return `True` if `clean in _EXEMPT_BUILD_AND_LOG_PREFIXES` or `clean.startswith(("build/reviews/", "build/quality/", ".devtool/logs/"))` or `bookkeeping.is_bookkeeping_path(rel_path, active_epic)` is `True`.
  - Skip the record if and only if `_is_exempt_review_status_path` returns `True` for **every** path in the record's candidate paths; otherwise append the canonical display line.
- Downstream `blocking_changes()` (`line[3:].strip() == bookkeeping.VSCODE_SETTINGS`) and `tree_changes()` (`set(status_lines(...)) ^ set(before)`) continue working without signature changes.

### 3. Rust Proof Measurement Report Accuracy and Anonymization

- In both `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` (`L6`) and `.devtool/epic/verification_integrity/rust_proof_measurement.md` (`L5`), replace `- **Measured repository**: D3Nexus (a private Rust workspace)` with `- **Measured repository**: a private Rust workspace`.
- In `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md`:
  - Below `L8` (which states the report `"is not changed afterwards"`), add a one-line dated erratum note separated by blank lines: `*Erratum (2026-12-16): Anonymized the measured repository header and corrected the prose descriptions of input-value disclosure and \`[]\` / timeout-\`null\` field semantics below; all measured numbers and the run-of-record evidence JSON remain unchanged.*`.
  - `L14` (pre-erratum baseline): Replace `"Three inputs, set by Role 1.0, select what is measured; the report names them and never gives their values:"` with `"Three inputs, set by Role 1.0, select what is measured; the report withholds the repository path (`VINT_RUST_REPO`) while stating the test command (`VINT_RUST_TEST_CMD`) and the merge base resolved from `VINT_RUST_BASE`:"`.
  - `L24`: Replace `"Its keys are the following; a field that belongs to a run that did not happen is \`null\`."` with `"Its keys are the following; when no revert run happened, scalar fields of the revert run (`revert_exit`, `revert_seconds`) are `null` while `revert_compiling` is an empty list `[]`, and `control_exit` or `revert_exit` is also `null` when its run timed out."`.
  - `L34-L35` & `L42`: Update `control_exit` (`"Exit code of the control run; \`null\` when the control run timed out."`), `revert_exit` (`"Exit code of the revert run; \`null\` when no revert run was made or when the revert run timed out."`), and `revert_compiling` (`"The same for the revert run; \`[]\` when no revert run was made."`).
- `.devtool/epic/verification_integrity/evidence/rust_proof_measure.json` MUST remain byte-for-byte untouched.

### 4. Pure Read-Only Gate Ledger Scan and Shared UTC Timestamp Sort

In `scripts/resume_context.py`:

```python
def parse_gate_timestamp_utc(raw: object) -> datetime | None:
    """Parse an ISO-8601 gate ledger timestamp (`Z` or explicit offset) into a UTC datetime, or None."""
    if not isinstance(raw, str):
        return None
    return _state_envelope._parse_iso_datetime(raw)


def gate_entry_utc_sort_key(entry: Mapping[str, object]) -> tuple[int, datetime, str]:
    """Chronological UTC sort key placing valid timestamps first and unparsable strings in a deterministic tail bucket."""
    raw_ts = str(entry.get("timestamp", ""))
    parsed = parse_gate_timestamp_utc(entry.get("timestamp"))
    if parsed is not None:
        return (0, parsed, "")
    return (1, datetime.min.replace(tzinfo=timezone.utc), raw_ts)
```

- Bind `_gate_entry_sort_key = gate_entry_utc_sort_key` so existing internal callers stay compatible.
- Rewrite `scan_gate_ledger(root: Path, epic_slug: str | None = None) -> list[dict[str, object]]` (`L1818-L1845`) to be **strictly read-only**:
  - Do **not** call `hydrate_gate_ledger_jsonl_if_needed(devtool_dir)` and do **not** call `gate_ledger_lock(devtool_dir)` (`open("a+")` / `LOCK_EX`).
  - If `jsonl_path.is_file()`, open with `jsonl_path.open("r", encoding="utf-8")`, attempt `fcntl.flock(fh.fileno(), fcntl.LOCK_SH)` inside `contextlib.suppress(OSError)` (and unlock in `finally` with `contextlib.suppress(OSError)`), and parse via `_parse_gate_ledger_jsonl_text(fh.read())`.
  - If `md_path.is_file()`, also read `parse_gate_ledger_markdown(md_path)` and merge JSONL entries followed by Markdown entries via `_dedup_and_sort_gate_entries([...jsonl_entries, ...md_entries])` so entries present in either file are visible even before a write hydrates `.devtool/state/gate_ledger.jsonl`.
  - Retain `hydrate_gate_ledger_jsonl_if_needed` under `gate_ledger_lock` on all mutating paths (`record_gate_approval`, `revoke_gate_approval`, `render_gate_ledger_markdown`, `_append_gate_entry_jsonl_only`, and `LifecycleRunner._sync_gate_ledger_fallback`).
- In `collect_harvest_data` (`L2663`, and `scan_project_ledger` at `L2380`), wrap `ensure_ledger(root)` as `try: ledger_path = ensure_ledger(root) except OSError: ledger_path = root / ".devtool" / "PROJECT_LEDGER.md"` (falling back to `DEFAULT_LEDGER_TEMPLATE.strip()` in `scan_project_ledger` when `not ledger_path.exists()`, and wrapping `migrate_legacy_storage` directory/file writes in `contextlib.suppress(OSError)`) so read-only harvests (`--json`, `--full`, default compact) never write or raise `PermissionError` on `0o555`/`0o444` `.devtool` directories (`[SE-04]`).

In `scripts/back_pressure.py` (`L171-L226`):

- In `_read_jsonl_ledger`, validate `resume_context.parse_gate_timestamp_utc(data.get("timestamp")) is not None`; if `None`, raise `_BackPressureError(f"gate ledger: line {lineno} lacks a valid ISO-8601 timestamp")`.
- In `_read_markdown_ledger`, validate `all(resume_context.parse_gate_timestamp_utc(entry.get("timestamp")) is not None for entry in entries)`; if any row returns `None`, raise `_BackPressureError("gate ledger: GATE_LEDGER.md holds a row without a valid ISO-8601 timestamp")`.
- In `awaiting_epics`, sort `merged` with `merged.sort(key=resume_context.gate_entry_utc_sort_key)`.

In `skills/check-tasks/resources/scripts/check_tasks.py` (`L3008-L3011`):

- Add helper `_gate_utc_sort_key(entry: Mapping[str, Any]) -> tuple[int, datetime, str, int]` using `_load_state_envelope()._parse_iso_datetime(str(entry.get("timestamp", "")))` (with graceful fallback bucket `(1, datetime.min.replace(tzinfo=timezone.utc), raw_ts, gate_int)` if unparsable) and sort `merged.sort(key=_gate_utc_sort_key)`.

### 5. Per-Signal Hermetic Host Gate, Subprocess Reaping, and Full `verify.sh` Row Warning

1. **`_host_heavy_semaphore.py:resolve_host_load_gate` (`L196-L233`)**:
   - Compute `hermetic = active_env.get("VERIFY_SH_ACTIVE") == "1" or bool(active_env.get("PYTEST_CURRENT_TEST"))`.
   - Evaluate each signal's default independently:
     - `default_load_max = 0.0 if hermetic else DEFAULT_HOST_LOAD_MAX`
     - `max_ratio = _env_non_negative_float(active_env, "D3NEXUS_HOST_LOAD_MAX", default_load_max)`
     - `memory_level = 0 if hermetic else DEFAULT_HOST_MEMORY_LEVEL` (overridden when `(active_env.get("D3NEXUS_HOST_MEMORY_GATE") or "").strip()` parses to an int in `_HOST_MEMORY_LEVELS`).
   - When `max_ratio <= 0 and memory_level <= 0`, return `None` (preserving `resolve_host_load_gate(marker) is None`, `resolve_host_load_gate({**marker, "D3NEXUS_HOST_LOAD_MAX": "1.0"}) -> HostLoadGate(1.0, 0, ...)`, and `resolve_host_load_gate({**marker, "D3NEXUS_HOST_MEMORY_GATE": "4"}) -> HostLoadGate(0.0, 4, ...)`).
   - Update `skills/quality_check/references/gate4-speed-guide.md` (`L85-L95`) to document independent per-signal hermetic defaults under `VERIFY_SH_ACTIVE=1` and pytest.
2. **`tests/test_gfhs_fast_path_and_runner.py` (`L865-L940`, `L1032-L1072`)**:
   - Add `"D3NEXUS_HOST_LOAD_MAX": "0"` and `"D3NEXUS_HOST_MEMORY_GATE": "0"` to `env` in `_run_gfhs_st_04_queued_polyglot_provider_refreshes_waiting_heartbeat` and `peer_env` / `extra_env` in `_run_gfhs_ar_02_web_peer_serialization_and_nested_reentrancy_no_deadlock`.
   - Ensure `holder` (in `st_04`) and `p_poly` + `p_web` (in `ar_02`) are wrapped in `try/finally` cleanup blocks that call `kill()` and `wait(timeout=2.0)` whenever `poll() is None`.
3. **`tests/test_ohk_docs_and_acceptance.py` (`L380-L388`)**:
   - Extract any lines matching `re.compile(r"^\s*FAIL\b")` from `proc.stdout` into `fail_lines`; when `proc.returncode != 0` and `fail_lines` is non-empty, prepend `"FAILING SUITES/SECTIONS:\n" + "\n".join(fail_lines) + "\n---\n"` ahead of `tail_out` in the assertion failure message.
4. **`check_task_contract.py` & `check_epic_readiness.py` (`LCD-3`, `[SE-03]`)**:
   - In `check_task_contract.py` (when `design and not allow_hist`), add `check_full_verify_sh_rows(check: Checker, stem: str, rows: Sequence[Any]) -> None` scanning rows with `row.phase in ("RED", "GREEN", "REGRESSION")`:
     - Split `row.command` into sequential subcommands (`registry._split_sequential_subcommands`). Skip any subcommand whose leading `env` assignments include `VERIFY_SH_ACTIVE=1`.
     - **Direct invocation**: if any token normalizes to `scripts/verify.sh` (or ends with `/scripts/verify.sh`) and `"--static-only"` is not among the subcommand's tokens, append `f"warning: {stem}:{row.id}: {row.phase} row invokes full scripts/verify.sh without VERIFY_SH_ACTIVE=1; scope task checks to Allowed files or pass --static-only"`.
     - **Indirect test-suite invocation**: for each existing `.py` test path referenced in the subcommand (stripping `::<node_id>`), inspect its AST once (cached per path): if any `subprocess.(run|Popen|call|check_call|check_output)` call contains a string literal mentioning `"scripts/verify.sh"`, does not include `"--static-only"`, and its `cwd` keyword argument is either omitted or a `Name` in `{"REPO_ROOT", "KIT_ROOT"}`, append `f"warning: {stem}:{row.id}: {row.phase} row runs {rel_test_path} which spawns full scripts/verify.sh without VERIFY_SH_ACTIVE=1"`.
   - In `check_epic_readiness.py:check_preflight` (`L185-L189`), after running `check_task_contract.py --design`, iterate `res3.stderr.splitlines()` and for every line starting with `"warning: "` that contains `"scripts/verify.sh"`, append `Finding("R1", "WARN", f"check_task_contract.py --design: {line}")`.

### 6. Critic Metadata Eligibility in Fast-Path Gate 4 Rebinding (`verify_polyglot_registry.py`)

- In `REBIND_ALLOWED_METADATA_PATTERNS` (`L55-L64`), add:
  - `".devtool/epic/<slug>/critic_measurement.md"`
  - `".devtool/epic/<slug>/critic_review.json"`
  - `".devtool/epic/<slug>/critic_design.json"`
- In `_is_rebind_allowed_metadata_path(rel_path: str) -> bool` (`L887-L893`), extend the `len(parts) == 4` `.devtool/epic/<slug>/<fname>` allowlist from `("review_results.md", "principal_review.md")` to `("review_results.md", "principal_review.md", "critic_measurement.md", "critic_review.json", "critic_design.json")`.
- All contract and grading artifacts (`<epic_dir>.md`, `*-design.md`, `bdd_scenarios.md`, `task_*.md`, `handoff.md`, `manual_smoke_checklist.md`, `.devtool/features/**`, `docs/superpowers/**`) remain strictly `False`.
- In `_is_clean_check_exempt(rel_path: str) -> bool` (`L1176-L1205`), exempt `"build/quality"`, `"build/reviews"`, and `".devtool/logs"` (and paths starting with `"build/quality/"`, `"build/reviews/"`, or `".devtool/logs/"`) so `--mark-gate4-complete` and `--rebind-if-code-unchanged` align with `run_external_review.py` and `prove_epic_tests.py` in repositories without `.gitignore` (`[SE-06]`), while continuing to fail closed on any other untracked or dirty file under `build/`.

## Least-Confident Decisions

### LCD-1: Expanding untracked directories in `run_external_review.py:status_lines()` via `-z --untracked-files=all`

- **Assumption**: Switching `status_lines()` from `git status --porcelain` to NUL-delimited `git status --porcelain -z --untracked-files=all` only expands collapsed untracked directory lines (`?? <dir>/`) into per-file untracked lines (`?? <dir>/<file>`) and leaves every tracked modification, rename, `.vscode/settings.json` window-title exemption, and `bookkeeping.is_bookkeeping_path` check equivalent once `tests/test_gfhs_vscode_settings_guard.py` (`L357`, `[SE-01]`) is amended from `"?? .vscode/"` to `"?? .vscode/other.json"`. Not benchmarked on repositories containing tens of thousands of un-ignored untracked files outside `build/`.
- **If wrong**: Either another test or caller asserts collapsed untracked directory strings, or `-uall` adds latency on huge un-ignored untracked trees. It shows first in `task_02`'s `REGRESSION` suite (`test_run_external_review.py`, `test_bookkeeping_paths.py`, `test_gfhs_vscode_settings_guard.py`, `test_vint_reports_and_briefs_integration.py`).
- **Tasks**: `task_02_review_dirty_check_untracked_build_dir.md`

### LCD-2: Removing on-read disk hydration from `resume_context.scan_gate_ledger`

- **Assumption**: No production caller or test depends on `scan_gate_ledger(root)` writing `.devtool/state/gate_ledger.jsonl` to disk during a read, because every write and render path (`record_gate_approval`, `revoke_gate_approval`, `render_gate_ledger_markdown`, `_append_gate_entry_jsonl_only`, and `LifecycleRunner._sync_gate_ledger_fallback`) already calls `hydrate_gate_ledger_jsonl_if_needed(devtool_dir)` under exclusive `gate_ledger_lock`, while `scan_gate_ledger` will now merge both `gate_ledger.jsonl` and `GATE_LEDGER.md` in memory.
- **If wrong**: A caller that inspects `.devtool/state/gate_ledger.jsonl` directly on disk after calling `scan_gate_ledger` on a fresh checkout (before any gate write occurs) finds no JSONL file on disk. It shows first in `task_05`'s `REGRESSION` suite (`test_gate_approval_ledger.py`, `test_resume_context.py`, `test_pcb_back_pressure_integration.py`, `test_pcb_runner_integration.py`).
- **Tasks**: `task_05_utc_timestamp_sorting_in_ledger_readers.md`

### LCD-3: AST-based indirect `scripts/verify.sh` detection in `check_task_contract.py`

- **Assumption**: Matching `subprocess.(run|Popen|call|check_call|check_output)` AST calls that contain a `"scripts/verify.sh"` string literal without `"--static-only"` and with `cwd` omitted or bound to `REPO_ROOT`/`KIT_ROOT` accurately warns on test suites that spawn full repository-wide `verify.sh` runs (such as `tests/test_ohk_docs_and_acceptance.py`) while producing zero false warnings on suites that read `scripts/verify.sh` text or run `verify.sh` inside a temporary `tmp_path` mini-kit fixture (`tests/test_polyglot_gate4.py`).
- **If wrong**: Either a wrapper helper hides the `"scripts/verify.sh"` literal in a module constant (missing an indirect warning) or an existing epic's readiness test unexpectedly triggers `R1 WARN`. It shows first in `task_06`'s `REGRESSION` suite (`test_check_task_contract.py`, `test_check_epic_readiness.py`, `test_pcb_readiness_r10_integration.py`).
- **Tasks**: `task_06_host_memory_gate_env_isolation_in_verify_sh.md`

## Impact Analysis

| File | Change | Existing callers and tests to keep green |
|---|---|---|
| `skills/dev-implementation/resources/scripts/_stack_lifecycle_registry.py` (`2663` lines) | Update 3 `BUILTIN_STACKS` `proof_keep_globs` (`L433-L438`, `L555`, `L596-L602`) | `tests/test_stack_lifecycle_registry.py`, `tests/test_vint_registry_signals.py` (`(amend)`), `tests/test_vint_proof_revert_integration.py` |
| `CHANGELOG.md` | Document nested built-in `proof_keep_globs` and host-gate/ledger hardening | `tests/test_pcb_docs_contract_integration.py` |
| `skills/dev-implementation/resources/scripts/run_external_review.py` (`6739` lines) | NUL-delimited `-z --untracked-files=all` parser in `status_lines` (`L933-L948`) | `skills/dev-implementation/resources/scripts/test_run_external_review.py`, `tests/test_bookkeeping_paths.py`, `tests/test_vint_reports_and_briefs_integration.py`, `tests/test_gfhs_vscode_settings_guard.py` (`(amend)`) |
| `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` (`80` lines) | Anonymize `L6`; add dated erratum note below `L8`; fix `L14`, `L24`, `L34-L35`, `L42` | `check_document.py`, `audit_epic.py` on `verification_integrity` evidence |
| `.devtool/epic/verification_integrity/rust_proof_measurement.md` (`55` lines) | Anonymize `L5` | `check_document.py` |
| `scripts/resume_context.py` (`4852` lines) | `parse_gate_timestamp_utc`, `gate_entry_utc_sort_key` (`L541-L547`), pure read-only `scan_gate_ledger` (`L1818-L1845`), read-only `OSError` guard on `ensure_ledger` (`L2380`, `L2663`) and `migrate_legacy_storage` (`L304-L323`) | `scripts/test_resume_context.py`, `tests/test_gate_approval_ledger.py`, `tests/test_rsdh_harvester_and_pic.py`, `tests/test_pcb_runner_integration.py` |
| `scripts/back_pressure.py` (`441` lines) | Strict ISO-8601 timestamp check (`L171-L210`) + `gate_entry_utc_sort_key` sort (`L224`) | `tests/test_pcb_back_pressure_integration.py` |
| `skills/check-tasks/resources/scripts/check_tasks.py` (`7142` lines) | `_gate_utc_sort_key` in `parse_gate_ledger_entries` (`L3009`) | `tests/test_check_tasks_fsm.py` |
| `skills/quality_check/resources/scripts/_host_heavy_semaphore.py` (`533` lines) | Independent per-signal `hermetic` defaults in `resolve_host_load_gate` (`L203-L232`) | `tests/test_ghc_load_gate.py`, `tests/test_tsl_test_state_lock.py`, `tests/test_hwt_wait_telemetry.py` |
| `skills/quality_check/references/gate4-speed-guide.md` (`206` lines) | Clarify per-signal `VERIFY_SH_ACTIVE=1` / pytest exemption (`L85-L95`) | `check_document.py` |
| `skills/dev-implementation/resources/scripts/check_task_contract.py` (`3614` lines) | `check_full_verify_sh_rows` warning helper (`L3185-L3290`) | `skills/dev-implementation/resources/scripts/test_check_task_contract.py`, `tests/test_slqr_task_and_plan_contracts.py` |
| `skills/dev-implementation/resources/scripts/check_epic_readiness.py` (`1232` lines) | Propagate `scripts/verify.sh` contract warnings as `R1 WARN` (`L185-L190`) | `skills/dev-implementation/resources/scripts/test_check_epic_readiness.py`, `tests/test_pcb_readiness_r10_integration.py` |
| `tests/test_gfhs_fast_path_and_runner.py` (`1422` lines) | `(amend)` Zero `D3NEXUS_HOST_*` and `try/finally` child reaping in `st_04` (`L849-L940`) and `ar_02` (`L1032-L1072`) | Self + `scripts/verify.sh` parallel run |
| `tests/test_ohk_docs_and_acceptance.py` (`422` lines) | `(amend)` Prepend `FAIL` lines in `_assert_verify_sh_passes` (`L380-L388`) | Self |
| `skills/quality_check/resources/scripts/verify_polyglot_registry.py` (`3055` lines) | Add 3 critic metadata filenames to `REBIND_ALLOWED_METADATA_PATTERNS` (`L55-L64`) and `_is_rebind_allowed_metadata_path` (`L887-L893`), and exempt `build/quality`, `build/reviews`, and `.devtool/logs` in `_is_clean_check_exempt` (`L1176-L1205`, `[SE-06]`) | `tests/test_gfhs_fast_path_and_runner.py`, `tests/test_rwc_flutter_cache_env.py`, `tests/test_polyglot_gate4.py` |
| `scripts/verify.sh` (`771` lines) | Register 7 new Section 49 `tests/test_vlh_*.py` suites (`L692`) | Static sections 1–10 (`bash scripts/verify.sh --static-only --quiet`) |

 Charter note: `scripts/verify.sh` (touched in Task `08`) matches `.agents/config/charter.json` `load_bearing_paths`, and `skills/quality_check/references/gate4-speed-guide.md` (touched in Task `06`) matches `behaviour_doc_paths`. All seven tasks of this epic declare `review_tier: "full"`, satisfying `R9` and `R10`, and Gate 5 will surface `load-bearing-path` for Role 1.0 inspection.

## Shared Contract Impact

None — self-contained feature. The repository has no `shared-contracts/` directory.

## Integration Test Plan and Boundary Matrix

Integration test roots: tests
Protected paths: .agents/quality/**, .devtool/epic/verification_and_ledger_hardening/bdd_scenarios.md
Integration results: python3 -m pytest -q --tb=short --maxfail=3 --junitxml=build/test-results/verification-and-ledger-hardening.xml tests/test_vlh_proof_keep_globs_integration.py tests/test_vlh_review_dirty_check_integration.py tests/test_vlh_rust_report_docs_integration.py tests/test_vlh_gate_ledger_utc_integration.py tests/test_vlh_host_gate_and_contract_warn_integration.py tests/test_vlh_rebind_critic_metadata_integration.py tests/test_vlh_e2e_acceptance.py -> build/test-results/verification-and-ledger-hardening.xml

Every test file in this epic carries `integration` or `e2e` in its filename and provides both direct function tests and `Test*Integration` provenance coverage under `tests/`.

| Boundary | Producer | Consumer | Verification Tier |
| :--- | :--- | :--- | :--- |
| Stack `BUILTIN_STACKS` keep globs to negative-proof revert plan | `_stack_lifecycle_registry.proof_keep_globs` | `proof_revert.compute_revert_set` | Tier A Unit + Tier C1 git fixture across nested Rust/Android/iOS paths |
| Git porcelain `-z -uall` stream to review admission & tree mutation check | `git status --porcelain -z --untracked-files=all` | `run_external_review.status_lines`, `blocking_changes`, `tree_changes` | Tier C1 git fixture without `.gitignore` |
| Rust measurement reports to document linter and frozen JSON evidence | `2026-12-13-verification-integrity-rust-proof-measurement.md`, `rust_proof_measurement.md` | `check_document.py`, `evidence/rust_proof_measure.json` integrity | Tier C1 subprocess document linter + git blob check |
| Dual-file gate ledger (`gate_ledger.jsonl` + `GATE_LEDGER.md`) to read-only callers | `resume_context.parse_gate_timestamp_utc`, `scan_gate_ledger` | `resume_context.py --check-gate`, `back_pressure.awaiting_epics`, `check_tasks.parse_gate_ledger_entries` | Tier A Unit + Tier C1 `0o555`/`0o444` read-only filesystem & mixed-TZ git fixtures |
| Environment signals to host load gate and heavy-slot subprocesses | `os.environ` (`VERIFY_SH_ACTIVE`, `D3NEXUS_HOST_*`) | `_host_heavy_semaphore.resolve_host_load_gate`, `test_gfhs_fast_path_and_runner.py` | Tier A Unit + Tier C1 subprocess slot contention under simulated host pressure |
| Task `Verification` rows to readiness `R1` warnings | `check_task_contract.check_full_verify_sh_rows` | `check_task_contract.py --design`, `check_epic_readiness.py` | Tier C1 subprocess on temporary epic fixtures |
| Post-Gate-4 critic commits to receipt rebinding | `git diff --name-only <verified_code_sha>..HEAD` | `verify_polyglot_registry.py --rebind-if-code-unchanged` | Tier A Unit + Tier C1 git fixture with certified `gate4_receipt.json` |

## Verification Environment

- **Data Isolation**: Every test builds its own git repository, `.devtool/state` directory, lock directory, and home directory inside a pytest `tmp_path`, with `GIT_CONFIG_GLOBAL=/dev/null` and `HOME` and `REAL_HOME` pointing into `tmp_path`. Any `chmod(0o555)` / `chmod(0o444)` permission test restores `0o755` / `0o644` in a `try/finally` block so pytest `tmp_path` cleanup never fails.
- **No external model is called**: No test in this epic invokes `claude`, `codex`, `kiro`, `agy`, or `ollama`.
- **Forbidden Live Stores**: The live `.devtool/state/` directory of this checkout, `~/.claude`, `~/.codex`, `~/.gemini`, host heavy-slot locks outside `tmp_path`, and any network endpoint. Read-only inspection of tracked kit files (`scripts/verify.sh`, `docs/reports/...`, `.devtool/epic/verification_integrity/...`, `.devtool/features/task_04_...`) is permitted in read-only assertions only. No task declares any `Needs` variable.
- **Live-store sentinel**: Task `01` (`tests/test_vlh_proof_keep_globs_integration.py`) includes `test_vlh_ar_01_fixtures_stay_inside_tmp_path`, verifying that temporary git fixtures and state paths resolve strictly under `tmp_path`.

## Comprehensive BDD Scenario Coverage

All 28 scenarios (`VLH-HP-01`..`VLH-HP-07`, `VLH-EC-01`..`VLH-EC-07`, `VLH-ST-01`..`VLH-ST-04`, `VLH-AR-01`..`VLH-AR-05`, `VLH-FR-01`..`VLH-FR-05`) across Happy Path, Edge Cases, State Transitions, Architecture and Isolation, and Fault Resilience are specified in [bdd_scenarios.md](bdd_scenarios.md).

## Rollout Strategy and Mitigation

- **Parallel Wave 1, single Wave 2**: Tasks `01`, `02`, `03`, `05`, `06`, and `07` have completely disjoint `Allowed files` and execute concurrently in Wave 1. Task `08` depends on all six Wave 1 tasks, runs cross-component end-to-end acceptance tests, and registers all seven new `tests/test_vlh_*.py` suites in Section 49 of `scripts/verify.sh`.
- **Backlog preservation for Epic B**: `.devtool/features/task_04_drop_design_critic_fold_into_principal_review.md` remains untouched at `status: "backlog"` (`epic: "project_charter_backpressure_followups"`) so Epic B (`merged_red_team_review_consolidation`) consumes it immediately after Gate 5 of this epic.
- **Safe rollback**: Each Wave 1 task touches an isolated subsystem and can be reverted independently without affecting sibling components; reverting Task `08` removes only Section 49 from `scripts/verify.sh` and `tests/test_vlh_e2e_acceptance.py`.

## Kanban Tasks Breakdown

1. [Task 01](task_01_keep_globs_match_nested_build_files.md) — Nested built-in `proof_keep_globs` (`**/.cargo/config.toml`, `**/gradle/**`, `**/*.xcodeproj/**`) in `_stack_lifecycle_registry.py`, `CHANGELOG.md` entry, `(amend)` update in `tests/test_vint_registry_signals.py`, and `tests/test_vlh_proof_keep_globs_integration.py` (`VLH-HP-01`, `VLH-EC-01`, `VLH-AR-01`; `review_tier: "full"`).
2. [Task 02](task_02_review_dirty_check_untracked_build_dir.md) — NUL-delimited `git status --porcelain -z --untracked-files=all` dirty check in `run_external_review.py:status_lines()`, `(amend)` update in `tests/test_gfhs_vscode_settings_guard.py`, and `tests/test_vlh_review_dirty_check_integration.py` (`VLH-HP-02`, `VLH-EC-02`, `VLH-FR-01`; `LCD-1`; `review_tier: "full"`).
3. [Task 03](task_03_rust_measurement_report_wording.md) — Rust proof measurement report wording fixes and repository anonymization in `docs/reports/2026-12-13-verification-integrity-rust-proof-measurement.md` and `.devtool/epic/verification_integrity/rust_proof_measurement.md`, verified by `tests/test_vlh_rust_report_docs_integration.py` (`VLH-HP-03`, `VLH-AR-02`; `review_tier: "full"`).
4. [Task 05](task_05_utc_timestamp_sorting_in_ledger_readers.md) — Pure read-only `scan_gate_ledger` in-memory merge in `scripts/resume_context.py` and shared UTC chronological timestamp sorting across `scripts/resume_context.py`, `scripts/back_pressure.py`, and `skills/check-tasks/resources/scripts/check_tasks.py`, verified by `tests/test_vlh_gate_ledger_utc_integration.py` (`VLH-HP-04`, `VLH-EC-03`, `VLH-ST-01`, `VLH-AR-03`, `VLH-FR-02`; `LCD-2`; `review_tier: "full"`).
5. [Task 06](task_06_host_memory_gate_env_isolation_in_verify_sh.md) — Independent per-signal hermetic host-gate defaults in `_host_heavy_semaphore.py` and `gate4-speed-guide.md`, `(amend)` subprocess env isolation and child reaping in `tests/test_gfhs_fast_path_and_runner.py`, `(amend)` `FAIL`-suite extraction in `tests/test_ohk_docs_and_acceptance.py`, and design-time full `scripts/verify.sh` row warnings in `check_task_contract.py` and `check_epic_readiness.py`, verified by `tests/test_vlh_host_gate_and_contract_warn_integration.py` (`VLH-HP-05`, `VLH-EC-04`, `VLH-EC-05`, `VLH-ST-02`, `VLH-FR-03`; `LCD-3`; `review_tier: "full"`).
6. [Task 07](task_07_rebind_allow_critic_measurement_metadata.md) — Allow `critic_measurement.md`, `critic_review.json`, and `critic_design.json` in `verify_polyglot_registry.py` (`REBIND_ALLOWED_METADATA_PATTERNS` and `_is_rebind_allowed_metadata_path`), verified by `tests/test_vlh_rebind_critic_metadata_integration.py` (`VLH-HP-06`, `VLH-EC-06`, `VLH-ST-03`, `VLH-FR-04`; `review_tier: "full"`).
7. [Task 08](task_08_end_to_end_acceptance_and_suite_registration.md) — End-to-end cross-component acceptance suite `tests/test_vlh_e2e_acceptance.py`, `_is_clean_check_exempt` un-ignored `build/quality` symmetry in `verify_polyglot_registry.py` (`[SE-06]`), and Section 49 registration of all seven new `tests/test_vlh_*.py` suites in `scripts/verify.sh` (`VLH-HP-07`, `VLH-EC-07`, `VLH-ST-04`, `VLH-AR-04`, `VLH-AR-05`, `VLH-FR-05`; `R10` load-bearing path; `review_tier: "full"`).

Dependencies: Tasks `01`, `02`, `03`, `05`, `06`, and `07` run in parallel (Layer 1); all six block Task `08` (Layer 2). Follow-up number `04` (`task_04_drop_design_critic_fold_into_principal_review.md`) is intentionally reserved in `.devtool/features/` as `status: "backlog"` for Epic B.

## Spec Errata

- **[SE-01] `tests/test_gfhs_vscode_settings_guard.py` requires an `(amend)` marker for per-file untracked output under `--untracked-files=all` (Ref: Source Spec, Section 2.2 and Section 4)**: `tests/test_gfhs_vscode_settings_guard.py:357` asserts `changed == ["?? .vscode/"]` when `.vscode/other.json` is left behind inside an untracked `.vscode/` directory. With `status_lines()` upgraded to `git status --porcelain -z --untracked-files=all`, git reports the exact untracked sibling file `["?? .vscode/other.json"]` instead of the collapsed directory `"?? .vscode/"`. Task `02` therefore declares `tests/test_gfhs_vscode_settings_guard.py (amend) — status_lines --untracked-files=all reports exact untracked sibling file '?? .vscode/other.json' instead of collapsed directory '?? .vscode/'` and updates line 357 accordingly, while keeping critic-rebind tests in a dedicated new file `tests/test_vlh_rebind_critic_metadata_integration.py` so Tasks `06` and `07` have zero `Allowed files` overlap.
- **[SE-02] Canonical `(amend) — <reason>` bullet grammar in task contracts (Ref: Source Spec, Section 4)**: Section 4 of the spec wrote `(amend: <reason>)` as prose shorthand. Per `verification-row-grammar.md` Rule 9, `task_contract.py` parses `(amend)` only as a standalone token before an em-dash/hyphen reason (`- \`path/to/test.py\` (amend) — <reason>`). Every task contract in Step 2 uses the canonical `(amend) — <reason>` syntax.
- **[SE-03] AST-scoped indirect `scripts/verify.sh` detection and `--static-only` exemption in `check_task_contract.py` (Ref: Source Spec, Section 2.5 item 4)**: Section 2.5 item 4 of the spec proposed warning whenever a target test file's source text contains the substring `"scripts/verify.sh"`. A repository scan showed that over a dozen existing acceptance and unit test suites contain `"scripts/verify.sh"` solely as a fixture string or `read_text()` target without spawning `verify.sh`, and `tests/test_polyglot_gate4.py` spawns `verify.sh` only against a 1-test `tmp_path` mini-kit (`cwd=kit`), while `TIER-B` rows legitimately run `bash scripts/verify.sh --static-only --quiet`. `check_full_verify_sh_rows` therefore exempts `--static-only` invocations and scopes indirect test-file detection to AST `subprocess.(run|Popen|call|check_call|check_output)` calls referencing `"scripts/verify.sh"` without `"--static-only"` where `cwd` is omitted or bound to `REPO_ROOT`/`KIT_ROOT`.
- **[SE-04] Guarding `ensure_ledger(root)` and legacy storage migration against `OSError` on read-only harvests in `scripts/resume_context.py` (Ref: Source Spec, Section 2.4 item 1 and Section 3 invariant 2)**: Making `scan_gate_ledger` read-only alone is not sufficient for `VLH-AR-03` (`resume_context.py --json --epic demo` on a `0o555`/`0o444` `.devtool` fixture without `PROJECT_LEDGER.md`), because `collect_harvest_data` (`scripts/resume_context.py:2663`) and `scan_project_ledger` (`:2380`) call `ensure_ledger(root)` (`:332-338`), which attempts to create `.devtool/PROJECT_LEDGER.md` and raises `PermissionError`. Task `05` therefore wraps `ensure_ledger(root)` in `collect_harvest_data` and `scan_project_ledger` as `try: ledger_path = ensure_ledger(root) except OSError: ledger_path = root / ".devtool" / "PROJECT_LEDGER.md"` (and suppresses `OSError` around `migrate_legacy_storage` writes), preserving writable bootstrap behavior while guaranteeing read-only harvests never write or fail with `PermissionError`.
- **[SE-05] Narrowing `_assert_verify_sh_passes` failure-line extraction regex to leading `FAIL` prefix (Ref: Source Spec, Section 2.5 item 3)**: Section 2.5 item 3 of the spec cited `^\s*(?:FAIL\b|not ok\b|❌)` as an illustrative pattern for failing suite lines. Inspection of `scripts/verify.sh` (`L34`, `L54`, `L737`) shows that `scripts/verify.sh` emits failure summary lines exclusively with a leading `  FAIL ` prefix and never emits `not ok` or `❌`. Module Contracts §5 item 3 and Task `06` therefore match `r"^\s*FAIL\b"` specifically.
- **[SE-06] Aligning `verify_polyglot_registry._is_clean_check_exempt` with `run_external_review` and `prove_epic_tests` on un-ignored `build/quality` receipts (Ref: Source Spec, Section 2.2, Section 2.6, and Section 3 invariant 3)**: End-to-end execution of `VLH-EC-07` and `VLH-FR-05` in Task `08` exposed an asymmetry between `run_external_review.py` / `prove_epic_tests.py` (which exempt `build/quality/`, `build/reviews/`, and `.devtool/logs/`) and `verify_polyglot_registry.py:_is_clean_check_exempt` (`L1176-L1205`), which relied solely on `scripts/_bookkeeping_paths.py` and therefore rejected its own untracked `build/quality/gate4_receipt.json` as `dirty_working_tree` during `--mark-gate4-complete` and `--rebind-if-code-unchanged` in repositories without `.gitignore`. Task `08` extends `_is_clean_check_exempt` in `verify_polyglot_registry.py` to exempt `build/quality`, `build/reviews`, and `.devtool/logs` (and paths under those three prefixes), while keeping all other paths under `build/` (such as `build/dist/bundle.js` and `build/rogue.txt`) strictly non-exempt.
